"""Shared UART PPP, UTC clock and verified TLS helpers for MicroPython."""
import gc
import os
import socket
import struct
import time
from machine import Pin, UART, RTC
from lte import LTE

APN = "simplio.apn"
MODEM_BAUD = 115200
MODEM_TX_PIN = 0
MODEM_RX_PIN = 1
PWRKEY_PIN = 3
LDO_EN_PIN = 5
LDO_START_DELAY_MS = 100
REGISTRATION_TIMEOUT_MS = 90000
PPP_TIMEOUT_MS = 30000
TIME_SERVER = "time.windows.com"
TIME_PORT = 123
TIME_TIMEOUT_S = 10
SOCKET_TIMEOUT_S = 20


def run_with_ppp(name, action):
    """Run one application, then stop PPP and release modem power."""
    ldo = Pin(LDO_EN_PIN, Pin.OUT, value=0)
    modem = None
    failed = False
    print("[INFO]", name, "/ one run")
    try:
        ldo.value(1)
        time.sleep_ms(LDO_START_DELAY_MS)
        uart = UART(0, baudrate=MODEM_BAUD, tx=Pin(MODEM_TX_PIN), rx=Pin(MODEM_RX_PIN))
        modem = LTE(APN, uart, pwrkey_pin=PWRKEY_PIN, ldo_en_pin=None)
        gc.collect()
        config = modem.start_ppp(
            registration_timeout_ms=REGISTRATION_TIMEOUT_MS,
            ppp_timeout_ms=PPP_TIMEOUT_MS,
        )
        if not config[0] or config[0] == "0.0.0.0":
            raise OSError("PPP IP address missing")
        for key, value in zip(("IP", "NETMASK", "GATEWAY", "DNS"), config):
            print("[PPP] {}: {}".format(key, value))
        result = action()
    except BaseException as error:
        failed = True
        print("[FAIL]", repr(error))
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
            ldo.value(0)
            print("[STATE] LDO_EN = LOW")
    print("[PASS]", name, "application completed; modem power released")
    return result


def open_tcp(host, port, timeout=SOCKET_TIMEOUT_S):
    info = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0]
    sock = socket.socket(info[0], info[1], info[2])
    try:
        sock.settimeout(timeout)
        sock.connect(info[-1])
        return sock
    except BaseException:
        sock.close()
        raise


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


def sync_utc(host=TIME_SERVER, timeout=TIME_TIMEOUT_S):
    """Read one SNTP response and update the Pico RTC, not modem CCLK."""
    address = socket.getaddrinfo(host, TIME_PORT, socket.AF_INET, socket.SOCK_DGRAM)[0][-1]
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    nonce = os.urandom(8)
    request = bytearray(48)
    request[0] = 0x23
    request[40:48] = nonce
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


def tls_context(ca_file, cert_file=None, key_file=None):
    native_tls = False
    try:
        import ssl
    except ImportError:
        import tls as ssl
        native_tls = True
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_mode = ssl.CERT_REQUIRED
    if native_tls:
        with open(ca_file, "rb") as source:
            context.load_verify_locations(source.read())
    else:
        context.load_verify_locations(cafile=ca_file)
    if cert_file or key_file:
        if not cert_file or not key_file:
            raise ValueError("Both client certificate and key are required")
        if native_tls:
            with open(cert_file, "rb") as source:
                cert_data = source.read()
            with open(key_file, "rb") as source:
                key_data = source.read()
            context.load_cert_chain(cert_data, key_data)
        else:
            context.load_cert_chain(cert_file, key_file)
    return context


def open_tls(host, port, ca_file, timeout=SOCKET_TIMEOUT_S):
    context = tls_context(ca_file)
    raw = open_tcp(host, port, timeout)
    try:
        return context.wrap_socket(raw, server_hostname=host)
    except BaseException:
        raw.close()
        raise
