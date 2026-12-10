"""TS Legend: rule AUTO cho từng đơn vị (nhân vật + từng võ tướng) + đội hình xuất trận.

Rule (``client.rules`` = {"nv": {...}, "<mã võ tướng>": {...}}, mỗi mục {"mode", "skills": [mã skill theo thứ tự]}):
  * ``smart``   🧠 Tự động: như cũ (hồi sinh → hồi máu → giải → xoá khiên → khống chế → buff → đánh), dame tính theo
                hệ số skill.
  * ``power``   💥 Sức Mạnh: chỉ đánh, skill dame cao nhất (hệ số wiki × số mục tiêu trúng × khắc hệ; trận nào đã
                đo được dame thật của skill thì dùng số thật).
  * ``effect``  🌀 Hiệu Ứng: khống chế (không khống chế lại mục tiêu đang bị khống chế, mục tiêu hụt nhiều lần thì bỏ),
                rồi đòn có hiệu ứng / làm yếu; không còn gì để gây hiệu ứng thì đánh như Sức Mạnh.
  * ``support`` 💚 Hỗ Trợ: hồi sinh, hồi máu, giải trạng thái, khiên / buff mọi loại (không buff lại người đang có),
                hồi SP; không ai cần thì đánh như Sức Mạnh.
  * ``pick``    🎯 Skill chọn sẵn: CHỈ dùng các skill đã chọn, theo thứ tự ưu tiên; không skill nào dùng được thì
                đánh thường.

Đội hình (võ tướng mang theo = võ tướng ra trận, tối đa 4): S:015-008 danh sách mang theo, S:015-001 / 002 thêm /
bớt, S:015-010 / 011 xe ngựa, S:019-001 / 004 võ tướng đi theo (出戰), S:019-002 thu về. Đổi đội hình:
C:019-002 (thu võ tướng đi theo nếu phải cất nó), C:015-010 ``u8 ô`` cất vào xe ngựa, C:015-011 ``u8 ô xe`` lấy ra,
C:019-001 ``u16 mã`` cho đi theo (client UITeam.OnClick_FollowNpcState).
"""
from __future__ import annotations

import json
import os
import struct
import threading
import time

from . import legend_smartai as AI

MODES = ("smart", "power", "effect", "support", "pick")
MODE_NAME = {"smart": "Tự động", "power": "Sức Mạnh", "effect": "Hiệu Ứng", "support": "Hỗ Trợ", "pick": "Skill chọn"}
MAX_CARRY = 4

_TAGS = None


def tags():
    global _TAGS
    if _TAGS is None:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "skill_tags.json"),
                      encoding="utf-8") as f:
                _TAGS = {int(k): v for k, v in json.load(f).items()}
        except (OSError, ValueError):
            _TAGS = {}
    return _TAGS


# ---------------------------------------------------------------- skill: dame + vai trò
def power(sid):
    """Dame lên 1 mục tiêu tính theo đòn đánh thường = 1 (hệ số × phần chia × (1 + % cộng thêm), wiki)."""
    try:
        from .skill_power import POWER
    except Exception:
        POWER = {}
    p = POWER.get(int(sid))
    if p is None:
        s = AI.skill(sid)
        return 1.0 if s and s.get("atk") else 0.0
    return p[0] * p[1] * (1.0 + p[2])


def is_revive(sid):
    """Hồi sinh đồng đội: cờ Skill_C hoặc wiki ghi "Hồi sinh … đồng đội" (vd 11049 Ta ra lệnh cho ngươi!)."""
    s = AI.skill(sid) or {}
    fx = (tags().get(int(sid), {}).get("fx") or "").lower()
    return bool(s.get("revive")) or (fx.startswith("hồi sinh") and "đồng đội" in fx[:60])


def role(sid):
    """Vai chính của skill cho giao diện / rule: dmg, aoe, cc, debuff, heal, revive, buff, shield, cleanse, sp."""
    s = AI.skill(sid) or {}
    if is_revive(sid):
        return "revive"
    if s.get("heal"):
        return "heal"
    if s.get("cleanse") and not s.get("atk"):
        return "cleanse"
    if s.get("sprec"):
        return "sp"
    if s.get("shield") or s.get("guard"):
        return "shield"
    if s.get("buff") and not s.get("atk"):
        return "buff"
    if (s.get("hcc") or s.get("scc") or s.get("taunt")) and power(sid) < 0.9:
        return "cc"
    if s.get("debuf") and power(sid) < 0.9:
        return "debuff"
    if s.get("atk"):
        return "aoe" if s.get("n", 1) >= 3 else "dmg"
    if s.get("hcc") or s.get("scc"):
        return "cc"
    if s.get("buff"):
        return "buff"
    return "other"


