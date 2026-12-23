"""TS Legend: 🔥 18 Tầng Địa Ngục (wiki: "Tháp Địa Ngục", T5 + T7, 08:00–23:00, Chuyển sinh 3+, đội 1–5 người).

Giao thức lấy từ capture VPN 19/12/2026 17:50–18:28 (legend_vpn_20261219_174701.pcap, cổng 6613), đội trưởng đi đủ 18 tầng:
  * Vào: C:4d-03 ``07 01`` -> S:07-00 sang map 60911 (tầng n = map 60910 + n) -> C:0c-01. Chữ server S:02-00 (UTF-16):
    "Địa Ngục tầng n: đi tới chạm <tên> cai ngục (đội trưởng xác nhận để đánh)".
  * Mỗi tầng 3 ải: đi tới cai ngục -> C:14-08 ``u16 ải`` -> S:0b-fa vào trận ngay, không có hộp thoại. Chạm sai thứ tự thì
    server chỉ trả S:14-08 ``00``, không vào trận. Riêng ải 2 tầng 18 trong capture là bấm NPC: C:20-02 ``08`` +
    C:14-01 ``u16 2`` (cũng vào trận ngay).
  * Thắng: trước S:0b-00 có chữ "Qua ải 1/3! Đi tiếp tới <tên>"; ải 3: "Qua tầng n! Thưởng lần đầu lượt này: …" + "Đang
    đưa xuống tầng n+1…", ~1,5 giây sau server tự đưa sang map kế. Tầng 18: "Chinh phục Địa Ngục 18 tầng!", đứng yên.
  * Bấm lại Diêm La Vương sau khi thắng: hộp thoại "Lượt này đã nhận thưởng tầng này (đánh lại vẫn được EXP)", nút
    Khiêu chiến ``/นรก สู้ 3`` / Xem thưởng ``/นรก รางวัล`` / Về thành ``/นรก ออก``. Lần đánh lại trong capture là người chơi
    bấm nhầm: bot chỉ hạ Diêm La Vương 1 lần, không bao giờ bấm Khiêu chiến ở Diêm La Vương.
  * Capture không thua trận nào: không có câu "Qua …" sau trận = thua -> đánh lại đúng ải đang thua, kể cả Diêm La Vương
    (theo giới hạn thua). Bị đưa ra ngoài thì vào lại rồi đánh tiếp.
  * Wiki: tiến độ giữ cả ngày -> vào lại thì theo map + tên cai ngục server báo để đánh tiếp đúng ải. Nếu server đưa về
    tầng đã qua (hộp thoại "đã nhận thưởng", tầng 1–17) thì bấm Khiêu chiến để đi tiếp xuống tầng lúc nãy ra
    (chưa có capture đoạn này).
"""
from __future__ import annotations

import math
import re
import struct
import time

from .legend_events import _Ctx, _base, _finish, _human, _lost, _stages, _too_many, _won, menu_buttons
from .legend_smartai import fight_label

TOTAL = 18


class Tower:
    """Dữ liệu riêng của 1 tháp 18 tầng (Địa Ngục ở file này, Thiên Đường ở legend_heaven.py)."""

    def __init__(self, mode, title, icon, act, base, out, fight, guards, routes, exit_npc=3, npc_stages=(),
                 ends=()):
        self.mode, self.title, self.icon = mode, title, icon
        self.act = act                           # thân C:4d-03
        self.base = base                         # tầng n = map base + n
        self.out, self.fight = out, fight        # lệnh chat Về thành / Khiêu chiến (không kèm số ải)
        self.guards, self.routes = guards, routes
        self.exit_npc = exit_npc                 # NPC tầng 18 bấm để mở hộp thoại Về thành
        self.npc_stages = npc_stages             # (tầng, ải) phải bấm NPC thay vì chạm
        self.ends = ends                         # chỗ đứng khi chạm thần canh 3 từng tầng

    def touch(self, floor, stage):
        """Chỗ nhân vật đứng lúc game báo chạm vùng thần canh (C:14-08) trong capture đi tay. Ải 1, 2 = điểm đầu của
        đường sang ải kế; ải phải bấm NPC -> None."""
        if (floor, stage) in self.npc_stages:
            return None
        return self.routes[floor - 1][stage][0] if stage < 3 else self.ends[floor - 1]

    def vpn_route(self, floor, stage, route, pos=None):
        """Game thật: đường đã ghi dừng trước vùng thần canh tới ~90 px -> nối tới chỗ chạm + 40 px, bước vào là game tự
        báo chạm. Dừng ngoài vùng (tới 22/12) thì phải đợi bot tự gửi, rồi lúc đi ải sau lại vướng đúng vùng này."""
        t = self.touch(floor, stage)
        if t is None:
            return route
        if math.dist(route[-1], t) > 150:        # Thiên Đường tầng 18 ải 1: đoạn đi tay không dẫn tới vùng
            route = []
        q = route[-2] if len(route) > 1 and math.dist(route[-1], t) < 5 else route[-1] if route else pos or t
        n = math.dist(q, t)
        over = [(int(t[0] + (t[0] - q[0]) * 40 / n), int(t[1] + (t[1] - q[1]) * 40 / n))] if n else []
        return list(route) + [t] + over

    def floor_of(self, scene):
        """Map -> tầng 1..18, ngoài tháp = None."""
        return scene - self.base if scene is not None and self.base < scene <= self.base + TOTAL else None


