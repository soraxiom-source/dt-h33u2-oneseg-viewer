# MicroPython (Pico W): receive-only UART sniffer on GP1 (UART0 RX). No pin is driven.
import time
from machine import Pin, UART, time_pulse_us

STD = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)


def estimate_baud(seconds=20):
    pin = Pin(1, Pin.IN)
    shortest, n = None, 0
    t_end = time.ticks_add(time.ticks_ms(), seconds * 1000)
    while time.ticks_diff(t_end, time.ticks_ms()) > 0:
        w = time_pulse_us(pin, 0, 200000)
        if w > 0:
            n += 1
            if shortest is None or w < shortest:
                shortest = w
    print("pulses", n, "shortest_low_us", shortest)
    if not shortest:
        return None
    raw = 1e6 / shortest
    return min(STD, key=lambda b: abs(b - raw))


def sniff(baud, seconds):
    u = UART(0, baudrate=baud, rx=Pin(1), timeout=50)
    print("listen baud", baud, "for", seconds, "s")
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < seconds * 1000:
        d = u.read(64)
        if d:
            a = "".join(chr(c) if 32 <= c < 127 else "." for c in d)
            print("%7d | %s | %s" % (time.ticks_diff(time.ticks_ms(), t0), " ".join("%02x" % c for c in d), a))
    u.deinit()
    print("done")


baud = estimate_baud(20)
print("estimated baud", baud)
sniff(baud or 115200, 40)
