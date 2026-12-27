"""TS Legend: 2K (Tháp Nhị Kiều) — cùng tuyến đường + logic với TS Realm (realm/tower2k.py), chạy trên kết nối
TS Legend của tab (legend_session, đăng nhập LS-token).

Không viết lại phần leo tháp: ``LegendTower`` là lớp vỏ quanh ``LegendClient`` có đúng các thuộc tính / hàm mà
realm/tower2k.py dùng trên GameClient của ts_bot (current_map, pos, state.in_battle, send, move_to, _enter_gate,
_event_gate, party_members, entity_names, …) nên ``tower2k.Climb`` / ``Gather`` / ``enter_tower`` / ``talk_npc`` /
``stash_all_pets`` / ``close_dialog`` / ``dialog_until_battle`` / ``prepare_round`` chạy y nguyên. Đánh trận:
``fight_one`` (thay ``floor_crawl._fight_one`` của ts_bot) + ``legend_smartai.Fighter`` (AUTO thông minh hoặc
đánh thường).

Gói TS Legend trùng họ TS Online với TS Realm (khung ``op sub 00 | thân`` = ``op`` + ``sub u16``), đối chiếu
Common/protocal.lua + Logic/*.lua của client H5 (số thập phân như Realm, hex trong ngoặc):
  * Vào tháp: C:077-003 (4d-03) ``u16 hoạt động`` — ActivityInfo_C.dat: hoạt động 1 = 搶救二喬 (kind 30, cấp 15),
    trùng Realm ``03 00 01 00`` -> S:077-003 ``u8 kq`` -> dịch chuyển tới sảnh 12921.
  * Mình đổi map: S:007-000 (07-00) / S:012-000 (0c-00) ``i64 roleId, u16 scene, u16 x, u16 y`` -> C:012-001 (0c-01).
  * Người chơi: S:003-000 (03-00) PlayerAppear (Role.PlayerAppear): scene ở thân[19:21], tên L(1) ở thân[44] (UTF-8).
  * Đội: C:013-007 (0d-07) ``i64`` mời; S:013-009 (0d-09) ``i64`` lời mời tới mình -> C:013-008 (0d-08) ``01, i64``;
    S:013-005 (0d-05) ``i64 đội trưởng, i64 người vào``; S:013-006 (0d-06) n x {``i64 đội trưởng, u8 n, n x i64``};
    S:013-004 (0d-04) ``i64`` rời đội; S:013-014 (0d-0e) đổi đội trưởng; C:013-004 ``i64 đội trưởng`` rời đội.
  * Sự kiện / thoại: C:020-008 (14-08) ``u16 idx``; S:020-001..006 (14-01..06) ``kq, u16 nhóm, u8 thứ tự, u8 kiểu``
    (kiểu 3 vào trận, 5 chờ cả đội, 6 hỏi); C:020-006 (14-06) đi tiếp; C:020-009 (14-09) ``u8`` trả lời;
    S:020-008 (14-08) hết sự kiện; S:020-041 (14-29) ``u8`` thông báo 2K. NPC: C:032-002 (20-02) ``08`` + C:020-001.
  * Võ tướng: S:015-008 (0f-08) mang theo; C:015-010 (0f-0a) ``u8 ô`` cất xe ngựa; S:015-002 (0f-02) bỏ 1 con;
    C:019-002 (13-02) thu võ tướng đi theo.
"""
from __future__ import annotations

import math
import struct
import threading
import time

from . import legend_smartai as AI
from . import tower2k as tk

ACTIVITY_2K = 1                 # ActivityInfo_C.dat: id 1 = Nhị Kiều / 搶救二喬 (kind 30 JudgmentTower)
ENTER_WAIT = 25.0
IDLE_SCALE = 1.0                # test đặt nhỏ để khỏi chờ thật (chờ hết trận / hết thoại)
HARD_DIALOG = (3,)              # kiểu trang thoại = vào trận: thành viên không bấm tiếp
RESCAN_GAP = 20.0               # giây: chưa thấy người cần mời thì xin lại danh sách người chơi trên map
MAX_CARRY = 4                   # Role.maxFollowNpc: tối đa 4 võ tướng mang theo
TEAM_INVITE = {1: "đã đồng ý vào đội", 2: "từ chối lời mời", 3: "không phản hồi lời mời"}
TEAM_MSG = {                    # S:013-013 (TextData 40142/40143/40322/30152/30153/20388/20755)
    1: "đội bên kia đã đủ người", 2: "đội mình đã đủ người", 3: "người đó đang bận (đang trong sự kiện)",
    4: "khác tầng tháp: tầng của bạn thấp hơn đội", 5: "khác tầng tháp: người đó ở tầng cao hơn đội",
    6: "đội đã giải tán", 7: "mình đang trong tổ đội phó bản", 8: "người đó đang trong tổ đội phó bản",
}
MSG_2K = {1: "chưa tới giờ / không vào được tháp", 2: "tháp 2K đã mở", 3: "tháp 2K đã đóng"}


