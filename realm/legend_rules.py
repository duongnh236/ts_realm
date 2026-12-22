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

Đội hình ra trận (capture 10/12/2026 11:12, bấm ra trận / nghỉ ở ngoài và trong trận):
  * S:019-008 (13-08) ``u8 n, n x u16 mã`` = danh sách võ tướng RA TRẬN (tối đa 4, con đầu = con dẫn / đi theo),
    S:019-004 ``u16 mã`` = con dẫn, S:019-002 = không còn con nào ra trận.
  * Ngoài trận: C:019-001 ``u16 mã`` BẬT / TẮT con đó (đang ra trận thì cho nghỉ, đang nghỉ thì cho ra);
    C:019-002 cho nghỉ con dẫn (con đầu danh sách).
  * Trong trận: C:019-001 chỉ GỌI THÊM con đang nghỉ (con đang đánh thì không đổi), C:019-002 cho nghỉ con dẫn;
    server đổi danh sách sau khi hết lượt đang đánh. Muốn cho nghỉ con khác trong trận -> bot đợi hết trận rồi làm.
  * Võ tướng mang theo (S:015-008, tối đa 4) khác với ra trận; con trong xe ngựa phải lấy ra (C:015-011 ``u8 ô xe``)
    trước khi cho ra trận. Đang mang đủ 4 con thì ĐỔI: C:015-012 ``u8 ô đang mang, u8 ô xe`` -> S:015-008 + S:015-010
    mới (pcap 12–15/12). Con bị đổi vào xe phải đang NGHỈ, còn ra trận thì server lờ đi (pcap 15/12 19:45:40, 21:06:44).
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


def category(sid):
    """Ô rule của skill (theo cách người chơi chia):
    support = có lợi cho phe mình (hồi HP / SP, khiên, kính, buff, giải, hồi sinh);
    effect  = bất lợi cho địch mà không có dame chính (trói, khống chế, choáng, ngủ, hỗn loạn, mất lượt, làm yếu);
    power   = skill dame, kể cả dame kèm thiêu đốt / độc / hiệu ứng phụ."""
    s = AI.skill(sid) or {}
    w = s.get("w")
    if w in EFFECT_W and not (s.get("heal") or s.get("buff") or s.get("shield")):
        return "effect"
    if w in SUPPORT_W and not s.get("atk"):
        return "support"
    if is_revive(sid) or s.get("heal") or s.get("sprec") or s.get("shield") or s.get("guard") \
            or ((s.get("buff") or s.get("cleanse")) and not s.get("atk")):
        return "support"
    if not s.get("atk"):
        if s.get("hcc") or s.get("scc") or s.get("debuf") or s.get("taunt") or s.get("dispel"):
            return "effect"
        return "support" if s.get("buff") else "other"
    if (s.get("hcc") or s.get("scc") or s.get("taunt")) and power(sid) < 0.9:   # khống chế, dame chỉ là phụ
        return "effect"
    return "power"


EFFECT_W = (3, 15, 16, 21)                       # Skill_C "w": khống chế, làm yếu, xoá khiên địch, khiêu khích
SUPPORT_W = (4, 5, 6, 7, 8, 9, 14, 17, 18, 19)    # buff / khiên, giải, hồi SP, hồi máu, hồi sinh, hồi theo lượt…


def card(sid, tag=""):
    """Thông tin 1 skill cho app."""
    s = AI.skill(sid) or {}
    t = tags().get(int(sid), {})
    return {"id": int(sid), "name": AI.skill_name(sid), "sp": s.get("sp", 0), "n": s.get("n", 1), "el": s.get("el", 0),
            "role": role(sid), "power": round(power(sid), 2), "effect": is_effect(sid), "support": is_support(sid),
            "cat": category(sid),
            "team": "team" in (t.get("k") or ()) or (is_support(sid) and s.get("n", 1) >= 3),
            "boss_immune": bool(t.get("boss")), "fx": t.get("fx", ""), "tag": tag}


