"""HTTP GET then POST once, using MicroPython requests."""
from cz_net import run_with_ppp

SERVER_HOST = "postman-echo.com"
SERVER_PORT = 80
GET_PATH = "/get?test=123"
POST_PATH = "/post"
PAYLOAD = {"test": "123"}
SOCKET_TIMEOUT_S = 20


def application():
    import requests
    base = "http://{}:{}".format(SERVER_HOST, SERVER_PORT)
    for method, path in (("GET", GET_PATH), ("POST", POST_PATH)):
        print("[HTTP]", method, path)
        response = None
        try:
            if method == "GET":
                response = requests.get(base + path, timeout=SOCKET_TIMEOUT_S)
            else:
                response = requests.post(base + path, json=PAYLOAD, timeout=SOCKET_TIMEOUT_S)
            print("[HTTP STATUS]", response.status_code)
            if response.status_code != 200:
                raise OSError("HTTP status is not 200")
            data = response.json()
            field = "args" if method == "GET" else "json"
            if data.get(field) != PAYLOAD:
                raise ValueError("HTTP JSON echo mismatch")
            print("[HTTP] JSON echo matched:", field)
        finally:
            if response is not None:
                response.close()
    return True


def main():
    import requests
    run_with_ppp("HTTPClient", application)


if __name__ == "__main__":
    main()
