"""TS Legend: 🌍 Boss thế giới — đánh hết lượt trong ngày bằng 1 võ tướng + skill chọn riêng.

Giao thức (capture PCAPdroid 11/12/2026 12:08, cổng 6613):

  * NPC Boss Thế Giới ở thành chính (map 0x2ee1, khoảng x 1877, y 1191). Người chơi đi bộ tới (C:06-01 ``u8 hướng,
    u16 x, u16 y`` mỗi ~0,4s, bước ~90) rồi bấm NPC: C:20-02 ``08`` + C:14-01 ``u16 45`` -> S:02-0a hộp thoại
    (chữ Thái) với nút "Thách đấu Boss Thế Giới" = lệnh chat ``/บอสพิเศษ บอสโลก`` (+ Phần thưởng, Bảng xếp hạng, Luật).
  * Thách đấu: C:02-02 ``/บอสพิเศษ บอสโลก`` -> S:0b-fa vào trận ngay + S:02-0a "lần thứ 3/5 hôm nay (còn 2) —
    boss hôm nay: <tên> (hệ <x>)". Trận: nhân vật + CHỈ con võ tướng dẫn đầu (đi theo, S:13-04) vs boss 100.000.000 HP.
  * Trong trận: S:49-04 ``u32 dame đã gây, u8 số lượt còn`` (bắt đầu 20) sau mỗi lượt.
  * Hết trận: S:0b-00 rồi S:49-03 ``u8 mục, u32 giá trị``: 1 = dame trận này, 2 = dame cao nhất hôm nay,
    3 = tổng dame hôm nay, 4 = hạng (+ u32 nữa, chưa rõ). Đạt mốc tổng dame thì quà gửi thư sau 00:00.
  * Chọn võ tướng = cho con đó dẫn đầu đội ra trận (C:19-001 bật / tắt từng con, con bật trước đứng đầu).
  * Đang ở map khác: bay về thành chính bằng Thiên Hành (UITeleport.SendUseWarp) C:44-01 ``u16 scene, u8 số`` =
    ``e1 2e 00`` -> S:07-00 tới 12001 (310, 1530) + S:44-01 ``00`` (capture VPN 14/12 4028s; game cấm khi đang đánh /
    có tổ đội / map 10701). Bay không được thì đi bộ qua cửa: 12003 -> cửa 1 -> 12002 (130, 370) -> cửa 2 ->
    12001 (110, 910) (capture VPN 16/12 1545s, fen tự chạy).
"""
from __future__ import annotations

import math
import random
import re
import struct
import time

CITY = 0x2EE1
NPC = 45
NPC_POS = (1877, 1191)
CMD = "/บอสพิเศษ บอสโลก"
WARP_NO = 0                        # C:44-01 e1 2e 00: Thiên Hành về thành chính
# Đi bộ dự phòng: map -> (đường tới cửa, id cửa). 12003: ngược CITY_ROUTE của legend_party (cửa 6 -> cửa 1).
DOOR_ROUTE = {
    0x2EE3: ([(318, 172), (344, 203), (383, 282), (449, 339), (533, 375), (614, 409), (691, 459), (763, 509),
              (838, 562), (913, 615), (987, 669), (1061, 723), (1135, 778), (1187, 834)], 1),
    0x2EE2: ([(133, 370), (225, 371), (313, 370), (400, 376), (492, 370), (580, 370), (671, 370), (751, 404),
              (837, 437), (916, 475), (997, 499), (1087, 481), (1171, 503)], 2),
}
_EL = {"ดิน": "Thổ", "น้ำ": "Thủy", "ไฟ": "Hỏa", "ลม": "Phong", "แสง": "Quang", "มืด": "Ám"}


def chat_cmd(text):
    raw = text.encode("utf-16-le")
    return bytes([len(raw)]) + raw + b"\x00\x00"


def _dir(a, b):
    from .legend_team import direction
    return direction(a, b)