def is_effect(sid):
    """Skill gây hiệu ứng lên địch: khống chế, làm yếu, hoặc đòn kèm hiệu ứng (thiêu, hỗn loạn, choáng… theo wiki)."""
    s = AI.skill(sid) or {}
    if s.get("hcc") or s.get("scc") or s.get("debuf") or s.get("taunt") or s.get("dispel"):
        return True
    return bool(s.get("atk")) and "onhit" in (tags().get(int(sid), {}).get("k") or ())


def is_support(sid):
    s = AI.skill(sid) or {}
    return bool(is_revive(sid) or s.get("heal") or s.get("cleanse") or s.get("buff") or s.get("shield")
                or s.get("sprec") or s.get("guard"))


def card(sid, tag=""):
    """Thông tin 1 skill cho app."""
    s = AI.skill(sid) or {}
    t = tags().get(int(sid), {})
    return {"id": int(sid), "name": AI.skill_name(sid), "sp": s.get("sp", 0), "n": s.get("n", 1), "el": s.get("el", 0),
            "role": role(sid), "power": round(power(sid), 2), "effect": is_effect(sid), "support": is_support(sid),
            "team": "team" in (t.get("k") or ()) or (is_support(sid) and s.get("n", 1) >= 3),
            "boss_immune": bool(t.get("boss")), "fx": t.get("fx", ""), "tag": tag}


# ---------------------------------------------------------------- đội hình
def track(c, pkt):
    """Gọi trong luồng đọc của LegendClient cho mọi gói: giữ danh sách võ tướng mang theo / xe ngựa / đi theo."""
    op, sub = pkt[6], pkt[7]
    if op not in (0x0F, 0x13):
        return
    b = bytes(pkt[9:])
    r = c.__dict__.setdefault("roster", {"pets": {}, "cart": {}, "follow": 0, "gone": {}})
    me = getattr(c, "player_id", None)
    if op == 0x0F and sub == 0x08 and b:
        r["pets"] = {p["slot"]: p for p in AI.parse_pets(b)}
    elif op == 0x0F and sub == 0x01 and len(b) >= 11 and struct.unpack_from("<q", b)[0] == me:
        slot, nid = b[8], struct.unpack_from("<H", b, 9)[0]
        old = r["gone"].pop(nid, None) or {}
        r["pets"][slot] = {"slot": slot, "npc": nid, "lv": old.get("lv", 0), "name": old.get("name", "")}
    elif op == 0x0F and sub == 0x02 and len(b) >= 9 and struct.unpack_from("<q", b)[0] == me:
        p = r["pets"].pop(b[8], None)
        if p:
            r["gone"][p["npc"]] = p
    elif op == 0x0F and sub == 0x0A:                    # xe ngựa: n x {ô, u16 mã, u8 cấp, u32 hp, L tên}
        o = 0
        while len(b) - o >= 9:
            slot, nid, lv = struct.unpack_from("<BHB", b, o)
            o += 8
            n = b[o]
            name = b[o + 1:o + 1 + n].decode("utf-8", "replace")
            o += 1 + n
            r["cart"][slot] = {"slot": slot, "npc": nid, "lv": lv, "name": name}
    elif op == 0x0F and sub == 0x0B and b:
        p = r["cart"].pop(b[0], None)
        if p:
            r["gone"][p["npc"]] = p
    elif op == 0x13 and sub in (0x01, 0x04) and len(b) >= 2:
        r["follow"] = struct.unpack_from("<H", b)[0]
    elif op == 0x13 and sub == 0x02:
        r["follow"] = 0


def _npc_name(nid, fallback=""):
    d = AI.npc_info(nid)
    return fallback or (d[4] if d and len(d) > 4 and d[4] else "Võ tướng %d" % nid)


def unit_skills(c, nid=None):
    """[(skill, nhãn)] của nhân vật (nid None) hoặc võ tướng ``nid`` (bảng NPC + vũ khí chuyên dụng + hồn)."""
    if nid is None:
        pkt = (getattr(c, "last_pkts", None) or {}).get((0x08, 0x0D))
        sk = AI.parse_player_skills(bytes(pkt[9:])) if pkt else None
        return [(s, "") for s, lv in sorted((sk or {}).items()) if lv and AI.skill(s) and s not in (AI.ATTACK, AI.DEFEND)]
    info = None
    for p in (getattr(c, "roster", None) or {}).get("pets", {}).values():
        if p["npc"] == nid:
            info = p
    out = [(s, "") for s in AI.pet_skills(nid, info)]
    have = {s for s, _ in out}
    w = AI.weapon_skill(nid, info)
    if w and AI.skill(w) and w not in have:
        out.append((w, "VK"))
        have.add(w)
    for k in AI.soul_skills(nid, getattr(c, "souls", None)):
        if AI.skill(k) and k not in have:
            out.append((k, "Hồn"))
            have.add(k)
    return out


