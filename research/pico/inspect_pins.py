# MicroPython: read-only grep of pin usage in the auto-run modules.
for name in ("pkvlink_wl.py", "pkvlink.py", "wl_test.py", "config.py"):
    try:
        for i, line in enumerate(open(name)):
            if "Pin" in line or "PIN" in line or "UART" in line or "pin" in line[:40] or "GP" in line:
                print("%s:%d: %s" % (name, i + 1, line.rstrip()[:120]))
    except OSError as e:
        print(name, e)
