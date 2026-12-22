"""TS Legend: túi đồ, đồ đang mặc (nhân vật + võ tướng), thay đồ, tủ đồ (bộ đồ lưu sẵn).

Giao thức (Lua client Common/protocal.lua + capture 11/12, 13/12, 15/12/2026):
  * ThingData 35 byte: +0 mã(2) +2 số lượng(4) +6 hư hại +7 hệ +8 giá trị hệ +16 thuộc tính đá +17 cấp đá +18 cấp
    cường hoá +30 cấp tinh luyện +31..33 dòng phụ cũ. Riêng đồ Thần Trang (kind 90) có thêm 21 byte ngay sau:
    u8 cấp + 4 x {u8 thuộc tính, u16 giá trị, u16 cộng thêm}. Gói không có cờ báo -> dựa vào kind của món
    (đúng hết các gói túi trong capture; cách dò cũ làm rớt món: túi 148 chỉ đọc được 41).
  * S:023-005 túi: u8 ?, u16 n, n x {u8 ô, món}.   S:023-008 đặt 1 ô: u8 ô, món, u8.   S:023-009 bớt: u8 ô, i32.
    S:023-010 dời: u8 từ ô, i32 số lượng, u8 tới ô.
    Có 2 túi: game bấm đổi túi = C:023-240 -> S:023-240 [túi 1 / 2, u8] + S:023-005 của túi đó. Chỉ thấy (và mặc
    được từ) túi đang mở.
  * S:023-011 đồ nhân vật đang mặc: u8 n, n x món (vị trí = fitType của món).
  * S:015-008 võ tướng mang theo: khối trang bị mỗi con = 6 món liền nhau, ô trống = 35 byte 0.
  * Mặc: nhân vật C:023-011 [ô túi] -> S:023-017 [ô túi]; võ tướng C:023-017 [tướng 1..4, ô túi] -> S:023-023 y vậy.
    Món cũ cùng vị trí về đúng ô túi đó (client tự đổi chỗ, server không gửi lại túi).
  * Cởi: nhân vật C:023-012 [vị trí, ô túi trống] -> S:023-016; võ tướng C:023-018 [tướng, vị trí, ô] -> S:023-022.
  * Mất đồ đang mặc: S:023-012 / 019 [vị trí], S:023-021 / 051 [tướng, vị trí]. Thay thẳng: S:023-024 [tướng, món],
    S:023-035 (đồ hỏng) [vị trí, món, tướng].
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
MYTH_KIND = 90         # Thần Trang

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


def _read(b, o):
    """Đọc 1 món tại ``o`` -> (món, vị trí kế tiếp). Đồ Thần Trang (kind 90) có thêm 21 byte dòng phụ."""
    if o + THING > len(b):
        raise IndexError(o)
    e = o + THING
    n = EXTRA if stats(struct.unpack_from("<H", b, o)[0]).get("kind") == MYTH_KIND else 0
    return thing(b[o:e], b[e:e + n]), e + n


def parse_bag(b):
    """S:023-005 (thân gói) -> {ô: món}."""
    out = {}
    if len(b) < 3:
        return out
    o = 3
    for _ in range(struct.unpack_from("<H", b, 1)[0]):
        if o + 1 + THING > len(b):
            break
        slot = b[o]
        it, o = _read(b, o + 1)
        it["slot"] = slot
        out[slot] = it
    return out


def parse_char_equip(b):
    """S:023-011 -> {vị trí: món}."""
    out = {}
    o = 1
    for _ in range(b[0] if b else 0):
        if o + THING > len(b):
            break
        it, o = _read(b, o)
        fit = stats(it["id"]).get("fit")
        if it["id"] and fit:
            out[fit] = it
    return out


def parse_pet_equip(blk):
    """Khối trang bị 1 võ tướng (S:015-008) -> {vị trí: món}: 6 món liền nhau, ô trống = 35 byte 0."""
    out = {}
    o = 0
    while o + THING <= len(blk):
        it, o = _read(blk, o)
        fit = stats(it["id"]).get("fit")
        if it["id"] and fit:
            out[fit] = it
    return out


# ---------------------------------------------------------------- theo dõi trên client
def state(c):
    return c.__dict__.setdefault("inv", {"bag": {}, "bag_no": 1, "char": {}, "pets": {}, "lock": threading.Lock()})


def _worn(st, unit):
    """Đồ đang mặc của ``unit`` (0 = nhân vật, 1..4 = võ tướng), sửa trực tiếp được."""
    return st["char"] if not unit else st["pets"].setdefault(unit, {})


def _put(st, slot, it):
    """Đặt món vào ô túi (None = ô trống)."""
    if it and it.get("id"):
        st["bag"][slot] = dict(it, slot=slot)
    else:
        st["bag"].pop(slot, None)


def _wear(st, unit, it):
    """Đặt món lên người -> món cũ cùng vị trí."""
    fit = stats(it["id"]).get("fit")
    if not fit:
        return None
    worn = _worn(st, unit)
    old = worn.get(fit)
    worn[fit] = {k: v for k, v in it.items() if k != "slot"}
    return old


def track(c, pkt):
    """Gọi trong luồng đọc của LegendClient cho S:023-xx và S:015-008."""
    op, sub = pkt[6], pkt[7]
    b = bytes(pkt[9:])
    st = state(c)
    with st["lock"]:
        if op == 0x0F and sub == 0x08:
            from .legend_smartai import parse_pets
            st["pets"] = {p["slot"]: parse_pet_equip(p.get("equip_raw") or b"") for p in parse_pets(b)}
        elif op == 0x17:
            _track_item(st, sub, b)


def _track_item(st, sub, b):
    bag = st["bag"]
    if sub == 5:                                             # cả túi
        st["bag"] = parse_bag(b)
    elif sub == 8 and len(b) >= 1 + THING:                   # đặt 1 ô túi
        _put(st, b[0], _read(b, 1)[0])
    elif sub == 9 and len(b) >= 5:                           # bớt số lượng
        it = bag.get(b[0])
        if it:
            it["qty"] -= struct.unpack_from("<i", b, 1)[0]
            if it["qty"] <= 0:
                bag.pop(b[0], None)
    elif sub == 10 and len(b) >= 6:                          # dời ô / tách món
        src, qty, dst = struct.unpack_from("<BiB", b)
        it = bag.get(src)
        if it and src != dst:
            to = bag.get(dst)
            _put(st, dst, dict(it, qty=qty + (to["qty"] if to else 0)))
            it["qty"] -= qty
            if it["qty"] <= 0:
                bag.pop(src, None)
    elif sub == 11 and b:                                    # danh sách đồ nhân vật đang mặc
        st["char"] = parse_char_equip(b)
    elif (sub == 17 and b) or (sub == 23 and len(b) >= 2):   # mặc xong: món cũ về đúng ô túi đó
        unit, slot = (0, b[0]) if sub == 17 else (b[0], b[1])
        new = bag.get(slot)
        if new and stats(new["id"]).get("fit"):
            _put(st, slot, _wear(st, unit, new))
    elif (sub == 16 and len(b) >= 2) or (sub == 22 and len(b) >= 3):      # cởi về ô túi
        unit, fit, slot = (0, b[0], b[1]) if sub == 16 else (b[0], b[1], b[2])
        old = _worn(st, unit).pop(fit, None)
        if old:
            _put(st, slot, old)
    elif sub in (12, 19) and b:                              # mất món nhân vật đang mặc
        st["char"].pop(b[0], None)
    elif sub in (21, 51) and len(b) >= 2:                    # mất món võ tướng đang mặc
        _worn(st, b[0]).pop(b[1], None)
    elif sub == 240 and b:                                   # đang mở túi 1 / 2 (S:023-005 của túi đó theo sau)
        st["bag_no"] = b[0]
    elif sub == 24 and len(b) >= 1 + THING:                  # võ tướng mặc thẳng 1 món
        _wear(st, b[0], _read(b, 1)[0])
    elif sub == 35 and len(b) >= 2 + THING:                  # đồ đang mặc bị hỏng -> món khác
        it, o = _read(b, 1)
        if o < len(b):
            _wear(st, b[o], it)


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


WAIT_EQUIP = 3.0       # giây đợi server báo đã mặc


def equip_wait(c, unit, bag_slot, timeout=WAIT_EQUIP):
    """Mặc rồi đợi server xác nhận (S:023-017 / 023-023 -> track đổi đồ đang mặc). -> True nếu món đã lên người."""
    import time
    st = state(c)
    with st["lock"]:
        it = st["bag"].get(bag_slot)
        fit = stats(it["id"]).get("fit") if it else None
    if not fit:
        return False
    equip(c, unit, bag_slot)
    end = time.time() + timeout
    while True:
        with st["lock"]:
            # món mặc được thì rời ô túi (ô trống hoặc thành món cũ): so cả ô, phòng khi 2 món giống hệt nhau
            worn = _worn(st, unit).get(fit)
            if worn and sig(worn) == sig(it) and st["bag"].get(bag_slot) is not it:
                return True
        if time.time() >= end:
            return False
        time.sleep(0.05)


def apply_set(c, unit, items, log=print, sleep=None):
    """Thay bộ đồ: ``items`` [{"fit", "id", "sig"}]. Tìm trong túi đúng món (cùng dòng phụ + cường hoá), không có thì
    món cùng mã; mỗi món đợi server xác nhận rồi mới sang món sau, cách nhau như người bấm.
    -> (số món đã thay, [món không thấy trong túi], [món server không cho mặc])."""
    import random
    import time
    sleep = sleep or time.sleep
    st = state(c)
    done, miss, refused = 0, [], []
    for want in items:
        iid, fit = int(want["id"]), int(want["fit"])
        with st["lock"]:
            worn = _worn(st, unit).get(fit)
            if worn and sig(worn) == want.get("sig"):
                continue
            cands = [x for x in st["bag"].values() if x["id"] == iid]
            pick = next((x for x in cands if sig(x) == want.get("sig")), None)
            if pick is None:
                if worn and worn["id"] == iid:       # chính món đó, đã cường hoá / đổi dòng phụ sau khi lưu bộ
                    continue
                pick = max(cands, key=lambda x: (x.get("myth", 0), x.get("enh", 0)), default=None)
        name = L.item_name(iid)
        if pick is None:
            miss.append(name)
            continue
        who = "Nhân vật" if not unit else "Võ tướng %d" % unit
        if equip_wait(c, unit, pick["slot"]):
            done += 1
            log("👕 %s %s ← %s" % (who, FIT.get(fit, ""), name))
        else:
            refused.append(name)
            log("⚠️ %s %s: game không nhận %s" % (who, FIT.get(fit, ""), name))
        sleep(random.uniform(0.45, 0.9))
    return done, miss, refused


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
