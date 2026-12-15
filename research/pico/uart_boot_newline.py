# MicroPython (Pico W): wait for boot output on GP1, then send only "\r\n" every 100 ms for 3 s.
import time
from machine import Pin, UART


def show(tag, d):
    a = "".join(chr(c) if 32 <= c < 127 else "." for c in d)
    print("%7d %s | %s | %s" % (time.ticks_diff(time.ticks_ms(), T0), tag, " ".join("%02x" % c for c in d), a))


u = UART(0, baudrate=115200, tx=Pin(0), rx=Pin(1), timeout=20)
T0 = time.ticks_ms()
first = None
sent = 0
last_tx = 0
try:
    print("waiting up to 60 s for boot output (replug tuner now)")
    while time.ticks_diff(time.ticks_ms(), T0) < 75000:
        d = u.read(64)
        now = time.ticks_ms()
        if d:
            show("RX", d)
            if first is None:
                first = now
                print("boot output detected -> sending \\r\\n every 100 ms for 3 s")
        if first is not None:
            if time.ticks_diff(now, first) < 3000 and time.ticks_diff(now, last_tx) >= 100:
                u.write(b"\r\n")
                sent += 1
                last_tx = now
            elif time.ticks_diff(now, first) > 15000:
                break
        elif time.ticks_diff(now, T0) > 60000:
            print("no boot output within 60 s")
            break
finally:
    u.deinit()
    Pin(0, Pin.IN)
    print("sent \\r\\n x%d; GP0 back to input; done" % sent)
