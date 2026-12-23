"""Minimal MQTT 3.1.1 QoS 0 client with bounded socket reads."""
from time import ticks_ms, ticks_add, ticks_diff, sleep_ms
import errno
from cz_net import open_tcp, read_exact, write_all

MAX_PACKET_BYTES = 4096
RECEIVE_POLL_MS = 10


def mqtt_string(value):
    data = value.encode() if isinstance(value, str) else value
    if len(data) > 65535:
        raise ValueError("MQTT string too long")
    return bytes((len(data) >> 8, len(data) & 255)) + data


def remaining_length(value):
    result = bytearray()
    while True:
        byte = value % 128
        value //= 128
        result.append(byte | (128 if value else 0))
        if not value:
            return result


class Client:
    def __init__(self, host, port, client_id, context=None, timeout=20):
        self.host = host
        self.port = port
        self.client_id = client_id
        self.context = context
        self.timeout = timeout
        self.stream = None
        self.raw_socket = None
        self.packet_id = 0
        self.connected = False

    def _send(self, header, payload):
        if len(payload) > MAX_PACKET_BYTES:
            raise ValueError("MQTT packet exceeds limit")
        write_all(self.stream, bytes((header,)) + remaining_length(len(payload)) + payload)

    def _set_timeout(self, timeout):
        # The native TLS stream has no socket settimeout method.
        self.raw_socket.settimeout(timeout)

    def _read_until(self, size, deadline, idle=False):
        if deadline is None:
            return read_exact(self.stream, size)
        result = bytearray()
        while len(result) < size:
            remaining = ticks_diff(deadline, ticks_ms())
            if remaining <= 0:
                if idle and not result:
                    return None
                raise OSError("MQTT packet receive deadline exceeded")
            try:
                part = self.stream.read(size - len(result))
            except OSError as error:
                code = error.args[0] if error.args else None
                if code not in (errno.EAGAIN, errno.EWOULDBLOCK,
                                -errno.EAGAIN, -errno.EWOULDBLOCK):
                    raise
                part = None
            if part is None:
                sleep_ms(min(RECEIVE_POLL_MS, remaining))
                continue
            if part == b"":
                raise OSError("Peer closed before complete MQTT packet")
            result.extend(part)
        return bytes(result)

    def _receive(self, first=None, deadline=None):
        if first is None:
            first = self._read_until(1, deadline)[0]
        length = 0
        multiplier = 1
        for _ in range(4):
            byte = self._read_until(1, deadline)[0]
            length += (byte & 127) * multiplier
            if length > MAX_PACKET_BYTES:
                raise ValueError("MQTT packet exceeds limit")
            if not byte & 128:
                return first, self._read_until(length, deadline)
            multiplier *= 128
        raise ValueError("Invalid MQTT remaining length")

    def connect(self):
        raw = open_tcp(self.host, self.port, self.timeout)
        self.raw_socket = raw
        self.stream = raw
        try:
            if self.context is not None:
                self.stream = self.context.wrap_socket(raw, server_hostname=self.host)
            payload = b"\x00\x04MQTT\x04\x02\x00\x3c" + mqtt_string(self.client_id)
            self._send(0x10, payload)
            header, reply = self._receive()
            if header != 0x20 or reply != b"\x00\x00":
                raise OSError("MQTT connection rejected")
            self.connected = True
            print("[MQTT] Connected")
        except BaseException:
            self.close()
            raise

    def subscribe(self, topic):
        self.packet_id = self.packet_id % 65535 + 1
        pid = bytes((self.packet_id >> 8, self.packet_id & 255))
        self._send(0x82, pid + mqtt_string(topic) + b"\x00")
        for _ in range(16):
            header, payload = self._receive()
            if header >> 4 == 3:
                print("[MQTT] Early retained/message packet skipped")
                continue
            if header != 0x90 or payload != pid + b"\x00":
                raise OSError("MQTT QoS 0 subscription not confirmed")
            print("[MQTT] Subscribed:", topic)
            return
        raise OSError("MQTT SUBACK not received within packet limit")

    def publish(self, topic, data):
        self._send(0x30, mqtt_string(topic) + data)
        print("[MQTT] Published bytes:", len(data))

    def wait_echo(self, topic, expected, timeout_ms=20000):
        target = topic.encode() if isinstance(topic, str) else topic
        deadline = ticks_add(ticks_ms(), timeout_ms)
        while True:
            remaining = ticks_diff(deadline, ticks_ms())
            if remaining <= 0:
                raise OSError("MQTT echo timeout")
            self._set_timeout(remaining / 1000)
            header, payload = self._receive()
            if header >> 4 == 13:
                continue
            if header >> 4 != 3 or header & 6 or len(payload) < 2:
                raise ValueError("Unsupported MQTT packet")
            size = payload[0] * 256 + payload[1]
            if size > len(payload) - 2:
                raise ValueError("Invalid MQTT topic length")
            received_topic = payload[2:2 + size]
            message = payload[2 + size:]
            if received_topic == target and message == expected:
                print("[MQTT] Publish loopback confirmed:", topic)
                self._set_timeout(self.timeout)
                return
            print("[MQTT] Other message ignored; bytes:", len(message))

    def wait_message(self, topic, timeout_ms):
        """Return one QoS 0 message, or None after an idle receive timeout."""
        if timeout_ms <= 0:
            raise ValueError("MQTT receive timeout must be positive")
        target = topic.encode() if isinstance(topic, str) else topic
        deadline = ticks_add(ticks_ms(), timeout_ms)
        try:
            self.raw_socket.setblocking(False)
            while True:
                remaining = ticks_diff(deadline, ticks_ms())
                if remaining <= 0:
                    return None
                first = self._read_until(1, deadline, idle=True)
                if first is None:
                    return None
                header, payload = self._receive(first[0], deadline)
                if header == 0xD0 and not payload:
                    continue
                if header >> 4 != 3 or header & 6 or len(payload) < 2:
                    raise ValueError("Unsupported MQTT packet")
                size = payload[0] * 256 + payload[1]
                if not size or size > len(payload) - 2:
                    raise ValueError("Invalid MQTT topic length")
                if payload[2:2 + size] == target:
                    return payload[2 + size:]
        finally:
            self._set_timeout(self.timeout)

    def disconnect(self):
        try:
            if self.connected and self.stream is not None:
                self._send(0xE0, b"")
                print("[MQTT] DISCONNECT sent")
        finally:
            self.close()

    def close(self):
        stream = self.stream
        raw = self.raw_socket
        self.stream = None
        self.raw_socket = None
        self.connected = False
        try:
            if stream is not None:
                stream.close()
        finally:
            if raw is not None and raw is not stream:
                raw.close()