# Tên 3 cai ngục mỗi tầng (chữ "<tên> chặn đường xuống tầng tiếp theo!")
GUARDS = [
    ("Bạch Khô Lâu", "Cương Thi", "Cốt Yêu Nữ"),
    ("Huyết Nha Quỷ", "Đãng Du Hồn", "Trủng Giác Quỷ"),
    ("Zombie", "Quỷ Hút Máu", "Thiết Diện Quỷ"),
    ("Nữ Bạt", "Thủy Quỷ", "Quỷ Quan"),
    ("Khô Cốt Nam", "Đẩu Bồng Ma", "Tà Ảnh Quỷ Sứ"),
    ("Minh Quỷ", "Minh Sai", "Ngưu Đầu"),
    ("Phiêu Hỏa Quỷ", "Cửu Vĩ Hồ", "Tu La Yêu Tướng"),
    ("Bạo Phá Tà Quỷ", "Kinh", "Tu La Yêu Tướng"),
    ("Minh Sai", "Minh Hà B.Vương", "Tu La Ma Quân"),
    ("Quỷ Hắc Hổ", "Khốn", "Bạch Vô Thường"),
    ("Mèo Đêm", "Miên", "Hắc Vô Thường"),
    ("Cương Hoạt Nhân", "Minh Sai", "Phán Quan"),
    ("Nhiễu Tâm Ma", "Hoang Thần", "Âm Ti Tham Quan"),
    ("Nhiếp Tâm Ma", "Tai Thần", "Cứu Thục Quan"),
    ("Quỷ Tâm Ma", "Cửu Âm Mị Cơ", "Thục Ác Đảo Chủ"),
    ("Đảo Tâm Ma", "Quỷ Diện Tả Từ", "Yêu Quỷ Vương"),
    ("Huyễn Tâm Ma", "Yêu Miêu Tử", "Cửu Âm Mị Cơ"),
    ("Minh Sai", "Cứu Thục Quan", "Diêm La Vương"),
]

