"""Rút kịch bản PB đội từ capture -> tests/data/legend_pb14.json (server giả của test_legend_team phát lại).

    python3 scripts/make_team_fixture.py "captures/PCAPdroid_09_thg 12_11_27_23.pcap"

Giữ các gói server liên quan (sự kiện 14-xx, nhiệm vụ 18-xx, dịch chuyển 07-00 của mình, trận 0b-xx / 34-01,
kết thúc 2f-0c, NPC di chuyển 16-02) sau mỗi lần nói NPC / vào vùng sự kiện thành công, chia đoạn theo chỗ client
phải trả lời (C:14-06 hoặc nhóm lệnh trận C:32-01). Cửa dịch chuyển (có đích) để server giả xử lý chung.
Tên nhân vật đổi thành TestPlayer.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_tower2k_route as g  # noqa: E402

g.PORT = 6613
ME = bytes.fromhex("6422000000000000")
WARP_DOORS = {2, 4, 6}                    # cửa có đích trong scene 62011
KEEP = {(0x0B, 0xFA), (0x0B, 0x00), (0x0B, 0x01), (0x34, 0x01), (0x2F, 0x0C), (0x16, 0x02)}


def keep(p):
    op, sub = p[6], p[7]
    if op in (0x14, 0x18) or (op, sub) in KEEP:
        return True
    return (op, sub) == (0x07, 0x00) and p[9:17] == ME


def main(path, out):
    pk = sorted(g.packets(path), key=lambda x: x[0])
    t0 = next(t for t, d, p in pk if d == "C" and p[6:8] == b"\x2f\x02")
    t1 = next(t for t, d, p in pk if d == "C" and p[6:8] == b"\x0d\x04" and t > t0)
    pk = [x for x in pk if t0 <= x[0] <= t1]
    blocks, cur = [], None
    i = 0
    while i < len(pk):
        t, d, p = pk[i]
        op, sub, body = p[6], p[7], p[9:]
        if d == "C" and (op, sub) in ((0x14, 0x01), (0x14, 0x08)):
            nxt = next((q for _, dd, q in pk[i + 1:] if dd == "S" and q[6] == 0x14 and 1 <= q[7] <= 8), None)
            ok = nxt is not None and nxt[7] != 8
            warp = op == 0x14 and sub == 0x08 and body[0] in WARP_DOORS
            cur = None
            if ok and not warp:
                cur = {"trigger": [op, sub, body.hex()], "segs": [{"wait": None, "pk": []}]}
                blocks.append(cur)
        elif cur is not None and d == "C" and (op, sub) == (0x14, 0x06):
            cur["segs"].append({"wait": "1406", "pk": []})
        elif cur is not None and d == "C" and (op, sub) == (0x32, 0x01):
            prev = pk[i - 1]
            if not (prev[1] == "C" and prev[2][6:8] == b"\x32\x01"):
                n = 1
                while i + n < len(pk) and pk[i + n][1] == "C" and pk[i + n][2][6:8] == b"\x32\x01":
                    n += 1
                cur["segs"].append({"wait": "3201x%d" % n, "pk": []})
        elif cur is not None and d == "C" and (op, sub) == (0x06, 0x01):
            cur = None                                   # đi bộ = hết kịch bản của trigger này
        elif cur is not None and d == "S" and keep(p):
            cur["segs"][-1]["pk"].append(p[6:].replace(b"ConChimNon", b"TestPlayer").hex())
        i += 1
    for b in blocks:
        b["segs"] = [s for s in b["segs"] if s["pk"] or s["wait"]]
    json.dump({"source": os.path.basename(path), "blocks": blocks}, open(out, "w"), indent=0)
    print(out, os.path.getsize(out), [(b["trigger"], len(b["segs"])) for b in blocks])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else
         os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "data", "legend_pb14.json"))
