"""In toàn bộ gói game (cổng 6614, XOR 0xAD) trong file PCAPdroid, để tìm gói của 1 chức năng.

    python3 scripts/dump_pcap.py "captures/xxx.pcap"            # in hết (bỏ gói đi bộ/heartbeat)
    python3 scripts/dump_pcap.py file.pcap --stats               # đếm theo opcode
    python3 scripts/dump_pcap.py file.pcap --op 14-08,0b         # chỉ in các opcode này
    python3 scripts/dump_pcap.py file.pcap --from 120 --to 200   # theo giây tính từ đầu file
    python3 scripts/dump_pcap.py file.pcap --port 6613           # server TS Legend

Dòng in: giây  C/S  OP-SUB  len  hex(thân sau header 6 byte)
"""
import argparse
import collections
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import gen_tower2k_route  # noqa: E402
from gen_tower2k_route import packets  # noqa: E402

NOISE = {(0x06, 0x01), (0x0a, 0x00)}  # đi bộ C, heartbeat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcap")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--op", default="")
    ap.add_argument("--all", action="store_true", help="không bỏ gói đi bộ/heartbeat")
    ap.add_argument("--from", dest="t0", type=float, default=0)
    ap.add_argument("--to", dest="t1", type=float, default=1e12)
    ap.add_argument("--port", type=int, default=6614, help="cổng server game (6614 TS Realm, 6613 TS Legend)")
    a = ap.parse_args()
    gen_tower2k_route.PORT = a.port
    pk = packets(a.pcap)
    if not pk:
        print("không có gói cổng %d" % a.port)
        return
    base = pk[0][0]
    want = set()
    for s in filter(None, a.op.lower().split(",")):
        want.add(s)
    cnt = collections.Counter()
    for t, d, p in pk:
        rel = t - base
        if rel < a.t0 or rel > a.t1:
            continue
        op, sub = p[6], (p[7] if len(p) > 7 else -1)
        key = "%02x-%02x" % (op, sub & 0xFF)
        if a.stats:
            cnt[(d, key)] += 1
            continue
        if want and key not in want and "%02x" % op not in want:
            continue
        if not a.all and not want and (op, sub) in NOISE:
            continue
        print("%8.2f %s %s %4d %s" % (rel, d, key, len(p), p[6:].hex(" ")))
    if a.stats:
        for (d, k), n in sorted(cnt.items()):
            print(d, k, n)


if __name__ == "__main__":
    main()