# Đường đi tới cai ngục 1 / 2 / 3 của từng tầng (C:06-01 trong capture; bỏ đoạn đi lạc ở tầng 16 và 18)
ROUTES = [
    (  # tầng 1
        [(716, 240)],
        [(633, 253), (630, 254), (549, 272), (471, 318), (411, 382), (355, 450), (308, 524)],
        [(294, 540), (292, 543), (240, 618), (202, 698), (225, 785), (291, 847), (366, 900), (439, 955), (509, 1014)],
    ),
    (  # tầng 2
        [(716, 239)],
        [(629, 248), (627, 251), (561, 313), (487, 366), (416, 424), (348, 485), (288, 554)],
        [(286, 557), (284, 560), (239, 639), (282, 715), (304, 801), (353, 877), (424, 934), (495, 992)],
    ),
    (  # tầng 3
        [(716, 240), (640, 286)],
        [(617, 298), (614, 299), (534, 343), (463, 401), (394, 461), (335, 529)],
        [(316, 557), (314, 559), (254, 628), (246, 715), (272, 801), (359, 824), (433, 877), (498, 941), (549, 1016)],
    ),
    (  # tầng 4
        [(717, 242), (643, 288)],
        [(621, 294), (618, 295), (535, 332), (460, 384), (390, 443), (327, 509)],
        [(302, 549), (301, 553), (265, 636), (249, 726), (295, 799), (368, 853), (424, 925), (474, 1001)],
    ),
    (  # tầng 5
        [(716, 241), (631, 273)],
        [(631, 273), (628, 275), (551, 325), (477, 378), (460, 391), (457, 394), (404, 468)],
        [(355, 541), (352, 543), (294, 613), (261, 698), (257, 787), (306, 864), (369, 930), (439, 982)],
    ),
    (  # tầng 6
        [(716, 241), (640, 287)],
        [(631, 292), (627, 293), (544, 330), (469, 382), (398, 440), (331, 502)],
        [(285, 548), (284, 552), (240, 632), (242, 721), (279, 804), (351, 859), (420, 918), (478, 989)],
    ),
    (  # tầng 7
        [(716, 240)],
        [(635, 262), (632, 263), (554, 310), (479, 363), (410, 423), (341, 483)],
        [(287, 550), (285, 553), (235, 629), (233, 715), (299, 778), (347, 855), (407, 923), (472, 987)],
    ),
    (  # tầng 8
        [(716, 240), (641, 287)],
        [(622, 297), (618, 298), (535, 336), (459, 387), (389, 445), (324, 509)],
        [(281, 559), (280, 562), (257, 650), (269, 740), (292, 828), (354, 894), (418, 959), (476, 1029)],
    ),
    (  # tầng 9
        [(717, 242), (643, 288)],
        [(639, 289), (635, 290), (554, 331), (480, 384), (410, 443), (355, 515)],
        [(336, 542), (334, 545), (286, 623), (245, 704), (271, 787), (345, 840), (406, 907), (457, 983)],
    ),
    (  # tầng 10
        [(718, 243), (647, 289)],
        [(615, 295), (611, 297), (534, 345), (463, 402), (398, 466), (335, 532)],
        [(326, 544), (323, 546), (262, 613), (243, 701), (275, 786), (327, 861), (381, 935), (445, 999)],
    ),
    (  # tầng 11
        [(716, 241), (631, 273)],
        [(617, 279), (614, 280), (539, 333), (472, 395), (409, 461), (351, 531)],
        [(332, 553), (330, 556), (285, 635), (267, 724), (277, 814), (334, 885), (388, 958), (448, 1026)],
    ),
    (  # tầng 12
        [(716, 240), (631, 272)],
        [(625, 275), (621, 276), (543, 321), (470, 377), (402, 438), (345, 509)],
        [(332, 547), (330, 550), (303, 636), (291, 721), (275, 810), (303, 887), (363, 956), (426, 1021)],
    ),
    (  # tầng 13
        [(716, 241), (643, 288)],
        [(633, 293), (630, 294), (547, 331), (480, 392), (419, 461), (364, 533)],
        [(354, 545), (352, 547), (308, 626), (272, 710), (316, 787), (363, 864), (402, 947)],
    ),
    (  # tầng 14
        [(716, 240), (631, 273)],
        [(631, 273), (628, 274), (560, 335), (500, 404), (431, 463), (359, 519)],
        [(334, 545), (332, 548), (297, 632), (269, 719), (294, 806), (337, 886), (387, 962), (460, 1017)],
    ),
    (  # tầng 15
        [(717, 242), (643, 288)],
        [(629, 294), (626, 295), (547, 341), (482, 405), (413, 464), (342, 522)],
        [(324, 540), (322, 543), (289, 627), (281, 718), (317, 801), (361, 881), (415, 953), (485, 1011)],
    ),
    (  # tầng 16
        [(717, 242), (643, 288), (570, 305)],
        [(585, 290), (583, 292), (527, 364), (478, 441), (412, 504)],
        [(368, 542), (367, 546), (331, 629), (298, 696), (329, 778), (363, 863), (413, 938), (468, 1011)],
    ),
    (  # tầng 17
        [(717, 242), (643, 288)],
        [(636, 291), (633, 293), (567, 355), (506, 423), (439, 486)],
        [(378, 543), (375, 545), (327, 623), (282, 702), (278, 791), (323, 870), (375, 945), (437, 1012)],
    ),
    (  # tầng 18
        [(879, 856), (875, 765)],
        [(873, 732), (874, 728), (898, 640), (916, 555), (956, 487), (926, 412), (861, 375), (771, 381), (699, 369)],
        [(695, 369), (614, 340)],
    ),
]