def roster(c):
    """-> {"nv": {...}, "pets": [...mang theo], "cart": [...xe ngựa], "follow": mã} cho app."""
    r = getattr(c, "roster", None) or {"pets": {}, "cart": {}, "follow": 0}
    nv = {"key": "nv", "name": getattr(c, "char_name", None) or "Nhân vật",
          "skills": [card(s, t) for s, t in unit_skills(c, None)]}
    pets = []
    for slot, p in sorted(r["pets"].items()):
        d = AI.npc_info(p["npc"])
        pets.append({"key": "c%d" % slot, "slot": slot, "npc": p["npc"], "lv": p.get("lv", 0),
                     "name": _npc_name(p["npc"], p.get("name", "")), "el": d[0] if d else 0,
                     "follow": p["npc"] == r.get("follow"),
                     "skills": [card(s, t) for s, t in unit_skills(c, p["npc"])]})
    cart = []
    for slot, p in sorted(r["cart"].items(), key=lambda kv: -kv[1].get("lv", 0)):
        d = AI.npc_info(p["npc"])
        cart.append({"key": "x%d" % slot, "slot": slot, "npc": p["npc"], "lv": p.get("lv", 0),
                     "name": _npc_name(p["npc"], p.get("name", "")), "el": d[0] if d else 0,
                     "skills": [card(s, t) for s, t in unit_skills(c, p["npc"])]})
    return {"nv": nv, "pets": pets, "cart": cart, "follow": r.get("follow", 0), "max": MAX_CARRY}


def deploy(c, keys, log=print, stop=None, gap=0.8):
    """Đổi võ tướng mang theo (= ra trận) cho đúng ``keys`` ("c<ô>" đang mang, "x<ô xe>" trong xe ngựa), tối đa 4.
    -> (ok, câu báo)."""
    r = getattr(c, "roster", None)
    if not r:
        return False, "chưa có danh sách võ tướng (đăng nhập lại)"
    keys = list(dict.fromkeys(keys))[:MAX_CARRY]
    keep = {int(k[1:]) for k in keys if k.startswith("c")}
    take = [int(k[1:]) for k in keys if k.startswith("x")]
    out = [s for s in sorted(r["pets"]) if s not in keep]
    follow = r.get("follow", 0)
    for s in out:
        if stop is not None and stop():
            return False, "đã dừng"
        p = r["pets"].get(s)
        if p is None:
            continue
        if p["npc"] == follow:
            c.send(0x13, 0x02)                           # thu võ tướng đi theo trước khi cất
            time.sleep(gap * 1.5)
            follow = 0
        log("🐴 cất %s (cấp %s) vào xe ngựa" % (_npc_name(p["npc"], p.get("name", "")), p.get("lv", "?")))
        c.send(0x0F, 0x0A, bytes([s & 0xFF]))
        time.sleep(gap)
    for s in take:
        if stop is not None and stop():
            return False, "đã dừng"
        p = r["cart"].get(s)
        if p is None:
            continue
        log("🐴 lấy %s (cấp %s) từ xe ngựa ra" % (_npc_name(p["npc"], p.get("name", "")), p.get("lv", "?")))
        c.send(0x0F, 0x0B, bytes([s & 0xFF]))
        time.sleep(gap)
    time.sleep(gap * 2)
    now = [p["npc"] for _, p in sorted(r["pets"].items())]
    if now and not r.get("follow"):
        c.send(0x13, 0x01, struct.pack("<H", now[0]))   # cho 1 con đi theo như client
        time.sleep(gap)
    names = ", ".join(_npc_name(n) for n in now) or "không con nào"
    ok = len(now) == len(keys)
    return ok, ("ra trận: %s" % names) if ok else ("server chưa cập nhật đủ (đang mang: %s)" % names)


# ---------------------------------------------------------------- lưu rule theo tab
_RULES = {}
_LOCK = threading.Lock()


def set_rules(tab, rules, client=None):
    clean = {}
    for k, v in (rules or {}).items():
        if not isinstance(v, dict):
            continue
        mode = v.get("mode") if v.get("mode") in MODES else "smart"
        sks = []
        for x in v.get("skills") or []:
            try:
                sks.append(int(x))
            except (TypeError, ValueError):
                pass
        clean[str(k)] = {"mode": mode, "skills": sks}
    with _LOCK:
        _RULES[str(tab)] = clean
    if client is not None:
        client.rules = clean
    return clean


def rules_for(tab):
    return _RULES.get(str(tab), {})
