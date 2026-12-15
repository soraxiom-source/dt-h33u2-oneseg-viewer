# MicroPython (Pico W): receive-only, 115200 fixed, 60 s on GP1 (UART0 RX).
import time
from machine import Pin, UART

u = UART(0, baudrate=115200, rx=Pin(1), timeout=50)
print("listen baud 115200 for 60 s")
t0 = time.ticks_ms()
while time.ticks_diff(time.ticks_ms(), t0) < 60000:
    d = u.read(64)
    if d:
        a = "".join(chr(c) if 32 <= c < 127 else "." for c in d)
        print("%7d | %s | %s" % (time.ticks_diff(time.ticks_ms(), t0), " ".join("%02x" % c for c in d), a))
u.deinit()
print("done")
