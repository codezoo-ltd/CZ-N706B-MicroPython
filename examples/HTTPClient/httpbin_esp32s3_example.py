"""HTTPS GET/POST with requests; server certificate verification is skipped."""
import gc
from cz_dns import resolve_ipv4
import requests
import sys
import network
from machine import Pin, UART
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
SERVER_HOST = "httpbin.org"
SERVER_PORT = 443
GET_PATH = "/get?device=cz-n706b&sample=1"
POST_PATH = "/post"
GET_EXPECTED = {"device": "cz-n706b", "sample": "1"}
PAYLOAD = {"device": "cz-n706b", "sample": 1}
SOCKET_TIMEOUT_S = 30


def check_echo(response, method, field, expected):
    try:
        print("[HTTP STATUS]", response.status_code)
        if response.status_code != 200:
            raise OSError("HTTPS status is not 200")
        echoed = response.json().get(field)
        print("[HTTPS]", method, field + ":", echoed)
        if echoed != expected:
            raise ValueError("HTTPS JSON echo mismatch")
        print("[HTTPS] JSON echo matched:", field)
    finally:
        response.close()


def application():
    # MicroPython requests uses CERT_NONE; this is a connectivity exercise.
    print("[WARNING] requests HTTPS skips server certificate verification")
    base = "https://{}:{}".format(SERVER_HOST, SERVER_PORT)
    print("[HTTPS] GET", GET_PATH)
    response = requests.get(base + GET_PATH, timeout=SOCKET_TIMEOUT_S)
    check_echo(response, "GET", "args", GET_EXPECTED)
    print("[HTTPS] POST", POST_PATH)
    response = requests.post(base + POST_PATH, json=PAYLOAD, timeout=SOCKET_TIMEOUT_S)
    check_echo(response, "POST", "json", PAYLOAD)
    return True


class RequestSocket:
    """Route requests to the resolved IPv4 address without changing Host or SNI."""

    def __init__(self, module, address):
        self.socket = module.socket
        self.SOCK_STREAM = module.SOCK_STREAM
        self.AF_INET = module.AF_INET
        self.address = address

    def getaddrinfo(self, host, port, *args):
        if isinstance(host, bytes):
            host = host.decode()
        if host != SERVER_HOST or int(port) != SERVER_PORT:
            raise OSError("Unexpected HTTP destination")
        return [(self.AF_INET, self.SOCK_STREAM, 0, "", (self.address, SERVER_PORT))]


def main():
    print("[INFO] HTTPClient requests HTTPS / one run")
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
        address = resolve_ipv4(SERVER_HOST, dns)
        stage = "HTTP requests"
        original = requests.socket
        requests.socket = RequestSocket(original, address)
        try:
            application()
        finally:
            requests.socket = original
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
    print("[PASS] HTTPClient requests HTTPS completed and modem power released")


if __name__ == "__main__":
    main()