# Chỗ đứng lúc chạm cai ngục 3 của từng tầng (C:06-01 đầu tiên sau trận)
ENDS = [(520, 1023), (534, 1030), (566, 1039), (497, 1034), (487, 1021), (505, 1023),
        (512, 1030), (478, 1032), (486, 1030), (482, 1035), (454, 1031), (440, 1033),
        (441, 1021), (478, 1030), (505, 1032), (479, 1026), (459, 1030), (546, 314)]

_GO = r"(?:Địa Ngục|Thang Thiên) tầng %s: đi tới chạm (.+?) (?:cai ngục|thần canh)"
_NEXT = re.compile(r"[Qq]ua ải (\d)/3!")
_FLOOR = re.compile(r"[Qq]ua tầng (\d+)!")


HELL = Tower("dianguc", "18 Tầng Địa Ngục", "🔥", b"\x07\x01", 60910, "/นรก ออก", "/นรก สู้", GUARDS, ROUTES,
             npc_stages=((18, 2),), ends=ENDS)


def parse_sys(pkt):
    """Chữ hệ thống S:02-00: ``10 byte, L(tên kênh UTF-8), L(chữ UTF-16LE)`` -> chữ hoặc ""."""
    if len(pkt) < 21 or pkt[6] != 0x02 or pkt[7] != 0x00:
        return ""
    b = bytes(pkt[9:])
    o = 11 + b[10]
    if o >= len(b):
        return ""
    raw = b[o + 1:o + 1 + b[o]]
    return raw[:len(raw) & ~1].decode("utf-16-le", "replace").strip("\x00 ")


class _Sys:
    """Giữ chữ hệ thống S:02-00 kèm giờ nhận."""

    def __init__(self, c):
        self.c = c
        self.msgs = []
        c.listeners.append(self._on)

    def detach(self):
        try:
            self.c.listeners.remove(self._on)
        except ValueError:
            pass

    def _on(self, pkt):
        if pkt[6] == 0x02 and pkt[7] == 0x00:
            s = parse_sys(pkt)
            if s:
                self.msgs.append((time.time(), s))
                del self.msgs[:-80]

    def find(self, since, *pats):
        for t, s in reversed(list(self.msgs)):
            if t >= since:
                for p in pats:
                    m = p.search(s)
                    if m:
                        return m
        return None

    def wait(self, since, timeout, *pats):
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            m = self.find(since, *pats)
            if m:
                return m
            time.sleep(0.05)
        return self.find(since, *pats)

    def last(self, since):
        """Câu server gần nhất, bỏ tin toàn server (có thẻ màu) — để báo lý do khi lệnh không ăn."""
        return next((s for t, s in reversed(list(self.msgs)) if t >= since and "<color" not in s), "")


def run_dianguc(client, **kw):
    """🔥 18 Tầng Địa Ngục, xem ``run_tower``."""
    return run_tower(HELL, client, **kw)


