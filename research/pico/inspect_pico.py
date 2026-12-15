# MicroPython: read-only listing of files and boot.py/main.py contents.
import os
print("files:", os.listdir())
for name in ("boot.py", "main.py"):
    try:
        print("=====", name, "=====")
        print(open(name).read())
    except OSError as e:
        print(name, "not found", e)
