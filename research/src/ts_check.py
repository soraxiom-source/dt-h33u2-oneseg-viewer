#!/usr/bin/env python3
"""MPEG-TS の簡易チェッカー (依存なし)。

dth10-diag tune --file で記録した raw TS を読み、次を表示する:
  - 0x47 同期率、PID ごとのパケット数とスクランブル済みパケット数
  - PAT (サービスID → PMT PID)、PMT (各 ES の stream_type)
  - SDT のサービス名 (ARIB 8単位符号を簡易デコード)
  - 部分受信 (ワンセグ) サービスの判別

--extract-oneseg OUT で、ワンセグサービスの PAT (そのサービスだけに書き換え)・
PMT・ES・PCR の PID だけを抜き出す。暗号化されたパケットは扱わない。

  python3 ts_check.py logs/ch27.ts
  python3 ts_check.py logs/ch27.ts --extract-oneseg logs/ch27_1seg.ts
"""

import argparse
import sys
from collections import Counter, defaultdict

TS = 188
ONESEG_PMT_PIDS = range(0x1FC8, 0x1FD0)

STREAM_TYPES = {
    0x01: "MPEG-1 Video", 0x02: "MPEG-2 Video", 0x03: "MPEG-1 Audio",
    0x04: "MPEG-2 Audio", 0x06: "PES private (字幕など)", 0x0D: "DSM-CC (データ放送)",
    0x0F: "AAC (ADTS)", 0x1B: "H.264", 0x24: "H.265",
}
SERVICE_TYPES = {0x01: "デジタルTV", 0x02: "デジタル音声", 0xA1: "臨時映像",
                 0xC0: "データ (ワンセグ)"}


# ---------------------------------------------------------------- packets

def find_sync(data):
    for off in range(min(TS, len(data))):
        if all(data[off + i * TS] == 0x47 for i in range(5) if off + i * TS < len(data)):
            return off
    return 0


def packets(data, off):
    for pos in range(off, len(data) - TS + 1, TS):
        yield pos, data[pos:pos + TS]


def pid_of(pkt):
    return ((pkt[1] & 0x1F) << 8) | pkt[2]


def payload_of(pkt):
    afc = (pkt[3] >> 4) & 3
    if afc in (0, 2):
        return b""
    start = 4
    if afc == 3:
        start += 1 + pkt[4]
    return pkt[start:] if start < TS else b""


# ---------------------------------------------------------------- sections

class SectionReader:
    """PID ごとにセクションを組み立てる (pointer_field 対応)。"""

    def __init__(self):
        self.buf = defaultdict(bytearray)

    def feed(self, pkt):
        if pkt[0] != 0x47 or pkt[1] & 0x80 or (pkt[3] >> 6) & 3:
            return []
        pid = pid_of(pkt)
        pl = payload_of(pkt)
        if not pl:
            return []
        buf = self.buf[pid]
        if pkt[1] & 0x40:
            ptr = pl[0]
            if buf:
                buf += pl[1:1 + ptr]
            out = self._drain(buf)
            buf.clear()
            buf += pl[1 + ptr:]
        else:
            if not buf:
                return []
            buf += pl
            out = []
        return out + self._drain(buf)

    @staticmethod
    def _drain(buf):
        out = []
        while len(buf) >= 3 and buf[0] != 0xFF:
            length = ((buf[1] & 0x0F) << 8) | buf[2]
            if len(buf) < 3 + length:
                break
            sec = bytes(buf[:3 + length])
            del buf[:3 + length]
            if crc32(sec) == 0:
                out.append(sec)
        if buf[:1] == b"\xff":
            buf.clear()
        return out


def crc32(data):
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= b << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) if crc & 0x80000000 else (crc << 1)
            crc &= 0xFFFFFFFF
    return crc


def parse_pat(sec):
    progs = {}
    for i in range(8, len(sec) - 4, 4):
        num = (sec[i] << 8) | sec[i + 1]
        pid = ((sec[i + 2] & 0x1F) << 8) | sec[i + 3]
        if num:
            progs[num] = pid
    return (sec[3] << 8) | sec[4], progs


def parse_pmt(sec):
    pcr = ((sec[8] & 0x1F) << 8) | sec[9]
    pinfo = ((sec[10] & 0x0F) << 8) | sec[11]
    i = 12 + pinfo
    es = []
    while i + 5 <= len(sec) - 4:
        st = sec[i]
        pid = ((sec[i + 1] & 0x1F) << 8) | sec[i + 2]
        ilen = ((sec[i + 3] & 0x0F) << 8) | sec[i + 4]
        es.append((st, pid))
        i += 5 + ilen
    return pcr, es


