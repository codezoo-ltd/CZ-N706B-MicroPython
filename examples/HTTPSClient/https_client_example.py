"""HTTPS GET then POST with CA and hostname verification."""
import json
from cz_net import run_with_ppp, sync_utc, tls_context
from cz_http import request

SERVER_HOST = "httpbin.org"
SERVER_PORT = 443
GET_PATH = "/get?test=val"
POST_PATH = "/post"
GET_EXPECTED = {"test": "val"}
POST_PAYLOAD = {"test": "123"}
CA_FILE = "/certs/httpbin_ca.pem"
TIME_SERVER = "time.windows.com"
SOCKET_TIMEOUT_S = 20


def application():
    sync_utc(TIME_SERVER)
    context = tls_context(CA_FILE)
    for method, path in (("GET", GET_PATH), ("POST", POST_PATH)):
        body = json.dumps(POST_PAYLOAD).encode() if method == "POST" else None
        headers = {"Content-Type": "application/json"} if body is not None else None
        response = None
        try:
            print("[HTTPS]", method, path)
            response = request(SERVER_HOST, SERVER_PORT, path, method, body,
                               headers, context, SOCKET_TIMEOUT_S)
            print("[HTTP STATUS]", response.status)
            if response.status != 200:
                raise OSError("HTTPS response is not 200")
            data = response.json()
            field = "args" if method == "GET" else "json"
            expected = GET_EXPECTED if method == "GET" else POST_PAYLOAD
            if data.get(field) != expected:
                raise ValueError("HTTPS JSON echo mismatch")
            print("[HTTPS] Verified TLS and JSON echo matched:", field)
        finally:
            if response is not None:
                response.close()
    return True


def main():
    run_with_ppp("HTTPSClient", application)


if __name__ == "__main__":
    main()
