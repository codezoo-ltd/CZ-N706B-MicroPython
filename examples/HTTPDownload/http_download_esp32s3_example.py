"""ESP32-S3 HTTPDownload. Replaces /http_10k.bin and its .part file."""
import socket
import os
import errno
import hashlib
import binascii
import gc
from cz_dns import resolve_ipv4
import sys
import network
from machine import Pin, UART
from time import sleep_ms, ticks_ms, ticks_diff
from lte import LTE, UART_RX_BUFFER_BYTES


APN = "simplio.apn"
MODEM_BAUD = 115200
MODEM_UART_ID = 2
MODEM_TX_PIN = 17
MODEM_RX_PIN = 18
PWRKEY_PIN = 2
LDO_EN_PIN = 1
LDO_START_DELAY_MS = 100
REGISTRATION_TIMEOUT_MS = 90000
PPP_TIMEOUT_MS = 30000
SERVER_HOST = "dl.testfile.cc"
SERVER_PORT = 80
DOWNLOAD_PATH = "/10kb.dat"
TARGET_FILE = "/http_10k.bin"
TEMP_FILE = TARGET_FILE + ".part"
EXPECTED_BYTES = 10240
READ_BYTES = 512
SOCKET_TIMEOUT_S = 60


MAX_HEADER_BYTES = 16384


def read_exact(stream, size):
    result = bytearray()
    while len(result) < size:
        part = stream.read(size - len(result))
        if not part:
            raise OSError("Peer closed before complete data")
        result.extend(part)
    return bytes(result)


def write_all(stream, data):
    offset = 0
    while offset < len(data):
        count = stream.write(memoryview(data)[offset:])
        if not count:
            raise OSError("Socket write did not complete")
        offset += count


def read_line(stream, limit=2048):
    result = bytearray()
    while len(result) < limit:
        ch = stream.read(1)
        if not ch:
            raise OSError("Peer closed before line ending")
        result.extend(ch)
        if ch == b"\n":
            if not result.endswith(b"\r\n"):
                raise ValueError("Invalid CRLF line ending")
            return bytes(result[:-2])
    raise ValueError("Protocol line exceeds limit")


class Response:
    def __init__(self, stream):
        self.stream = stream
        self.closed = False
        status = read_line(stream).split(b" ", 2)
        if len(status) < 2 or not status[0].startswith(b"HTTP/1."):
            raise ValueError("Invalid HTTP status line")
        self.status = int(status[1])
        self.headers = {}
        total = 0
        while True:
            line = read_line(stream)
            total += len(line) + 2
            if total > MAX_HEADER_BYTES:
                raise ValueError("HTTP headers exceed limit")
            if not line:
                break
            if b":" not in line:
                raise ValueError("Invalid HTTP header")
            key, value = line.split(b":", 1)
            key = key.decode().strip().lower()
            value = value.decode().strip()
            if key in ("content-length", "transfer-encoding") and key in self.headers:
                raise ValueError("Ambiguous HTTP body framing")
            self.headers[key] = value
        transfer = self.headers.get("transfer-encoding", "").lower()
        if transfer not in ("", "chunked"):
            raise ValueError("Unsupported HTTP transfer encoding")
        if transfer and "content-length" in self.headers:
            raise ValueError("Ambiguous HTTP body framing")
        self.chunked = transfer == "chunked"
        self.remaining = int(self.headers.get("content-length", "-1"))
        if self.remaining < -1:
            raise ValueError("Invalid HTTP body length")
        self.chunk_remaining = 0
        self.done = False

    def read(self, size=512):
        if size <= 0:
            raise ValueError("Body read size must be positive")
        if self.done:
            return b""
        if self.chunked:
            if self.chunk_remaining == 0:
                line = read_line(self.stream, 128).split(b";", 1)[0]
                self.chunk_remaining = int(line, 16)
                if self.chunk_remaining < 0:
                    raise ValueError("Invalid chunk size")
                if self.chunk_remaining == 0:
                    trailer_bytes = 0
                    while True:
                        trailer = read_line(self.stream)
                        trailer_bytes += len(trailer) + 2
                        if trailer_bytes > MAX_HEADER_BYTES:
                            raise ValueError("HTTP trailers exceed limit")
                        if not trailer:
                            break
                    self.done = True
                    return b""
            data = read_exact(self.stream, min(size, self.chunk_remaining))
            self.chunk_remaining -= len(data)
            if self.chunk_remaining == 0 and read_exact(self.stream, 2) != b"\r\n":
                raise ValueError("Invalid chunk terminator")
            return data
        if self.remaining == 0:
            self.done = True
            return b""
        if self.remaining > 0:
            data = self.stream.recv(min(size, self.remaining))
            if not data:
                raise OSError("Peer closed before Content-Length")
            self.remaining -= len(data)
            return data
        data = self.stream.recv(size)
        if not data:
            self.done = True
            return b""
        return data

    def close(self):
        if not self.closed:
            self.stream.close()
            self.closed = True


def request(address):
    stream = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        stream.settimeout(SOCKET_TIMEOUT_S)
        stream.connect((address, SERVER_PORT))
        host = SERVER_HOST if SERVER_PORT == 80 else "{}:{}".format(SERVER_HOST, SERVER_PORT)
        message = (
            "GET {} HTTP/1.1\r\nHost: {}\r\nRange: bytes=0-{}\r\n"
            "Accept-Encoding: identity\r\nConnection: close\r\n\r\n"
        ).format(DOWNLOAD_PATH, host, EXPECTED_BYTES - 1)
        print("[HTTP] GET", DOWNLOAD_PATH)
        write_all(stream, message.encode())
        return Response(stream)
    except BaseException:
        stream.close()
        raise


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def prepare_download_files():
    # Delete only the two configured download paths, before enabling PPP.
    for path in (TARGET_FILE, TEMP_FILE):
        try:
            os.remove(path)
        except OSError as error:
            if not error.args or error.args[0] != errno.ENOENT:
                print("[FILE ERROR] Cannot remove:", path)
                raise
            print("[FILE] Absent; deletion skipped:", path)
        else:
            print("[FILE] Deleted existing file:", path)


