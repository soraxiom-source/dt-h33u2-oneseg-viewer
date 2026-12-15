#!/usr/bin/env python3
"""Extra standard GET_DESCRIPTOR reads for DT-H33/U2 (read-only, no vendor/SET/OUT requests)."""
import os
import usb.core
import usb.util
import libusb_package

LOGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs")
dev = usb.core.find(idVendor=0x0411, idProduct=0x017C, backend=libusb_package.get_libusb1_backend())
out = []


def get(val, idx, n, label, hide=False):
    try:
        d = bytes(dev.ctrl_transfer(0x80, 6, val, idx, n, timeout=1000))
        out.append(f"{label}: {len(d)} bytes: {'(hidden)' if hide else d.hex(' ')}")
        return d
    except usb.core.USBError as e:
        out.append(f"{label}: {e}")
        return None


get(0x0600, 0, 10, "(a) DEVICE_QUALIFIER")
h = get(0x0700, 0, 9, "(b) OTHER_SPEED_CONFIGURATION head")
if h and len(h) >= 4:
    get(0x0700, 0, h[2] | h[3] << 8, "(b) OTHER_SPEED_CONFIGURATION full")
get(0x0F00, 0, 5, "(c) BOS")
for i in range(33):
    d = get(0x0300 | i, 0 if i == 0 else 0x0409, 255, f"(d) STRING[{i}]", hide=(i == 3))
    if d and len(d) > 2 and i not in (0, 3):
        out.append(f"    -> {d[2:d[0]].decode('utf-16-le', 'replace')!r}")
get(0x03EE, 0, 18, "(e) MS OS STRING[0xEE]")
usb.util.dispose_resources(dev)
text = "\n".join(out) + "\n"
open(os.path.join(LOGS, "std_descriptors_extra.txt"), "w").write(text)
print(text)
