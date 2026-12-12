"""TS Legend: túi đồ, đồ đang mặc (nhân vật + võ tướng), thay đồ, tủ đồ (bộ đồ lưu sẵn).

Giao thức (Lua client data/lua/bundle.json "物品" + capture PCAPdroid 11/12/2026 12:05):
  * S:023-005 túi: u8 ?, u16 n, n × {u8 ô, ThingData 35 byte [+ 21 byte dòng phụ với đồ Thần Thoại]}.
    ThingData: +0 mã(2) +2 số lượng(4) +6 hư hại +7 hệ +8 giá trị hệ +16 thuộc tính đá +17 cấp đá +18 cấp
    cường hoá +30 cấp tinh luyện +31..33 dòng phụ cũ. Khối 21 byte: u8 cờ + 4 × {u8 thuộc tính, u32 giá trị}.
    Không có cờ báo khối 21 byte -> cắt sao cho bản ghi sau có ô tăng dần + mã đồ có thật.
  * S:023-011 đồ nhân vật đang mặc: u8 n, n × ThingData 35 byte (vị trí = fitType của món).
  * S:015-008 võ tướng mang theo: khối trang bị mỗi con (legend_smartai.parse_pets -> "equip_raw"),
    ô có đồ = ThingData 35 + 21 byte dòng phụ.
  * Mặc đồ: nhân vật C:023-011 ``u8 ô túi`` -> S:023-011 ``u8 ô túi`` (theo TS Realm, chưa có capture TS Legend); võ tướng C:023-017 ``u8 võ tướng 1..4, u8 ô túi`` -> server
    S:023-023 ``u8 võ tướng, u8 ô túi``: món cũ cùng vị trí về đúng ô túi đó (client tự đổi, server không gửi túi).
  * Cởi (không dùng): C:023-012 ``vị trí, ô túi trống``; võ tướng C:023-018 ``võ tướng, vị trí, ô túi trống``.
"""
from __future__ import annotations

import json
import os
import struct
import threading

from . import legend_lohk as L

FIT = {1: "Mũ", 2: "Áo", 3: "Vũ khí", 4: "Tay", 5: "Giày", 6: "Trang sức"}
ATTR = {25: "HP", 26: "SP", 27: "Trí", 28: "Công", 29: "Thủ", 30: "Nhanh", 88: "Hút HP khi đánh",
        89: "Hút SP khi đánh", 90: "Kháng trạng thái %", 91: "Phản sát thương %", 92: "Kháng giải",
        101: "Công %", 102: "Thủ %", 103: "Bạo kích %", 104: "ST bạo kích %", 105: "Né %", 106: "Chính xác %",
        107: "HP tối đa %", 108: "SP tối đa %", 109: "Trí %", 110: "Lượng hồi %", 111: "Được hồi %",
        112: "Giảm ST liên tục %", 113: "Tăng tổng ST %", 114: "Giảm ST nhận %", 207: "HP", 208: "SP", 210: "Công",
        211: "Thủ", 212: "Trí", 214: "Nhanh", 218: "Thể lực (Hpx)", 219: "Tinh lực (Spx)", 226: "Bạo kích"}
QUALITY = {0: "Thường", 1: "Tốt", 2: "Hiếm", 3: "Sử thi", 4: "Thần thoại", 5: "Truyền thuyết"}
THING = 35
EXTRA = 21

_DATA = {}


def _json(name):
    if name not in _DATA:
        raw = {}
        here = os.path.dirname(os.path.abspath(__file__))
        for p in (os.path.join(here, "..", "android", "app", "build", "gameassets", "train_bot_data", name),
                  os.path.join(here, name)):
            try:
                with open(p, encoding="utf-8") as f:
                    raw = json.load(f)
                break
            except (OSError, ValueError):
                continue
        if not raw:
            try:
                from train_bot import client as _tb
                raw = _tb._load_json_data_file(name) or {}
            except Exception:
                raw = {}
        _DATA[name] = raw
    return _DATA[name]


def stats(iid):
    return _json("equip_stats.json").get(hex(iid)) or {}


def is_equip(iid):
    return bool(stats(iid).get("fit"))


def _extra(b):
    """Khối 21 byte dòng phụ -> [(thuộc tính, giá trị)]."""
    out = []
    if len(b) < EXTRA:
        return out
    for i in range(4):
        a, v = struct.unpack_from("<BH", b, 1 + 5 * i)          # thuộc tính, giá trị (u16) [+ extra u16]
        if a in ATTR and (v or struct.unpack_from("<H", b, 4 + 5 * i)[0]):
            out.append((a, v))
    return out


