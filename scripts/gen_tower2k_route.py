"""Sinh realm/tower2k_route.py từ capture PCAPdroid chạy tay hết 2K (Nhị Kiều).

    python3 scripts/gen_tower2k_route.py "captures/PCAPdroid_29_thg 11_15_03_14.pcap"

Đọc gói TCP cổng 6614 (XOR 0xAD), theo map của chính mình (S:012-000 / S:007-000 entity mình), rồi
cắt từng bước trên mỗi tầng:
  * ``fight``: đi theo đường (các C:006-001 trước đó) rồi C:020-008 [idx] -> có S:052 (vào trận).
  * ``gate``:  đi theo đường rồi C:020-008 [idx] -> đổi map.
  * ``npc``:   đi theo đường rồi C:032-002 ``02 00 08`` + C:020-001 [npc u16] -> thoại -> C:020-009 [mã]
               -> đổi map (tầng chốt 12934/12939/12949/12954 và về 12061 ở cuối).
Bấm C:020-008 mà không vào trận / không đổi map thì bỏ (đường đi gộp sang bước sau).
"""
import json
import os
import struct
import sys

XT = bytes(i ^ 0xAD for i in range(256))
PORT = 6614


def _records(path):
    d = open(path, "rb").read()
    assert struct.unpack("<I", d[:4])[0] == 0xA1B2C3D4, "chỉ đọc pcap thường"
    lt = struct.unpack("<I", d[20:24])[0]
    i = 24
    while i + 16 <= len(d):
        ts, us, cl, _ol = struct.unpack("<IIII", d[i:i + 16])
        i += 16
        pkt = d[i:i + cl]
        i += cl
        yield ts + us / 1e6, (pkt[14:] if lt == 1 else pkt)


def packets(path):
    streams = {}
    for t, p in _records(path):
        if not p or p[0] >> 4 != 4 or p[9] != 6:
            continue
        ihl = (p[0] & 15) * 4
        tp = p[ihl:]
        sp, dp, seq = struct.unpack(">HHI", tp[:8])
        data = tp[(tp[12] >> 4) * 4:]
        if data and PORT in (sp, dp):
            key = (p[12:16], sp, p[16:20], dp)
            streams.setdefault(key, {}).setdefault(seq, (t, data))
    out = []
    for key, segs in streams.items():
        d = "C" if key[3] == PORT else "S"
        buf, times, nxt = b"", [], None
        for seq in sorted(segs):
            t, data = segs[seq]
            if nxt is not None and seq < nxt:
                if nxt - seq >= len(data):
                    continue
                data = data[nxt - seq:]
                seq = nxt
            times.append((len(buf), t))
            buf += data
            nxt = seq + len(data)
        dec = buf.translate(XT)
        i, ti = 0, 0
        while i + 7 <= len(dec):
            if dec[i:i + 2] != b"\xc0\x91":
                i += 1
                continue
            n = struct.unpack_from("<H", dec, i + 2)[0]
            if n < 7 or i + n > len(dec):
                break
            while ti + 1 < len(times) and times[ti + 1][0] <= i:
                ti += 1
            out.append((times[ti][1], d, dec[i:i + n]))
            i += n
    out.sort(key=lambda r: r[0])
    return out


def build(path):
    pk = packets(path)
    me = None
    for _t, d, p in pk:
        if d == "S" and p[6] == 0x01 and p[7:9] == b"\x02\x00" and len(p) >= 22:
            me = p[14:22]          # S:001-002 [02 00][00 01 00 01 00][entity 8B] (realm_login)
            break
    floors = {}                    # scene -> [steps]
    order = []
    cur = None
    path = []
    pend = None                    # bước đang chờ kết quả

    def close(outcome=None, to=None):
        nonlocal pend, path
        if pend is None:
            return
        if outcome is None:        # không vào trận, không đổi map -> bỏ, giữ đường đi
            path = pend["path"] + path
        else:
            step = dict(pend, act=outcome)
            if to:
                step["to"] = to
            if outcome != "fight" or step.get("kind") == "1408":
                step.pop("kind", None)
                floors.setdefault(pend["scene"], []).append(step)
        pend = None

    for t, d, p in pk:
        op, sub = p[6], (p[7] if len(p) > 7 else -1)
        if d == "S" and op in (0x0C, 0x07) and len(p) >= 21 and p[7:9] == b"\x00\x00":
            if me is not None and p[9:17] != me:
                continue
            m = struct.unpack_from("<H", p, 17)[0]
            if m != cur:
                if pend is not None:
                    close("npc" if pend.get("kind") == "npc" else "gate", to=m)
                cur = m
                path = []
                if m not in order:
                    order.append(m)
        elif d == "S" and op == 0x34 and pend is not None and pend.get("kind") == "1408":
            close("fight")
        elif d == "C" and op == 0x06 and len(p) >= 14:
            x, y = struct.unpack_from("<HH", p, 10)
            path.append([x, y])
        elif d == "C" and op == 0x14 and sub == 0x08 and len(p) >= 10:
            close(None)
            pend = {"kind": "1408", "scene": cur, "idx": p[9], "path": path}
            path = []
        elif d == "C" and op == 0x14 and sub == 0x01 and len(p) >= 11:
            close(None)
            pend = {"kind": "npc", "scene": cur, "npc": struct.unpack_from("<H", p, 9)[0],
                    "codes": [], "path": path}
            path = []
        elif d == "C" and op == 0x14 and sub == 0x09 and pend is not None and pend.get("kind") == "npc":
            pend["codes"].append(p[9])
    close(None)
    route = []
    for scene in order:
        steps = floors.get(scene) or []
        if steps and any(s["act"] in ("gate", "npc") for s in steps):
            for s in steps:
                s.pop("scene", None)
                if s["act"] == "npc":
                    s["code"] = (s.pop("codes") or [30])[-1]
            route.append({"scene": scene, "steps": steps})
    return route


def main():
    src = sys.argv[1]
    route = build(src)
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "..", "realm", "tower2k_route.py")
    with open(out, "w", encoding="utf-8") as f:
        f.write('"""SINH TỰ ĐỘNG bởi scripts/gen_tower2k_route.py từ capture chạy tay 2K (%s).\n\n'
                % os.path.basename(src))
        f.write("Mỗi tầng: scene + các bước theo đúng thứ tự người chơi làm. ``path`` = các điểm C:006-001 đi qua.\n"
                "fight: C:020-008 [idx] rồi đánh; gate: C:020-008 [idx] đổi map ``to``;\n"
                "npc: C:032-002 020008 + C:020-001 [npc] -> thoại -> C:020-009 [code] -> map ``to``.\n"
                '"""\n')
        f.write("ROUTE = ")
        f.write(json.dumps(route, ensure_ascii=False, separators=(",", ":")).replace('{"scene"', '\n    {"scene"'))
        f.write("\n")
    n = sum(len(r["steps"]) for r in route)
    print("%d tầng, %d bước -> %s" % (len(route), n, out))
    for r in route:
        print(r["scene"], [(s["act"], s.get("idx", s.get("npc")), s.get("to"), len(s["path"])) for s in r["steps"]])


if __name__ == "__main__":
    main()
