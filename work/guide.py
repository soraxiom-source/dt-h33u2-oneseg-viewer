import json
import os
import re
import signal
import subprocess
import sys
from threading import Timer
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "ariblib"))
from ariblib.aribstr import AribString

DTH = ROOT / "dth-2.0.0-aarch64-apple-darwin"
DLL = ROOT / "pcast-dll/app/Cobalt/CoBDACom.dll"


def publish(path, value):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def word(data, index):
    return (data[index] << 8) | data[index + 1]


def descriptors(data):
    while len(data) >= 2 and len(data) >= data[1] + 2:
        end = data[1] + 2
        yield data[0], data[2:end]
        data = data[end:]


def arib(data):
    try:
        return str(AribString(bytearray(data))).strip()
    except (ValueError, IndexError, UnicodeError):
        return ""


class Guide:
    def __init__(self):
        self.buffer = b""
        self.sections = {}
        self.continuity = {}
        self.pmt = set()
        self.video = {}
        self.count = Counter()
        self.services = {}
        self.events = {}

    def feed(self, data):
        self.buffer += data
        offset = 0
        while len(self.buffer) - offset >= 188:
            packet = self.buffer[offset:offset + 188]
            if packet[0] != 0x47:
                offset += 1
                continue
            self.packet(packet)
            offset += 188
        self.buffer = self.buffer[offset:]

    def packet(self, p):
        if p[1] & 0x80 or not p[3] & 0x10:
            return
        pid = word(p, 1) & 0x1fff
        if not p[3] & 0xc0:
            self.count[pid] += 1
        if pid not in {0, 0x11, 0x12, 0x26, 0x27} and pid not in self.pmt:
            return
        start = bool(p[1] & 0x40)
        seq = p[3] & 15
        old = self.continuity.get(pid)
        if old == seq:
            return
        self.continuity[pid] = seq
        partial = self.sections.get(pid, b"") if old is not None and (old + 1) % 16 == seq else b""
        payload = p[5 + p[4]:] if p[3] & 0x20 else p[4:]
        if not payload:
            return
        if start:
            pointer = payload[0] + 1
            if partial:
                self.consume(partial + payload[1:pointer])
            partial = payload[pointer:]
        elif partial:
            partial += payload
        self.sections[pid] = self.consume(partial)

    def consume(self, data):
        while len(data) >= 3 and data[0] != 0xff:
            size = (word(data, 1) & 0xfff) + 3
            if size < 12:
                return b""
            if size > len(data):
                return data
            self.section(data[:size - 4])
            data = data[size:]
        return b"" if data[:1] == b"\xff" else data

    def section(self, s):
        if not s[5] & 1:
            return
        table, service = s[0], word(s, 3)
        if table == 0:
            self.pmt.update(word(s, i + 2) & 0x1fff for i in range(8, len(s) - 3, 4) if word(s, i))
        elif table == 2 and len(s) >= 12:
            i = 12 + (word(s, 10) & 0xfff)
            while i + 5 <= len(s):
                if s[i] == 0x1b:
                    self.video[service] = word(s, i + 1) & 0x1fff
                i += 5 + (word(s, i + 3) & 0xfff)
        elif table == 0x42:
            i = 11
            while i + 5 <= len(s):
                sid = word(s, i)
                end = i + 5 + (word(s, i + 3) & 0xfff)
                for tag, d in descriptors(s[i + 5:end]):
                    if tag == 0x48 and len(d) > 2 + d[1]:
                        n = 2 + d[1]
                        self.services[sid] = (d[0], arib(d[n + 1:n + 1 + d[n]]))
                i = end
        elif table == 0x4e and s[6] == 0 and len(s) >= 26:
            end = 26 + (word(s, 24) & 0xfff)
            for tag, d in descriptors(s[26:end]):
                if tag == 0x4d and len(d) > 3:
                    self.events[service] = arib(d[4:4 + d[3]])
                    break

    def channels(self):
        return [dict(service=sid, name=self.services.get(sid, (0, ""))[1],
                     title=self.events.get(sid, ""))
                for sid, pid in sorted(self.video.items())
                if self.count[pid] > 0 and self.services.get(sid, (0xc0, ""))[0] == 0xc0]


def inspect(data):
    guide = Guide()
    guide.feed(data)
    return guide.channels()


def relay(path):
    guide = Guide()
    last = None
    while True:
        data = os.read(0, 188 * 64)
        if not data:
            break
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
        guide.feed(data)
        current = guide.channels()
        if current != last:
            publish(path, current)
            last = current


def scan(catalog, progress, serial):
    channels = []
    first, last = 13, 52
    publish(progress, {"message": "受信確認 0 / 40ch · 約1〜2分かかります"})
    locked = []
    command = [DTH / "dth10-diag", "--serial", serial, "scan",
               "--first", str(first), "--last", str(last), "--wait-ms", "1900"]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as diagnostic:
        deadline = Timer(110, diagnostic.kill)
        deadline.start()
        try:
            for line in diagnostic.stdout:
                match = re.match(r"ch\s+(\d+)(?: .*?\bsync\s+(\d+))?", line)
                if not match:
                    continue
                channel = int(match[1])
                if match[2] is not None and int(match[2]) >= 9:
                    locked.append(channel)
                publish(progress, {"message": f"受信確認 {channel - first + 1} / {last - first + 1}ch · 候補 {len(locked)}"})
            if diagnostic.wait() != 0:
                raise subprocess.CalledProcessError(diagnostic.returncode, command)
        finally:
            deadline.cancel()
            if diagnostic.poll() is None:
                diagnostic.kill()
    for index, channel in enumerate(locked, 1):
        publish(progress, {"message": f"局名を取得中 · 物理{channel}ch（{index}/{len(locked)}） · 1候補最大22秒"})
        try:
            captured = subprocess.run([DTH / "dth", "tune", "--serial", serial, "--mode", "device",
                                       "--channel", str(channel), "--app-keys", DLL, "--no-state",
                                       "--duration", "6"], capture_output=True, timeout=22)
        except subprocess.TimeoutExpired:
            continue
        for service in inspect(captured.stdout):
            # Refresh programme titles after selecting a station.
            service.pop("title", None)
            channels.append(dict(service, channel=channel))
    if channels:
        publish(catalog, channels)
    text = f"ワンセグ {len(channels)}局を登録しました。" if channels else "ワンセグ局を登録できませんでした。アンテナを確認してください。"
    publish(progress, {"message": text, "done": True, "found": len(channels)})


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "inspect":
        print(json.dumps(inspect(Path(sys.argv[2]).read_bytes()), ensure_ascii=False))
    elif mode == "relay":
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        relay(Path(sys.argv[2]))
    elif mode == "scan":
        def cancel(_signum, _frame):
            raise SystemExit(130)

        signal.signal(signal.SIGTERM, cancel)
        try:
            scan(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
        except (OSError, subprocess.SubprocessError) as error:
            print(error, file=sys.stderr)
            publish(Path(sys.argv[3]), {"message": "スキャンに失敗しました。USB・アンテナを確認してください。", "done": True})
            sys.exit(1)