def thing(raw, extra=b""):
    iid, qty = struct.unpack_from("<HI", raw)
    return {"id": iid, "qty": qty, "enh": raw[18], "refine": raw[30] if len(raw) > 30 else 0,
            "stone": (raw[16], raw[17]), "element": raw[7], "aff": _extra(extra),
            "myth": extra[0] if len(extra) >= EXTRA else 0,           # cấp Thần Trang (+N)
            "aff_x": _extra_bonus(extra)}


def _extra_bonus(b):
    """Phần cộng thêm (extra, u16) của từng dòng phụ Thần Trang (client: tên + giá trị + "+" + extra)."""
    out = []
    if len(b) < EXTRA:
        return out
    for i in range(4):
        a, v, x = struct.unpack_from("<BHH", b, 1 + 5 * i)
        if a in ATTR and (v or x):
            out.append(x)
    return out


def gear():
    """realm/legend_gear.json: bộ đồ (Suit_C.dat), chỉ số chính Thần Trang (SacredEquipPrimary), tên chỉ số (TextData)."""
    if "gear" not in _DATA:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "legend_gear.json"), encoding="utf-8") as f:
                _DATA["gear"] = json.load(f)
        except (OSError, ValueError):
            _DATA["gear"] = {"suits": {}, "primary": {}, "attr_names": {}}
    return _DATA["gear"]


def attr_name(a):
    n = (gear().get("attr_names") or {}).get(str(a))
    return (n or ATTR.get(a) or "#%d" % a).rstrip(" :：")


def parse_bag(b):
    """S:023-005 (thân gói) -> {ô: món}."""
    if len(b) < 3:
        return {}
    n = struct.unpack_from("<H", b, 1)[0]
    out, o, prev = {}, 3, -1

    def ok(p, cur):
        if p == len(b):
            return True
        if p + 3 > len(b):
            return False
        iid = struct.unpack_from("<H", b, p + 1)[0]
        return b[p] > cur and iid != 0 and (L.item_name(iid) != hex(iid) or is_equip(iid))

    for _ in range(n):
        if o + 1 + THING > len(b):
            break
        slot = b[o]
        ext = next((e for e in (0, EXTRA) if ok(o + 1 + THING + e, slot)), None)
        if ext is None:
            ext = EXTRA if is_equip(struct.unpack_from("<H", b, o + 1)[0]) else 0
        it = thing(b[o + 1:o + 1 + THING], b[o + 1 + THING:o + 1 + THING + ext])
        it["slot"] = slot
        out[slot] = it
        o += 1 + THING + ext
        prev = slot
    return out


def parse_char_equip(b):
    """S:023-011 -> {vị trí: món}."""
    out = {}
    if not b:
        return out
    for i in range(b[0]):
        o = 1 + i * THING
        if o + THING > len(b):
            break
        it = thing(b[o:o + THING])
        fit = stats(it["id"]).get("fit")
        if it["id"] and fit:
            out[fit] = it
    return out


def parse_pet_equip(blk):
    """Khối trang bị 1 võ tướng (S:015-008) -> {vị trí: món}: tìm ThingData (mã đồ mặc được, số lượng 1)."""
    out = {}
    i = 0
    while i + THING <= len(blk):
        iid, qty = struct.unpack_from("<HI", blk, i)
        fit = stats(iid).get("fit") if qty == 1 else None
        if fit and fit not in out:
            out[fit] = thing(blk[i:i + THING], blk[i + THING:i + THING + EXTRA])
            i += THING
            continue
        i += 1
    return out


# ---------------------------------------------------------------- theo dõi trên client
def state(c):
    return c.__dict__.setdefault("inv", {"bag": {}, "char": {}, "pets": {}, "lock": threading.Lock()})


