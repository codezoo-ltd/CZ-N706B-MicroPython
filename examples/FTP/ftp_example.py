"""Test passive FTP once over LTE PPP, without changing local files."""
import socket
from cz_net import run_with_ppp
from cz_ftp import FTP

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


def application():
    print("[FTP DNS] Resolving:", FTP_HOST)
    try:
        addresses = socket.getaddrinfo(FTP_HOST, FTP_PORT, socket.AF_INET, socket.SOCK_STREAM)
        if not addresses:
            raise OSError("FTP DNS returned no IPv4 address")
        address = addresses[0][-1][0]
    except OSError as error:
        print("[FTP DNS FAIL]", repr(error))
        print("[FTP DNS] Check FTP_HOST and PPP DNS; no automatic retry")
        raise
    print("[FTP DNS] IPv4:", address)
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
    run_with_ppp("FTP", application)


if __name__ == "__main__":
    main()