def parse_sdt(sec):
    services = {}
    i = 11
    while i + 5 <= len(sec) - 4:
        sid = (sec[i] << 8) | sec[i + 1]
        dlen = ((sec[i + 3] & 0x0F) << 8) | sec[i + 4]
        j, end = i + 5, i + 5 + dlen
        while j + 2 <= end:
            tag, ln = sec[j], sec[j + 1]
            d = sec[j + 2:j + 2 + ln]
            if tag == 0x48 and len(d) >= 3:
                stype = d[0]
                plen = d[1]
                provider = arib_decode(d[2:2 + plen])
                nlen = d[2 + plen] if 2 + plen < len(d) else 0
                name = arib_decode(d[3 + plen:3 + plen + nlen])
                services[sid] = (stype, provider, name)
            j += 2 + ln
        i = end
    return services


# ---------------------------------------------------------------- ARIB 8単位符号 (簡易)

KANJI, ALNUM, HIRA, KATA, OTHER = "kanji", "alnum", "hira", "kata", "other"
FINALS_1 = {0x4A: ALNUM, 0x36: ALNUM, 0x30: HIRA, 0x37: HIRA, 0x31: KATA, 0x38: KATA}
FINALS_2 = {0x42: KANJI, 0x39: KANJI, 0x3A: KANJI, 0x3B: OTHER}


def _char(g, b1, b2=None):
    if g == ALNUM:
        return chr(b1)
    if g == HIRA:
        return _jis(0x24, b1)
    if g == KATA:
        return _jis(0x25, b1)
    if g == KANJI and b2 is not None:
        return _jis(b1, b2)
    return "〓"


def _jis(b1, b2):
    try:
        return bytes([b1 | 0x80, b2 | 0x80]).decode("euc_jp")
    except UnicodeDecodeError:
        return "〓"


def arib_decode(data):
    g = [KANJI, ALNUM, HIRA, KATA]
    gl, gr = 0, 2
    out = []
    i = 0
    while i < len(data):
        b = data[i]
        if b == 0x1B and i + 1 < len(data):          # ESC
            n = data[i + 1]
            if n == 0x24 and i + 2 < len(data):       # 2バイト集合
                f = data[i + 2]
                if f in (0x28, 0x29, 0x2A, 0x2B) and i + 3 < len(data):
                    g[f - 0x28] = FINALS_2.get(data[i + 3], OTHER)
                    i += 4
                    continue
                g[0] = FINALS_2.get(f, OTHER)
                i += 3
                continue
            if n in (0x28, 0x29, 0x2A, 0x2B) and i + 2 < len(data):
                f = data[i + 2]
                if f == 0x20 and i + 3 < len(data):    # DRCS
                    g[n - 0x28] = OTHER
                    i += 4
                    continue
                g[n - 0x28] = FINALS_1.get(f, FINALS_2.get(f, OTHER))
                i += 3
                continue
            shifts = {0x6E: ("l", 2), 0x6F: ("l", 3), 0x7E: ("r", 1), 0x7D: ("r", 2), 0x7C: ("r", 3)}
            if n in shifts:
                side, idx = shifts[n]
                if side == "l":
                    gl = idx
                else:
                    gr = idx
            i += 2
            continue
        if b == 0x0F:                                 # LS0
            gl = 0
        elif b == 0x0E:                               # LS1
            gl = 1
        elif b in (0x19, 0x1D) and i + 1 < len(data):  # SS2 / SS3
            gs = g[2 if b == 0x19 else 3]
            if gs == KANJI and i + 2 < len(data):
                out.append(_char(gs, data[i + 1] & 0x7F, data[i + 2] & 0x7F))
                i += 3
            else:
                out.append(_char(gs, data[i + 1] & 0x7F))
                i += 2
            continue
        elif b == 0x20 or b == 0xA0:
            out.append(" ")
        elif 0x21 <= b <= 0x7E or 0xA1 <= b <= 0xFE:
            cur = g[gl] if b < 0x80 else g[gr]
            if cur in (KANJI, OTHER):
                if i + 1 < len(data):
                    out.append(_char(cur, b & 0x7F, data[i + 1] & 0x7F))
                i += 2
                continue
            out.append(_char(cur, b & 0x7F))
        i += 1
    return "".join(out)


# ---------------------------------------------------------------- analysis

def analyze(data):
    off = find_sync(data)
    total = sync_ok = 0
    counts, scrambled, errors = Counter(), Counter(), Counter()
    reader = SectionReader()
    pat, pmts, sdt = {}, {}, {}
    tsid = None
    for _, pkt in packets(data, off):
        total += 1
        if pkt[0] != 0x47:
            continue
        sync_ok += 1
        pid = pid_of(pkt)
        counts[pid] += 1
        if pkt[1] & 0x80:
            errors[pid] += 1
        if (pkt[3] >> 6) & 3:
            scrambled[pid] += 1
        if pid == 0 or pid == 0x11 or pid in pat.values():
            for sec in reader.feed(pkt):
                tid = sec[0]
                if pid == 0 and tid == 0x00:
                    tsid, progs = parse_pat(sec)
                    pat.update(progs)
                elif pid == 0x11 and tid == 0x42:
                    sdt.update(parse_sdt(sec))
                elif tid == 0x02:
                    sid = (sec[3] << 8) | sec[4]
                    pmts[sid] = parse_pmt(sec)
    return dict(offset=off, total=total, sync_ok=sync_ok, counts=counts,
                scrambled=scrambled, errors=errors, pat=pat, pmts=pmts, sdt=sdt, tsid=tsid)


