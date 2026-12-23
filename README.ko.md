# CZ-N706B MicroPython

[English](README.md) · [온라인 매뉴얼](https://www.codezoo.co.kr/n706b/micropython/) · [01 개발환경 설정과 배선](https://www.codezoo.co.kr/n706b/micropython-setup/)

CZ-N706B 모뎀을 UART로 연결하고 PPP로 LTE 통신을 실습합니다. 02~12번은 Raspberry Pi Pico, Pico 2, ESP32-S3 N16R8에서 실행할 수 있습니다. **13 AWS_IoT는 Pico 2와 ESP32-S3에서만 지원합니다.** Pico(RP2040)는 메모리가 부족해 이 예제를 실행할 수 없습니다.

## 첫 연결 확인

1. 매뉴얼 01에서 전원, 안테나, SIM과 배선을 확인하고 PPP를 지원하는 MicroPython 펌웨어를 설치합니다. Pico는 Pimoroni pico_ppp, Pico 2는 Pimoroni pico2, ESP32-S3 N16R8은 ESP32_GENERIC_S3-SPIRAM_OCT를 사용합니다.
2. Thonny에서 보드와 포트를 선택하고 [lte.py](lib/lte.py)를 보드 루트에 `/lte.py`로 저장합니다.
3. 아래 표에서 보드에 맞는 **02 PPPConnect** 실행 파일을 PC에서 엽니다. SIM에 맞게 APN을 설정하고 핀 번호를 확인한 뒤 **F5**를 누릅니다. 실행 시 모바일 데이터가 사용됩니다.
4. PPP 주소가 할당되고 모뎀 전원이 꺼진 뒤 `[PASS]`가 출력되는지 확인합니다. 각 예제는 한 번만 실행됩니다.

| 보드 | UART (115200, 8N1) | TX → 모뎀 RX | RX ← 모뎀 TX | LDO_EN | PWRKEY |
|---|---|---|---|---|---|
| Pico / Pico 2 | 0 | GP0 | GP1 | GP5 | GP3 |
| ESP32-S3 N16R8 | 2 | GPIO17 | GPIO18 | GPIO1 | GPIO2 |

Pico와 Pico 2의 APN과 핀 번호는 02~04번의 경우 실행 파일에서, 05~13번은 [cz_net.py](lib/cz_net.py)에서 설정합니다. ESP32-S3는 각 실행 파일에서 설정합니다.

## 예제별 파일

보드 이름을 클릭하면 실행 파일이 열립니다. **lte.py**와 해당 보드 오른쪽 열의 추가 모듈을 파일명 그대로 보드 루트에 저장합니다. 실행 전에 표 아래의 준비 사항도 확인합니다.

| 매뉴얼 | Pico 실행 파일 | 추가 모듈 | S3 실행 파일 | 추가 모듈 |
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

## 예제별 준비 사항과 주의점

- **05**는 `requests`가 필요합니다. HTTPS 실습에서는 서버 인증서를 검증하지 않으므로 테스트 데이터만 사용합니다. 인증서를 검증하는 방법은 08번에서 확인할 수 있습니다.
- **07 / 08**은 [httpbin_ca.pem](certs/httpbin_ca.pem)을 보드의 `/certs/`에 저장합니다.
- **09**는 기존 `/http_10k.bin`과 `/http_10k.bin.part`를 삭제한 뒤 10,240바이트를 다운로드합니다.
- **10 / 13**은 `n706ea/topic/get`을 구독하고 `n706ea/topic/put`에 `Hello CodeZoo`를 한 번 발행합니다. 60초 안에 get 토픽으로 메시지를 보내면 수신 내용을 출력하고 종료합니다. 응답이 없어도 60초 후 정상 종료합니다. 10번은 공개 브로커를 사용하므로 민감한 정보를 보내지 않습니다.
- **11**은 [gts_root_r1.pem](certs/gts_root_r1.pem)을 보드의 `/certs/`에 저장합니다. `GMAIL_USER`, `GMAIL_APP_PASSWORD`(공백 없이 입력), `RECIPIENT`를 설정합니다. 실행할 때마다 이메일을 한 통 발송합니다.
- **12**는 평문 FTP를 사용합니다. 테스트 계정으로 `FTP_HOST`, `FTP_USER`, `FTP_PASSWORD`를 설정합니다. [test.txt](examples/FTP/test.txt)를 서버의 `/micropython/test.txt` 경로에 바이너리 모드로 업로드합니다. 끝에 줄바꿈을 추가하지 않고 13바이트를 유지합니다.
- **13**은 [AmazonRootCA1.pem](certs/AmazonRootCA1.pem), 본인의 기기 인증서 `aws_cert.pem`, 개인키 `aws_private.key`를 보드의 `/certs/`에 저장합니다. `BROKER_HOST`에는 AWS IoT Core 데이터 엔드포인트의 호스트명만 입력합니다. 포트는 8883입니다. AWS 정책에서 기기 연결과 해당 토픽의 구독, 수신, 발행을 허용합니다.

저장소에는 공개 CA 인증서만 포함됩니다. 계정 정보와 개인키, 실제 접속 정보를 입력한 실행 파일은 저장소 밖에 보관합니다.
