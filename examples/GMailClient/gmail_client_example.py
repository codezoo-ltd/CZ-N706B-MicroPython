"""Send one Gmail message per F5/reset after verified TLS."""
from cz_net import run_with_ppp, sync_utc, open_tls
from cz_smtp import send_message, safe_address

SERVER_HOST = "smtp.gmail.com"
SERVER_PORT = 465
CA_FILE = "/certs/gts_root_r1.pem"
TIME_SERVER = "time.windows.com"
SOCKET_TIMEOUT_S = 30
GMAIL_USER = "YOUR_GMAIL_ADDRESS"
GMAIL_APP_PASSWORD = "YOUR_APP_PASSWORD"
RECIPIENT = "RECIPIENT_EMAIL_ADDRESS"
SUBJECT = "CZ-N706B MicroPython SMTP test"
BODY = "Hello. This message was sent by Pico using CZ-N706B LTE PPP."


def application():
    sync_utc(TIME_SERVER)
    stream = open_tls(SERVER_HOST, SERVER_PORT, CA_FILE, SOCKET_TIMEOUT_S)
    try:
        send_message(stream, GMAIL_USER, GMAIL_APP_PASSWORD, RECIPIENT, SUBJECT, BODY)
    finally:
        stream.close()
    return True


def main():
    if GMAIL_USER.startswith("YOUR_") or GMAIL_APP_PASSWORD == "YOUR_APP_PASSWORD":
        raise ValueError("Configure Gmail address and Google app password first")
    safe_address(GMAIL_USER)
    safe_address(RECIPIENT)
    run_with_ppp("GMailClient", application)


if __name__ == "__main__":
    main()
