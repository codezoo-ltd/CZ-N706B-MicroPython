"""Passive FTP client for a bounded application download, not modem AT FTP."""
from cz_net import open_tcp, read_line, write_all


class FTP:
    def __init__(self, host, port=21, timeout=20):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.control = None
        self.ready = False

    def response(self):
        first = read_line(self.control, 1024)
        if len(first) < 4 or not first[:3].isdigit():
            raise ValueError("Invalid FTP response")
        code = int(first[:3])
        if first[3:4] == b"-":
            for _ in range(40):
                line = read_line(self.control, 1024)
                if line.startswith(first[:3] + b" "):
                    return code, line
            raise ValueError("FTP multiline response exceeds limit")
        if first[3:4] != b" ":
            raise ValueError("Invalid FTP response separator")
        return code, first

    def command(self, value, expected=None):
        if "\r" in value or "\n" in value:
            raise ValueError("Invalid FTP command")
        write_all(self.control, value.encode() + b"\r\n")
        code, line = self.response()
        if expected is not None and code not in expected:
            raise OSError("FTP command failed", value.split(" ", 1)[0], code)
        return code, line

    def login(self, user, password):
        self.control = open_tcp(self.host, self.port, self.timeout)
        try:
            code, _ = self.response()
            if code != 220:
                raise OSError("FTP welcome rejected", code)
            code, _ = self.command("USER " + user, (230, 331))
            if code == 331:
                self.command("PASS " + password, (230,))
            self.command("TYPE I", (200,))
            self.ready = True
            print("[FTP] Login confirmed; binary mode")
        except BaseException:
            self.close()
            raise

    def passive_port(self):
        code, line = self.command("EPSV")
        if code == 229:
            start, end = line.find(b"("), line.find(b")")
            if start < 0 or end <= start:
                raise ValueError("Invalid EPSV response")
            part = line[start + 1:end]
            fields = part.split(part[:1])
            if len(fields) != 5 or fields[1:3] != [b"", b""]:
                raise ValueError("Invalid EPSV address")
            port = int(fields[3])
        elif code in (500, 501, 502, 504, 522):
            _, line = self.command("PASV", (227,))
            start, end = line.find(b"("), line.find(b")")
            if start < 0 or end <= start:
                raise ValueError("Invalid PASV response")
            nums = [int(x) for x in line[start + 1:end].split(b",")]
            if len(nums) != 6 or any(not 0 <= x <= 255 for x in nums):
                raise ValueError("Invalid PASV address")
            port = nums[4] * 256 + nums[5]
        else:
            raise OSError("FTP passive mode rejected", code)
        if not 1 <= port <= 65535:
            raise ValueError("Invalid FTP data port")
        return port

    def retrieve(self, remote_path, sink, max_bytes):
        if not self.ready:
            raise OSError("FTP control boundary unavailable")
        port = self.passive_port()
        # Connect to the control server, not the untrusted PASV address field.
        data = open_tcp(self.host, port, self.timeout)
        self.ready = False
        received = 0
        try:
            self.command("RETR " + remote_path, (125, 150))
            while True:
                block = data.read(512)
                if not block:
                    break
                received += len(block)
                if received > max_bytes:
                    raise ValueError("FTP download exceeds limit")
                sink(block)
            data.close()
            code, _ = self.response()
            if code not in (226, 250):
                raise OSError("FTP transfer not completed", code)
            self.ready = True
            return received
        finally:
            data.close()

    def read_bytes(self, remote_path, limit=2048):
        result = bytearray()
        self.retrieve(remote_path, result.extend, limit)
        return bytes(result)

    def close(self):
        if self.control is not None:
            self.control.close()
        self.ready = False

    def quit(self):
        try:
            if self.ready:
                self.command("QUIT", (221,))
        finally:
            self.close()
