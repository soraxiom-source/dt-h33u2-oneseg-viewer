#!/usr/bin/env python3
"""Send already-tested, low-risk requests to DT-H33/U2 with timestamps, to correlate with UART output.

Standard GET_DESCRIPTOR / GET_STATUS / SET_CONFIGURATION(1), and vendor IN bRequest 0x00/0x01
(both returned "EVA1KERN" earlier). No other vendor requests, no OUT data, no resets.
"""
import os
import time

import libusb_package
import usb.core
import usb.util

LOGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs")
T0 = time.time()
lines = []


def log(msg):
    line = "%7.3f %s" % (time.time() - T0, msg)
    print(line, flush=True)
    lines.append(line)


dev = usb.core.find(idVendor=0x0411, idProduct=0x017C, backend=libusb_package.get_libusb1_backend())
log("start wall=%s" % time.strftime("%H:%M:%S"))
steps = [
    ("GET_DESCRIPTOR device", lambda: dev.ctrl_transfer(0x80, 6, 0x0100, 0, 18, timeout=1000)),
    ("GET_STATUS device", lambda: dev.ctrl_transfer(0x80, 0, 0, 0, 2, timeout=1000)),
    ("SET_CONFIGURATION(1)", lambda: dev.set_configuration(1)),
    ("vendor IN 0x00", lambda: dev.ctrl_transfer(0xC0, 0x00, 0, 0, 64, timeout=1000)),
    ("vendor IN 0x01", lambda: dev.ctrl_transfer(0xC0, 0x01, 0, 0, 64, timeout=1000)),
    ("GET_DESCRIPTOR config", lambda: dev.ctrl_transfer(0x80, 6, 0x0200, 0, 32, timeout=1000)),
]
for name, fn in steps:
    time.sleep(4)
    try:
        r = fn()
        log("%s -> %s" % (name, bytes(r).hex(" ") if r is not None else "ok"))
    except usb.core.USBError as e:
        log("%s -> ERROR %r -- stop" % (name, e))
        break
usb.util.dispose_resources(dev)
open(os.path.join(LOGS, "usb_stimulus.txt"), "w").write("\n".join(lines) + "\n")
