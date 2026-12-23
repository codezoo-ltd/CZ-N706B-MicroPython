"""CZ-N706B HTTPSClient / one run per F5."""

import gc
from cz_https import HTTPSClient
import os
import struct
import time
from cz_dns import resolve_ipv4
import socket
import sys
import network
from machine import Pin, UART, RTC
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
TIME_SERVER = "time.windows.com"
TIME_PORT = 123
TIME_TIMEOUT_S = 10


SERVER_HOST = "httpbin.org"
SERVER_PORT = 443
GET_PATH = "/get?test=val"
POST_PATH = "/post"
GET_EXPECTED = {"test": "val"}
POST_PAYLOAD = {"test": "123"}
CA_FILE = "/certs/httpbin_ca.pem"
SOCKET_TIMEOUT_S = 20


def sync_utc(address, timeout):
    """Read one SNTP response and update the ESP32-S3 RTC, not modem CCLK."""
    nonce = os.urandom(8)
    request = bytearray(48)
    request[0] = 0x23
    request[40:48] = nonce
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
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


def application(dns):
    print("[TLS] CA:", CA_FILE)
    client = HTTPSClient(SERVER_HOST, SERVER_PORT, CA_FILE, dns, SOCKET_TIMEOUT_S)

    result = client.get(GET_PATH)
    if result.get("args") != GET_EXPECTED:
        raise ValueError("HTTPS GET echo mismatch")
    print("[HTTPS] Verified TLS and JSON echo matched: args")

    result = client.post(POST_PATH, POST_PAYLOAD)
    if result.get("json") != POST_PAYLOAD:
        raise ValueError("HTTPS POST echo mismatch")
    print("[HTTPS] Verified TLS and JSON echo matched: json")


def main():
    print("[INFO] HTTPSClient / one run")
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
        print("[RTC BEFORE]", RTC().datetime())
        stage = "DNS lookup"
        address = (resolve_ipv4(TIME_SERVER, dns), TIME_PORT)
        stage = "SNTP and RTC update"
        print("[SNTP] Target:", address)
        sync_utc(address, TIME_TIMEOUT_S)
        print("[RTC AFTER UTC]", RTC().datetime())
        stage = "HTTPS client"
        application(dns)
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
    print("[PASS] HTTPSClient completed and modem power released")


if __name__ == "__main__":
    main()
