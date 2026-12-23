"""CZ-N706B TCPClient / one run per F5."""

import gc
from cz_dns import resolve_ipv4
import socket
import sys
import network
from machine import Pin, UART
from time import sleep_ms, ticks_add, ticks_diff, ticks_ms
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
    print("[INFO] TCPClient / one run")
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
        stage = "DNS lookup"
        address = (resolve_ipv4(SERVER_HOST, dns), SERVER_PORT)
        stage = "TCP socket"
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(SOCKET_TIMEOUT_S)
            stage = "TCP connect"
            sock.connect(address)
            print("[TCP] Connected:", address)
            stage = "TCP write"
            if sock.write(PAYLOAD) != len(PAYLOAD):
                raise OSError("Incomplete TCP write")
            print("[TX]", repr(PAYLOAD))
            stage = "TCP echo receive"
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
    print("[PASS] TCPClient completed and modem power released")


if __name__ == "__main__":
    main()