class _Watch:
    def __init__(self, c):
        self.c = c
        self.ev = []
        self.dmg = 0
        self.left = None
        self.res = {}
        c.listeners.append(self._on)

    def detach(self):
        try:
            self.c.listeners.remove(self._on)
        except ValueError:
            pass

    def _on(self, pkt):
        op, sub = pkt[6], pkt[7]
        b = bytes(pkt[9:])
        if op == 0x0B and sub == 0xFA:
            self.dmg, self.left, self.res = 0, None, {}
            self.ev.append(("start", None))
        elif op == 0x0B and sub == 0x00:
            self.ev.append(("end", None))
        elif op == 0x44 and sub == 0x01 and len(b) >= 1:
            self.ev.append(("warp", b[0]))
        elif op == 0x49 and sub == 0x04 and len(b) >= 5:
            self.dmg, self.left = struct.unpack_from("<I", b)[0], b[4]
        elif op == 0x49 and sub == 0x03 and len(b) >= 5:
            self.res[b[0]] = struct.unpack_from("<I", b, 1)[0]
            if b[0] == 4:
                self.ev.append(("result", dict(self.res)))
        elif op == 0x02 and sub == 0x0A:
            t = b.decode("utf-8", "replace")
            m = re.search(r"(\d+)/(\d+)", t) if "บอสโลก" in t else None
            if m and "ท้าทาย" in t:
                el = re.search(r"\(ธาตุ(\S+?)\)", t)
                self.ev.append(("tries", (int(m.group(1)), int(m.group(2)), _EL.get(el.group(1)) if el else None)))
            elif "บอสโลก" in t and "/บอสพิเศษ" in t:
                self.ev.append(("dialog", t))
            elif "บอสโลก" in t or "หมด" in t or "ครบ" in t:
                self.ev.append(("msg", t))

    def take(self, kind, timeout):
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            for i, (k, v) in enumerate(self.ev):
                if k == kind:
                    del self.ev[i]
                    return k, v
            time.sleep(0.05)
        return None


def _boss_rule(r):
    """Rule app (🧠 / 🎯) -> rule AUTO: Tự động = Sức Mạnh (dồn dame boss), Chọn skill = pick."""
    r = r or {}
    if r.get("mode") == "pick" and r.get("skills"):
        try:
            return {"mode": "pick", "skills": [int(x) for x in r["skills"]], "hp": 60}
        except (TypeError, ValueError):
            pass
    return {"mode": "power", "skills": [], "sel": {}, "hp": 60}


def lead_pet(c, npc, log=print, gap=0.6):
    """Cho võ tướng ``npc`` dẫn đầu đội ra trận (con duy nhất vào trận Boss thế giới). -> True nếu đã đúng."""
    r = getattr(c, "roster", None) or {}
    line = list(r.get("lineup") or [])
    carried = {p.get("npc") for p in (r.get("pets") or {}).values()}
    if not npc or (line and line[0] == npc):
        return True
    if npc not in carried:
        log("⚠️ võ tướng đã chọn không còn mang theo — đánh với con đang dẫn đầu")
        return False
    from .legend_rules import _npc_name, _wait_lineup
    log("🐉 Cho %s dẫn đầu đội (vào trận Boss thế giới)" % _npc_name(npc))
    order = [npc] + [n for n in line if n != npc]
    for n in line:                                   # cho nghỉ hết rồi bật lại, con chọn bật trước
        t0 = time.time()
        c.send(0x13, 0x01, struct.pack("<H", n))
        _wait_lineup(r, t0)
        time.sleep(random.uniform(gap * 0.6, gap * 1.2))
    for n in order[:4]:
        t0 = time.time()
        c.send(0x13, 0x01, struct.pack("<H", n))
        _wait_lineup(r, t0)
        time.sleep(random.uniform(gap * 0.6, gap * 1.2))
    now = list(r.get("lineup") or [])
    return bool(now) and now[0] == npc


