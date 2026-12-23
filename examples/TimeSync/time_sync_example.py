"""Set the Pico RTC from one SNTP reply over LTE PPP."""
from machine import RTC
from cz_net import run_with_ppp, sync_utc

TIME_SERVER = "time.windows.com"
TIME_TIMEOUT_S = 10


def application():
    before = RTC().datetime()
    print("[RTC BEFORE]", before)
    sync_utc(TIME_SERVER, TIME_TIMEOUT_S)
    print("[RTC AFTER UTC]", RTC().datetime())
    return True


def main():
    run_with_ppp("TimeSync", application)


if __name__ == "__main__":
    main()
