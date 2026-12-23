"""Small HTTP/1.1 client with bounded headers and streaming body reads."""
import json
from cz_net import open_tcp, read_exact, read_line, write_all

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


def request(host, port, path, method="GET", body=None, headers=None, context=None, timeout=20):
    if method not in ("GET", "POST") or not path.startswith("/"):
        raise ValueError("Unsupported HTTP request")
    for value in (host, path):
        if "\r" in value or "\n" in value:
            raise ValueError("Invalid HTTP target")
    raw = open_tcp(host, port, timeout)
    stream = raw
    try:
        if context is not None:
            stream = context.wrap_socket(raw, server_hostname=host)
        payload = body or b""
        write_all(stream, (method + " " + path + " HTTP/1.1\r\n").encode())
        fields = {"Host": host, "Connection": "close", "Accept-Encoding": "identity"}
        if body is not None:
            fields["Content-Length"] = str(len(payload))
        if headers:
            for key, value in headers.items():
                if any(ch in key + value for ch in "\r\n"):
                    raise ValueError("Invalid HTTP header value")
                if key.lower() in ("content-length", "transfer-encoding", "host"):
                    raise ValueError("Reserved HTTP header")
                fields[key] = value
        for key, value in fields.items():
            write_all(stream, (key + ": " + value + "\r\n").encode())
        write_all(stream, b"\r\n")
        if payload:
            write_all(stream, payload)
        return Response(stream)
    except BaseException:
        stream.close()
        if stream is not raw:
            raw.close()
        raise
