"""Direct IPv4 DNS for MicroPython over PPP (UDP, A records)."""

import socket


PUBLIC_DNS = "1.1.1.1"
DNS_PORT = 53
DNS_TIMEOUT_S = 6
DNS_BUFFER_BYTES = 512


def u16(data, pos):
    return data[pos] * 256 + data[pos + 1]


def read_name(data, pos):
    labels = []
    end = None
    for _ in range(128):
        size = data[pos]
        pos += 1
        if size == 0:
            return b".".join(labels).lower(), end or pos
        if size >= 192:
            if end is None:
                end = pos + 1
            pos = (size & 63) * 256 + data[pos]
        elif size <= 63:
            labels.append(data[pos:pos + size])
            pos += size
        else:
            raise ValueError("Invalid DNS label")
    raise ValueError("DNS name too long")


def parse_a(data, ident, host):
    if len(data) < 12 or data[:2] != ident or data[2] & 0xfa != 0x80:
        raise ValueError("Bad or truncated DNS reply")
    count = u16(data, 6)
    if data[3] & 15 or u16(data, 4) != 1:
        raise ValueError("DNS response code", data[3] & 15)
    name, pos = read_name(data, 12)
    if name != host.lower().encode() or u16(data, pos) != 1 or u16(data, pos + 2) != 1:
        raise ValueError("Wrong DNS question")
    pos += 4
    aliases = {}
    addresses = {}
    for _ in range(count):
        owner, pos = read_name(data, pos)
        kind = u16(data, pos)
        cls = u16(data, pos + 2)
        size = u16(data, pos + 8)
        pos += 10
        if pos + size > len(data):
            raise ValueError("Short DNS record")
        if cls == 1 and kind == 1 and size == 4:
            addresses[owner] = ".".join(str(v) for v in data[pos:pos + size])
        elif cls == 1 and kind == 5:
            alias, end = read_name(data, pos)
            if end != pos + size:
                raise ValueError("Invalid CNAME")
            aliases[owner] = alias
        pos += size
    for _ in range(count + 1):
        if name in addresses:
            return addresses[name]
        if name not in aliases:
            break
        name = aliases[name]
    return None


def _query(host, server, timeout_s):
    from os import urandom
    target = (server, DNS_PORT)
    ident = urandom(2)
    query = ident + bytes((1, 0, 0, 1)) + bytes(6)
    for label in host.split("."):
        query += bytes((len(label),)) + label.encode()
    query += bytes((0, 0, 1, 0, 1))
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(timeout_s)
        if sock.sendto(query, target) != len(query):
            raise OSError("Short DNS write")
        data, peer = sock.recvfrom(DNS_BUFFER_BYTES)
        if peer != target:
            raise ValueError("Unexpected DNS peer")
        return parse_a(data, ident, host)
    finally:
        sock.close()


def _ipv4(text):
    parts = text.split(".")
    return len(parts) == 4 and all(
        0 < len(p) <= 3 and p.isdigit() and int(p) <= 255 for p in parts
    )


def resolve_ipv4(host, dns, fallback=PUBLIC_DNS, timeout_s=DNS_TIMEOUT_S):
    """Return one IPv4 address. Pass fallback=None to use only the PPP resolver."""
    if host.endswith("."):
        host = host[:-1]
    if _ipv4(host):
        return host
    if len(host) > 253 or len(host.encode()) != len(host):
        raise ValueError("Expected an ASCII hostname")
    if any(not 1 <= len(label) <= 63 for label in host.split(".")):
        raise ValueError("Invalid DNS label length")
    tried = []
    for server in (dns, fallback):
        if not server or server == "0.0.0.0" or server in tried or not _ipv4(server):
            continue
        tried.append(server)
        try:
            ip = _query(host, server, timeout_s)
            if ip and ip != "0.0.0.0":
                print("[DNS]", host, "->", ip, "via", server)
                return ip
            print("[DNS] No usable A record via", server)
        except (OSError, ValueError, IndexError) as error:
            print("[DNS]", server, repr(error))
    raise OSError("IPv4 lookup failed for " + host)