def oneseg_services(info):
    found = []
    for sid, pmt_pid in sorted(info["pat"].items()):
        stype = info["sdt"].get(sid, (None,))[0]
        if pmt_pid in ONESEG_PMT_PIDS or stype == 0xC0:
            found.append(sid)
    return found


def report(info):
    total, ok = info["total"], info["sync_ok"]
    print(f"パケット数 {total}  同期 0x47 {ok} ({100.0 * ok / total if total else 0:.2f}%)"
          f"  先頭オフセット {info['offset']}")
    if info["tsid"] is not None:
        print(f"TSID 0x{info['tsid']:04X}")
    print("\nPID       パケット数  スクランブル  誤り")
    for pid, n in sorted(info["counts"].items()):
        print(f"  0x{pid:04X}  {n:10d}  {info['scrambled'][pid]:12d}  {info['errors'][pid]:4d}")

    oneseg = set(oneseg_services(info))
    print("\nサービス (PAT / SDT / PMT)")
    if not info["pat"]:
        print("  PAT が見つかりません")
    for sid, pmt_pid in sorted(info["pat"].items()):
        stype, provider, name = info["sdt"].get(sid, (None, "", ""))
        tag = "  ← ワンセグ" if sid in oneseg else ""
        st = SERVICE_TYPES.get(stype, f"0x{stype:02X}" if stype is not None else "?")
        print(f"  サービスID 0x{sid:04X} ({sid})  PMT 0x{pmt_pid:04X}  種別 {st}"
              f"  {provider} / {name}{tag}")
        if sid in info["pmts"]:
            pcr, es = info["pmts"][sid]
            print(f"      PCR 0x{pcr:04X}")
            for st_, pid in es:
                n = info["counts"].get(pid, 0)
                sc = info["scrambled"].get(pid, 0)
                print(f"      ES 0x{pid:04X}  stream_type 0x{st_:02X} "
                      f"{STREAM_TYPES.get(st_, '?')}  {n} パケット (スクランブル {sc})")
        else:
            print("      PMT 未受信")


# ---------------------------------------------------------------- extraction

def build_pat(tsid, sid, pmt_pid, version=0):
    body = bytes([0x00, 0xB0, 0x0D, tsid >> 8, tsid & 0xFF, 0xC1 | (version << 1), 0, 0,
                  sid >> 8, sid & 0xFF, 0xE0 | (pmt_pid >> 8), pmt_pid & 0xFF])
    sec = body + crc32(body).to_bytes(4, "big")
    return sec


def extract(data, info, sid, out_path):
    pmt_pid = info["pat"][sid]
    keep = {pmt_pid}
    if sid in info["pmts"]:
        pcr, es = info["pmts"][sid]
        keep.add(pcr)
        keep.update(pid for _, pid in es)
    keep.discard(0x1FFF)
    pat_sec = build_pat(info["tsid"] or 0, sid, pmt_pid)
    cc = 0
    written = 0
    with open(out_path, "wb") as f:
        for _, pkt in packets(data, info["offset"]):
            if pkt[0] != 0x47:
                continue
            pid = pid_of(pkt)
            if pid == 0:
                if not pkt[1] & 0x40:
                    continue
                p = bytes([0x47, 0x40, 0x00, 0x10 | cc]) + b"\x00" + pat_sec
                f.write(p + b"\xff" * (TS - len(p)))
                cc = (cc + 1) & 0x0F
                written += 1
            elif pid in keep:
                f.write(pkt)
                written += 1
    return sorted(keep), written


def main():
    ap = argparse.ArgumentParser(description="MPEG-TS の簡易チェッカー")
    ap.add_argument("ts")
    ap.add_argument("--extract-oneseg", metavar="OUT", help="ワンセグサービスだけを抜き出す")
    ap.add_argument("--service", type=lambda s: int(s, 0), help="抜き出すサービスID (既定: 最初のワンセグ)")
    args = ap.parse_args()

    with open(args.ts, "rb") as f:
        data = f.read()
    info = analyze(data)
    report(info)

    if args.extract_oneseg:
        sid = args.service
        if sid is None:
            cands = oneseg_services(info)
            if not cands:
                sys.exit("\nワンセグのサービスが見つかりません (--service で指定できます)")
            sid = cands[0]
        if sid not in info["pat"]:
            sys.exit(f"\nサービスID 0x{sid:04X} は PAT にありません")
        pids, n = extract(data, info, sid, args.extract_oneseg)
        print(f"\n抜き出し: サービス 0x{sid:04X}  PID {', '.join(f'0x{p:04X}' for p in pids)}"
              f"  {n} パケット → {args.extract_oneseg}")


if __name__ == "__main__":
    main()