# ---------------------------------------------------------------- đội hình
def track(c, pkt):
    """Gọi trong luồng đọc của LegendClient cho mọi gói: giữ danh sách võ tướng mang theo / xe ngựa / đi theo."""
    op, sub = pkt[6], pkt[7]
    if op == 0x0B and sub in (0xFA, 0x00):
        r = c.__dict__.setdefault("roster", {"pets": {}, "cart": {}, "follow": 0, "gone": {}, "lineup": [],
                                             "battle": False})
        r["battle"] = sub == 0xFA
        if sub == 0x00 and r.get("pending") is not None:   # hết trận: làm nốt phần đổi đội hình phải đợi
            threading.Thread(target=_after_battle, args=(c,), daemon=True).start()
        return
    if op not in (0x0F, 0x13):
        return
    b = bytes(pkt[9:])
    r = c.__dict__.setdefault("roster", {"pets": {}, "cart": {}, "follow": 0, "gone": {}, "lineup": [], "battle": False})
    me = getattr(c, "player_id", None)
    if op == 0x0F and sub == 0x08 and b:
        r["pets"] = {p["slot"]: p for p in AI.parse_pets(b)}
    elif op == 0x0F and sub == 0x01 and len(b) >= 11 and struct.unpack_from("<q", b)[0] == me:
        # chưa có mẫu gói này trong capture: chỉ nhận khi mã võ tướng hợp lệ (gói cập nhật chỉ số cùng mã 0f-01 từng
        # ghi đè ô thành "Võ tướng 0" và gom hết hồn chưa gắn của túi vào đó); cùng con thì giữ thông tin cũ (cấp skill,
        # vũ khí) để không mất skill
        slot, nid = b[8], struct.unpack_from("<H", b, 9)[0]
        cur = r["pets"].get(slot)
        if nid and AI.npc_info(nid) and not (cur and cur.get("npc") == nid):
            old = r["gone"].pop(nid, None) or {}
            r["pets"][slot] = dict(old, slot=slot, npc=nid)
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
    elif op == 0x13 and sub == 0x08 and b:
        r["lineup"] = [struct.unpack_from("<H", b, 1 + 2 * i)[0] for i in range(b[0]) if 3 + 2 * i <= len(b)]
        r["lineup_at"] = time.time()
    elif op == 0x13 and sub == 0x02:
        r["follow"] = 0
        r["lineup"] = []
        r["lineup_at"] = time.time()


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
    for k in AI.soul_skills(nid, getattr(c, "souls", None)) if nid else ():
        if AI.skill(k) and k not in have:
            out.append((k, "Hồn"))
            have.add(k)
    return out


def roster(c):
    """-> {"nv": {...}, "pets": [...mang theo], "cart": [...xe ngựa], "follow": mã} cho app.
    ``key`` theo mã võ tướng, không theo ô: đổi với xe ngựa xong thì số ô trỏ sang con khác."""
    r = getattr(c, "roster", None) or {"pets": {}, "cart": {}, "follow": 0}
    nv = {"key": "nv", "name": getattr(c, "char_name", None) or "Nhân vật",
          "skills": [card(s, t) for s, t in unit_skills(c, None)]}
    pets = []
    for slot, p in sorted(r["pets"].items()):
        if not p.get("npc"):
            continue
        d = AI.npc_info(p["npc"])
        line = r.get("lineup") or []
        pets.append({"key": "n%d" % p["npc"], "slot": slot, "npc": p["npc"], "lv": p.get("lv", 0),
                     "name": _npc_name(p["npc"], p.get("name", "")), "el": d[0] if d else 0,
                     "follow": p["npc"] == r.get("follow"), "fight": p["npc"] in line,
                     "order": line.index(p["npc"]) if p["npc"] in line else -1,
                     "skills": [card(s, t) for s, t in unit_skills(c, p["npc"])]})
    cart = []
    for slot, p in sorted(((k, v) for k, v in r["cart"].items() if v.get("npc")), key=lambda kv: -kv[1].get("lv", 0)):
        d = AI.npc_info(p["npc"])
        cart.append({"key": "n%d" % p["npc"], "slot": slot, "npc": p["npc"], "lv": p.get("lv", 0),
                     "name": _npc_name(p["npc"], p.get("name", "")), "el": d[0] if d else 0,
                     "skills": [card(s, t) for s, t in unit_skills(c, p["npc"])]})
    return {"nv": nv, "pets": pets, "cart": cart, "follow": r.get("follow", 0), "max": MAX_CARRY,
            "lineup": list(r.get("lineup") or []), "battle": bool(r.get("battle")),
            "pending": r.get("pending") is not None}


def _wait_lineup(r, since, timeout=2.5):
    end = time.time() + timeout
    while time.time() < end and r.get("lineup_at", 0) <= since:
        time.sleep(0.05)


