"""One-message SMTP-over-TLS sender. Credentials are never logged."""
import binascii
from cz_net import read_line, write_all


def safe_address(value):
    if not value or value.count("@") != 1 or any(ch in value for ch in "\r\n <>\t"):
        raise ValueError("Use one plain email address")
    value.encode("ascii")
    return value


def b64(data):
    return binascii.b2a_base64(data).strip()


def reply(stream, expected):
    first_code = None
    for _ in range(40):
        line = read_line(stream, 1024)
        if len(line) < 4 or not line[:3].isdigit() or line[3:4] not in (b" ", b"-"):
            raise ValueError("Invalid SMTP reply")
        code = int(line[:3])
        if first_code is None:
            first_code = code
        if code != first_code:
            raise ValueError("Inconsistent multiline SMTP reply")
        print("[SMTP RX]", code, "-" if line[3:4] == b"-" else "")
        if line[3:4] == b" ":
            if code != expected:
                raise OSError("Unexpected SMTP status", code)
            return
    raise ValueError("SMTP reply exceeds line limit")


def command(stream, data, expected, label):
    print("[SMTP TX]", label)
    write_all(stream, data + b"\r\n")
    reply(stream, expected)


def send_message(stream, user, password, recipient, subject, body):
    sender = safe_address(user)
    recipient = safe_address(recipient)
    if any(ch in subject for ch in "\r\n"):
        raise ValueError("Use a single ASCII subject line")
    subject.encode("ascii")
    password = password.replace(" ", "")
    if not password or any(ch in password for ch in "\r\n"):
        raise ValueError("Invalid app password")
    reply(stream, 220)
    command(stream, b"EHLO pico.codezoo.local", 250, "EHLO")
    command(stream, b"AUTH LOGIN", 334, "AUTH LOGIN")
    command(stream, b64(user.encode()), 334, "Username hidden")
    command(stream, b64(password.encode()), 235, "App password hidden")
    command(stream, ("MAIL FROM:<" + sender + ">").encode(), 250, "MAIL FROM")
    command(stream, ("RCPT TO:<" + recipient + ">").encode(), 250, "RCPT TO")
    command(stream, b"DATA", 354, "DATA")
    body_bytes = body.encode()
    if len(body_bytes) > 4096:
        raise ValueError("Mail body exceeds example size limit")
    encoded = b64(body_bytes)
    lines = [encoded[i:i + 76] for i in range(0, len(encoded), 76)]
    message = (
        "From: <{}>\r\nTo: <{}>\r\nSubject: {}\r\n"
        "MIME-Version: 1.0\r\nContent-Type: text/plain; charset=UTF-8\r\n"
        "Content-Transfer-Encoding: base64\r\n\r\n"
    ).format(sender, recipient, subject).encode() + b"\r\n".join(lines) + b"\r\n.\r\n"
    if len(message) > 8192:
        raise ValueError("Mail exceeds example size limit")
    print("[MAIL] Send once; no automatic retry")
    write_all(stream, message)
    reply(stream, 250)
    print("[MAIL] Server accepted the message; check recipient inbox")
    try:
        command(stream, b"QUIT", 221, "QUIT")
        print("[SMTP] Session ended with 221")
    except OSError:
        print("[MAIL] Already accepted; QUIT reply not confirmed; do not resend")
