# MicroPython (Pico W): receive-only 1 MHz PIO sampling of GP1 via DMA.
# Capture A: starts at the first falling edge (pre-boot burst).
# Capture B: re-armed 2 s later, starts at the next falling edge (115200 boot log, for calibration).
# GP0 stays an input; nothing is transmitted.
import time
import gc
import rp2
from machine import Pin

Pin(0, Pin.IN)
RX = Pin(1, Pin.IN)
NBYTES = 30000  # 240 ms at 1 MHz


@rp2.asm_pio(in_shiftdir=rp2.PIO.SHIFT_LEFT, autopush=True, push_thresh=32, fifo_join=rp2.PIO.JOIN_RX)
def samp():
    wait(0, pin, 0)
    wrap_target()
    in_(pins, 1)
    wrap()


def capture(tag, wait_ms):
    buf = bytearray(NBYTES)
    sm = rp2.StateMachine(0, samp, freq=1_000_000, in_base=RX)
    dma = rp2.DMA()
    ctrl = dma.pack_ctrl(size=2, inc_read=False, inc_write=True, treq_sel=4, bswap=True)
    dma.config(read=sm, write=buf, count=NBYTES // 4, ctrl=ctrl, trigger=True)
    sm.active(1)
    t0 = time.ticks_ms()
    while dma.active() and time.ticks_diff(time.ticks_ms(), t0) < wait_ms:
        time.sleep_ms(2)
    ok = not dma.active()
    sm.active(0)
    dma.close()
    print("CAPTURE", tag, "ok" if ok else "timeout", "t_ms", time.ticks_diff(time.ticks_ms(), t0))
    if ok:
        for i in range(0, NBYTES, 64):
            print("HEX", tag, buf[i:i + 64].hex())
    return ok


gc.collect()
print("mem_free", gc.mem_free())
print("waiting up to 60 s for first falling edge (replug tuner now)")
if capture("A", 60000):
    time.sleep_ms(2000)
    capture("B", 5000)
print("done")
