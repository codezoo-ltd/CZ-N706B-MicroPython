"""CZ-N706B SSLTCPClient / one run per F5."""

import gc
import json
import binascii
try:
    import ssl
except ImportError:
    import tls as ssl
import os
import struct
import time
from cz_dns import resolve_ipv4
import socket
import sys
import network
from machine import Pin, UART, RTC
from time import sleep_ms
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
TIME_SERVER = "time.windows.com"
TIME_PORT = 123
TIME_TIMEOUT_S = 10


SERVER_HOST = "httpbin.org"
SERVER_PORT = 443
HTTP_PATH = "/get"
CA_FILE = "/certs/httpbin_ca.pem"
SOCKET_TIMEOUT_S = 20


MAX_HEADER_BYTES = 16384
MAX_JSON_BYTES = 8192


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
            data = read_exact(self.stream, min(size, self.remaining))
            self.remaining -= len(data)
            return data
        data = self.stream.read(size)
        if not data:
            self.done = True
            return b""
        return data

    def json(self, limit=MAX_JSON_BYTES):
        body = bytearray()
        while True:
            data = self.read(min(512, limit + 1 - len(body)))
            if not data:
                break
            body.extend(data)
            if len(body) > limit:
                raise ValueError("HTTP JSON body exceeds limit")
        return json.loads(bytes(body).decode())

    def close(self):
        if not self.closed:
            self.stream.close()
            self.closed = True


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


def sync_utc(address, timeout):
    """Read one SNTP response and update the ESP32-S3 RTC, not modem CCLK."""
    nonce = os.urandom(8)
    request = bytearray(48)
    request[0] = 0x23
    request[40:48] = nonce
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(timeout)
        if sock.sendto(request, address) != 48:
            raise OSError("SNTP request incomplete")
        response, peer = sock.recvfrom(49)
    finally:
        sock.close()
    if peer[0] != address[0] or peer[1] != TIME_PORT or len(response) != 48:
        raise ValueError("Unexpected SNTP response")
    if response[0] >> 6 == 3 or response[0] & 7 != 4 or not 1 <= response[1] <= 15:
        raise ValueError("SNTP server is not synchronized")
    if response[24:32] != nonce:
        raise ValueError("SNTP response does not match request")
    seconds = struct.unpack("!I", response[40:44])[0]
    if seconds < 2208988800:
        seconds += 4294967296
    unix = seconds - 2208988800
    epoch_offset = 946684800 if time.gmtime(0)[0] == 2000 else 0
    utc = time.gmtime(unix - epoch_offset)
    if not 2024 <= utc[0] <= 2099:
        raise ValueError("SNTP date outside supported range")
    RTC().datetime((utc[0], utc[1], utc[2], utc[6], utc[3], utc[4], utc[5], 0))
    print("[UTC] {:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}".format(*utc[:6]))
    return utc


def make_context():
    with open(CA_FILE, "rb") as source:
        pem = source.read().strip()
    lines = pem.split(b"\n")
    if not lines or lines[0].strip() != b"-----BEGIN CERTIFICATE-----" or lines[-1] != b"-----END CERTIFICATE-----":
        raise ValueError("Expected one PEM CA certificate")
    der = binascii.a2b_base64(b"".join(line.strip() for line in lines[1:-1]))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_mode = ssl.CERT_REQUIRED
    try:
        context.load_verify_locations(cadata=der)
    except TypeError:
        context.load_verify_locations(der)
    return context


def check_http(stream):
    response = None
    try:
        print("[TLS] Server certificate and hostname verified")
        request = "GET {} HTTP/1.1\r\nHost: {}\r\nConnection: close\r\nAccept-Encoding: identity\r\n\r\n".format(HTTP_PATH, SERVER_HOST)
        write_all(stream, request.encode())
        response = Response(stream)
        print("[HTTP STATUS]", response.status)
        if response.status != 200:
            raise OSError("TLS HTTP response is not 200")
        data = response.json()
        if data.get("url", "").split("?", 1)[0] != "https://" + SERVER_HOST + HTTP_PATH:
            raise ValueError("TLS HTTP URL echo mismatch")
        print("[TLS] Complete JSON response confirmed")
    finally:
        if response is not None:
            response.close()
        else:
            stream.close()
def main():
    print("[INFO] SSLTCPClient / one run")
    print("[FIRMWARE]", sys.implementation)
    print("[PPP] Available:", hasattr(network, "PPP"))
    if sys.platform != "esp32" or not hasattr(network, "PPP"):
        raise RuntimeError("Use ESP32-S3 MicroPython with network.PPP")
    print("[UART] ID/TX/RX/baud/rxbuf:", MODEM_UART_ID, MODEM_TX_PIN,
          MODEM_RX_PIN, MODEM_BAUD, UART_RX_BUFFER_BYTES)
    print("[GPIO] LDO_EN/PWRKEY:", LDO_EN_PIN, PWRKEY_PIN)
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
        print("[RTC BEFORE]", RTC().datetime())
        stage = "DNS lookup"
        address = (resolve_ipv4(TIME_SERVER, dns), TIME_PORT)
        stage = "SNTP and RTC update"
        print("[SNTP] Target:", address)
        sync_utc(address, TIME_TIMEOUT_S)
        print("[RTC AFTER UTC]", RTC().datetime())
        stage = "CA load"
        print("[TLS] CA:", CA_FILE)
        context = make_context()
        stage = "HTTPS DNS"
        address = (resolve_ipv4(SERVER_HOST, dns), SERVER_PORT)
        stage = "TCP connect"
        print("[TCP] Target:", address)
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            raw.settimeout(SOCKET_TIMEOUT_S)
            raw.connect(address)
            stage = "TLS handshake"
            print("[TLS] Connecting with SNI:", SERVER_HOST)
            stream = context.wrap_socket(raw, server_hostname=SERVER_HOST)
        except BaseException:
            raw.close()
            raise
        stage = "HTTP GET and JSON check"
        check_http(stream)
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
    print("[PASS] SSLTCPClient completed and modem power released")


if __name__ == "__main__":
    main()
