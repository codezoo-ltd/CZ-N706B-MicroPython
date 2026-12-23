"""Minimal MQTT 3.1.1 QoS 0 client with bounded socket reads."""
from time import ticks_ms, ticks_add, ticks_diff, sleep_ms
import errno
import binascii
from cz_net import open_tcp, read_exact, write_all

MAX_PACKET_BYTES = 4096
TLS_POLL_INTERVAL_MS = 10
TLS_PROGRESS_INTERVAL_MS = 5000


class _TLSStream:
    """Bound deferred TLS reads and writes without SSL socket-only methods."""
    def __init__(self, stream, timeout):
        self.stream = stream
        self.timeout = timeout

    def settimeout(self, timeout):
        self.timeout = timeout

    def _transfer(self, operation, value):
        started = ticks_ms()
        deadline = ticks_add(started, int(self.timeout * 1000))
        next_progress = ticks_add(started, TLS_PROGRESS_INTERVAL_MS)
        while True:
            remaining = ticks_diff(deadline, ticks_ms())
            if remaining <= 0:
                raise OSError(errno.ETIMEDOUT)
            try:
                result = operation(value)
            except OSError as error:
                code = error.args[0] if error.args else None
                if code not in (errno.EAGAIN, getattr(errno, "EWOULDBLOCK", errno.EAGAIN)):
                    raise
                result = None
            if result is not None:
                return result
            if ticks_diff(ticks_ms(), next_progress) >= 0:
                print("[MQTT TLS WAIT] elapsed ms:", ticks_diff(ticks_ms(), started))
                next_progress = ticks_add(ticks_ms(), TLS_PROGRESS_INTERVAL_MS)
            remaining = ticks_diff(deadline, ticks_ms())
            if remaining > 0:
                sleep_ms(min(TLS_POLL_INTERVAL_MS, remaining))

    def read(self, size):
        return self._transfer(self.stream.read, size)

    def write(self, data):
        return self._transfer(self.stream.write, data)

    def write_all(self, data):
        timeout = self.timeout
        deadline = ticks_add(ticks_ms(), int(timeout * 1000))
        offset = 0
        try:
            while offset < len(data):
                remaining = ticks_diff(deadline, ticks_ms())
                if remaining <= 0:
                    raise OSError(errno.ETIMEDOUT)
                self.timeout = remaining / 1000
                count = self.write(memoryview(data)[offset:])
                if not count:
                    raise OSError("TLS socket write did not complete")
                offset += count
        finally:
            self.timeout = timeout

    def close(self):
        self.stream.close()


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

    def _set_timeout(self, timeout):
        # MicroPython TLS streams may not expose socket timeout methods.
        if isinstance(self.stream, _TLSStream):
            self.stream.settimeout(timeout)
            return
        sock = self.raw_socket if self.raw_socket is not None else self.stream
        if sock is None:
            raise OSError("MQTT socket is not open")
        sock.settimeout(timeout)

    def _send(self, header, payload):
        if len(payload) > MAX_PACKET_BYTES:
            raise ValueError("MQTT packet exceeds limit")
        packet = bytes((header,)) + remaining_length(len(payload)) + payload
        if isinstance(self.stream, _TLSStream):
            self.stream.write_all(packet)
        else:
            write_all(self.stream, packet)
        return len(packet)

    def _read_until(self, size, deadline):
        if deadline is None:
            return read_exact(self.stream, size)
        result = bytearray()
        while len(result) < size:
            remaining = ticks_diff(deadline, ticks_ms())
            if remaining <= 0:
                raise OSError("MQTT packet receive deadline exceeded")
            self._set_timeout(remaining / 1000)
            part = self.stream.read(size - len(result))
            if not part:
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
        started = ticks_ms()
        stage = "TCP connect"
        raw = None
        try:
            print("[MQTT CONNECT] TCP connect; port:", self.port)
            raw = open_tcp(self.host, self.port, self.timeout)
            self.raw_socket = raw
            self.stream = raw
            print("[MQTT CONNECT] TCP connected; elapsed ms:", ticks_diff(ticks_ms(), started))
            if self.context is not None:
                stage = "TLS wrap"
                print("[MQTT CONNECT] Creating nonblocking TLS stream with endpoint SNI")
                raw.setblocking(False)
                tls = self.context.wrap_socket(
                    raw, server_hostname=self.host, do_handshake_on_connect=False)
                self.stream = _TLSStream(tls, self.timeout)
                print("[MQTT CONNECT] TLS stream ready; handshake deferred; elapsed ms:",
                      ticks_diff(ticks_ms(), started))
            self._set_timeout(self.timeout)
            payload = b"\x00\x04MQTT\x04\x02\x00\x3c" + mqtt_string(self.client_id)
            packet = b"\x10" + remaining_length(len(payload)) + payload
            print("[MQTT CONNECT PACKET] Prepared bytes:", len(packet))
            print("[MQTT CONNECT PACKET] HEX:", binascii.hexlify(packet).decode())
            stage = "CONNECT send"
            if self.context is not None:
                stage = "TLS handshake / CONNECT send"
                print("[MQTT CONNECT] TLS handshake and CONNECT write; timeout s:", self.timeout)
            written = self._send(0x10, payload)
            print("[MQTT CONNECT] CONNECT written; client ID:", self.client_id, "bytes:", written)
            if isinstance(self.stream, _TLSStream):
                cipher = getattr(self.stream.stream, "cipher", None)
                if cipher is not None:
                    try:
                        print("[MQTT TLS] Negotiated:", cipher())
                    except Exception as error:
                        print("[MQTT TLS] Cipher query unavailable:", repr(error))
                else:
                    print("[MQTT TLS] Cipher query not supported by this firmware")
            print("[MQTT CONNECT] Waiting for CONNACK; timeout s:", self.timeout)
            stage = "CONNACK receive"
            header, reply = self._receive(deadline=ticks_add(ticks_ms(), self.timeout * 1000))
            print("[MQTT CONNECT] Reply header:", hex(header), "payload bytes:", len(reply))
            if header == 0x20 and len(reply) == 2:
                print("[MQTT CONNECT] CONNACK flags:", reply[0], "return code:", reply[1])
            if header != 0x20 or reply != b"\x00\x00":
                raise OSError("MQTT connection rejected")
            self.connected = True
            print("[MQTT] Connected")
        except BaseException as error:
            print("[MQTT CONNECT FAIL] Stage:", stage, "elapsed ms:",
                  ticks_diff(ticks_ms(), started), "error:", repr(error))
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

    def wait_message(self, topic, timeout_ms=60000):
        """Return the first QoS 0 payload, or None on an idle receive timeout.

        The deadline covers all packets and fragments. A timeout inside a
        partial packet is an error; the caller must close the socket.
        """
        if timeout_ms <= 0:
            raise ValueError("MQTT receive timeout must be positive")
        target = topic.encode() if isinstance(topic, str) else topic
        deadline = ticks_add(ticks_ms(), timeout_ms)
        try:
            while True:
                remaining = ticks_diff(deadline, ticks_ms())
                if remaining <= 0:
                    return None
                self._set_timeout(remaining / 1000)
                try:
                    first = self.stream.read(1)
                except OSError as error:
                    if error.args and error.args[0] == errno.ETIMEDOUT:
                        return None
                    raise
                if not first:
                    raise OSError("MQTT peer closed while waiting for message")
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
