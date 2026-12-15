#!/usr/bin/env python3
"""Passive read test for BUFFALO DT-H33/U2 (0411:017C).

Sends only GET_STATUS and SET_CONFIGURATION(1), then listens on the IN
endpoints. No vendor requests, OUT transfers, resets, SET_INTERFACE or
CLEAR_FEATURE. Stops at the first error.
"""
import os
import sys
import time

import usb.core
import usb.util

VID, PID = 0x0411, 0x017C
EP_INT, EP_BULK = 0x84, 0x81
LOGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs")

lines = []


def log(msg):
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line)
    lines.append(line)


def save():
    with open(os.path.join(LOGS, "passive_read.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")


def is_timeout(e):
    return isinstance(e, usb.core.USBTimeoutError) or getattr(e, "errno", None) in (60, 110)


def read_ep(dev, ep, size, count):
    total = 0
    for i in range(count):
        try:
            data = bytes(dev.read(ep, size, timeout=1000))
            total += len(data)
            log(f"  EP 0x{ep:02x} read {i + 1}: {len(data)} bytes: {data.hex(' ')}")
        except usb.core.USBError as e:
            if is_timeout(e):
                log(f"  EP 0x{ep:02x} read {i + 1}: timeout")
            else:
                raise
    log(f"  EP 0x{ep:02x} total received: {total} bytes")


def main():
    import libusb_package
    backend = libusb_package.get_libusb1_backend()
    dev = usb.core.find(idVendor=VID, idProduct=PID, backend=backend)
    if dev is None:
        log("device not found")
        return 1
    log(f"opened bus {dev.bus} addr {dev.address}")
    claimed = False
    try:
        st = bytes(dev.ctrl_transfer(0x80, 0, 0, 0, 2))
        log(f"step1 GET_STATUS -> {st.hex(' ')}")

        dev.set_configuration(1)
        log("step2 SET_CONFIGURATION(1) -> ok")
        usb.util.claim_interface(dev, 0)
        claimed = True
        log("step2 claim_interface(0) -> ok")

        log("step3 EP 0x84 interrupt IN x10 (64B, 1000ms)")
        read_ep(dev, EP_INT, 64, 10)
        log("step3 EP 0x81 bulk IN x5 (512B, 1000ms)")
        read_ep(dev, EP_BULK, 512, 5)
    except usb.core.USBError as e:
        log(f"ERROR: {e!r} (errno={getattr(e, 'errno', None)}) -- stopped")
    finally:
        if claimed:
            try:
                usb.util.release_interface(dev, 0)
                log("step4 release_interface(0) -> ok")
            except usb.core.USBError as e:
                log(f"step4 release_interface error: {e!r}")
        usb.util.dispose_resources(dev)
        log("step4 dispose_resources -> ok")
        save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
