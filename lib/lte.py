"""CZ-N706B UART PPP driver for MicroPython on Pico, Pico 2 and ESP32-S3.

Pass a configured UART and the GPIO numbers wired to the
CZ-N706B board's PWRKEY and LDO_EN. Use 115200 baud, 8N1.
Supply 5 V to the modem board, share GND, and wire IOREF to host I/O voltage.
If LDO_EN is already held high externally, pass ldo_en_pin=None.

Example for Pico and Pico 2:

    from machine import Pin, UART
    from lte import LTE

    uart = UART(0, baudrate=115200, tx=Pin(0), rx=Pin(1))
    modem = LTE("simplio.apn", uart, pwrkey_pin=3,
                ldo_en_pin=5)
    try:
        print(modem.start_ppp())
        # Use socket, requests or MQTT here. Close application sockets first.
    finally:
        modem.power_off()

Board guide: https://www.codezoo.co.kr/n706b/
PPP dial command: https://www.codezoo.co.kr/n706b/network/
"""

import gc
from machine import Pin
from time import sleep_ms, ticks_add, ticks_diff, ticks_ms
import network

UART_RX_BUFFER_BYTES = 16384


class LTE:
    def __init__(self, apn, uart, *, pwrkey_pin, ldo_en_pin):
        apn_bytes = apn.encode("ascii")
        if not apn_bytes or any(
            ch not in b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-"
            for ch in apn_bytes
        ):
            raise ValueError("Invalid APN")

        self._apn = apn_bytes
        self._uart = uart
        self._uart.init(timeout=20, timeout_char=1, rxbuf=UART_RX_BUFFER_BYTES)
        self._pwrkey = Pin(pwrkey_pin, Pin.OUT, value=0)
        self._ldo_en = None
        if ldo_en_pin is not None:
            # Preserve supply when the host restarts and the modem is on.
            self._ldo_en = Pin(ldo_en_pin, Pin.OUT, value=1)
        self._ppp = None
        self._powered = False

    def _pulse_pwrkey(self, duration_ms):
        self._pwrkey.value(1)
        try:
            sleep_ms(duration_ms)
        finally:
            self._pwrkey.value(0)

    def power_on(self, timeout_ms=40000):
        """Wait for AT OK, with at most 20 AT commands at 2-second intervals."""
        if self._ldo_en is not None:
            self._ldo_en.value(1)
            sleep_ms(100)

        # Check for an already-running modem before sending a power pulse.
        deadline = ticks_add(ticks_ms(), timeout_ms)
        for attempt in range(20):
            started = ticks_ms()
            remaining = ticks_diff(deadline, started)
            if remaining <= 0:
                break
            try:
                self._command(b"AT", timeout_ms=min(750, remaining))
                self._powered = True
                return
            except OSError:
                if attempt == 0 and not self._powered:
                    self._pulse_pwrkey(1100)
                if attempt < 19:
                    next_at = ticks_add(started, 2000)
                    delay = ticks_diff(next_at, ticks_ms())
                    remaining = ticks_diff(deadline, ticks_ms())
                    if delay > 0 and remaining > 0:
                        sleep_ms(min(delay, remaining))
        raise OSError("No AT OK during power-on (up to 20 attempts)")

    def power_off(self, timeout_ms=6000):
        """Stop PPP and verify shutdown before disabling a managed LDO."""
        try:
            self.stop_ppp(wait_for_at=False)
        finally:
            if self._powered:
                # An unresponsive UART in PPP data mode cannot prove shutdown.
                at_seen = False
                try:
                    self._wait_at(2000)
                    at_seen = True
                except OSError:
                    pass

                self._pulse_pwrkey(3100)
                deadline = ticks_add(ticks_ms(), timeout_ms)
                missed = 0
                while ticks_diff(deadline, ticks_ms()) > 0:
                    remaining = ticks_diff(deadline, ticks_ms())
                    try:
                        self._command(b"AT", timeout_ms=min(500, remaining))
                    except OSError as error:
                        if error.args != ("Modem command timed out", b"AT"):
                            raise
                        missed += 1
                        if at_seen and missed >= 2:
                            self._powered = False
                            break
                    else:
                        at_seen = True
                        missed = 0

                    remaining = ticks_diff(deadline, ticks_ms())
                    if remaining > 0:
                        sleep_ms(min(250, remaining))
                else:
                    raise OSError("Modem shutdown not confirmed by AT")

            if self._ldo_en is not None:
                self._ldo_en.value(0)

    def _command(self, command, expected=b"OK", timeout_ms=3000, prefix=None):
        """Read only through the result line, leaving PPP bytes in the UART."""
        if self._uart.write(command + b"\r") != len(command) + 1:
            raise OSError("UART write failed", command)

        deadline = ticks_add(ticks_ms(), timeout_ms)
        reply = None
        line = bytearray()
        overflow = False
        while ticks_diff(deadline, ticks_ms()) > 0:
            byte = self._uart.read(1)
            if not byte:
                continue
            if byte != b"\n":
                if len(line) < 256:
                    line.extend(byte)
                else:
                    overflow = True
                continue

            result = bytes(line).strip() if not overflow else b""
            line = bytearray()
            overflow = False
            if result == expected or (
                expected == b"CONNECT" and result.startswith(b"CONNECT ")
            ):
                return reply
            if result in (b"ERROR", b"NO CARRIER", b"BUSY", b"NO DIALTONE") or (
                result.startswith((b"+CME ERROR:", b"+CMS ERROR:"))
            ):
                raise OSError("Modem rejected command", command, result)
            if prefix and result.startswith(prefix):
                reply = result

        raise OSError("Modem command timed out", command)

    def _wait_at(self, timeout_ms):
        deadline = ticks_add(ticks_ms(), timeout_ms)
        while ticks_diff(deadline, ticks_ms()) > 0:
            try:
                self._command(b"AT", timeout_ms=750)
                return
            except OSError:
                sleep_ms(200)
        raise OSError("No AT response on modem UART")

    def _wait_registration(self, timeout_ms):
        deadline = ticks_add(ticks_ms(), timeout_ms)
        while ticks_diff(deadline, ticks_ms()) > 0:
            reply = self._command(b"AT+CEREG?", prefix=b"+CEREG:")
            if reply:
                fields = reply.split(b":", 1)[1].split(b",")
                if len(fields) >= 2 and fields[1].strip() in (b"1", b"5"):
                    return
            sleep_ms(1000)
        raise OSError("LTE registration timed out")

    def start_ppp(self, connect=True, *, registration_timeout_ms=90000,
                  ppp_timeout_ms=30000):
        """Power on, dial PPP, and return (IP, subnet mask, gateway, DNS).

        connect=False reuses the previously configured APN. It still dials
        and negotiates a fresh PPP link when one is not already connected.
        """
        if not hasattr(network, "PPP"):
            raise RuntimeError("Install an Pico 2 MicroPython build with network.PPP")
        if self._ppp is not None:
            if self._ppp.isconnected():
                return self._ppp.ifconfig()
            self.stop_ppp()

        self.power_on()
        self._command(b"ATE0")
        if connect:
            self._command(b'AT+CGDCONT=1,"IP","' + self._apn + b'"')
            self._wait_registration(registration_timeout_ms)

        ppp = network.PPP(self._uart)
        self._command(b"ATD*99#", expected=b"CONNECT", timeout_ms=30000)
        self._ppp = ppp
        try:
            ppp.connect()
            deadline = ticks_add(ticks_ms(), ppp_timeout_ms)
            while not ppp.isconnected():
                if ticks_diff(deadline, ticks_ms()) <= 0:
                    raise OSError("PPP negotiation timed out", ppp.status())
                sleep_ms(100)
            return ppp.ifconfig()
        except BaseException:
            try:
                self.stop_ppp(wait_for_at=False)
            except Exception:
                # Keep the original exception and retain the PPP handle for retry.
                pass
            raise

    def stop_ppp(self, *, wait_for_at=True, timeout_ms=10000):
        """Wait for lwIP to release PPP while keeping the modem powered."""
        if self._ppp is None:
            return

        self._ppp.disconnect()
        deadline = ticks_add(ticks_ms(), timeout_ms)
        # INACTIVE (0) is published after ppp_free() in this RP2 port.
        status = self._ppp.status()
        while status != 0:
            if ticks_diff(deadline, ticks_ms()) <= 0:
                raise OSError("PPP shutdown timed out", status)
            sleep_ms(50)
            status = self._ppp.status()

        # Only detach after INACTIVE: PPP must retain UART RX while closing.
        # Remove the callback's bound-method reference to the PPP object.
        self._uart.irq(handler=None)
        # The PPP finalizer also touches stream.irq(). Detach the stream now,
        # while Python allocations are permitted, rather than at soft reset.
        self._ppp.config(stream=None)
        self._ppp = None
        gc.collect()
        if wait_for_at and self._powered:
            self._wait_at(5000)