def direction(a, b):
    from .legend_team import direction as d
    return d(a, b)


class _State:
    """``client.state`` của ts_bot ở mức tower2k cần."""

    def __init__(self, owner):
        self._o = owner
        self.quest_mode = False
        self.realm_mode = None
        self.char = None
        self.pet = None
        self.active_pet_id = 0

    @property
    def in_battle(self):
        return bool(self._o.fighter.battle)


class LegendTower:
    """Lớp vỏ quanh ``LegendClient`` cho realm/tower2k.py (xem docstring module)."""

    def __init__(self, lc, label="", smart=True, member=False, log=None):
        self.lc = lc
        self._label = label or getattr(lc, "user", "") or "?"
        self.log = log or (lambda m: None)
        self.member = bool(member)
        own = getattr(lc, "tap_fighter", None)              # game 2.7 (tap_2k): dùng bộ đánh của 📡, đừng gắn thêm bộ thứ 2
        self._shared = own is not None
        self.fighter = own if own is not None else AI.Fighter(lc, smart=smart, log=lambda m: self.log("  🧠 " + m) if smart else None)
        self.state = _State(self)
        self.current_map = getattr(lc, "scene", None)
        self.pos = getattr(lc, "pos", None)
        self.char_name = getattr(lc, "char_name", None)
        self.players = {}                  # entity -> {"scene", "pos", "at"}
        self.entity_names = {}
        self._realm_names = {}
        self._tk_appear = {}
        self._tk_trace = []
        self.teams = {}                    # roleId (i64) -> roleId đội trưởng
        self.team_order = []               # thứ tự vào đội (roleId)
        self.realm_notices = []            # (seq, giờ, chữ)
        self.realm_notice_seq = 0
        self._tk_dialog_open = False
        self._tk_page_type = None
        self._tk_page_at = 0.0
        self._last_dialog_evt = 0.0
        self._genuine_end_seen = 0.0
        self._gate_choice_pending = False
        self._realm_pet_slots = []
        self._realm_pet_count = None
        self.cart = {}                     # ô xe ngựa -> (mã võ tướng, cấp) — S:015-010 / S:015-011
        self.invite_notes = {}             # entity -> (giờ, lý do server báo khi mời / vào đội)
        self._last_invited = None
        self.accept_from = set()           # i64 roleId được phép mời mình (thành viên)
        self.warps = 0
        self.act_result = None
        self.flee_mode = False
        self._team_dungeon_until = 0.0
        self._in_scene_gate = False
        self._healed_note = False
        self._lock = threading.Lock()
        lc.listeners.append(self.on_packet)

    def detach(self):
        try:
            self.lc.listeners.remove(self.on_packet)
        except ValueError:
            pass
        if not self._shared:
            self.fighter.detach()

    # ---- thuộc tính kiểu GameClient
    @property
    def running(self):
        return bool(self.lc.alive)

    @property
    def me(self):
        return self.lc.player_id

    @property
    def self_entity(self):
        return struct.pack("<q", self.me) if self.me is not None else b""

    @property
    def event_dang_mo(self):
        return self._tk_dialog_open

    @property
    def party_leader(self):
        lead = self.teams.get(self.me)
        return struct.pack("<q", lead) if lead is not None else None

    @property
    def party_members(self):
        lead = self.teams.get(self.me)
        if lead is None:
            return []
        order = [lead] + [r for r in self.team_order if r != lead and self.teams.get(r) == lead]
        return [struct.pack("<q", r) for r in order]

    def send(self, op, payload=b""):
        """Gửi kiểu ts_bot: ``payload`` = ``sub u16 | thân`` (Realm) = ``sub, 00, thân`` (Legend)."""
        payload = bytes(payload)
        self.lc.send(op, payload[0] if payload else 0, payload[2:])

    # ---- gói từ luồng đọc
    def _notice(self, text):
        if not text:
            return
        self.realm_notice_seq += 1
        self.realm_notices.append((self.realm_notice_seq, time.time(), text))
        del self.realm_notices[:-60]

    def _arrive(self, rid, scene, x, y):
        if rid == self.me:
            if scene != self.current_map:
                self.warps += 1
                self._tk_dialog_open = False
            self.current_map, self.pos = scene, (x, y)
            return
        ent = struct.pack("<q", rid)
        p = self.players.setdefault(ent, {})
        p.update(scene=scene, pos=(x, y), at=time.time())
        if scene == self.current_map:
            self._tk_appear[ent] = (scene, time.time())

    def on_packet(self, pkt):
        op, sub = pkt[6], pkt[7]
        b = pkt[9:]
        if op in (0x07, 0x0C) and sub == 0x00 and len(b) >= 14:
            rid = struct.unpack_from("<q", b)[0]
            self._arrive(rid, *struct.unpack_from("<HHH", b, 8))
        elif op == 0x03 and sub == 0x00 and len(b) >= 45:
            self._appear(b)
        elif op == 0x06 and sub == 0x01 and len(b) >= 13:
            ent = bytes(b[:8])
            if ent in self.players:
                self.players[ent]["pos"] = struct.unpack_from("<HH", b, 9)
        elif op == 0x0D:
            self._team(sub, b)
        elif op == 0x01 and sub == 0x01 and len(b) >= 8:      # S:001-001 người chơi thoát game
            self._team_remove(struct.unpack_from("<q", b)[0])
        elif op == 0x14:
            self._dialog(sub, b, pkt)
        elif op == 0x02 and sub == 0x0A:
            from .legend_lohk import parse_text
            self._notice(parse_text(pkt))
        elif op == 0x02 and sub == 0x00 and len(b) >= 12:
            try:
                o = 10
                o += 1 + b[o]
                n = b[o]
                self._notice(bytes(b[o + 1:o + 1 + n]).decode("utf-8", "replace"))
            except IndexError:
                pass
        elif op == 0x0F:
            self._pets(sub, b)
        elif op == 0x13:
            if sub in (0x01, 0x04) and len(b) >= 2:
                self.state.active_pet_id = struct.unpack_from("<H", b)[0]
            elif sub == 0x02:
                self.state.active_pet_id = 0
        elif op == 0x4D and sub == 0x03 and b:
            self.act_result = b[0]

    def _appear(self, b):
        rid = struct.unpack_from("<q", b)[0]
        scene, x, y = struct.unpack_from("<HHH", b, 19)
        n = b[44]
        name = bytes(b[45:45 + n]).decode("utf-8", "replace").replace("\ufeff", "").strip()
        ent = struct.pack("<q", rid)
        if name:
            self.entity_names.setdefault(ent, set()).add(name)
            self._realm_names[ent] = name
            if rid == self.me:
                self.char_name = name
        self._arrive(rid, scene, x, y)
        if rid != self.me and scene == self.current_map:
            self._tk_appear[ent] = (scene, time.time())

    def _team(self, sub, b):
        if sub == 0x05 and len(b) >= 16:
            lead, rid = struct.unpack_from("<qq", b)
            for r in (lead, rid):
                if r not in self.team_order:
                    self.team_order.append(r)
            self.teams[lead] = lead
            self.teams[rid] = lead
        elif sub == 0x06:
            o = 0
            while len(b) - o >= 9:
                lead, n = struct.unpack_from("<qB", b, o)
                o += 9
                self.teams[lead] = lead
                if lead not in self.team_order:
                    self.team_order.append(lead)
                for _ in range(n):
                    if len(b) - o < 8:
                        break
                    r = struct.unpack_from("<q", b, o)[0]
                    o += 8
                    self.teams[r] = lead
                    if r not in self.team_order:
                        self.team_order.append(r)
        elif sub == 0x04 and len(b) >= 8:
            self._team_remove(struct.unpack_from("<q", b)[0])
        elif sub == 0x0A and len(b) >= 2:                   # S:013-010 kết quả lời mời: 1 đồng ý, 2 từ chối, 3 im
            res, n = b[0], b[1]
            name = bytes(b[2:2 + n]).decode("utf-8", "replace").strip()
            ent = tk.find_entity(self, name) or self._last_invited
            why = TEAM_INVITE.get(res, "kết quả mời %d" % res)
            if ent is not None and res != 1:
                self.invite_notes[bytes(ent)] = (time.time(), why)
            self.log("[%s] 2K: %s %s" % (self._label, name or "?", why))
        elif sub == 0x0D and b:                             # S:013-013 thông báo tổ đội
            why = TEAM_MSG.get(b[0])
            if why:
                if self._last_invited is not None:
                    self.invite_notes[bytes(self._last_invited)] = (time.time(), why)
                self.log("[%s] 2K: server báo \"%s\"" % (self._label, why))
        elif sub == 0x0E and len(b) >= 8:
            lead = struct.unpack_from("<q", b)[0]
            old = self.teams.get(lead)
            rest = [struct.unpack_from("<q", b, 8 + 8 * i)[0] for i in range((len(b) - 8) // 8)]
            for r in [r for r, l in self.teams.items() if l in (old, lead)]:
                self.teams.pop(r, None)
            for r in [lead] + rest:
                self.teams[r] = lead
            self.team_order = [lead] + [r for r in self.team_order if r in rest] + [r for r in rest if r not in self.team_order]
        elif sub == 0x09 and len(b) >= 8:
            rid = struct.unpack_from("<q", b)[0]
            if rid in self.accept_from:
                self.log("[%s] 2K: nhận lời mời vào đội của %s" % (self._label, self._realm_names.get(
                    struct.pack("<q", rid), rid)))
                self.lc.send(0x0D, 0x08, b"\x01" + struct.pack("<q", rid))

    def _team_remove(self, rid):
        """Như Team.RemoveMember của client: đội trưởng rời = giải tán; đội chỉ còn đội trưởng = giải tán."""
        lead = self.teams.get(rid)
        if lead is None:
            return
        if lead == rid:
            for r in [r for r, l in self.teams.items() if l == rid]:
                self.teams.pop(r, None)
        else:
            self.teams.pop(rid, None)
            if not any(l == lead and r != lead for r, l in self.teams.items()):
                self.teams.pop(lead, None)
        self.team_order = [r for r in self.team_order if r in self.teams]

    def invite_note(self, ent):
        """Lý do server vừa báo cho lần mời ``ent`` (≤ 2 phút) — hiện trên app cạnh tên."""
        got = self.invite_notes.get(bytes(ent)) if ent else None
        if got and time.time() - got[0] < 120:
            return got[1]
        return None

    def _dialog(self, sub, b, pkt):
        if self.current_map not in tk.tower_scenes() and not self.member:
            return
        self._tk_trace.append((time.time(), bytes(pkt[7:31]).hex()))
        del self._tk_trace[:-24]
        if sub in (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x10, 0x0D):
            self._last_dialog_evt = time.time()
            if 0x01 <= sub <= 0x06 and len(b) >= 5:
                self._tk_page_type = b[4]
                self._tk_page_at = time.time()
                self._tk_dialog_open = True
                if b[4] == 6:
                    self._gate_choice_pending = True
                if self.member and b[4] not in HARD_DIALOG:
                    threading.Timer(0.6, self._member_next).start()
            elif sub == 0x0D:
                self._tk_dialog_open = False
        elif sub == 0x08:
            self._tk_dialog_open = False
            if b and b[0] in (0x03, 0x04):
                self._genuine_end_seen = time.time()
        elif sub == 0x07:
            self._tk_dialog_open = False
        elif sub == 0x11:
            self._gate_choice_pending = True
            self._last_dialog_evt = time.time()
        elif sub == 0x29 and b:
            self._notice("2K: %s" % MSG_2K.get(b[0], "thông báo kiểu %d" % b[0]))

    def _member_next(self):
        if self.lc.alive and self._tk_dialog_open and not self.fighter.battle:
            try:
                self.lc.send(0x14, 0x06)
            except OSError:
                pass

    def _pets(self, sub, b):
        if sub == 0x08 and b:
            got = AI.parse_pets(b)
            self._realm_pet_count = b[0]
            self._realm_pet_slots = [(p["slot"], p["npc"]) for p in got] if got or b[0] == 0 else \
                self._realm_pet_slots
        elif sub == 0x02 and len(b) >= 9 and struct.unpack_from("<q", b)[0] == self.me:
            slot = b[8]
            self._realm_pet_slots = [(s, p) for s, p in self._realm_pet_slots if s != slot]
            self._realm_pet_count = len(self._realm_pet_slots)
        elif sub == 0x0A:                                   # S:015-010 xe ngựa: n x {ô, u16 mã, u8 cấp, u32 hp, L tên}
            o = 0
            while len(b) - o >= 9:
                slot, nid, lv = struct.unpack_from("<BHB", b, o)
                o += 8
                n = b[o]
                o += 1 + n
                self.cart[slot] = (nid, lv)
        elif sub == 0x0B and b:                             # S:015-011 bớt 1 con trong xe ngựa
            self.cart.pop(b[0], None)
        elif sub == 0x01 and len(b) >= 13 and struct.unpack_from("<q", b)[0] == self.me:
            slot, nid = b[8], struct.unpack_from("<I", b, 9)[0]
            self._realm_pet_slots = [(s, p) for s, p in self._realm_pet_slots if s != slot] + [(slot, nid)]
            self._realm_pet_count = len(self._realm_pet_slots)

    # ---- hàm kiểu GameClient
    def move_to(self, x, y):
        """Như GameClient.move_to của TS Realm: trong trận / vừa hết trận thì KHÔNG đi và không cộng vị trí (lệnh đi
        bị trận nuốt mà bot vẫn tưởng đã tới -> bước sau cắt thẳng từ chỗ sai, trông như đi xuyên tường)."""
        x, y = int(x), int(y)
        if self.fighter.battle or self.in_combat(idle_secs=1.0):
            self._wait_combat_clear(idle=1.0, cap=300.0)
            from .legend_walk import is_vpn
            q = getattr(self.lc, "pos", None) if is_vpn(self.lc) else None   # VPN: vị trí game tự gửi
            if q:
                self.pos = tuple(q)
        d = direction(self.pos, (x, y)) if self.pos else 4
        from .legend_walk import step
        step(self.lc, d, x, y)                    # VPN: nhân vật trong game tự đi tới điểm này
        self.pos = (x, y)

    def in_combat(self, idle_secs=1.5):
        return bool(self.fighter.battle) or time.time() - (self.fighter.ended_at or 0) < idle_secs

    def _wait_combat_clear(self, idle=3.0, cap=300.0):
        t0 = time.time()
        idle *= IDLE_SCALE
        while self.running and time.time() - t0 < cap:
            if not self.fighter.battle and time.time() - (self.fighter.ended_at or 0) >= idle:
                return True
            time.sleep(0.2)
        return not self.fighter.battle

    def heal_full(self, force=False):
        """TS Legend chưa có gói hồi máu ngoài trận đã kiểm chứng -> không làm gì (AI tự hồi trong trận)."""
        if not self._healed_note:
            self._healed_note = True
            self.log("[%s] 2K: TS Legend chưa hỗ trợ hồi máu ngoài trận — AUTO thông minh tự hồi trong trận"
                     % self._label)

    def scene_resume(self):
        self.lc.send(0x0C, 0x01)
        self.lc.send(0x07, 0x01)

    def invite_entity(self, ent):
        self._last_invited = bytes(ent)[:8]
        self.invite_notes.pop(self._last_invited, None)
        self.lc.send(0x0D, 0x07, bytes(ent)[:8])

    def leave_party(self, leader_entity=None):
        lead = self.teams.get(self.me)
        if leader_entity:
            lead = struct.unpack_from("<q", bytes(leader_entity))[0]
        if lead is not None:
            self.lc.send(0x0D, 0x04, struct.pack("<q", lead))

    def _entity_is_visible_on_current_scene(self, ent):
        p = self.players.get(bytes(ent))
        if p is None:
            return False, "chưa thấy"
        return p.get("scene") == self.current_map, "map %s" % p.get("scene")

    def _remember_entity_name(self, ent, name, *_a, **_k):
        self.entity_names.setdefault(bytes(ent), set()).add(name)

    def _adv_dialog_until_idle(self, min_n=3, gap=0.4, idle=1.5, max_wait=25.0):
        t0 = time.time()
        sent = 0
        idle, gap = idle * IDLE_SCALE, gap * IDLE_SCALE
        self._last_dialog_evt = time.time()
        while self.running and time.time() - t0 < max_wait:
            if self.fighter.battle:
                self._wait_combat_clear(idle=1.0, cap=600.0)
                continue
            self.send(0x14, b"\x06\x00")
            sent += 1
            time.sleep(max(0.2 * IDLE_SCALE, gap))
            if sent >= min_n and (time.time() - self._last_dialog_evt) > idle and not self._tk_dialog_open:
                break
        return sent

    def _gate(self, x, y, idx, expected_map, timeout, presses_gap=0.7):
        start = self.current_map
        if self.pos is None or math.dist(self.pos, (x, y)) > 30:
            self.move_to(x, y)
            time.sleep(0.4 if tk.STEP_GAP else 0)
        self.send(0x14, b"\x08\x00" + struct.pack("<H", int(idx)))
        t0 = time.time()
        last = 0.0
        while self.running and time.time() - t0 < timeout:
            if self.current_map is not None and self.current_map != start:
                time.sleep(0.5 if tk.STEP_GAP else 0)
                self.scene_resume()
                return expected_map is None or self.current_map == expected_map
            if self.fighter.battle:
                self._wait_combat_clear(idle=1.0, cap=300.0)
                continue
            if self._tk_dialog_open and time.time() - last >= presses_gap:
                self.send(0x14, b"\x06\x00")
                last = time.time()
            time.sleep(0.1)
        return False

    def finish_last_floor(self, steps, beaten):
        """Tầng cuối (Phượng Hoàng): đánh xong boss thì mở thoại với boss để hiện Nam Đẩu + Bắc Đẩu Tinh Quân
        (nhận quà) -> xong, đứng tại chỗ (không chọn "về thành" như TS Realm).
        Capture 2K 13/12 09:40 (tầng 12959): sau trận boss, bot TS Realm đi tới boss, gửi 032-002 + C:020-001 [idx 2]
        -> server mở bảng lựa chọn (S:020-001 loại 6) -> bot chọn mã 30 (C:020-009 1e) = về Cửa Thành 12061.
        Giờ: vẫn mở thoại boss như thế nhưng KHÔNG trả lời bảng lựa chọn bằng mã 30; bảng được để hiện trong game
        (VPN) để fen bấm dòng gọi Nam / Bắc Đẩu Tinh Quân, bot đứng tại chỗ."""
        npc = next((st for st in steps if st.get("act") == "npc"), None)
        if npc is None:
            return False
        path = npc.get("path") or []
        if path and (self.pos is None or math.dist(self.pos, tuple(path[-1])) > 60):
            tk.walk(self, path, self._stop_ev())
        if self.fighter.battle or self.in_combat(idle_secs=1.5):
            self._wait_combat_clear(idle=3.0, cap=300.0)
        try:
            from . import vpn_tap
            vpn_tap.hide_talk(False)            # cho bảng lựa chọn của boss hiện trong game
        except Exception:
            pass
        for attempt in range(3):
            prev = self._last_dialog_evt
            self._gate_choice_pending = False
            self.send(0x20, b"\x02\x00\x08")
            time.sleep(0.3)
            self.send(0x14, b"\x01\x00" + struct.pack("<H", int(npc["npc"])))
            t0 = time.time()
            while self.running and time.time() - t0 < 5.0 and self._last_dialog_evt <= prev \
                    and not self._gate_choice_pending:
                time.sleep(0.1)
            if self._last_dialog_evt > prev or self._gate_choice_pending:
                # bấm qua các trang thoại thường; tới bảng lựa chọn thì dừng, không chọn "về thành"
                t1 = time.time()
                while self.running and not self._gate_choice_pending and time.time() - t1 < 15.0:
                    if getattr(self, "event_dang_mo", False):
                        self.send(0x14, b"\x06\x00")
                        time.sleep(0.7)
                    else:
                        time.sleep(0.2)
                self.log("[%s] 2K: đã mở thoại boss tầng cuối (idx %s) — bảng lựa chọn để hiện trong game, "
                         "không chọn về thành; đứng tại chỗ" % (self._label, npc["npc"]))
                return True
            time.sleep(1.5)
        self.log("[%s] 2K: tầng cuối — boss idx %s không mở thoại (3 lần)" % (self._label, npc["npc"]))
        return False

    def _stop_ev(self):
        ev = threading.Event()
        if not self.running:
            ev.set()
        return ev

    def _enter_gate(self, x, y, idx, timeout=25.0, expected_map=None):
        return self._gate(x, y, idx, expected_map, timeout)

    def _event_gate(self, x, y, idx, dest):
        return self._gate(x, y, idx, dest, 60.0)

    def fight_one(self, idx, stop, heal=None, lost_check=None):
        """Bản TS Legend của floor_crawl._fight_one: "won" | "lost" | None (điểm này không ra trận)."""
        prev = self._last_dialog_evt
        n0 = self.fighter.battles
        self.send(0x14, b"\x08\x00" + struct.pack("<H", int(idx)))
        t0 = time.time()
        while self.running and not stop.is_set() and time.time() - t0 < 3.0:
            if self.fighter.battle or self._last_dialog_evt > prev or self.fighter.battles > n0:
                break
            time.sleep(0.1)
        else:
            return None
        until = getattr(self, "_dialog_until_battle", None)
        ok = until(cap_n=15, gap=0.7) if until else tk.dialog_until_battle(self)
        if not ok and self.fighter.battles == n0:
            self._adv_dialog_until_idle(min_n=2, gap=0.4, idle=1.2, max_wait=8.0)
            return None
        if not self.running or stop.is_set():
            return None
        self._wait_combat_clear(idle=3.0, cap=900.0)
        self._adv_dialog_until_idle(min_n=3, gap=0.5, idle=1.5, max_wait=25.0)
        res = self.fighter.result or "won"
        if res != "lost" and lost_check is not None:
            try:
                if lost_check():
                    res = "lost"
            except Exception:
                pass
        self.log("[%s] 2K: xong trận idx %d -> %s" % (self._label, idx, "THẮNG" if res == "won" else "THUA"))
        if heal is not None:
            heal()
        return res


# ---------------------------------------------------------------- chạy
def _active(t, stop):
    return t.running and not stop.is_set()


def ask_scene(t, wait=3.0):
    """Chưa biết đang ở map nào (kết nối mở trước khi theo dõi): gửi C:0c-01 rồi chờ server báo lại."""
    if t.current_map is not None:
        return t.current_map
    t.scene_resume()
    end = time.time() + wait
    while time.time() < end and t.current_map is None and t.running:
        time.sleep(0.2)
    return t.current_map


def go_lobby(t, stop, say):
    """Chọn hoạt động 2K (C:4d-03 ``01 00``) -> sảnh 12921. True nếu tới."""
    if t.fighter.battle:
        t._wait_combat_clear(idle=2.0, cap=180.0)
    t.act_result = None
    t.leave_party()
    time.sleep(0.5 if tk.STEP_GAP else 0)
    t.lc.send(0x4D, 0x03, struct.pack("<H", ACTIVITY_2K))
    end = time.time() + ENTER_WAIT
    while time.time() < end and _active(t, stop):
        if t.current_map == tk.ENTRY_MAP:
            time.sleep(0.6 if tk.STEP_GAP else 0)
            t.scene_resume()
            return True
        if t.act_result not in (None, 0, 1):
            say("2K: server từ chối vào tháp (mã %s)" % t.act_result)
            return False
        time.sleep(0.2)
    return t.current_map == tk.ENTRY_MAP


def enter(t, stop, st, say):
    """Đưa tab vào tháp: đang ở tầng nào thì leo tiếp từ đó; không thì sảnh -> cổng -> Thông Đạo 12922."""
    m = ask_scene(t)
    for _ in range(2):
        if m is not None or not _active(t, stop):
            break
        m = ask_scene(t, wait=4.0)                     # hỏi lại: chưa chắc ở ngoài tháp thì không vào sảnh
    if m is None:
        why = "chưa biết đang đứng ở map nào (server chưa báo) — không tự vào sảnh để khỏi về lại tầng 1"
        st.update(phase="stopped", state="Không vào được tháp 2K: " + why)
        say("[%s] 2K: %s. Đi một bước trong game hoặc bấm lại." % (t._label, why))
        return False
    if m in tk.tower_scenes() and m not in (tk.ENTRY_MAP, tk.EXIT_MAP):
        st.update(resume=m != tk.START_MAP, state="Tập trung tại %s" % tk.floor_label(m))
        say("[%s] 2K: đang ở %s -> tập trung và leo tiếp từ đây" % (t._label, tk.floor_label(m)))
        return True
    seq0 = t.realm_notice_seq
    say("[%s] 2K: đang ở %s (map %s, ngoài tháp) -> vào tháp từ đầu" % (
        t._label, tk.scene_name(m) if m != tk.ENTRY_MAP else "sảnh Tháp Luyện", m))
    if m != tk.ENTRY_MAP:
        st["state"] = "Chọn hoạt động Nhị Kiều"
        if not go_lobby(t, stop, say):
            said = [x for s, _, x in t.realm_notices if s > seq0]
            why = ("server báo \"%s\"" % said[-1][:160]) if said else \
                "chọn hoạt động xong vẫn ở map %s, chưa tới sảnh %s" % (t.current_map, tk.ENTRY_MAP)
            st.update(phase="stopped", state="Không vào được tháp 2K: " + why)
            say("[%s] 2K: không vào được tháp: %s" % (t._label, why))
            return False
    st["state"] = "Đi cổng vào tháp"
    if tk.enter_tower(t, stop, since_seq=seq0):
        return True
    why = getattr(t, "_tk_round_why", None) or "tới sảnh %s nhưng qua cổng vào tháp không được (đang ở %s)" % (
        tk.ENTRY_MAP, t.current_map)
    st.update(phase="stopped", state="Không vào được tháp 2K: " + why)
    say("[%s] 2K: %s" % (t._label, why))
    return False


def gather(t, g, st, go, opts, wait_people, stop, say):
    auto = opts.get("auto_start", True) is not False
    limit = float(opts.get("gather_timeout") or 0)
    t0 = time.time()
    asked = 0.0
    st["state"] = "Đang mời đội ở điểm tập trung"
    say("[%s] 2K: tập trung ở %s — chờ %s" % (t._label, tk.scene_name(t.current_map),
                                             ", ".join(m["name"] for m in g.members()) or "(đi một mình)"))
    while _active(t, stop):
        st["members"] = g.members()
        st["party_size"] = len(t.party_members) or 1
        if not wait_people:
            break
        if g.full() and auto:
            say("[%s] 2K: đủ đội -> chạy" % t._label)
            break
        if go.is_set():
            say("[%s] 2K: bấm Chạy luôn -> đi với %d người" % (t._label, len(t.party_members) or 1))
            break
        if limit and time.time() - t0 > limit:
            say("[%s] 2K: chờ quá %d giây -> đi với người đã vào" % (t._label, int(limit)))
            break
        unseen = [nm for nm in g.names if tk.find_entity(t, nm) is None]
        if unseen and time.time() - asked >= RESCAN_GAP:
            # Kết nối mở khi đã đứng sẵn trên tầng (leo tiếp) thì server không gửi lại S:003-000 của người
            # đang đứng quanh đó -> bot không biết roleId để mời. C:012-001 (đổi map xong) = xin lại danh sách.
            asked = time.time()
            say("[%s] 2K: chưa thấy %s quanh đây -> xin server danh sách người chơi trên map" % (
                t._label, ", ".join(unseen)))
            t.scene_resume()
            time.sleep(1.0 if tk.STEP_GAP else 0.01)
        g.tick()
        time.sleep(1.0 if tk.STEP_GAP else 0.01)
    st["members"] = g.members()


def take_pets_out(t, stop=None, say=print):
    """Lấy võ tướng trong xe ngựa ra (C:015-011 ``u8 ô``, con cấp cao trước) tới khi mang đủ ``MAX_CARRY``.
    -> số con đang mang theo."""
    have = len(tk.carried_pets(t))
    want = sorted(t.cart.items(), key=lambda kv: -kv[1][1])[:max(0, MAX_CARRY - have)]
    if not want:
        return have
    if t.fighter.battle:
        t._wait_combat_clear(idle=2.0, cap=120.0)
    for slot, _ in want:
        if stop is not None and stop.is_set():
            break
        t.lc.send(0x0F, 0x0B, bytes([slot & 0xFF]))
        time.sleep(0.8 if tk.STEP_GAP else 0.01)
    end = time.time() + (3.0 if tk.STEP_GAP else 0.3)
    while time.time() < end and len(tk.carried_pets(t)) < have + len(want):
        time.sleep(0.1 if tk.STEP_GAP else 0.005)
    now = len(tk.carried_pets(t))
    say("[%s] 2K: lấy %d võ tướng từ xe ngựa ra -> đang mang %d con" % (t._label, max(0, now - have), now))
    return now


def arrange_pets(t, bots, pet_mode, stop, st, say):
    """Sau khi chốt đội: ≤ 2 người -> mỗi tab bot mang tối đa võ tướng (10 ô trận - số người, chia đều = 4 con,
    đúng bằng số mang theo tối đa) nên lấy hết trong xe ngựa ra; ≥ 3 người + chọn xe ngựa -> cất hết."""
    size = len(t.party_members) or 1
    mine = [t] + [b for b in bots if b.running and b.teams.get(b.me) == t.me]
    if size <= 2:
        st["state"] = "Đội %d người -> mang tối đa võ tướng" % size
        say("[%s] 2K: đội %d người -> mỗi người ra tối đa %d võ tướng%s" % (
            t._label, size, MAX_CARRY, " (bỏ qua cất xe ngựa)" if pet_mode == "cart" else ""))
        for c in mine:
            take_pets_out(c, stop=stop, say=say)
    elif pet_mode == "cart":
        st["state"] = "Cất võ tướng vào xe ngựa"
        for c in mine:
            tk.stash_all_pets(c, stop=stop, say=say)
    st["carried"] = len(tk.carried_pets(t))


def run_leader(t, stop, st, go, opts, bots=(), say=print):
    """Đội trưởng (hoặc đi 1 mình): vào tháp, cất pet (nếu chọn), mời đội, leo hết tháp. -> (xong?, lý do)."""
    pet_mode = "cart" if opts.get("pet_mode") == "cart" else "use"
    st.update(phase="gather", state="Đi tới điểm tập trung", pet_mode=pet_mode,
              max_fails=int(opts.get("max_fails") or tk.MAX_FAILS))
    if not enter(t, stop, st, say):
        return False, st.get("state", "không vào được tháp")
    lead = t.teams.get(t.me)
    if lead is not None and lead != t.me:            # đang là thành viên đội người khác -> rời trước khi mời
        say("[%s] 2K: đang ở trong đội người khác -> rời đội để tự lập đội" % t._label)
        t.leave_party()
        time.sleep(1.0 if tk.STEP_GAP else 0)
    for b in bots:
        b.accept_from.add(t.me)
    names = [n for n in (opts.get("names") or []) if str(n or "").strip()]
    room = tk.PARTY_MAX - 1 - len(bots)
    if len(names) > room:
        say("2K: party tối đa 5 người -> bỏ bớt tên: %s" % ", ".join(names[room:]))
        names = names[:max(0, room)]
    g = tk.Gather(t, names, bots, say=say, bots_first=opts.get("invite_order") == "bots_first")
    gather(t, g, st, go, opts, bool(names or bots), stop, say)
    if not _active(t, stop):
        st.update(phase="stopped", state="Dừng lúc đang tập trung")
        return False, "dừng lúc đang tập trung"
    arrange_pets(t, bots, pet_mode, stop, st, say)
    if not _active(t, stop):
        st.update(phase="stopped", state="Dừng lúc sắp xếp võ tướng")
        return False, "dừng lúc sắp xếp võ tướng"
    st.update(phase="run", state="Bắt đầu leo")
    t.climb = tk.Climb(t, stop, heal_party=None, max_fails=st["max_fails"], status=st, say=say)
    done, why = t.climb.run()
    if done:
        say("[%s] 2K: xong lượt — đứng tại tầng cuối với Nam / Bắc Đẩu Tinh Quân (nhận quà), giữ nguyên tổ đội"
            % t._label)
    return done, why


def run_member(t, leader, stop, done, st, opts, say=print):
    """Thành viên: vào tháp (tới 12922), chờ đội trưởng mời, đi theo + tự đánh tới khi đội trưởng xong."""
    st.update(phase="member", state="Vào tháp")
    t.accept_from.add(leader.me)
    if not enter(t, stop, st, say):
        return False
    st.update(phase="member", state="Chờ đội trưởng %s mời rồi đi theo" % (leader.char_name or leader._label))
    out_since = None
    while _active(t, stop):
        if done.is_set():
            say("[%s] 2K: đội trưởng đã xong -> thành viên dừng" % t._label)
            break
        if not leader.running:
            say("[%s] 2K: đội trưởng mất kết nối -> thành viên dừng" % t._label)
            break
        lead = t.teams.get(t.me)
        if lead != leader.me:
            out_since = out_since or time.time()
            if time.time() - out_since > float(opts.get("out_grace") or 900):
                say("[%s] 2K: ngoài đội quá lâu -> thành viên dừng" % t._label)
                break
        else:
            out_since = None
            if t.current_map in tk.tower_scenes():
                st.update(state="Đi theo đội trưởng · %s" % tk.floor_label(t.current_map), scene=t.current_map)
        time.sleep(1.0 if tk.STEP_GAP else 0.01)
    st.update(phase="done", state="Đội trưởng đã xong / dừng")
    return True
