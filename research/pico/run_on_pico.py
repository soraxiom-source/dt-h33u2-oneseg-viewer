#!/usr/bin/env python3
"""Run a MicroPython script on the Pico via raw REPL (pyserial) and log output.

usage: run_on_pico.py /dev/cu.usbmodemXXXX script.py logfile
"""
import sys
import time

import serial

port, script, logpath = sys.argv[1:4]
code = open(script, "rb").read()
s = serial.Serial(port, 115200, timeout=0.2)
s.write(b"\r\x03\x03")
time.sleep(0.3)
s.write(b"\r\x01")
time.sleep(0.3)
s.reset_input_buffer()
s.write(code + b"\x04")
with open(logpath, "w") as log:
    deadline = time.time() + 120
    buf = b""
    while time.time() < deadline:
        chunk = s.read(256)
        if chunk:
            buf += chunk
            text = chunk.decode("utf-8", "replace")
            sys.stdout.write(text)
            log.write(text)
            log.flush()
            if buf.endswith(b"\x04>") or b"\x04\x04>" in buf:
                break
s.write(b"\x02")
s.close()
