"""Sinh realm/legend_team.json (dữ liệu tự đánh phó bản đội TS Legend) từ dữ liệu client H5.

Cần thư mục chứa các file đã giải mã (TSE1 -> .plain, xem notes/legend_pb_survey.md):
  data_Data_Dungeon_C.dat.plain, data-vi_Data_Mark_C.dat.plain, data-vi_Data_MarkStep_C.dat.plain,
  data-vi_Data_MarkGroupData.dat.plain, maps_<scene>.json.plain cho mọi scene của PB đội.

    python3 scripts/gen_legend_team.py <thư mục> [realm/legend_team.json]

Bố cục (Lua client): Data/DungeonData.lua, Data/MarkData.lua (ReadInfo / ReadStep), Logic/DataManager.lua
(OnLoadMarkGroupData). missionFlag của PB = id nhiệm vụ (mark); bước nhiệm vụ cho biết đích: endSceneId,
endPosition, endEventKind (1 = nói NPC, 2 = cửa / vùng) và endEventId (id NPC / cửa trong scene).
"""
import json
import os
import struct
import sys


def _u16s(d, o):
    n = struct.unpack_from("<H", d, o)[0]
    return d[o + 2:o + 2 + n].decode("utf-16le", "replace"), o + 2 + n


def dungeons(p):
    d = open(p, "rb").read()
    o, out = 4, {}
    for _ in range(struct.unpack_from("<i", d)[0]):
        f = struct.unpack_from("<HIBHHBHHHHHHHHHI", d, o)
        o += 42
        k = ["id", "name", "kind", "minLv", "maxLv", "maxPlayer", "missionFlag", "dailyFlag", "dailyCount",
             "skipFlag", "time", "sceneId", "costPoint", "loot", "extra", "info"]
        r = dict(zip(k, f))
        out[r["id"]] = r
    return out


def marks(p):
    d = open(p, "rb").read()
    o, out = 4, {}
    for _ in range(struct.unpack_from("<i", d)[0]):
        name, o = _u16s(d, o)
        kind, mid, bit, gain = struct.unpack_from("<BHHB", d, o)
        o += 6
        _, o = _u16s(d, o)
        out[mid] = {"name": name, "kind": kind, "steps": {}}
    return out


def steps(p, m):
    d = open(p, "rb").read()
    o = 4
    for _ in range(struct.unpack_from("<i", d)[0]):
        mid, st = struct.unpack_from("<HB", d, o)
        o += 3
        desc, o = _u16s(d, o)
        conds = []
        for _i in range(5):
            k, cid, cnt, sc, x, y, ek, ei = struct.unpack_from("<BHBHHHBB", d, o)
            o += 12
            if k:
                conds.append({"kind": k, "id": cid, "count": cnt, "scene": sc, "pos": [x, y], "ek": ek, "ei": ei})
        _, o = _u16s(d, o)
        es, ex, ey, eek, eei, tp, ct = struct.unpack_from("<HHHBBBB", d, o)
        o += 10
        if mid in m:
            m[mid]["steps"][st] = {"desc": desc, "scene": es, "pos": [ex, ey], "ek": eek, "ei": eei,
                                   "conds": conds}
    assert o == len(d)


def scene(p):
    s = json.load(open(p, encoding="utf-8"))
    return {
        "id": s["sceneId"], "size": s["size"], "cell": s["cell"],
        "grid": s["grid"]["rows"],
        "doors": [{"id": x["id"], "cells": x["cells"],
                   "to": ([x["target"]["sceneId"]] + list(x["target"]["pos"])) if x.get("target") else None}
                  for x in s["doors"] if x.get("trigger", True)],
        "npcs": {str(n["id"]): {"pos": n["pos"], "npc": n["npcId"], "move": n.get("motionType", 1)}
                 for n in s["npcs"] + s.get("hiddenNpcs", [])},
    }


def main(src, out):
    D = dungeons(os.path.join(src, "data_Data_Dungeon_C.dat.plain"))
    M = marks(os.path.join(src, "data-vi_Data_Mark_C.dat.plain"))
    steps(os.path.join(src, "data-vi_Data_MarkStep_C.dat.plain"), M)
    res = {"dungeons": {}, "scenes": {}}
    need = set()
    for did, r in sorted(D.items()):
        if r["kind"] != 1:
            continue
        mk = M.get(r["missionFlag"])
        if not mk or not mk["steps"]:
            continue
        res["dungeons"][str(did)] = {"mission": r["missionFlag"], "scene": r["sceneId"], "name": mk["name"],
                                     "lv": [r["minLv"], r["maxLv"]],
                                     "steps": {str(k): v for k, v in sorted(mk["steps"].items())}}
        need.add(r["sceneId"])
        need.update(v["scene"] for v in mk["steps"].values())
    todo = sorted(need)
    while todo:
        sid = todo.pop()
        p = os.path.join(src, "maps_%d.json.plain" % sid)
        if not os.path.exists(p):
            print("THIẾU scene", sid, "-> tải maps/%d.json rồi giải mã" % sid)
            continue
        sc = scene(p)
        res["scenes"][str(sid)] = sc
        for d in sc["doors"]:
            t = d["to"] and d["to"][0]
            if t and 62000 <= t < 63000 and str(t) not in res["scenes"] and t not in todo:
                todo.append(t)
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("ghi", out, os.path.getsize(out), "byte;", "PB", sorted(map(int, res["dungeons"])),
          "scene", sorted(map(int, res["scenes"])))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else
         os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "realm", "legend_team.json"))