def track(c, pkt):
    """Gọi trong luồng đọc của LegendClient cho S:017-xx và S:015-008."""
    op, sub = pkt[6], pkt[7]
    b = bytes(pkt[9:])
    st = state(c)
    with st["lock"]:
        if op == 0x17 and sub == 0x05:
            st["bag"] = parse_bag(b)
        elif op == 0x17 and sub == 0x0B and len(b) > 2:                 # danh sách đồ nhân vật đang mặc
            st["char"] = parse_char_equip(b)
        elif op == 0x17 and sub == 0x08 and len(b) >= 1 + THING:      # đặt 1 ô túi
            ext = b[1 + THING:1 + THING + EXTRA]
            it = thing(b[1:1 + THING], ext)
            it["slot"] = b[0]
            if it["id"]:
                st["bag"][b[0]] = it
            else:
                st["bag"].pop(b[0], None)
        elif op == 0x17 and sub == 0x09 and len(b) >= 5:               # bớt số lượng
            it = st["bag"].get(b[0])
            if it:
                it["qty"] -= struct.unpack_from("<i", b, 1)[0]
                if it["qty"] <= 0:
                    st["bag"].pop(b[0], None)
        elif (op == 0x17 and sub == 0x17 and len(b) >= 2) or (op == 0x17 and sub == 0x0B and 1 <= len(b) <= 2):
            # mặc đồ xong (S:023-023 võ tướng [tướng, ô túi] / S:023-011 nhân vật [ô túi]): món cũ về đúng ô túi đó
            pet, slot = (b[0], b[1]) if sub == 0x17 else (0, b[0])
            new = st["bag"].get(slot)
            if new is None:
                return
            fit = stats(new["id"]).get("fit")
            worn = st["char"] if not pet else st["pets"].setdefault(pet, {})
            old = worn.get(fit)
            worn[fit] = {k: v for k, v in new.items() if k != "slot"}
            if old and old.get("id"):
                old = dict(old, slot=slot)
                st["bag"][slot] = old
            else:
                st["bag"].pop(slot, None)
        elif op == 0x0F and sub == 0x08:
            from .legend_smartai import parse_pets
            st["pets"] = {p["slot"]: parse_pet_equip(p.get("equip_raw") or b"") for p in parse_pets(b)}


# ---------------------------------------------------------------- cho app
def info(it):
    s = stats(it["id"])
    desc = (_json("items_desc.json").get(hex(it["id"])) or "")
    g = gear()
    main = None
    if s.get("kind") == 90 and s.get("a"):                    # Thần Trang: chỉ số chính theo cấp (MAX = cấp 15)
        pr = (g.get("primary") or {}).get(str(s["a"][0][0]))
        if pr:
            lv = max(0, min(15, it.get("myth", 0)))
            main = [attr_name(pr["att"]), pr["lv"][lv], pr["lv"][15]]
    suit = None
    sd = (g.get("suits") or {}).get(str(s.get("suit", 0))) if s.get("suit") else None
    if sd:
        suit = {"id": s["suit"], "name": sd["name"], "max": sd["max"],
                "attrs": [[n, attr_name(a), v] for n, a, v in sd["attrs"]]}
    xs = it.get("aff_x") or []
    return {"id": it["id"], "slot": it.get("slot"), "qty": it.get("qty", 1), "name": L.item_name(it["id"]),
            "lv": s.get("lv", 0), "q": s.get("q", 0), "quality": QUALITY.get(s.get("q", 0), ""),
            "fit": s.get("fit", 0), "fit_name": FIT.get(s.get("fit", 0), ""), "suit": s.get("suit", 0),
            "enh": it.get("enh", 0), "refine": it.get("refine", 0),
            "aff": [[attr_name(a), v, xs[i] if i < len(xs) else 0] for i, (a, v) in enumerate(it.get("aff") or [])],
            "base": [] if main else [[attr_name(a), v] for a, v in s.get("a") or [] if a >= 200 and a in ATTR and v],
            "main": main, "myth": it.get("myth", 0), "suit_set": suit, "kind": s.get("kind", 0),
            "sig": sig(it), "desc": desc[:240], "equip": bool(s.get("fit"))}


def sig(it):
    """Dấu nhận 1 món cụ thể (mã + dòng phụ + cường hoá) để tìm lại đúng món khi thay bộ."""
    return "%d:%d:%s" % (it["id"], it.get("enh", 0), ",".join("%d=%d" % av for av in it.get("aff") or []))


def snapshot(c):
    st = state(c)
    with st["lock"]:
        bag = sorted(st["bag"].values(), key=lambda x: x["slot"])
        char = dict(st["char"])
        pets = {k: dict(v) for k, v in st["pets"].items()}
    roster = (getattr(c, "roster", None) or {}).get("pets") or {}
    from .legend_rules import _npc_name
    return {"bag": [info(x) for x in bag],
            "char": {"name": getattr(c, "char_name", None) or "Nhân vật",
                     "equip": {str(f): info(x) for f, x in char.items()}},
            "pets": [{"slot": s, "npc": (roster.get(s) or {}).get("npc", 0),
                      "name": _npc_name((roster.get(s) or {}).get("npc", 0), (roster.get(s) or {}).get("name", ""))
                      if (roster.get(s) or {}).get("npc") else "Võ tướng %d" % s,
                      "equip": {str(f): info(x) for f, x in eq.items()}}
                     for s, eq in sorted(pets.items())]}


