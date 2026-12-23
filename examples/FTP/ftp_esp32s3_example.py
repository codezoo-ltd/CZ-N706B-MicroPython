"""ESP32-S3 passive FTP test. Plain FTP sends credentials without encryption."""
import gc
from cz_dns import resolve_ipv4
import sys
import network
from machine import Pin, UART
from time import sleep_ms
from lte import LTE, UART_RX_BUFFER_BYTES
from cz_ftp import FTP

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
FTP_HOST = "YOUR_FTP_HOST"
FTP_PORT = 21
FTP_USER = "YOUR_FTP_USER"
FTP_PASSWORD = "YOUR_FTP_PASSWORD"
FTP_DIRECTORY = "/micropython"
FTP_FILE = "test.txt"
FTP_TIMEOUT_S = 20
MAX_DOWNLOAD_BYTES = 2048
EXPECTED_CONTENT = b"Hello CodeZoo"


def validate_settings():
    for value in (FTP_HOST, FTP_USER, FTP_PASSWORD, FTP_DIRECTORY, FTP_FILE):
        if not value or "\r" in value or "\n" in value or "\x00" in value:
            raise ValueError("FTP settings must be nonempty and contain no CR/LF/NUL")
    if any(value.startswith("YOUR_FTP_") for value in (FTP_HOST, FTP_USER, FTP_PASSWORD)):
        raise ValueError("Configure FTP host, user and password before running")
    if any(char in FTP_HOST for char in (":", "/", " ", "\t")):
        raise ValueError("FTP_HOST must contain only a hostname or IPv4 address")
    if not 1 <= FTP_PORT <= 65535 or FTP_TIMEOUT_S <= 0 or MAX_DOWNLOAD_BYTES <= 0:
        raise ValueError("Invalid FTP port, timeout or download limit")
    if not EXPECTED_CONTENT or len(EXPECTED_CONTENT) > MAX_DOWNLOAD_BYTES:
        raise ValueError("Expected content must fit within the download limit")


def application(address):
    ftp = FTP(address, FTP_PORT, timeout=FTP_TIMEOUT_S)
    stage = "TCP connect / FTP login"
    try:
        print("[FTP] TCP connect and login; port:", FTP_PORT)
        ftp.login(FTP_USER, FTP_PASSWORD)
        stage = "directory check"
        _, line = ftp.command("PWD", (257,))
        print("[FTP] Initial directory:", line.decode())
        ftp.command("CWD " + FTP_DIRECTORY, (250,))
        _, line = ftp.command("PWD", (257,))
        print("[FTP] Test directory:", line.decode())
        stage = "file receive"
        content = ftp.read_bytes(FTP_FILE, limit=MAX_DOWNLOAD_BYTES)
        print("[FTP] Received bytes:", len(content))
        print("[FTP] Message:", content.decode("utf-8"))
        if content != EXPECTED_CONTENT:
            raise ValueError("FTP content differs from EXPECTED_CONTENT")
        print("[FTP] Content verified")
        stage = "QUIT"
        ftp.quit()
        print("[FTP] QUIT confirmed")
    except BaseException as error:
        print("[FTP FAIL] Stage:", stage, "error:", repr(error))
        # Do not send more commands after a failed or unresolved transfer.
        ftp.close()
        raise
    return True


def main():
    validate_settings()
    print("[INFO] FTPClient / one run")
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
        address = resolve_ipv4(FTP_HOST, dns)
        stage = "FTP session"
        application(address)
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
    print("[PASS] FTPClient completed and modem power released")


if __name__ == "__main__":
    main()