def _carried(r):
    return {p["npc"]: slot for slot, p in list(r["pets"].items()) if p.get("npc")}


def _cart_slot(r, npc):
    return next((slot for slot, p in list(r["cart"].items()) if p.get("npc") == npc), None)


def deploy(c, keys, log=print, stop=None, gap=0.6):
    """Đặt võ tướng ra trận đúng ``keys`` ("n<mã võ tướng>", đang mang hay trong xe ngựa đều được), tối đa 4.
    Ngoài trận: bật / tắt từng con (C:019-001), con trong xe ngựa thì lấy ra / đổi với con đang nghỉ trước.
    Trong trận: gọi thêm ngay, phần cho nghỉ + đổi xe ngựa để hết trận.
    -> (ok, câu báo)."""
    r = getattr(c, "roster", None)
    if not r:
        return False, "chưa có danh sách võ tướng (đăng nhập lại)"
    want = []
    for k in list(dict.fromkeys(keys))[:MAX_CARRY]:
        n = int(k[1:]) if k[:1] == "n" and k[1:].isdigit() else 0
        if n not in _carried(r) and _cart_slot(r, n) is None:
            return False, "không thấy võ tướng %s trong đội hình — bấm ⟳ Tải đội hình rồi chọn lại" % (
                _npc_name(n) if n else k)
        want.append(n)
    return set_lineup(c, want, log=log, stop=stop, gap=gap)


def _take_from_cart(c, n, want, log, timeout=3.0):
    """Ngoài trận: lấy võ tướng ``n`` từ xe ngựa ra; đang mang đủ thì đổi với 1 con đang nghỉ ngoài ``want``.
    -> đã mang theo chưa."""
    r = c.roster
    slot = _cart_slot(r, n)
    if slot is None:
        log("⚠️ không thấy %s trong xe ngựa" % _npc_name(n))
        return False
    have = _carried(r)
    if len(have) < MAX_CARRY:
        log("🐴 lấy %s từ xe ngựa ra" % _npc_name(n))
        c.send(0x0F, 0x0B, bytes([slot & 0xFF]))
    else:
        line = r.get("lineup") or []
        rest = [(s, m) for m, s in have.items() if m not in want and m not in line]
        if not rest:
            log("⚠️ không có con nào đang nghỉ để đổi lấy %s" % _npc_name(n))
            return False
        mine, out = min(rest)
        log("🐴 đổi %s vào xe ngựa, lấy %s ra" % (_npc_name(out), _npc_name(n)))
        c.send(0x0F, 0x0C, bytes([mine & 0xFF, slot & 0xFF]))
    end = time.time() + timeout
    while time.time() < end and n not in _carried(r):
        time.sleep(0.05)
    if n in _carried(r):
        return True
    log("⚠️ server chưa đưa %s ra khỏi xe ngựa" % _npc_name(n))
    return False


def set_lineup(c, want, log=print, stop=None, gap=0.6):
    with c.__dict__.setdefault("_lineup_lock", threading.Lock()):   # bấm liên tục: làm lần lượt
        return _set_lineup(c, want, log, stop, gap)


def fill_lineup(c, log=print, stop=None):
    """Cho hết võ tướng đang mang ra trận (tối đa 4, giữ thứ tự đang có). C:019-001 là nút bật / tắt nên chưa nhận
    đội hình từ server (S:019-008) thì không đụng vào. -> đã ra đủ chưa."""
    r = getattr(c, "roster", None) or {}
    if not r.get("lineup_at") or not r.get("pets"):
        log("⚠️ chưa có đội hình từ server — vào với đội hình hiện tại")
        return False
    cur = [n for n in r.get("lineup") or []]
    want = (cur + [n for _s, n in sorted((s, n) for n, s in _carried(r).items()) if n not in cur])[:MAX_CARRY]
    ok, msg = set_lineup(c, want, log=log, stop=stop)
    log(("✅ " if ok else "⚠️ ") + msg)
    return ok


