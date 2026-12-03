"""Dữ liệu cho tab "Sân đấu": diễn lại trận trực tiếp theo gói server (chỉ đọc, KHÔNG gửi gói nào).

Gắn vào ``client.battle_tracker.apply`` như ``battle_view``. Mỗi hành động (S:050-001) thành 1 sự kiện có
số thứ tự tăng dần; app gọi ``poll(since)`` vài lần mỗi giây, nhận danh sách ô hiện tại + các sự kiện mới.
Hình trong app là hình tự vẽ, không lấy từ game.
"""
from __future__ import annotations

import collections
import threading
import time

from . import status_logic as sl

HP, SP = 25, 26                       # thuộc tính máu / mana trong S:050-001
KEEP = 400                            # số sự kiện giữ lại
BOUND_TICK = 20003                    # đòn tự trừ máu mỗi lượt (trói / độc / phản)
REVIVE = 11013
DEFEND, FLEE, NORMAL = 17001, 18001, 10000
ELEMENTS = {1: "Địa", 2: "Thủy", 3: "Hỏa", 4: "Phong", 5: "Tâm"}
STEALTH = sl.STEALTH_BUFFS
BARRIER = frozenset((10010, 10041))
MIRROR = frozenset((10026, 10040))
PLAYER_KINDS = frozenset((1, 2, 9, 28))
PET_KINDS = frozenset((4, 29))


def skill_element(sid):
    """Hệ của skill: 1 Địa, 2 Thủy, 3 Hỏa, 4 Phong; 0 = không hệ."""
    e = int(sid or 0) // 1000 - 9
    return e if 1 <= e <= 4 and int(sid) not in (NORMAL,) else 0


def status_badge(kind, sid):
    """(nhóm icon, tên) cho 1 trạng thái trên người."""
    sid = int(sid)
    if sid in STEALTH:
        return "stealth", sl.skill_label(sid)
    if sid in BARRIER:
        return "barrier", sl.skill_label(sid)
    if sid in MIRROR:
        return "mirror", sl.skill_label(sid)
    if sid in sl.REFLECT_BUFFS:
        return "reflect", sl.skill_label(sid)
    cc = sl.cc_kind(sid)
    if cc:
        return cc, sl.skill_label(sid)
    if kind == sl.HARD_KIND:
        return "lock", sl.skill_label(sid)
    if sid in sl.BOSS_BUFFS:
        return "buff", sl.skill_label(sid)
    return ("debuff" if kind == 3 else "buff"), ""