def equip(c, unit, bag_slot):
    """Mặc món ở ô túi ``bag_slot`` cho ``unit`` (0 = nhân vật, 1..4 = võ tướng)."""
    if unit:
        c.send(0x17, 0x11, bytes([unit & 0xFF, bag_slot & 0xFF]))
    else:
        c.send(0x17, 0x0B, bytes([bag_slot & 0xFF]))


def apply_set(c, unit, items, log=print, sleep=None):
    """Thay bộ đồ: ``items`` [{"fit", "id", "sig"}]. Món đang mặc trùng thì bỏ qua; tìm trong túi đúng món (ưu tiên
    cùng dòng phụ) rồi mặc, mỗi món cách nhau như người bấm. -> (số món đã thay, [món không tìm thấy])."""
    import random
    import time
    sleep = sleep or time.sleep
    st = state(c)
    done, miss = 0, []
    for want in items:
        with st["lock"]:
            worn = (st["char"] if not unit else st["pets"].get(unit, {})).get(int(want["fit"]))
            if worn and (sig(worn) == want.get("sig") or (worn["id"] == want["id"] and not want.get("sig"))):
                continue
            cands = [x for x in st["bag"].values() if x["id"] == int(want["id"])]
            exact = [x for x in cands if sig(x) == want.get("sig")]
            pick = (exact or cands or [None])[0]
        if pick is None:
            miss.append(L.item_name(int(want["id"])))
            continue
        equip(c, unit, pick["slot"])
        log("👕 %s %s ← %s" % ("Nhân vật" if not unit else "Võ tướng %d" % unit,
                               FIT.get(int(want["fit"]), ""), L.item_name(pick["id"])))
        done += 1
        t0 = time.time()
        while time.time() - t0 < 2.0:                    # đợi server báo đã mặc (túi đổi chỗ)
            with st["lock"]:
                cur = st["bag"].get(pick["slot"])
            if cur is None or sig(cur) != sig(pick):
                break
            sleep(0.05)
        sleep(random.uniform(0.45, 0.9))
    return done, miss


# ---------------------------------------------------------------- hình đồ (từ offline_core.pak trên máy)
_PAKS = ("/storage/emulated/0/Android/data/com.fen.tsrealm/files/offline_core.pak",
         "/sdcard/Android/data/com.fen.tsrealm/files/offline_core.pak")
_ICON = {"zip": None, "map": None, "dir": None, "lock": threading.Lock()}


def _pak():
    if _ICON["zip"] is None:
        import zipfile
        for p in _PAKS + (os.environ.get("TS_LEGEND_PAK", ""),):
            if p and os.path.exists(p):
                try:
                    _ICON["zip"] = zipfile.ZipFile(p)
                    _ICON["dir"] = os.path.join(os.path.dirname(p), "item_icons")
                    break
                except Exception:
                    continue
        if _ICON["zip"] is None:
            _ICON["zip"] = False
    return _ICON["zip"] or None


def _icon_map():
    if _ICON["map"] is None:
        z = _pak()
        m = {}
        if z:
            try:
                from . import tsg
                m = {k: v["icon"] for k, v in tsg.items(z.read("data/data-vi/Data/Item_C.dat")).items()}
            except Exception:
                m = {}
        _ICON["map"] = m
    return _ICON["map"]


def icon(iid):
    """Đường dẫn PNG hình món ``iid`` (tạo + cache lần đầu), "" nếu máy không có offline_core.pak."""
    with _ICON["lock"]:
        z = _pak()
        if not z:
            return ""
        ic = _icon_map().get(int(iid))
        if not ic:
            return ""
        path = os.path.join(_ICON["dir"], "%d.png" % ic)
        if os.path.exists(path):
            return path
        try:
            from . import tsg
            os.makedirs(_ICON["dir"], exist_ok=True)
            data = tsg.png(*tsg.tsg_rgba(z.read("data/tex/pmg/%d.tsg" % ic)))
            with open(path, "wb") as f:
                f.write(data)
            return path
        except Exception:
            return ""
