# CZ-N706B MicroPython

[한국어](README.ko.md) · [Online guide](https://www.codezoo.co.kr/n706b/micropython/?lang=en) · [01 Firmware and wiring](https://www.codezoo.co.kr/n706b/micropython-setup/?lang=en)

Connect a Raspberry Pi Pico, Pico 2 or ESP32-S3 N16R8 to LTE using the CZ-N706B modem over UART PPP. Examples 02–12 support all three boards. **13 AWS_IoT requires Pico 2 or ESP32-S3** due to memory limits on the original Pico (RP2040).

## First connection

1. Follow guide 01 for power, antenna, SIM and wiring. Install MicroPython with PPP support. The guide uses Pimoroni pico_ppp for Pico, pico2 for Pico 2 and ESP32_GENERIC_S3-SPIRAM_OCT for ESP32-S3 N16R8.
2. In Thonny, select the board and port. Save [lte.py](lib/lte.py) as `/lte.py` on the board.
3. Open the **02 PPPConnect** script for your board from the table on your computer. Set the SIM APN and check the pins. Run with **F5**. This uses mobile data.
4. Check for a PPP address, modem shutdown and `[PASS]`. Each script runs once.

| Board | UART (115200, 8N1) | TX → modem RX | RX ← modem TX | LDO_EN | PWRKEY |
|---|---|---|---|---|---|
| Pico / Pico 2 | 0 | GP0 | GP1 | GP5 | GP3 |
| ESP32-S3 N16R8 | 2 | GPIO17 | GPIO18 | GPIO1 | GPIO2 |

For Pico and Pico 2, configure APN and pins in the script for 02–04 and in [cz_net.py](lib/cz_net.py) for 05–13. For ESP32-S3, configure them in each script.

## Example files

Click the board name for the script. Copy **lte.py** and the extra modules in the adjacent column to the board root. Keep the filenames unchanged. Check the additional requirements below before running.

| Guide | Pico script | Extra modules | S3 script | Extra modules |
|---|---|---|---|---|
| 02 PPPConnect | [Pico / Pico 2](examples/PPPConnect/ppp_connect_example.py) | — | [ESP32-S3](examples/PPPConnect/ppp_connect_esp32s3_example.py) | — |
| 03 TCPClient | [Pico / Pico 2](examples/TCPClient/tcp_echo_example.py) | — | [ESP32-S3](examples/TCPClient/tcp_echo_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) |
| 04 UDPClient | [Pico / Pico 2](examples/UDPClient/udp_echo_example.py) | — | [ESP32-S3](examples/UDPClient/udp_echo_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) |
| 05 HTTPClient HTTP | [Pico / Pico 2](examples/HTTPClient/http_client_example.py) | [cz_net.py](lib/cz_net.py) | [ESP32-S3](examples/HTTPClient/http_client_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) |
| 05 HTTPClient HTTPS | [Pico / Pico 2](examples/HTTPClient/httpbin_example.py) | [cz_net.py](lib/cz_net.py) | [ESP32-S3](examples/HTTPClient/httpbin_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) |
| 06 TimeSync | [Pico / Pico 2](examples/TimeSync/time_sync_example.py) | [cz_net.py](lib/cz_net.py) | [ESP32-S3](examples/TimeSync/time_sync_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) |
| 07 SSLTCPClient | [Pico / Pico 2](examples/SSLTCPClient/ssl_tcp_example.py) | [cz_http.py](lib/cz_http.py) · [cz_net.py](lib/cz_net.py) | [ESP32-S3](examples/SSLTCPClient/ssl_tcp_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) |
| 08 HTTPSClient | [Pico / Pico 2](examples/HTTPSClient/https_client_example.py) | [cz_http.py](lib/cz_http.py) · [cz_net.py](lib/cz_net.py) | [ESP32-S3](examples/HTTPSClient/https_client_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) · [cz_https.py](lib/cz_https.py) |
| 09 HTTPDownload | [Pico / Pico 2](examples/HTTPDownload/http_download_example.py) | [cz_http.py](lib/cz_http.py) · [cz_net.py](lib/cz_net.py) | [ESP32-S3](examples/HTTPDownload/http_download_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) |
| 10 MQTTClient | [Pico / Pico 2](examples/MQTTClient/mqtt_client_example.py) | [cz_mqtt.py](lib/cz_mqtt.py) · [cz_net.py](lib/cz_net.py) | [ESP32-S3](examples/MQTTClient/mqtt_client_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) · [cz_mqtt.py](lib/cz_mqtt.py) · [cz_net.py](lib/cz_net.py) |
| 11 GMailClient | [Pico / Pico 2](examples/GMailClient/gmail_client_example.py) | [cz_net.py](lib/cz_net.py) · [cz_smtp.py](lib/cz_smtp.py) | [ESP32-S3](examples/GMailClient/gmail_client_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) · [cz_net.py](lib/cz_net.py) · [cz_smtp.py](lib/cz_smtp.py) |
| 12 FTPClient | [Pico / Pico 2](examples/FTP/ftp_example.py) | [cz_ftp.py](lib/cz_ftp.py) · [cz_net.py](lib/cz_net.py) | [ESP32-S3](examples/FTP/ftp_esp32s3_example.py) | [cz_dns.py](lib/cz_dns.py) · [cz_ftp.py](lib/cz_ftp.py) · [cz_net.py](lib/cz_net.py) |
| 13 AWS_IoT | [Pico 2](examples/AWS_IoT/aws_iot_example.py) | [cz_aws_mqtt.py](lib/cz_aws_mqtt.py) · [cz_net.py](lib/cz_net.py) | [ESP32-S3](examples/AWS_IoT/aws_iot_esp32s3_example.py) | [cz_aws_mqtt.py](lib/cz_aws_mqtt.py) · [cz_dns.py](lib/cz_dns.py) · [cz_net.py](lib/cz_net.py) |

## Additional requirements

- **05** uses `requests`. The HTTPS demo skips certificate verification. Use only test data. See 08 for verified HTTPS.
- **07 / 08** require [httpbin_ca.pem](certs/httpbin_ca.pem) in `/certs/` on the board.
- **09** deletes existing `/http_10k.bin` and `/http_10k.bin.part` before downloading 10,240 bytes.
- **10 / 13** subscribe to `n706ea/topic/get` and publish `Hello CodeZoo` once to `n706ea/topic/put`. Send a reply to the get topic within 60 seconds. Both a reply and a timeout end the session. Example 10 uses a public broker. Keep messages non-sensitive.
- **11** requires [gts_root_r1.pem](certs/gts_root_r1.pem) in `/certs/`. Set `GMAIL_USER`, `GMAIL_APP_PASSWORD` (without spaces) and `RECIPIENT`. Each run sends one email.
- **12** uses plain FTP. Use a test account and set `FTP_HOST`, `FTP_USER` and `FTP_PASSWORD`. Upload [test.txt](examples/FTP/test.txt) to `/micropython/test.txt` on the server in binary mode. Keep exactly 13 bytes with no trailing newline.
- **13** requires [AmazonRootCA1.pem](certs/AmazonRootCA1.pem), your device certificate `aws_cert.pem` and private key `aws_private.key` in `/certs/`. Set `BROKER_HOST` to your AWS IoT Core data endpoint hostname without a scheme or port. The example uses port 8883. Allow the device to connect, subscribe, receive and publish on the corresponding resources.

Keep credentials and personalized scripts outside the repository. Only public CA certificates are included.
