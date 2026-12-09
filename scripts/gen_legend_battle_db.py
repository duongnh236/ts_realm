"""Sinh realm/legend_battle_db.json cho AUTO thông minh TS Legend (realm/legend_smartai.py).

    python3 scripts/gen_legend_battle_db.py <tsr_skilldb.lua> <data-vi_Data_Npc_C.dat.plain> [realm/legend_battle_db.json]

* tsr_skilldb.lua: bảng skill đã phân loại (sinh từ Skill_C.dat bởi make_skilldb.py, commit e6f6008):
  ``git show e6f6008:android/app/src/main/assets/h5bot/tsr_skilldb.lua``.
* Npc_C.dat (data-vi, đã giải mã TSE1): bố cục theo Data/NpcData.lua của client H5 (NpcData.New) — lấy
  hệ, cấp, độ hiếm, 3 skill + skill đặc hữu + skill cường hoá, tên của mọi NPC (võ tướng của mình + quái).
"""
import json
import re
import struct
import sys


def skills(lua_path):
    out = {}
    for line in open(lua_path, encoding="utf-8"):
        m = re.match(r"\s*\[(\d+)\]=\{(.*)\},\s*$", line)
        if not m:
            continue
        sid, body = int(m.group(1)), m.group(2)
        name = re.search(r'name="((?:[^"\\]|\\.)*)"', body)
        body = re.sub(r',?name="(?:[^"\\]|\\.)*"', "", body)
        d = {}
        cl = re.search(r"cl=\{([\d,]*)\}", body)
        if cl:
            d["cl"] = [int(x) for x in cl.group(1).split(",") if x]
            body = body.replace(cl.group(0), "")
        for k, v in re.findall(r"(\w+)=(true|-?\d+)", body):
            d[k] = True if v == "true" else int(v)
        d.pop("icon", None)
        d["name"] = name.group(1) if name else ""
        out[sid] = d
    return out


def npcs(path):
    b = open(path, "rb").read()
    n = struct.unpack_from("<i", b)[0]
    o, out = 4, {}
    for _ in range(n):
        ln = struct.unpack_from("<H", b, o)[0]
        name = b[o + 2:o + 2 + ln].decode("utf-16le", "replace").strip()
        o += 2 + ln
        kind, nid = struct.unpack_from("<BH", b, o)
        o += 3 + 4 + 16 + 4                                 # pic, mask, 4 màu, catch/body/weapon/level
        lv = b[o - 1]
        o += 8 + 12                                         # hpBase, spBase, 6 chỉ số
        o += 1 + 2                                          # moral, moralValue
        el = b[o]
        o += 1
        sk = list(struct.unpack_from("<3H", b, o))
        o += 6
        special = struct.unpack_from("<H", b, o)[0]
        o += 2 + 1 + 2 + 1 + 2 + 2                          # turn, passive, passiveLv, saddle, upgradeItem
        upgrade = struct.unpack_from("<H", b, o)[0]
        o += 2 + 2 + 8 + 1
        rare = b[o]
        o += 1
        out[nid] = [el, rare, lv, [s for s in sk + [special, upgrade] if s], name]
    return out


def main():
    sk = skills(sys.argv[1])
    np = npcs(sys.argv[2])
    dst = sys.argv[3] if len(sys.argv) > 3 else "realm/legend_battle_db.json"
    keep = {k: v for k, v in np.items() if v[3] or v[1] >= 4}
    with open(dst, "w", encoding="utf-8") as f:
        json.dump({"skills": {str(k): v for k, v in sorted(sk.items())},
                   "npcs": {str(k): v for k, v in sorted(keep.items())}}, f, ensure_ascii=False,
                  separators=(",", ":"))
    print("%d skill, %d npc -> %s" % (len(sk), len(keep), dst))


if __name__ == "__main__":
    main()
