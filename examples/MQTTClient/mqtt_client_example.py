"""Publish once, wait for one subscribed message, then release modem power."""
import machine
import binascii
from cz_net import run_with_ppp
from cz_mqtt import Client

BROKER_HOST = "broker.emqx.io"
BROKER_PORT = 1883
CLIENT_ID_PREFIX = "N706_Client_01"
SUBSCRIBE_TOPIC = "n706ea/topic/get"
PUBLISH_TOPIC = "n706ea/topic/put"
SOCKET_TIMEOUT_S = 20
RECEIVE_TIMEOUT_MS = 60000
PUBLISH_MESSAGE = b"Hello CodeZoo"


def application():
    client_id = CLIENT_ID_PREFIX + "_" + binascii.hexlify(machine.unique_id()).decode()[-6:]
    client = Client(BROKER_HOST, BROKER_PORT, client_id, timeout=SOCKET_TIMEOUT_S)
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
    run_with_ppp("MQTTClient", application)


if __name__ == "__main__":
    main()