def application(address):
    response = None
    created = False
    sha = hashlib.sha256()
    count = 0
    buffer = bytearray(EXPECTED_BYTES)
    try:
        response = request(address)
        print("[HTTP STATUS]", response.status)
        if response.status not in (200, 206):
            raise OSError("Download HTTP status not 200/206", response.status)
        if response.status == 206:
            content_range = response.headers.get("content-range", "")
            expected = "bytes 0-{}/".format(EXPECTED_BYTES - 1)
            if not content_range.startswith(expected):
                raise ValueError("Unexpected HTTP range response")
        length = response.headers.get("content-length")
        if length is not None and int(length) != EXPECTED_BYTES:
            raise ValueError("Download content length differs from expected size")
        print("[HTTP RX] Length:", length, "range:", response.headers.get("content-range"),
              "timeout s:", SOCKET_TIMEOUT_S)
        start = last = ticks_ms()
        progress = 0
        try:
            while True:
                block = response.read(READ_BYTES)
                if not block:
                    break
                if count + len(block) > EXPECTED_BYTES:
                    raise ValueError("Download exceeds requested size")
                buffer[count:count + len(block)] = block
                count += len(block)
                last = ticks_ms()
                if count >= progress:
                    print("[HTTP RX]", count, "/", EXPECTED_BYTES, "ms:", ticks_diff(last, start))
                    progress = (count // 1024 + 1) * 1024
        except OSError as error:
            print("[HTTP RX FAIL] bytes:", count, "remaining:", EXPECTED_BYTES - count,
                  "idle ms:", ticks_diff(ticks_ms(), last), repr(error))
            raise
        response.close()
        if count != EXPECTED_BYTES:
            raise ValueError("Incomplete download")
        sha.update(buffer)
        with open(TEMP_FILE, "wb") as file:
            created = True
            if file.write(buffer) != count:
                raise OSError("Download file write incomplete")
        if count != EXPECTED_BYTES or os.stat(TEMP_FILE)[6] != EXPECTED_BYTES:
            raise ValueError("Downloaded file size mismatch")
        os.rename(TEMP_FILE, TARGET_FILE)
        print("[FILE]", TARGET_FILE, "bytes:", count)
        print("[SHA256]", binascii.hexlify(sha.digest()).decode())
        return True
    finally:
        if response is not None:
            response.close()
        if created and exists(TEMP_FILE):
            os.remove(TEMP_FILE)


def main():
    print("[INFO] HTTPDownload / one run")
    print("[FIRMWARE]", sys.implementation)
    print("[PPP] Available:", hasattr(network, "PPP"))
    if sys.platform != "esp32" or not hasattr(network, "PPP"):
        raise RuntimeError("Use ESP32-S3 MicroPython with network.PPP")
    print("[UART] ID/TX/RX/baud/rxbuf:", MODEM_UART_ID, MODEM_TX_PIN,
          MODEM_RX_PIN, MODEM_BAUD, UART_RX_BUFFER_BYTES)
    print("[GPIO] LDO_EN/PWRKEY:", LDO_EN_PIN, PWRKEY_PIN)
    prepare_download_files()
    ldo_en = Pin(LDO_EN_PIN, Pin.OUT, value=0)
    modem = None
    failed = False
    stage = "UART setup"
    try:
        ldo_en.value(1)
        sleep_ms(LDO_START_DELAY_MS)
        uart = UART(
            MODEM_UART_ID,
            baudrate=MODEM_BAUD,
            tx=Pin(MODEM_TX_PIN),
            rx=Pin(MODEM_RX_PIN),
        )
        stage = "LTE driver initialization"
        modem = LTE(APN, uart, pwrkey_pin=PWRKEY_PIN, ldo_en_pin=None)
        gc.collect()
        print("[MEM] Free bytes:", gc.mem_free())
        stage = "Power, AT, registration and PPP"
        print("[STEP]", stage)
        config = modem.start_ppp(
            registration_timeout_ms=REGISTRATION_TIMEOUT_MS,
            ppp_timeout_ms=PPP_TIMEOUT_MS,
        )
        stage = "PPP address check"
        if len(config) != 4 or not config[0] or config[0] == "0.0.0.0":
            raise OSError("PPP did not provide an IP address")
        # ESP32-S3 PPP.ifconfig() on the tested build returns gateway before netmask.
        ip, gateway, netmask, dns = config
        for label, value in (("IP", ip), ("NETMASK", netmask),
                             ("GATEWAY", gateway), ("DNS", dns)):
            print("[PPP] {}: {}".format(label, value))
        stage = "DNS lookup"
        address = resolve_ipv4(SERVER_HOST, dns)
        stage = "HTTP download"
        application(address)
    except BaseException as error:
        failed = True
        print("[FAIL]", stage, repr(error))
        raise
    finally:
        try:
            if modem is not None:
                print("[STEP] Stop PPP and power off modem")
                modem.power_off()
                print("[STATE] PPP stopped; modem AT silence confirmed")
        except Exception as error:
            print("[SHUTDOWN ERROR]", repr(error))
            if not failed:
                raise
        finally:
            ldo_en.value(0)
            print("[STATE] LDO_EN = LOW")
    print("[PASS] HTTPDownload completed and modem power released")


if __name__ == "__main__":
    main()
