# MicroPython (Pico W): minimal console probe on UART0 (tx=GP0 -> J4 RXD, rx=GP1 <- J4 TXD).
# Sends only "\r\n", "\r\n", "?\r\n", "help\r\n", each followed by 2 s of receive.
import time
from machine import Pin, UART


def show(tag, d):
    a = "".join(chr(c) if 32 <= c < 127 else "." for c in d)
    print("%s | %s | %s" % (tag, " ".join("%02x" % c for c in d), a))


def listen(u, ms, tag):
    t0 = time.ticks_ms()
    got = 0
    while time.ticks_diff(time.ticks_ms(), t0) < ms:
        d = u.read(64)
        if d:
            got += len(d)
            show("RX[%s +%dms]" % (tag, time.ticks_diff(time.ticks_ms(), t0)), d)
    print("-- %s: %d bytes received" % (tag, got))


u = UART(0, baudrate=115200, tx=Pin(0), rx=Pin(1), timeout=50)
try:
    listen(u, 2000, "idle")
    for msg in (b"\r\n", b"\r\n", b"?\r\n", b"help\r\n"):
        show("TX", msg)
        u.write(msg)
        listen(u, 2000, repr(msg))
finally:
    u.deinit()
    Pin(0, Pin.IN)
    print("GP0 back to input; done")
