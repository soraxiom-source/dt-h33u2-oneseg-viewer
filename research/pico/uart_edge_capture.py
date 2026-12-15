# MicroPython (Pico W): receive-only edge timing capture on GP1 to estimate the baud
# of the pre-boot burst. GP0 stays an input; nothing is transmitted.
import time
import array
from machine import Pin

Pin(0, Pin.IN)
rx = Pin(1, Pin.IN)
N = 1500
ts = array.array("l", [0] * N)
lv = bytearray(N)
cnt = [0]


def cb(p):
    i = cnt[0]
    if i < N:
        ts[i] = time.ticks_us()
        lv[i] = p.value()
        cnt[0] = i + 1


print("waiting up to 60 s for first edge (replug tuner now)")
rx.irq(cb, Pin.IRQ_FALLING | Pin.IRQ_RISING, hard=True)
t0 = time.ticks_ms()
while cnt[0] == 0 and time.ticks_diff(time.ticks_ms(), t0) < 60000:
    time.sleep_ms(5)
if cnt[0]:
    time.sleep_ms(8000)
rx.irq(None)
n = cnt[0]
print("edges captured", n)
if n:
    base = ts[0]
    # split into bursts separated by > 50 ms of silence
    bursts, start = [], 0
    for i in range(1, n):
        if time.ticks_diff(ts[i], ts[i - 1]) > 50000:
            bursts.append((start, i))
            start = i
    bursts.append((start, n))
    for bi, (a, b) in enumerate(bursts):
        gaps = [time.ticks_diff(ts[i], ts[i - 1]) for i in range(a + 1, b)]
        gaps = [g for g in gaps if g > 0]
        t_ms = time.ticks_diff(ts[a], base) / 1000
        if not gaps:
            print("burst %d @%.1fms: %d edges" % (bi, t_ms, b - a))
            continue
        g = sorted(gaps)
        mn = g[0]
        p10 = g[len(g) // 10]
        print("burst %d @%.1fms: %d edges, dur %dus, min %dus, p10 %dus, median %dus, ~baud(min) %d, ~baud(p10) %d"
              % (bi, t_ms, b - a, time.ticks_diff(ts[b - 1], ts[a]), mn, p10, g[len(g) // 2],
                 1000000 // mn, 1000000 // p10))
        if bi == 0:
            print("burst0 first 120 gaps(us):", gaps[:120])
            print("burst0 levels:", "".join(str(x) for x in lv[a:min(b, a + 121)]))
print("done")
