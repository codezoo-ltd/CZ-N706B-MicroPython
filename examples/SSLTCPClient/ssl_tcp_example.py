"""Verified TLS socket and one HTTP request over LTE PPP."""
from cz_net import run_with_ppp, sync_utc, open_tls, write_all
from cz_http import Response

SERVER_HOST = "httpbin.org"
SERVER_PORT = 443
HTTP_PATH = "/get"
CA_FILE = "/certs/httpbin_ca.pem"
TIME_SERVER = "time.windows.com"
SOCKET_TIMEOUT_S = 20


def application():
    sync_utc(TIME_SERVER)
    stream = open_tls(SERVER_HOST, SERVER_PORT, CA_FILE, SOCKET_TIMEOUT_S)
    response = None
    try:
        print("[TLS] Server certificate and hostname verified")
        request = "GET {} HTTP/1.1\r\nHost: {}\r\nConnection: close\r\nAccept-Encoding: identity\r\n\r\n".format(HTTP_PATH, SERVER_HOST)
        write_all(stream, request.encode())
        response = Response(stream)
        print("[HTTP STATUS]", response.status)
        if response.status != 200:
            raise OSError("TLS HTTP response is not 200")
        data = response.json()
        if data.get("url", "").split("?", 1)[0] != "https://" + SERVER_HOST + HTTP_PATH:
            raise ValueError("TLS HTTP URL echo mismatch")
        print("[TLS] Complete JSON response confirmed")
    finally:
        if response is not None:
            response.close()
        else:
            stream.close()
    return True


def main():
    run_with_ppp("SSLTCPClient", application)


if __name__ == "__main__":
    main()
