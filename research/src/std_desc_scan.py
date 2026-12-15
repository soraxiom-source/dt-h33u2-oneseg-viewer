#!/usr/bin/env python3
"""Standard GET_DESCRIPTOR / GET_STATUS scan for DT-H33/U2 (read-only, no vendor requests)."""
import os
import usb.core
import libusb_package

LOGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs")
dev = usb.core.find(idVendor=0x0411, idProduct=0x017C, backend=libusb_package.get_libusb1_backend())
out = []


def get(bm, req, val, idx, n, label):
    try:
        d = bytes(dev.ctrl_transfer(bm, req, val, idx, n, timeout=1000))
        out.append(f"{label}: {len(d)} bytes: {d.hex(' ')}")
        return d
    except usb.core.USBError as e:
        out.append(f"{label}: {e}")
        return None


get(0x80, 6, 0x0600, 0, 10, "DEVICE_QUALIFIER")
get(0x80, 6, 0x0700, 0, 9, "OTHER_SPEED_CONFIG(head)")
for i in range(5, 16):
    d = get(0x80, 6, 0x0300 | i, 0x0409, 255, f"STRING[{i}]")
    if d and len(d) > 2:
        out.append(f"  -> {d[2:d[0]].decode('utf-16-le', 'replace')!r}")
d = get(0x80, 6, 0x03EE, 0, 255, "STRING[0xEE] (MS OS)")
if d and len(d) > 2:
    out.append(f"  -> {d[2:d[0]]!r}")
get(0x81, 0, 0, 0, 2, "GET_STATUS(interface 0)")
get(0x82, 0, 0, 0x81, 2, "GET_STATUS(EP 0x81)")
get(0x82, 0, 0, 0x84, 2, "GET_STATUS(EP 0x84)")
get(0x80, 8, 0, 0, 1, "GET_CONFIGURATION")
usb.util.dispose_resources(dev)
text = "\n".join(out) + "\n"
open(os.path.join(LOGS, "std_desc_scan.txt"), "w").write(text)
print(text)
