"""CZ-N706B UDPClient / one run per F5."""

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


def receive_echo(sock, address):
    deadline = ticks_add(ticks_ms(), SOCKET_TIMEOUT_S * 1000)
    while True:
        remaining = ticks_diff(deadline, ticks_ms())
        if remaining <= 0:
            raise OSError("UDP echo receive timeout")
        sock.settimeout(remaining / 1000)
        data, peer = sock.recvfrom(len(PAYLOAD) + 1)
        if peer[0] != address[0] or peer[1] != address[1]:
            print("[UDP] Ignored datagram from:", peer)
            continue
        print("[UDP] Reply from:", peer)
        print("[RX]", repr(data))
        if data != PAYLOAD:
            raise ValueError("UDP echo mismatch")
        return


def main():
    ldo_en = Pin(LDO_EN_PIN, Pin.OUT, value=0)
    modem = None
    failed = False
    print("[INFO] UDPClient / one run")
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
        print("[STEP] Resolve UDP server:", SERVER_HOST, SERVER_PORT)
        # lwIP DNS results may report SOCK_STREAM even for a UDP lookup.
        # Use the result only for the address; choose the UDP type explicitly.
        address = socket.getaddrinfo(
            SERVER_HOST, SERVER_PORT, socket.AF_INET
        )[0][-1]
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(SOCKET_TIMEOUT_S)
            print("[TX]", repr(PAYLOAD))
            sent = sock.sendto(PAYLOAD, address)
            if sent != len(PAYLOAD):
                raise OSError("Incomplete UDP datagram send")
            print("[UDP] Sent bytes:", sent)
            receive_echo(sock, address)
            print("[ECHO] UDP payload matched")
        finally:
            sock.close()
            print("[STATE] UDP socket closed")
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
    print("[PASS] UDPClient completed and modem power released")


if __name__ == "__main__":
    main()
