#!/usr/bin/env python3
"""Decode 1 MHz PIO sample captures (HEX lines from pico/uart_pio_capture.py).

usage: decode_capture.py logs/uart_pio_capture_raw.txt > logs/uart_preboot_baud.txt
"""
import collections
import sys

FS = 1_000_000
STD = (1200, 2400, 4800, 9600, 14400, 19200, 28800, 38400, 57600, 76800,
       115200, 230400, 460800, 921600)


def load(path):
    caps = collections.OrderedDict()
    for line in open(path, errors="replace"):
        parts = line.split()
        if len(parts) == 3 and parts[0] == "HEX":
            caps.setdefault(parts[1], bytearray()).extend(bytes.fromhex(parts[2]))
    return caps


def to_bits(data):
    return [(b >> (7 - i)) & 1 for b in data for i in range(8)]


def runs(bits):
    out, cur, n = [], bits[0], 0
    for b in bits:
        if b == cur:
            n += 1
        else:
            out.append((cur, n))
            cur, n = b, 1
    out.append((cur, n))
    return out


def decode(bits, baud, data_bits=8, parity=None, invert=False):
    spb = FS / baud
    if invert:
        bits = [1 - b for b in bits]
    out, errs, i, n = [], 0, 0, len(bits)
    frame = 1 + data_bits + (1 if parity else 0) + 1
    while i < n - int(spb * frame):
        if bits[i] == 1:
            i += 1
            continue
        mid = lambda k: bits[int(i + spb * (k + 0.5))]
        if mid(0) != 0:
            i += 1
            continue
        v = 0
        for k in range(data_bits):
            v |= mid(1 + k) << k
        ok = True
        if parity:
            p = mid(1 + data_bits)
            ones = bin(v).count("1") + p
            ok = (ones % 2 == 0) if parity == "E" else (ones % 2 == 1)
        if mid(frame - 1) != 1:
            ok = False
        if not ok:
            errs += 1
        out.append(v)
        i = int(i + spb * (frame - 0.5))
    return bytes(out), errs


def printable(b):
    return "".join(chr(c) if 32 <= c < 127 else ("\\n" if c == 10 else ("\\r" if c == 13 else ".")) for c in b)


def main():
    caps = load(sys.argv[1])
    for tag, data in caps.items():
        bits = to_bits(data)
        r = runs(bits)
        active = [x for x in r[1:-1]]
        print(f"=== capture {tag}: {len(bits)} samples ({len(bits) / 1000:.1f} ms), {len(r)} runs")
        if not active:
            print("  no activity")
            continue
        first = next((k for k, x in enumerate(bits) if x == 0), 0)
        last = len(bits) - next((k for k, x in enumerate(reversed(bits)) if x == 0), 0)
        print(f"  activity from {first} us to {last} us")
        hist = collections.Counter(n for _, n in active)
        print("  run-length histogram (us:count, shortest 25):",
              ", ".join(f"{k}:{hist[k]}" for k in sorted(hist)[:25]))
        lows = sorted(n for v, n in active if v == 0)
        unit = lows[0] if lows else None
        # robust unit: smallest length with >= 3 occurrences
        common = [k for k in sorted(hist) if hist[k] >= 3]
        unit2 = common[0] if common else unit
        print(f"  shortest run {min(hist)} us, smallest common run {unit2} us -> ~{FS / unit2:.0f} baud")
        cands = sorted(STD, key=lambda b: abs(FS / b - unit2))[:3]
        seg = bits[max(0, first - 20):last + 200]
        for baud in cands:
            for fmt in ((8, None, False), (7, "E", False), (8, "E", False), (8, None, True)):
                db, par, inv = fmt
                out, errs = decode(seg, baud, db, par, inv)
                name = f"{db}{par or 'N'}1{' inv' if inv else ''}"
                print(f"  [{baud} {name}] {len(out)} bytes, framing/parity errors {errs}")
                print(f"      hex: {out.hex(' ')[:600]}")
                print(f"      txt: {printable(out)[:300]}")


if __name__ == "__main__":
    main()
