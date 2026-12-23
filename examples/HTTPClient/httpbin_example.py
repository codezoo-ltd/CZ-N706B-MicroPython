"""HTTPS GET/POST with requests; server certificate verification is skipped."""
from cz_net import run_with_ppp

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
    import requests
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


def main():
    import requests
    run_with_ppp("HTTPClient requests HTTPS", application)


if __name__ == "__main__":
    main()