def _set_lineup(c, want, log, stop, gap):
    r = c.roster
    want = list(dict.fromkeys(want))[:MAX_CARRY]
    cur = list(r.get("lineup") or [])
    battle = bool(r.get("battle"))
    off = [n for n in cur if n not in want]
    on = [n for n in want if n not in cur]
    if not off and not on:
        r["pending"] = None
        return True, "ra trận: %s" % (", ".join(_npc_name(n) for n in cur) or "không con nào")
    if battle:
        cart = [n for n in on if n not in _carried(r)]
        for n in [n for n in on if n not in cart][:max(0, MAX_CARRY - len(cur))]:
            log("⚔ gọi %s ra trận (đổi sau lượt này)" % _npc_name(n))
            c.send(0x13, 0x01, struct.pack("<H", n))
            time.sleep(gap)
        if off or cart:
            r["pending"] = list(want)
            if off:
                log("⏳ cho nghỉ %s: đợi hết trận" % ", ".join(_npc_name(n) for n in off))
            if cart:
                log("⏳ lấy %s từ xe ngựa ra: đợi hết trận" % ", ".join(_npc_name(n) for n in cart))
            return True, "đang trong trận: phần còn lại làm sau trận"
        r["pending"] = None
        return True, "đã gửi trong trận"
    for n in off + on:                                   # ngoài trận: bật / tắt từng con, chờ server cập nhật
        if stop is not None and stop():
            return False, "đã dừng"
        if r.get("battle"):
            r["pending"] = list(want)
            return True, "vào trận giữa chừng: làm tiếp sau trận"
        if n in on and n not in _carried(r):             # ``off`` đã nghỉ xong nên có con để đổi vào xe
            took = _take_from_cart(c, n, want, log)
            if r.get("battle"):
                r["pending"] = list(want)
                return True, "vào trận giữa chừng: làm tiếp sau trận"
            if not took:
                continue
            time.sleep(gap / 2)
        t0 = time.time()
        log(("💤 cho %s nghỉ" if n in off else "⚔ cho %s ra trận") % _npc_name(n))
        c.send(0x13, 0x01, struct.pack("<H", n))
        _wait_lineup(r, t0)
        time.sleep(gap / 2)
    r["pending"] = None
    now = list(r.get("lineup") or [])
    ok = set(now) == set(want)
    names = ", ".join(_npc_name(n) for n in now) or "không con nào"
    return ok, ("ra trận: %s" % names) if ok else ("server chưa cập nhật đúng (đang ra trận: %s)" % names)


def _after_battle(c):
    time.sleep(1.5)
    r = getattr(c, "roster", None)
    if not r or r.get("pending") is None or r.get("battle"):
        return
    try:
        logf = getattr(c, "deploy_log", None) or (lambda m: None)
        ok, msg = set_lineup(c, r["pending"], log=logf)
        logf(("✅ " if ok else "⚠️ ") + "sau trận: " + msg)
    except Exception:
        pass


# ---------------------------------------------------------------- lưu rule theo tab
_RULES = {}
_LOCK = threading.Lock()


def _team(v, nv=None):
    """Ngưỡng chung cả đội: {"auto": bật tự hồi máu / mana cho cả đội, "item": hết skill hồi thì
    nhân vật dùng thuốc trong túi, "hp", "mp" (%)}. Rule cũ (ngưỡng
    từng đơn vị) -> lấy của nhân vật."""
    v = v if isinstance(v, dict) else {}
    nv = nv if isinstance(nv, dict) else {}

    def pct(key, d, lo, hi):
        try:
            x = v.get(key)
            return max(lo, min(hi, int(x if x is not None else (nv.get(key) or d))))
        except (TypeError, ValueError):
            return d
    return {"auto": v.get("auto", True) is not False, "item": v.get("item", True) is not False,
            "hp": pct("hp", 60, 5, 95), "mp": pct("mp", 40, 5, 95)}


def set_rules(tab, rules, client=None):
    clean = {}
    rules = rules or {}
    clean["_team"] = _team(rules.get("_team"), rules.get("nv"))
    for k, v in rules.items():
        if not isinstance(v, dict) or k == "_team":
            continue
        mode = v.get("mode") if v.get("mode") in MODES else "smart"
        sks = []
        for x in v.get("skills") or []:
            try:
                sks.append(int(x))
            except (TypeError, ValueError):
                pass
        sel = {}
        for m, lst in (v.get("sel") or {}).items() if isinstance(v.get("sel"), dict) else ():
            ids = []
            for x in lst or []:
                try:
                    ids.append(int(x))
                except (TypeError, ValueError):
                    pass
            if m in MODES and ids:
                sel[m] = ids
        clean[str(k)] = {"mode": mode, "skills": sks, "sel": sel}
    with _LOCK:
        _RULES[str(tab)] = clean
    if client is not None:
        client.rules = clean
    return clean


def rules_for(tab):
    return _RULES.get(str(tab), {})
