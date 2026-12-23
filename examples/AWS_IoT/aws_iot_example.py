"""Pico 2 AWS MQTT: publish once, wait for one message, then power off."""
import binascii
import machine
import network
try:
    import ssl
except ImportError:
    import tls as ssl
import sys
from cz_net import run_with_ppp, sync_utc, tls_context
from cz_aws_mqtt import Client

BROKER_HOST = "YOUR_ENDPOINT"
BROKER_PORT = 8883
CLIENT_ID_PREFIX = "N706_Client_01"
CA_FILE = "/certs/AmazonRootCA1.pem"
CLIENT_CERT_FILE = "/certs/aws_cert.pem"
CLIENT_KEY_FILE = "/certs/aws_private.key"
TIME_SERVER = "time.windows.com"
SOCKET_TIMEOUT_S = 30
SUBSCRIBE_TOPIC = "n706ea/topic/get"
PUBLISH_TOPIC = "n706ea/topic/put"
PUBLISH_MESSAGE = b"Hello CodeZoo"
RECEIVE_TIMEOUT_MS = 60000


def application():
    client_id = CLIENT_ID_PREFIX + "_" + binascii.hexlify(machine.unique_id()).decode()[-6:]
    print("[MQTT] Client ID:", client_id)
    print("[AWS] Endpoint:", BROKER_HOST)
    sync_utc(TIME_SERVER)
    context = tls_context(CA_FILE, CLIENT_CERT_FILE, CLIENT_KEY_FILE)
    client = Client(BROKER_HOST, BROKER_PORT, client_id, context, SOCKET_TIMEOUT_S)
    complete = False
    try:
        client.connect()
        print("[AWS PASS] CONNACK accepted")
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
    if "YOUR_ENDPOINT" in BROKER_HOST:
        raise ValueError("Configure your AWS IoT device endpoint first")
    print("[FIRMWARE]", sys.implementation)
    print("[FIRMWARE] Version:", sys.version)
    if not hasattr(network, "PPP"):
        raise RuntimeError("This firmware does not provide network.PPP")
    if not hasattr(ssl, "SSLContext"):
        raise RuntimeError("This firmware does not provide SSLContext")
    run_with_ppp("AWS_IoT", application)


if __name__ == "__main__":
    main()