def run(client, pet=0, rules=None, max_fights=0, goal=0, smart=True, log=print, should_stop=lambda: False, state=None,
        sleep=time.sleep):
    """Đánh Boss thế giới tới hết lượt hôm nay (hoặc ``max_fights`` trận). ``rules`` {"nv": {...}, "<mã>": {...}}."""
    st = state if state is not None else {}
    st.update(mode="world", title="Boss thế giới", state="Đang chuẩn bị", fights=0, wins=0, losses=0,
              max_losses=0, stages={}, rewards={}, items=[], current=None, why="", dmg=0, best=0, total=0,
              rank=0, tries=None, boss_el=None, turns_left=None, goal=goal)
    from . import legend_pb as P
    from .legend_smartai import Fighter
    d = P.Dungeon(client, log=log)
    fighter = d.ai = Fighter(client, smart=smart, log=lambda m: log("  🧠 " + m) if fighter.smart else None)
    w = _Watch(client)

    class _Rn:
        pass
    rn = _Rn()
    rn.fighter, rn.d = fighter, d
    st["_runner"] = rn
    vpn = bool(getattr(client, "vpn", False))
    old_rules = getattr(client, "rules", None)
    rules = rules or {}
    pet = int(pet or 0)

    def apply_rules():
        lead = ((getattr(client, "roster", None) or {}).get("lineup") or [0])[0] if not pet else pet
        nr = dict(old_rules or {})
        nr["nv"] = _boss_rule(rules.get("nv"))
        if lead:
            nr[str(lead)] = _boss_rule(rules.get(str(lead)))
        client.rules = nr

    def done(why):
        st["why"] = st["state"] = why
        st["current"] = None
        log("===== BOSS THẾ GIỚI: %s — %d trận, tổng dame hôm nay %s, hạng %s =====" % (
            why, st["fights"], "{:,}".format(st["total"]) if st["total"] else "?", st["rank"] or "?"))
        return st

    def near():
        p = getattr(client, "pos", None)
        return p is not None and math.hypot(p[0] - NPC_POS[0], p[1] - NPC_POS[1]) < 260

    def scene():
        return getattr(client, "scene", None)

    def entered(timeout):
        end = time.time() + timeout
        while time.time() < end and client.alive and not should_stop():
            if scene() == CITY:
                if not vpn:                               # bot tự đăng nhập: báo đổi map xong như client
                    sleep(random.uniform(0.6, 1.2))
                    client.send(0x0C, 0x01)
                    client.send(0x07, 0x01)
                sleep(random.uniform(1.0, 2.0))
                return True
            sleep(0.2)
        return scene() == CITY

    def fly():
        """Thiên Hành về thành chính (C:44-01). -> True nếu đã sang 12001."""
        w.ev = [e for e in w.ev if e[0] != "warp"]
        log("✈️ Bay về thành chính (Thiên Hành) tới NPC Boss Thế Giới…")
        client.send(0x44, 0x01, struct.pack("<HB", CITY, WARP_NO))
        r = w.take("warp", 4)
        if entered(4 if r is None or r[1] == 0 else 0.5):
            return True
        log("⚠️ Bay không được%s — đi bộ qua cửa" % (" (server trả mã %d: đang có tổ đội / đang đánh?)" % r[1]
                                                    if r is not None and r[1] else ""))
        return False

    def by_door():
        """Đi bộ qua cửa 12003 -> 12002 -> 12001 (đường quay từ capture)."""
        from . import legend_party as PT
        for _ in range(3):
            sc = scene()
            if sc == CITY:
                return True
            if sc not in DOOR_ROUTE or not client.alive or should_stop():
                return False
            pts, door = DOOR_ROUTE[sc]
            p = getattr(client, "pos", None)
            if p:
                k = min(range(len(pts)), key=lambda i: math.dist(pts[i], p))
                pts = pts[k:]
            log("🚶 Đi bộ tới cửa %d (map %d)…" % (door, sc))
            PT.walk(client, pts, should_stop, sleep=sleep, log=log, warped=lambda s0=sc: scene() != s0)
            game_walks = vpn and not getattr(client, "_walk_fallback", False)
            if not (game_walks and PT._wait(client, lambda s0=sc: scene() != s0, 2.5, should_stop, sleep)):
                client.send(0x14, 0x08, struct.pack("<H", door))
                PT._wait(client, lambda s0=sc: scene() != s0, 6.0, should_stop, sleep)
            if scene() == sc:
                return False
            if not vpn:
                sleep(random.uniform(0.6, 1.2))
                client.send(0x0C, 0x01)
                client.send(0x07, 0x01)
            sleep(random.uniform(1.0, 2.0))
        return scene() == CITY

    def walk():
        """Về thành chính (bay Thiên Hành, không được thì đi bộ qua cửa) rồi đi bộ tới NPC như người (bước ~90,
        0,4s). VPN: bot cho nhân vật trong game tự đi (legend_walk)."""
        from . import legend_walk as W
        if scene() is None:
            if not vpn:
                client.send(0x0C, 0x01)
                client.send(0x07, 0x01)
            end = time.time() + 4
            while scene() is None and time.time() < end and client.alive:
                sleep(0.2)
        if scene() is not None and scene() != CITY:
            st["state"] = "Đang bay về thành chính"
            if not fly() and not by_door():
                if not vpn:
                    log("⚠️ không về được thành chính (map %s) — về thành chính rồi chạy lại" % scene())
                    return False
                log("🚶 Bot chưa tự về được thành chính (map %s) — fen đưa nhân vật về thành chính, bot đợi (tối đa "
                    "2 phút)" % scene())
                end = time.time() + 120
                while scene() != CITY and time.time() < end and client.alive and not should_stop():
                    sleep(0.5)
                if scene() != CITY:
                    return False
        if vpn and getattr(client, "pos", None) is None:
            log("🚶 Chưa biết vị trí nhân vật — fen bấm đi 1 bước trong game để bot thấy (đợi tối đa 1 phút)")
            end = time.time() + 60
            while getattr(client, "pos", None) is None and time.time() < end and not should_stop():
                sleep(0.5)
            if getattr(client, "pos", None) is None:
                return True
        p = getattr(client, "pos", None)
        if p is None or near():
            return True
        goal = (NPC_POS[0] + random.randint(-40, 40), NPC_POS[1] + random.randint(30, 70))
        st["state"] = "Đang đi tới NPC Boss Thế Giới"
        log("🚶 Đi bộ tới NPC Boss Thế Giới…")
        for _ in range(200):
            if should_stop() or not client.alive:
                return False
            p = client.pos
            dx, dy = goal[0] - p[0], goal[1] - p[1]
            dist = math.hypot(dx, dy)
            if dist < 30:
                break
            step = min(dist, random.uniform(80, 95))
            nx, ny = int(p[0] + dx / dist * step), int(p[1] + dy / dist * step)
            W.step(client, _dir(p, (nx, ny)), nx, ny)       # VPN: nhân vật trong game tự đi (thấy trên màn hình)
            if not vpn or getattr(client, "_walk_fallback", False):
                client.pos = (nx, ny)
            else:
                W.arrive(client, (nx, ny), timeout=2.5, near=40, sleep=sleep, log=log)
            sleep(0.05 if W.game_walks(client) else random.uniform(0.38, 0.46))
        sleep(random.uniform(1.0, 2.5))
        return True

    def talk():
        w.ev.clear()
        client.send(0x20, 0x02, b"\x08")
        client.send(0x14, 0x01, struct.pack("<H", NPC))
        r = w.take("dialog", 5)
        sleep(random.uniform(1.0, 2.5))
        return r is not None

    try:
        if pet:
            st["state"] = "Đang đặt võ tướng"
            lead_pet(client, pet, log=log)
            sleep(random.uniform(0.8, 1.6))
        apply_rules()
        if not walk():
            return done("dừng: chưa tới được NPC Boss Thế Giới")
        while not should_stop():
            if max_fights and st["fights"] >= max_fights:
                return done("XONG — đủ %d trận" % max_fights)
            if goal and st["total"] >= goal:
                return done("XONG — tổng dame hôm nay %s ≥ mốc %s" % ("{:,}".format(st["total"]), "{:,}".format(goal)))
            if st["tries"] and st["tries"][0] >= st["tries"][1]:
                return done("XONG — hết lượt hôm nay (%d/%d)" % st["tries"][:2])
            st["state"] = "Đang nói chuyện NPC"
            if not talk():
                log("⚠️ NPC chưa trả lời (S:02-0a) — vẫn thử thách đấu")
            w.ev.clear()
            d.ev.clear()
            d.turns, d.battle = 0, False
            client.send(0x02, 0x02, chat_cmd(CMD))
            s = w.take("start", 8)
            if s is None:
                m = w.take("msg", 0.5)
                txt = m[1] if m else ""
                return done("dừng: không vào được trận%s" % (" — server: " + txt[:80] if txt else
                                                              " (hết lượt hôm nay / chưa tới giờ?)"))
            t = w.take("tries", 2)
            if t:
                st["tries"], st["boss_el"] = t[1][:2], t[1][2]
            n = st["fights"] + 1
            row = st["stages"].setdefault(n, {"name": "Lần %d" % (st["tries"][0] if st["tries"] else n), "done": 0,
                                              "max": 1, "fights": 0, "wins": 0, "losses": 0, "note": "", "dmg": 0})
            st["current"] = n
            log("⚔️ Boss thế giới lần %s%s" % ("%d/%d" % st["tries"] if st["tries"] else n,
                                              " · boss hệ %s" % st["boss_el"] if st["boss_el"] else ""))
            t0 = time.time()
            res = None
            end = time.time() + 600
            while time.time() < end and client.alive and not should_stop():
                st["turns_left"] = w.left
                st["dmg"] = row["dmg"] = w.dmg
                st["state"] = "Đang đánh · dame %s%s" % ("{:,}".format(w.dmg),
                                                      " · còn %d lượt" % w.left if w.left is not None else "")
                r = w.take("result", 0.5)
                if r is not None:
                    res = r[1]
                    break
                if w.take("end", 0) is not None and w.take("result", 3) is None:
                    res = {1: w.dmg}
                    break
            if res is None:
                return done("mất kết nối" if not client.alive else "dừng theo yêu cầu" if should_stop()
                            else "quá 10 phút chưa xong trận")
            st["fights"] += 1
            row.update(fights=1, done=1, dmg=res.get(1, w.dmg))
            st["dmg"] = row["dmg"]
            st["best"] = res.get(2, st["best"])
            st["total"] = res.get(3, st["total"] + row["dmg"])
            st["rank"] = res.get(4, st["rank"])
            row["note"] = "{:,} dame".format(row["dmg"])
            log("💥 Lần %s: %s dame (%ds) · cao nhất %s · tổng hôm nay %s · hạng %s" % (
                row["name"][4:], "{:,}".format(row["dmg"]), int(time.time() - t0), "{:,}".format(st["best"]),
                "{:,}".format(st["total"]), st["rank"] or "?"))
            sleep(random.uniform(4, 9))
        return done("dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return done("lỗi: %s" % e)
    finally:
        client.rules = old_rules
        w.detach()
        d.detach()
        fighter.detach()
        st.pop("_runner", None)
