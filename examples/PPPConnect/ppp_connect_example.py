"""CZ-N706B PPPConnect / one run per F5."""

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


def main():
    ldo_en = Pin(LDO_EN_PIN, Pin.OUT, value=0)
    modem = None
    failed = False
    print("[INFO] PPPConnect / one run")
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
        print("[STATE] PPP IP configuration confirmed")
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
    print("[PASS] PPPConnect completed and modem power released")


if __name__ == "__main__":
    main()
