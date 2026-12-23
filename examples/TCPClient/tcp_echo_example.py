"""CZ-N706B TCPClient / one run per F5."""

import socket
import gc
from machine import Pin, UART
from time import sleep_ms, ticks_add, ticks_diff, ticks_ms
from lte import LTE


APN = "simplio.apn"
MODEM_BAUD = 115200
MODEM_UART_ID = 0
MODEM_TX_PIN = 0
MODEM_RX_PIN = 1
PWRKEY_PIN = 3
LDO_EN_PIN = 5
LDO_START_DELAY_MS = 100
REGISTRATION_TIMEOUT_MS = 90000
PPP_TIMEOUT_MS = 30000
SERVER_HOST = "modules.telit.com"
SERVER_PORT = 10510
PAYLOAD = b"Hello CodeZoo"
SOCKET_TIMEOUT_S = 20


def receive_echo(sock, size):
    deadline = ticks_add(ticks_ms(), SOCKET_TIMEOUT_S * 1000)
    received = bytearray()
    while len(received) < size:
        remaining = ticks_diff(deadline, ticks_ms())
        if remaining <= 0:
            raise OSError("TCP echo receive timeout")
        sock.settimeout(remaining / 1000)
        chunk = sock.recv(size - len(received))
        if not chunk:
            raise OSError("TCP peer closed before the complete echo")
        received.extend(chunk)
    return bytes(received)


def main():
    ldo_en = Pin(LDO_EN_PIN, Pin.OUT, value=0)
    modem = None
    failed = False
    print("[INFO] TCPClient / one run")
    try:
        ldo_en.value(1)
        sleep_ms(LDO_START_DELAY_MS)
        uart = UART(
            MODEM_UART_ID,
            baudrate=MODEM_BAUD,
            tx=Pin(MODEM_TX_PIN),
            rx=Pin(MODEM_RX_PIN),
        )
        modem = LTE(APN, uart, pwrkey_pin=PWRKEY_PIN, ldo_en_pin=None)
        gc.collect()
        print("[STEP] LTE registration and PPP connection")
        config = modem.start_ppp(
            registration_timeout_ms=REGISTRATION_TIMEOUT_MS,
            ppp_timeout_ms=PPP_TIMEOUT_MS,
        )
        if len(config) != 4 or not config[0] or config[0] == "0.0.0.0":
            raise OSError("PPP did not provide an IP address")
        for label, value in zip(("IP", "NETMASK", "GATEWAY", "DNS"), config):
            print("[PPP] {}: {}".format(label, value))
        print("[STEP] Resolve TCP server:", SERVER_HOST, SERVER_PORT)
        family, kind, proto, _, address = socket.getaddrinfo(
            SERVER_HOST, SERVER_PORT, socket.AF_INET, socket.SOCK_STREAM
        )[0]
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(SOCKET_TIMEOUT_S)
            sock.connect(address)
            print("[TCP] Connected:", address)
            print("[TX]", repr(PAYLOAD))
            if sock.write(PAYLOAD) != len(PAYLOAD):
                raise OSError("Incomplete TCP write")
            echoed = receive_echo(sock, len(PAYLOAD))
            print("[RX]", repr(echoed))
            if echoed != PAYLOAD:
                raise ValueError("TCP echo mismatch")
            print("[ECHO] TCP payload matched")
        finally:
            sock.close()
            print("[STATE] TCP socket closed")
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
            ldo_en.value(0)
            print("[STATE] LDO_EN = LOW")
    print("[PASS] TCPClient completed and modem power released")


if __name__ == "__main__":
    main()
