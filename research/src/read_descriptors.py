#!/usr/bin/env python3
"""Read-only descriptor dump for BUFFALO DT-H33/U2 (0411:017C).

Only standard GET_DESCRIPTOR requests are issued. No SET_CONFIGURATION,
SET_INTERFACE, vendor requests, bulk/interrupt transfers or resets.
Requires pyusb + libusb-1.0.
"""
import os
import sys

import usb.core
import usb.util

VID, PID = 0x0411, 0x017C
LOGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "logs")

GET_DESCRIPTOR = 6
DT_DEVICE, DT_CONFIG, DT_STRING, DT_INTERFACE, DT_ENDPOINT = 1, 2, 3, 4, 5
XFER = {0: "Control", 1: "Isochronous", 2: "Bulk", 3: "Interrupt"}


def get_desc(dev, dtype, index, length, lang=0):
    data = dev.ctrl_transfer(0x80, GET_DESCRIPTOR, (dtype << 8) | index, lang, length)
    return bytes(data)


def read_string(dev, index, lang):
    if not index:
        return None
    raw = get_desc(dev, DT_STRING, index, 255, lang)
    return raw[2:raw[0]].decode("utf-16-le", "replace")


def hexdump(b):
    return " ".join(f"{x:02x}" for x in b)


def main():
    backend = None
    try:
        import libusb_package
        backend = libusb_package.get_libusb1_backend()
    except ImportError:
        pass
    dev = usb.core.find(idVendor=VID, idProduct=PID, backend=backend)
    if dev is None:
        sys.exit("DT-H33/U2 (0411:017C) not found")

    out = []
    devdesc = get_desc(dev, DT_DEVICE, 0, 18)
    out.append(f"Device descriptor ({len(devdesc)} bytes): {hexdump(devdesc)}")

    head = get_desc(dev, DT_CONFIG, 0, 9)
    total = head[2] | (head[3] << 8)
    cfg = get_desc(dev, DT_CONFIG, 0, total)
    with open(os.path.join(LOGS, "config_descriptor.bin"), "wb") as f:
        f.write(cfg)
    out.append(f"Config descriptor wTotalLength={total}, read {len(cfg)} bytes")
    out.append(hexdump(cfg))
    out.append("")

    langs = get_desc(dev, DT_STRING, 0, 255)
    lang_ids = [langs[i] | (langs[i + 1] << 8) for i in range(2, langs[0], 2)]
    out.append("LANGIDs: " + ", ".join(f"0x{x:04x}" for x in lang_ids))
    lang = lang_ids[0] if lang_ids else 0x0409
    for name, idx in (("iManufacturer", devdesc[14]), ("iProduct", devdesc[15]),
                      ("iSerialNumber", devdesc[16])):
        out.append(f"{name}[{idx}]: {read_string(dev, idx, lang)!r}")

    i = 0
    while i < len(cfg):
        blen, btype = cfg[i], cfg[i + 1]
        d = cfg[i:i + blen]
        if blen == 0:
            break
        if btype == DT_CONFIG:
            attrs = d[7]
            out.append(f"CONFIGURATION bNumInterfaces={d[4]} bConfigurationValue={d[5]} "
                       f"iConfiguration={d[6]}({read_string(dev, d[6], lang)!r}) "
                       f"bmAttributes=0x{attrs:02x} (self-powered={bool(attrs & 0x40)}, "
                       f"remote-wakeup={bool(attrs & 0x20)}) bMaxPower={d[8] * 2}mA")
        elif btype == DT_INTERFACE:
            out.append(f"  INTERFACE {d[2]} alt {d[3]} bNumEndpoints={d[4]} "
                       f"class=0x{d[5]:02x} subclass=0x{d[6]:02x} protocol=0x{d[7]:02x} "
                       f"iInterface={d[8]}({read_string(dev, d[8], lang)!r})")
        elif btype == DT_ENDPOINT:
            addr, attrs = d[2], d[3]
            mps = d[4] | (d[5] << 8)
            out.append(f"    ENDPOINT 0x{addr:02x} {'IN' if addr & 0x80 else 'OUT'} "
                       f"{XFER[attrs & 3]} wMaxPacketSize=0x{mps:04x} "
                       f"({mps & 0x7ff} x{((mps >> 11) & 3) + 1}) bInterval={d[6]}")
        else:
            out.append(f"  OTHER type=0x{btype:02x} len={blen}: {hexdump(d)}")
        i += blen

    text = "\n".join(out) + "\n"
    with open(os.path.join(LOGS, "config_descriptor.txt"), "w") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