def run_tower(tw, client, max_losses=3, smart=True, log=print, should_stop=lambda: False, state=None, sleep=time.sleep):
    """Đi tháp 18 tầng từ tầng server đưa tới cho tới khi hạ boss tầng 18 (1 lần), rồi về thành; thua thì đánh
    lại ải đang thua. Chạy ở tab đội trưởng (đội lập sẵn ở 👥 Tổ đội) hoặc đi 1 mình."""
    st = state if state is not None else {}
    title, floor_of, last = tw.title, tw.floor_of, tw.guards[-1][-1]
    _base(st, tw.mode, title, max_losses)
    _stages(st, TOTAL, "Tầng %d")
    ctx = _Ctx(client, st, smart, log, should_stop, sleep)
    w = ctx.w
    say = _Sys(client)
    is_menu = (lambda k, s: s.startswith("\x01M") and ("cai ngục" in s or "thần canh" in s))

    def here():
        return floor_of(getattr(client, "scene", None))

    def why(since):
        s = say.last(since) or w.reply(since)
        return (" — server: " + s[:140]) if s else ""

    def entered():
        """Vừa sang map: client chỉ báo C:0c-01 (VPN: game tự gửi)."""
        if not ctx.vpn:
            sleep(_human(0.6, 1.1))
            client.send(0x0C, 0x01)

    def stage_from(since, floor, timeout):
        """Ải đang phải đánh theo tên cai ngục server báo lúc tới tầng; không có chữ -> None."""
        m = say.wait(since, timeout, re.compile(_GO % floor))
        if m and m.group(1).strip() in tw.guards[floor - 1]:
            return tw.guards[floor - 1].index(m.group(1).strip()) + 1
        return None

    def click_npc(stage):
        client.send(0x20, 0x02, b"\x08")
        client.send(0x14, 0x01, struct.pack("<H", stage))

    def challenge(floor, stage, route, by_npc):
        """Đi tới cai ngục rồi chạm / bấm. -> "fight", hộp thoại (chữ, nút) hoặc None (server không cho đánh)."""
        n0 = ctx.fighter.battles
        t0 = time.time()
        fighting = (lambda: ctx.battle or ctx.fighter.battles > n0)
        ctx.walk(tw.vpn_route(floor, stage, route, getattr(client, "pos", None)) if ctx.vpn else route, warped=fighting)
        if fighting():
            return "fight"
        if should_stop() or not client.alive:
            return None
        if ctx.vpn and not by_npc and ctx.wait_start(n0, 0.6):   # game đi vào vùng cai ngục thì tự gửi C:14-08
            return "fight"

        def answer(timeout):
            end = time.time() + timeout
            while time.time() < end and client.alive:
                if fighting():
                    return "fight"
                s = w.find(t0, is_menu)
                if s is not None:
                    return menu_buttons(s)
                time.sleep(0.05)
            return None

        if not by_npc:
            client.send(0x14, 0x08, struct.pack("<H", stage))
            a = answer(4.0)
            if a is not None:
                return a
        click_npc(stage)
        return answer(5.0)

    def leave():
        """Về thành như capture: bấm NPC tầng 18 mở hộp thoại rồi bấm nút Về thành."""
        sleep(_human(2.0, 4.0))
        t0 = time.time()
        click_npc(tw.exit_npc)
        mb = menu_buttons(w.wait_msg(t0, is_menu, 4.0) or "")
        sleep(_human(0.8, 1.8))
        ctx.say(next((cmd for _lab, cmd in (mb[1] if mb else []) if cmd == tw.out), tw.out))
        if ctx.wait_scene(lambda s: floor_of(s) is None, 8.0):
            ctx.after_map()
            log("🏠 Đã về thành")
        else:
            log("⚠️ Chưa về thành được — bấm NPC tầng 18 › Về thành trong game")

    try:
        t_map = time.time()
        if here() is None:
            st["state"] = "Đang vào " + title
            log("🚶 Vào %s…" % title)
            err = ctx.activity(tw.act, lambda s: floor_of(s) is not None, title)
            if err:
                return _finish(ctx, st, title, "dừng: " + err + ("" if "server:" in err else why(t_map)))
        log("%s %s · %s · thua tối đa %s" % (tw.icon, title, fight_label(client, ctx.fighter.smart),
                                              max_losses or "∞"))
        replay = False               # đang đi lại tầng đã nhận thưởng để xuống tầng lúc nãy ra
        floor = None                 # tầng đang đánh; stage = ải 1..3
        stage, known, retry, resumed, reenter, skipped = 1, False, False, True, 0, 0
        while not should_stop():
            if not client.alive:
                return _finish(ctx, st, title, "mất kết nối")
            if _too_many(st):
                return _finish(ctx, st, title, "dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
            f = here()
            if f is None:                                  # thua bị đưa ra ngoài: vào lại (tiến độ giữ cả ngày)
                if reenter >= 2:
                    return _finish(ctx, st, title, "dừng: đã ra khỏi %s (map %s)" % (
                        title, getattr(client, "scene", None)))
                reenter += 1
                log("↩️ Đang ở ngoài %s — vào lại" % title)
                sleep(_human(1.5, 3.0))
                t_map = time.time()
                err = ctx.activity(tw.act, lambda s: floor_of(s) is not None, title)
                if err:
                    return _finish(ctx, st, title, "dừng: " + err + ("" if "server:" in err else why(t_map)))
                floor, resumed = None, True
                continue
            if f != floor:
                floor, retry, skipped = f, False, 0
                for i in range(1, f):
                    st["stages"][i]["done"] = 1
                stage = stage_from(t_map, f, 3.0)
                known = stage is not None
                stage = stage or 1
                sleep(_human(0.8, 1.8))
            name = tw.guards[floor - 1][stage - 1]
            boss = floor == TOTAL and stage == 3
            st["current"] = st["floor"] = floor
            st["state"] = "Tầng %d/18 · ải %d/3 · %s" % (floor, stage, name)
            paths = tw.routes[floor - 1]
            if retry and not ctx.vpn:                      # VPN: đi từ điểm gần chỗ đang đứng nhất
                route = paths[stage - 1][-2:]
            elif resumed and stage > 1:
                route = [p for r in paths[:stage] for p in r]
            else:
                route = paths[stage - 1]
            # Boss tầng 18 khi vào lại giữa chừng / đánh lại sau khi thua: bấm NPC, đã hạ rồi thì server chỉ mở hộp thoại
            # chứ không vào trận -> không hạ lần 2.
            by_npc = (boss and (resumed or retry or replay)) or (floor, stage) in tw.npc_stages
            t0 = time.time()
            ctx.d.turns = 0
            again = False
            r = challenge(floor, stage, route, by_npc)
            if r is None:
                if should_stop():
                    break
                if not client.alive:
                    return _finish(ctx, st, title, "mất kết nối")
                if resumed and not known and stage < 3 and skipped < 2:   # vào giữa tầng, không rõ ải nào: thử ải kế
                    skipped += 1
                    stage += 1
                    continue
                return _finish(ctx, st, title, "dừng: tầng %d ải %d (%s) không vào được trận%s (phải là đội trưởng / đi "
                                               "1 mình)" % (floor, stage, name, why(t0)))
            if r != "fight":                               # hộp thoại "đã nhận thưởng"
                if boss:
                    st["stages"][TOTAL]["done"] = 1
                    leave()
                    return _finish(ctx, st, title, "XONG — %s đã hạ rồi, không đánh lại" % last)
                if not known and stage < 3 and "đã nhận thưởng" not in r[0]:   # tầng này còn dở, ải này qua rồi
                    stage += 1
                    continue
                cmd = next((c for _lab, c in r[1] if c.startswith(tw.fight)), "")
                n0 = ctx.fighter.battles
                log("↪️ Tầng %d ải %d · %s đã qua rồi — đánh để đi tiếp xuống tầng lúc nãy ra" % (floor, stage, name))
                sleep(_human(0.8, 1.8))
                if cmd:
                    ctx.say(cmd)
                if not cmd or not ctx.wait_start(n0, 6.0):
                    return _finish(ctx, st, title, "dừng: tầng %d ải %d (%s) đã qua mà không đi tiếp được%s" % (
                        floor, stage, name, why(t0)))
                replay = again = True
            reenter = 0
            log("⚔️ Tầng %d/18 · ải %d/3 · %s" % (floor, stage, name))
            if not ctx.wait_end():
                return _finish(ctx, st, title, "mất kết nối" if not client.alive else
                               "quá lâu chưa xong tầng %d ải %d" % (floor, stage))
            secs = int(time.time() - t0)
            m = say.wait(t0, 4.0, _NEXT, _FLOOR)           # chữ "Qua …" tới trước S:0b-00
            won = bool(m) and int(m.group(1)) == (floor if m.re is _FLOOR else stage)
            if again and m is None:                        # chưa biết câu server khi đánh lại ải đã qua: theo máu 2 bên
                won = ctx.fighter.result == "won"
            if not won:
                _lost(ctx, st, floor)
                log("💀 THUA tầng %d ải %d · %s (%d lượt, %ds) — thua %d/%s" % (
                    floor, stage, name, ctx.d.turns, secs, st["losses"], st["max_losses"] or "∞"))
                retry = True
                ctx.wait_scene(lambda s: floor_of(s) != floor, 3.0)
                sleep(_human(2.0, 4.0))
                continue
            _won(ctx, st, floor, secs)
            st["stages"][floor]["done"] = 1 if stage == 3 else 0
            retry, resumed = False, False
            log("✅ QUA tầng %d ải %d/3 · %s (%d lượt, %ds)" % (floor, stage, name, ctx.d.turns, secs))
            if boss:
                leave()
                return _finish(ctx, st, title, "XONG — đã hạ %s, qua đủ 18 tầng" % last)
            if stage < 3:
                stage += 1
                sleep(_human(0.8, 2.0))
                continue
            t_map = time.time() - 1.0
            if not ctx.wait_scene(lambda s: floor_of(s) != floor, 12.0):
                return _finish(ctx, st, title, "dừng: qua tầng %d nhưng server không đưa xuống tầng kế%s" % (
                    floor, why(t0)))
            entered()
        return _finish(ctx, st, title, "dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return _finish(ctx, st, title, "lỗi: %s" % e)
    finally:
        say.detach()
        ctx.detach()
