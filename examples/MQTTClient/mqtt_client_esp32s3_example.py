"""Publish once, wait for one subscribed message, then release modem power."""
import machine
import binascii
import gc
from cz_dns import resolve_ipv4
import sys
import network
from machine import Pin, UART
from time import sleep_ms
from lte import LTE, UART_RX_BUFFER_BYTES
from cz_mqtt import Client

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
BROKER_HOST = "broker.emqx.io"
BROKER_PORT = 1883
CLIENT_ID_PREFIX = "N706_Client_01"
SUBSCRIBE_TOPIC = "n706ea/topic/get"
PUBLISH_TOPIC = "n706ea/topic/put"
SOCKET_TIMEOUT_S = 20
RECEIVE_TIMEOUT_MS = 60000
PUBLISH_MESSAGE = b"Hello CodeZoo"


def application(address):
    client_id = CLIENT_ID_PREFIX + "_" + binascii.hexlify(machine.unique_id()).decode()[-6:]
    print("[MQTT] Client ID:", client_id)
    client = Client(address, BROKER_PORT, client_id, timeout=SOCKET_TIMEOUT_S)
    complete = False
    try:
        client.connect()
        client.subscribe(SUBSCRIBE_TOPIC)
        client.publish(PUBLISH_TOPIC, PUBLISH_MESSAGE)
        print("[MQTT] Published:", PUBLISH_TOPIC, PUBLISH_MESSAGE.decode())
        print("[MQTT] Waiting up to", RECEIVE_TIMEOUT_MS, "ms on", SUBSCRIBE_TOPIC)
        message = client.wait_message(SUBSCRIBE_TOPIC, RECEIVE_TIMEOUT_MS)
        if message is None:
            print("[MQTT] Receive wait expired; disconnecting")
        else:
            print("[MQTT RX] Topic:", SUBSCRIBE_TOPIC)
            try:
                print("[MQTT RX] Message:", message.decode())
            except UnicodeError:
                print("[MQTT RX] Message bytes:", message)
        complete = True
    finally:
        if complete:
            client.disconnect()
        else:
            client.close()
    return True


def main():
    print("[INFO] MQTTClient / one run")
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
        address = resolve_ipv4(BROKER_HOST, dns)
        stage = "MQTT session"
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
    print("[PASS] MQTTClient completed and modem power released")


if __name__ == "__main__":
    main()
