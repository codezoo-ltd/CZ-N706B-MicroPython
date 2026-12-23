"""Verified HTTPS GET and JSON POST for MicroPython over PPP."""
import socket
import json
import binascii
from cz_dns import resolve_ipv4
try:
    import ssl
except ImportError:
    import tls as ssl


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


def make_context(ca_file):
    with open(ca_file, "rb") as source:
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


class HTTPSClient:
    """Use one TLS connection per request. Return decoded JSON for HTTP 200."""

    def __init__(self, host, port, ca_file, dns, timeout_s):
        self.host = host
        self.timeout_s = timeout_s
        self.context = make_context(ca_file)
        self.address = (resolve_ipv4(host, dns), port)

    def get(self, path):
        return self._request("GET", path, None)

    def post(self, path, payload):
        return self._request("POST", path, payload)

    def _request(self, method, path, body):
        print("[HTTPS]", method, path)
        print("[TCP] Target:", self.address)
        stream = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            stream.settimeout(self.timeout_s)
            stream.connect(self.address)
            print("[TLS] Connecting with SNI:", self.host)
            stream = self.context.wrap_socket(stream, server_hostname=self.host)
            return self._exchange(stream, method, path, body)
        finally:
            stream.close()

    def _exchange(self, stream, method, path, body):
        if not path.startswith("/") or any(ch in self.host + path for ch in "\r\n"):
            raise ValueError("Invalid HTTP target")
        payload = b""
        authority = self.host
        if self.address[1] != 443:
            authority += ":" + str(self.address[1])
        headers = [
            method + " " + path + " HTTP/1.1",
            "Host: " + authority,
            "Connection: close",
            "Accept-Encoding: identity",
        ]
        if method == "POST":
            payload = json.dumps(body).encode()
            headers.append("Content-Type: application/json")
            headers.append("Content-Length: " + str(len(payload)))
        write_all(stream, ("\r\n".join(headers) + "\r\n\r\n").encode() + payload)
        response = Response(stream)
        print("[HTTP STATUS]", response.status)
        if response.status != 200:
            raise OSError("HTTPS response is not 200")
        return response.json()