class BattleStage:
    def __init__(self, client, skill_info=None, npc_names=None, pet_names=None):
        self.c = client
        self._lock = threading.RLock()
        self._events = collections.deque(maxlen=KEEP)
        self._seq = 0
        self._tracker = None
        self._names = {}
        if skill_info is None or npc_names is None or pet_names is None:
            try:
                from train_bot import config
                skill_info = config.SKILL_INFO if skill_info is None else skill_info
                npc_names = config.NPC_NAMES if npc_names is None else npc_names
                pet_names = config.PET_NAMES if pet_names is None else pet_names
            except Exception:
                pass
        self.skills, self.npcs, self.pets = skill_info or {}, npc_names or {}, pet_names or {}
        self.ensure()

    # ---------- gắn vào tracker ----------
    def ensure(self):
        """Gắn (lại) vào tracker: đăng nhập lại ts_bot có thể tạo tracker mới."""
        tr = getattr(self.c, "battle_tracker", None)
        if tr is None or tr is self._tracker:
            return
        self._tracker = tr
        orig = tr.apply

        def apply(opcode, pkt):
            events = orig(opcode, pkt)
            try:
                if events and self._tracker is tr:
                    self._on(tr, events)
            except Exception:
                pass                      # chỉ để xem: hỏng thì bỏ qua, không ảnh hưởng trận
            return events

        tr.apply = apply

    def _push(self, **ev):
        self._seq += 1
        ev["seq"] = self._seq
        self._events.append(ev)

    def _on(self, tr, events):
        with self._lock:
            gen, turn = int(tr.generation), int(tr.turn)
            group = None
            for e in events:
                k = e.kind
                if k == "action":
                    key = (tuple(e.source), int(e.skill_id))
                    if group is None or group[0] != key:
                        group = (key, self._action(tr, e, gen, turn))
                    group[1]["hits"].append(self._hit(tr, e))
                    continue
                group = None
                if k == "start":
                    self._names = {}
                    self._push(k="start", gen=gen)
                elif k == "turn_start":
                    self._push(k="turn", gen=gen, turn=turn)
                elif k == "end":
                    self._push(k="end", gen=gen, win=self._won(tr))
                elif k == "flyout" and e.position:
                    self._push(k="flyout", pos=list(e.position))
                elif k == "spawn" and e.position and turn > 0:
                    self._push(k="spawn", pos=list(e.position), name=self._name(tr.units.get(tuple(e.position))))

    def _action(self, tr, e, gen, turn):
        sid = int(e.skill_id)
        ev = {"k": "act", "gen": gen, "turn": turn, "src": list(e.source), "sid": sid,
              "name": self.skill_name(sid), "el": skill_element(sid), "hits": []}
        self._push(**ev)
        stored = self._events[-1]
        return stored

    def _hit(self, tr, e):
        pl = e.payload or ()
        res = int(pl[1]) if len(pl) > 1 else 1
        dhp = dsp = 0
        for ch in (pl[3] if len(pl) > 3 else ()) or ():
            if ch[0] == HP:
                dhp += int(ch[1])
            elif ch[0] == SP:
                dsp += int(ch[1])
        u = tr.units.get(tuple(e.position))
        return {"pos": list(e.position), "miss": res == 0, "dhp": dhp, "dsp": dsp,
                "hp": int(getattr(u, "hp", 0) or 0), "sp": int(getattr(u, "sp", 0) or 0)}

    @staticmethod
    def _won(tr):
        foes = [u for (r, _c), u in tr.units.items() if r in (0, 1)]
        return bool(foes) and not any(u.hp > 0 for u in foes)

    # ---------- tên ----------
    def skill_name(self, sid):
        if sid == BOUND_TICK:
            return "Mất máu theo lượt"
        n = (self.skills.get(int(sid)) or {}).get("name")
        return (n or sl.skill_label(sid) or "Skill %d" % sid).strip()

    def _name(self, u):
        if u is None:
            return ""
        if getattr(u, "name", ""):
            return u.name.strip()
        rid = bytes(getattr(u, "role_id", b"") or b"")
        pid = int.from_bytes(rid[:2], "little") if len(rid) >= 2 else 0
        if u.role_kind in PET_KINDS:
            return (self.pets.get(pid) or "Võ tướng").rsplit(" rb", 1)[0].strip() or "Võ tướng"
        return self.npcs.get(int(getattr(u, "template_id", 0) or 0)) or self.npcs.get(pid) or "Quái"

    # ---------- xuất cho app ----------
    def units(self):
        tr = self._tracker
        me = bytes(getattr(self.c, "self_entity", b"") or b"")
        out = []
        for (row, col), u in sorted(list((getattr(tr, "units", None) or {}).items())):
            kind = "player" if u.role_kind in PLAYER_KINDS else ("pet" if u.role_kind in PET_KINDS else "npc")
            mine = bool(me) and (bytes(u.role_id) == me or bytes(u.master_id) == me)
            badges = []
            for sk, sid in sorted((tr.statuses.get((row, col)) or {}).items()):
                if sid:
                    b, n = status_badge(sk, sid)
                    badges.append({"b": b, "n": n})
            out.append({"row": row, "col": col, "kind": kind, "mine": mine, "name": self._name(u),
                        "el": int(getattr(u, "element", 0) or 0), "lv": int(getattr(u, "level", 0) or 0),
                        "hp": int(u.hp), "hpm": int(u.hp_max), "sp": int(u.sp), "spm": int(u.sp_max),
                        "dead": u.hp <= 0, "fly": getattr(u, "state", "") == "flyout", "st": badges})
        return out

    def poll(self, since=0):
        self.ensure()
        tr = self._tracker
        with self._lock:
            since = int(since or 0)
            evs = [] if since > self._seq else [e for e in self._events if e["seq"] > since]
            st = getattr(self.c, "state", None)
            m = getattr(self.c, "current_map", None)
            try:
                from train_bot import config
                mname = config.scene_name(m)
            except Exception:
                mname = None
            return {"ok": True, "active": bool(getattr(tr, "active", False)), "gen": int(getattr(tr, "generation", 0) or 0),
                    "turn": int(getattr(tr, "turn", 0) or 0), "seq": self._seq, "units": self.units(),
                    "ally": list(getattr(st, "ally_rows", (2, 3))), "map": m, "mapname": str(mname or m or ""),
                    "terrain": int(getattr(tr, "terrain", 0) or 0), "events": evs, "at": time.time()}
