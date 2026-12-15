#!/usr/bin/env python3
"""Vendor IN (bmRequestType 0xC0) scan for DT-H33/U2 (0411:017C).

bRequest 0..255, wValue 0, wIndex 0, wLength 64, timeout 300 ms.
Only device-to-host vendor requests. No OUT transfers, resets, SET_* or
CLEAR_FEATURE. Aborts on 3 consecutive timeouts or any error other than
STALL/timeout.
"""
import os
import time

import libusb_package
import usb.core
import usb.util

LOGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs")
LOG = os.path.join(LOGS, "vendor_in_scan.txt")


def ascii_view(b):
    return "".join(chr(x) if 32 <= x < 127 else "." for x in b)


def main():
    dev = usb.core.find(idVendor=0x0411, idProduct=0x017C,
                        backend=libusb_package.get_libusb1_backend())
    if dev is None:
        print("device not found")
        return
    hits, stalls, timeouts, consecutive_to = [], 0, 0, 0
    with open(LOG, "a") as f:
        f.write(f"# scan start {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        for req in range(256):
            try:
                d = bytes(dev.ctrl_transfer(0xC0, req, 0, 0, 64, timeout=300))
                line = f"bRequest 0x{req:02x}: {len(d)} bytes: {d.hex(' ')} |{ascii_view(d)}|"
                hits.append(line)
                consecutive_to = 0
            except usb.core.USBTimeoutError:
                line = f"bRequest 0x{req:02x}: timeout"
                timeouts += 1
                consecutive_to += 1
            except usb.core.USBError as e:
                if e.errno == 32:
                    line = f"bRequest 0x{req:02x}: STALL"
                    stalls += 1
                    consecutive_to = 0
                elif e.errno in (60, 110):
                    line = f"bRequest 0x{req:02x}: timeout"
                    timeouts += 1
                    consecutive_to += 1
                else:
                    line = f"bRequest 0x{req:02x}: ERROR {e!r} -- abort"
                    f.write(line + "\n")
                    print(line)
                    break
            f.write(line + "\n")
            f.flush()
            if consecutive_to >= 3:
                msg = f"abort: 3 consecutive timeouts at bRequest 0x{req:02x}"
                f.write(msg + "\n")
                print(msg)
                break
        summary = f"# summary: data={len(hits)} stall={stalls} timeout={timeouts} last_req=0x{req:02x}"
        f.write(summary + "\n")
    usb.util.dispose_resources(dev)
    print("\n".join(hits))
    print(summary)


if __name__ == "__main__":
    main()
