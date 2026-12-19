"""2K TS Legend (realm/legend_tower2k.py) + AUTO thông minh (realm/legend_smartai.py) với server giả, không cần mạng."""
import copy
import os
import queue
import struct
import sys
import threading
import time
import unittest
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from realm import legend_smartai as AI  # noqa: E402
from realm import legend_tower2k as LT  # noqa: E402
from realm import tower2k as tk  # noqa: E402
from realm.tower2k_route import ROUTE  # noqa: E402
import tempfile  # noqa: E402

# Số đo dame đã lưu (legend_dmg_learn.json) không được lọt giữa các lần chạy test
_LEARN_DIR = tempfile.mkdtemp()
AI.learn_path = lambda: os.path.join(_LEARN_DIR, AI.LEARN_FILE)

LEAD, MEM = 1001, 1002


def pkt(op, sub, body=b""):
    return b"\xc0\x91" + struct.pack("<H", 9 + len(body)) + b"\x00\x00" + bytes([op, sub, 0]) + bytes(body)


def role(kind, rid, master, col, row, maxhp=1000, hp=None, sp=200, maxsp=200, lv=50, el=1, name="x"):
    hp = maxhp if hp is None else hp
    b = struct.pack("<BBqHqBB", 1, kind, rid, 0, master, col, row) + struct.pack("<IIII", maxhp, maxsp, hp, sp)
    b += struct.pack("<HBB", lv, 0, el)
    nm = name.encode("utf-8")
    if kind in AI.PEOPLE:
        b += bytes([len(nm)]) + nm + bytes(4) + bytes(4) + bytes(2) + bytes(3) + bytes(8) + bytes(2) + bytes(4)
        b += b"\x01" + struct.pack("<H", 123) + b"\x00" + b"\x00" + bytes(4)
    elif kind in AI.PETS:
        b += bytes([len(nm)]) + nm
    return b


def roster(*roles):
    return pkt(0x0B, 0xFA, b"\x01" + struct.pack("<H", 7) + b"".join(roles))


def action(sc, sr, sk, targets):
    """targets: [(cột, hàng, [(thuộc tính, giá trị có dấu)])]"""
    body = struct.pack("<BBHBB", sc, sr, sk, 1, len(targets))
    for c, r, attrs in targets:
        body += struct.pack("<BBBBB", c, r, 1, 0, len(attrs))
        for k, v in attrs:
            body += struct.pack("<BIB", k, abs(v), 1 if v < 0 else 0)
    return pkt(0x32, 0x01, struct.pack("<H", len(body)) + body)


def appear(rid, scene, x, y, name):
    nm = name.encode("utf-8")
    b = struct.pack("<q", rid) + bytes(11) + struct.pack("<HHH", scene, x, y) + bytes(19) + bytes([len(nm)]) + nm
    b += bytes(12)
    return pkt(0x03, 0x00, b)


def pets_pkt(pets):
    """[(ô, mã NPC, [cấp 3 skill])] -> S:0f-08."""
    b = bytes([len(pets)])
    for slot, nid, lvs in pets:
        b += struct.pack("<BH", slot, nid) + bytes(4 + 1 + 4 + 2 + 12 + 1 + 1 + 1 + 2) + b"\x02ab" + bytes(lvs)
        b += bytes(AI.THING * AI.EQUIPS) + b"\x00\x00" + bytes(4) + b"\x00\x00\x00"
    return pkt(0x0F, 0x08, b)


class FakeLC:
    def __init__(self, pid, name, server=None):
        self.player_id = pid
        self.user = name
        self.char_name = name
        self.listeners = []
        self.alive = True
        self.sent = []
        self.scene = None
        self.pos = None
        self.server = server
        self.lock = threading.Lock()

    def send(self, op, sub, body=b""):
        self.sent.append((op, sub, bytes(body)))
        if self.server is not None:
            self.server.q.put(("c", self, op, sub, bytes(body)))

    def feed(self, p):
        with self.lock:
            for fn in list(self.listeners):
                fn(p)

    def commands(self):
        return [b for op, sub, b in self.sent if (op, sub) == (0x32, 0x01)]


# ---------------------------------------------------------------- AUTO thông minh
class SmartAITest(unittest.TestCase):
    def setUp(self):
        self.c = FakeLC(LEAD, "Lead")
        self.f = AI.Fighter(self.c, smart=True)
        self.c.feed(pkt(0x08, 0x0D, b"\x01" + struct.pack("<H", 0) + bytes([4]) +
                        b"".join(struct.pack("<HB", s, 5) for s in (10001, 10013, 11013, 11005))))

    def test_db_loaded(self):
        self.assertEqual(AI.skill_name(10000), "Đấu Vật")
        self.assertTrue(AI.skill(11013).get("revive"))
        self.assertEqual(AI.npc_info(10001)[3], [10006, 10008, 10013])

    def test_roster_parse_and_sides(self):
        self.c.feed(roster(role(1, LEAD, 0, 0, 2, name="Lead"), role(4, 10001, LEAD, 1, 2, name="Pet"),
                           role(1, MEM, 0, 0, 1, name="Mem"), role(3, 10004, 0, 2, 2), role(3, 10005, 0, 3, 2)))
        u = self.f.units
        self.assertEqual(len(u), 5)
        self.assertTrue(u[(0, 2)].main and u[(0, 2)].mine and u[(1, 2)].mine)
        self.assertTrue(u[(0, 1)].ally and not u[(0, 1)].mine)
        self.assertFalse(u[(2, 2)].ally)
        self.assertTrue(self.f.battle)

    def test_turn_sends_one_command_per_own_unit(self):
        self.c.feed(roster(role(1, LEAD, 0, 0, 2), role(4, 10001, LEAD, 1, 2), role(3, 10004, 0, 2, 2)))
        self.c.feed(pkt(0x34, 0x01))
        cmds = self.c.commands()
        self.assertEqual(len(cmds), 2)
        self.assertEqual({c[:2] for c in cmds}, {b"\x00\x02", b"\x01\x02"})
        for c in cmds:
            self.assertEqual(c[2:4], b"\x02\x02")

    def test_revive_dead_ally_first(self):
        self.c.feed(roster(role(1, LEAD, 0, 0, 2), role(4, 10001, LEAD, 1, 2, hp=0), role(3, 10004, 0, 2, 2)))
        self.c.feed(pkt(0x34, 0x01))
        main = [c for c in self.c.commands() if c[:2] == b"\x00\x02"][0]
        self.assertEqual(struct.unpack_from("<H", main, 4)[0], 11013)
        self.assertEqual(main[2:4], b"\x01\x02")

    def test_heal_low_main(self):
        heal = next(s for s, d in AI.db()["skills"].items() if d.get("heal") and d.get("n", 1) == 1 and d["sp"] < 100)
        self.f.my_skills = {heal: 3, 10001: 3}
        self.c.feed(roster(role(1, LEAD, 0, 0, 2, hp=200), role(3, 10004, 0, 2, 2)))
        self.c.feed(pkt(0x34, 0x01))
        cmd = self.c.commands()[0]
        self.assertEqual(struct.unpack_from("<H", cmd, 4)[0], heal)
        self.assertEqual(cmd[2:4], b"\x00\x02")

    def test_aoe_when_many_enemies(self):
        aoe = next(s for s, d in sorted(AI.db()["skills"].items()) if d.get("atk") and d.get("n", 1) >= 5
                   and not d.get("hcc") and d["sp"] <= 100)
        self.f.my_skills = {10001: 3, aoe: 3}
        foes = [role(3, 10004, 0, 2, r, lv=10) for r in range(5)]
        self.c.feed(roster(role(1, LEAD, 0, 0, 2), *foes))
        self.f.ai.cfg["control"] = self.f.ai.cfg["buffs"] = False
        self.c.feed(pkt(0x34, 0x01))
        self.assertEqual(struct.unpack_from("<H", self.c.commands()[0], 4)[0], aoe)

    def test_sp_respected_and_fallback_attack(self):
        self.f.my_skills = {10013: 3}
        self.c.feed(roster(role(1, LEAD, 0, 0, 2, sp=0), role(3, 10004, 0, 2, 2)))
        self.c.feed(pkt(0x34, 0x01))
        self.assertEqual(struct.unpack_from("<H", self.c.commands()[0], 4)[0], AI.ATTACK)

    def test_error_falls_back_to_normal_attack(self):
        self.f.ai.decide = lambda *a: 1 / 0
        self.c.feed(roster(role(1, LEAD, 0, 0, 2), role(3, 10004, 0, 2, 2)))
        self.c.feed(pkt(0x34, 0x01))
        self.assertEqual(struct.unpack_from("<H", self.c.commands()[0], 4)[0], AI.ATTACK)
        self.assertEqual(self.f.errors, 1)

    def test_normal_mode_attacks_only(self):
        self.f.smart = False
        self.c.feed(roster(role(1, LEAD, 0, 0, 2, hp=10), role(4, 10001, LEAD, 1, 2, hp=0), role(3, 10004, 0, 2, 2)))
        self.c.feed(pkt(0x34, 0x01))
        self.assertEqual([struct.unpack_from("<H", c, 4)[0] for c in self.c.commands()], [AI.ATTACK])

    def test_hp_updates_and_result(self):
        self.c.feed(roster(role(1, LEAD, 0, 0, 2), role(3, 10004, 0, 2, 2, maxhp=500)))
        self.c.feed(action(0, 2, 10000, [(2, 2, [(AI.HP, -300)])]))
        self.assertEqual(self.f.units[(2, 2)].hp, 200)
        self.c.feed(action(0, 2, 10000, [(2, 2, [(AI.HP, -300)])]))
        self.c.feed(pkt(0x0B, 0x00, bytes(10)))
        self.assertEqual(self.f.result, "won")
        self.c.feed(roster(role(1, LEAD, 0, 0, 2), role(3, 10004, 0, 2, 2)))
        self.c.feed(action(2, 2, 10000, [(0, 2, [(AI.HP, -5000)])]))
        self.c.feed(pkt(0x0B, 0x00, bytes(10)))
        self.assertEqual(self.f.result, "lost")
        self.assertEqual(self.f.battles, 2)

    def test_status_and_absolute_set(self):
        self.c.feed(roster(role(1, LEAD, 0, 0, 2), role(3, 10004, 0, 2, 2)))
        self.c.feed(action(2, 2, 10000, [(0, 2, [(AI.SEAL, 5)])]))
        self.assertEqual(self.f.units[(0, 2)].seal, 5)
        self.c.feed(pkt(0x34, 0x01))
        self.assertEqual(self.c.commands(), [])                # bị choáng: không gửi lệnh
        self.c.feed(pkt(0x35, 0x01, bytes([0, 2, 1]) + struct.pack("<H", 0)))
        self.assertEqual(self.f.units[(0, 2)].seal, 0)
        self.c.feed(pkt(0x33, 0x01, b"\x00" + struct.pack("<BBBi", 0, 2, AI.HP, 77)))
        self.assertEqual(self.f.units[(0, 2)].hp, 77)

    def test_refused_skill_not_reused(self):
        self.f.my_skills = {10013: 3}
        self.c.feed(roster(role(1, LEAD, 0, 0, 2), role(3, 10004, 0, 2, 2)))
        self.c.feed(pkt(0x34, 0x01))
        self.assertEqual(struct.unpack_from("<H", self.c.commands()[-1], 4)[0], 10013)
        self.c.feed(action(0, 2, 10000, [(2, 2, [(AI.HP, -1)])]))     # server dùng đánh thường
        self.c.feed(pkt(0x34, 0x01))
        self.assertEqual(struct.unpack_from("<H", self.c.commands()[-1], 4)[0], AI.ATTACK)

    def test_dead_target_redirect_keeps_chosen_skill(self):
        # Lỗi 19/12 (v1.4.52): đã set skill mà bot toàn đánh thường. Đích bot chọn bị đơn vị khác hạ trước khi tới lượt
        # -> server cho Đấu Vật vào con khác; bot hiểu nhầm là server cấm skill: bỏ skill tới hết trận, 3 lần là cấm luôn.
        self.c.rules = {"nv": {"mode": "pick", "skills": [10001]}}
        self.f.my_skills = {10001: 3}
        for _ in range(4):
            self.c.feed(roster(role(1, LEAD, 0, 0, 2, sp=200), role(3, 10004, 0, 2, 2), role(3, 10004, 0, 2, 1)))
            self.c.feed(pkt(0x34, 0x01))
            cmd = self.c.commands()[-1]
            self.assertEqual(struct.unpack_from("<H", cmd, 4)[0], 10001)
            tc, tr = cmd[2], cmd[3]
            other = (2, 1) if (tc, tr) == (2, 2) else (2, 2)
            self.c.feed(action(0, 1, 10000, [(tc, tr, [(AI.HP, -5000)])]))      # đồng đội hạ đích trước
            self.c.feed(action(0, 2, 10000, [(other[0], other[1], [(AI.HP, -10)])]))   # server: Đấu Vật con khác
            self.c.feed(pkt(0x34, 0x01))
            self.assertEqual(struct.unpack_from("<H", self.c.commands()[-1], 4)[0], 10001)
            self.c.feed(pkt(0x0B, 0x00, bytes(10)))
        self.assertEqual(self.f.banned, set())

    def test_pet_skills_from_s0f08(self):
        self.c.feed(pets_pkt([(1, 10001, [1, 0, 2])]))
        self.assertEqual(self.f.pets[10001]["skill_lv"], [1, 0, 2])
        self.assertEqual(AI.pet_skills(10001, self.f.pets[10001]), [10006, 10013])

    def test_transform_and_swap(self):
        self.c.feed(roster(role(1, LEAD, 0, 0, 2), role(3, 10004, 0, 2, 2)))
        self.c.feed(pkt(0x35, 0x0E, bytes([2, 2]) + struct.pack("<H", 10005)))
        self.assertEqual(self.f.units[(2, 2)].rid, 10005)
        self.c.feed(pkt(0x35, 0x07, bytes([2, 2, 3, 1])))
        self.assertIn((3, 1), self.f.units)


# ---------------------------------------------------------------- 2K với server giả
def short_route():
    keep = [12921, 12922, 12923, 12934, 12939, 12959]
    out = [copy.deepcopy(f) for f in ROUTE if f["scene"] in keep]
    for i, f in enumerate(out[:-1]):
        f["steps"][-1]["to"] = out[i + 1]["scene"]
    return out


class FakeServer:
    """Mô phỏng tối thiểu: hoạt động 2K, cổng, điểm quái (thoại -> trận -> tổng kết), NPC hỏi mã, đội."""

    def __init__(self, route, lose_first=()):
        self.route = {f["scene"]: f for f in route}
        self.q = queue.Queue()
        self.clients = []
        self.scene = {}
        self.beaten = set()
        self.pending = {}               # client -> ("fight", idx) đang mở thoại
        self.in_battle = None
        self.lose = set(lose_first)
        self.teams = {}
        self.fights = 0
        self.invites = []
        threading.Thread(target=self._loop, daemon=True).start()

    def add(self, c, scene=12061):
        c.server = self
        self.clients.append(c)
        self.scene[c.player_id] = scene
        c.scene, c.pos = scene, (100, 100)
        return c

    def push(self, c, p):
        self.q.put(("s", c, p))

    def _loop(self):
        while True:
            item = self.q.get()
            if item[0] == "s":
                item[1].feed(item[2])
            else:
                try:
                    self.on_client(*item[1:])
                except Exception as e:                    # pragma: no cover
                    print("server lỗi", e)

    def party(self, c):
        lead = self.teams.get(c.player_id)
        if lead is None:
            return [c]
        return [x for x in self.clients if self.teams.get(x.player_id) == lead]

    def warp(self, group, scene):
        for x in group:
            self.scene[x.player_id] = scene
            self.push(x, pkt(0x07, 0x00, struct.pack("<qHHH", x.player_id, scene, 150, 1600)))
        for x in group:
            for y in self.clients:
                if y is not x and self.scene[y.player_id] == scene:
                    self.push(y, appear(x.player_id, scene, 150, 1600, x.char_name))
                    self.push(x, appear(y.player_id, scene, 150, 1600, y.char_name))

    def step(self, c, key, val):
        f = self.route.get(self.scene[c.player_id])
        for s in (f or {}).get("steps", []):
            if s.get(key) == val:
                return s
        return None

    def on_client(self, c, op, sub, body):
        pid = c.player_id
        if (op, sub) == (0x4D, 0x03):
            self.push(c, pkt(0x4D, 0x03, b"\x00"))
            self.warp([c], 12921)
        elif (op, sub) == (0x0D, 0x07):
            rid = struct.unpack_from("<q", body)[0]
            self.invites.append(rid)
            t = next(x for x in self.clients if x.player_id == rid)
            self.push(t, pkt(0x0D, 0x09, struct.pack("<q", pid)))
        elif (op, sub) == (0x0D, 0x08) and body[0] == 1:
            lead = struct.unpack_from("<q", body, 1)[0]
            self.teams[lead] = lead
            self.teams[pid] = lead
            for x in self.party(c):
                self.push(x, pkt(0x0D, 0x05, struct.pack("<qq", lead, pid)))
        elif (op, sub) == (0x0D, 0x04):
            lead = self.teams.pop(pid, None)
            for x in self.clients:
                self.push(x, pkt(0x0D, 0x04, struct.pack("<q", pid) + bytes(4)))
            if lead == pid:
                for k in [k for k, v in self.teams.items() if v == pid]:
                    self.teams.pop(k)
        elif (op, sub) == (0x14, 0x08):
            idx = struct.unpack_from("<H", body)[0]
            s = self.step(c, "idx", idx)
            scene = self.scene[pid]
            if s is None:
                self.push(c, pkt(0x14, 0x08, b"\x00"))
            elif s["act"] == "gate":
                self.warp(self.party(c), s["to"])
            elif s["act"] == "fight" and (scene, idx) not in self.beaten:
                self.pending[pid] = (scene, idx)
                self.push(c, pkt(0x14, 0x01, b"\x00" + struct.pack("<H", 1) + b"\x01\x01"))
            else:
                self.push(c, pkt(0x14, 0x08, b"\x00"))
        elif (op, sub) == (0x14, 0x06):
            p = self.pending.pop(pid, None)
            if p is not None:
                self.in_battle = p
                self.fights += 1
                party = self.party(c)
                roles = [role(1, x.player_id, 0, 0, i, name=x.char_name) for i, x in enumerate(party)]
                roles += [role(3, 10004, 0, 2, 1, maxhp=300), role(3, 10005, 0, 2, 3, maxhp=300)]
                for x in party:
                    self.push(x, pkt(0x14, 0x01, b"\x00" + struct.pack("<H", 1) + b"\x02\x03"))
                    self.push(x, roster(*roles))
                    self.push(x, pkt(0x34, 0x01))
            elif self.in_battle is None:
                self.push(c, pkt(0x14, 0x08, b"\x03"))
        elif (op, sub) == (0x32, 0x01) and self.in_battle is not None:
            if body[:2] != b"\x00\x00":                    # chỉ lệnh của nhân vật đội trưởng quyết định
                return
            party = self.party(c)
            key = self.in_battle
            if key in self.lose:
                self.lose.discard(key)
                act = action(2, 1, 10000, [(0, i, [(AI.HP, -5000)]) for i in range(len(party))])
            else:
                self.beaten.add(key)
                act = action(0, 0, 10000, [(2, 1, [(AI.HP, -300)]), (2, 3, [(AI.HP, -300)])])
            self.in_battle = None
            for x in party:
                self.push(x, act)
                self.push(x, pkt(0x0B, 0x00, bytes(10)))
                self.push(x, pkt(0x14, 0x01, b"\x00" + struct.pack("<H", 1) + b"\x03\x01"))
        elif (op, sub) == (0x14, 0x01):
            npc = struct.unpack_from("<H", body)[0]
            if self.step(c, "npc", npc):
                self.pending[pid] = ("npc", npc)
                self.push(c, pkt(0x14, 0x01, b"\x00" + struct.pack("<H", 9) + b"\x01\x06"))
        elif (op, sub) == (0x14, 0x09):
            p = self.pending.pop(pid, None)
            if p and p[0] == "npc":
                s = self.step(c, "npc", p[1])
                if body[0] == s.get("code", 30):
                    self.warp(self.party(c), s["to"])
        elif (op, sub) == (0x0F, 0x0A):
            self.push(c, pkt(0x0F, 0x02, struct.pack("<q", pid) + body[:1] + b"\x00"))
        elif (op, sub) == (0x0F, 0x0B):                                  # lấy võ tướng từ xe ngựa
            slot = body[0]
            nid = 20000 + slot
            self.push(c, pkt(0x0F, 0x0B, bytes([slot])))
            self.push(c, pkt(0x0F, 0x01, struct.pack("<qBIBB", pid, 10 + slot, nid, 0, 0)))


class TowerTest(unittest.TestCase):
    def setUp(self):
        self._route, self._time, self._scale = tk.route, tk.time, LT.IDLE_SCALE
        self._gap, self._tw = tk.STEP_GAP, tk.TEAM_WAIT
        sr = short_route()
        tk.route = lambda: sr
        tk.STEP_GAP = 0
        tk.time = NS(time=time.time, sleep=lambda s: time.sleep(min(s, 0.002)))
        tk.TEAM_WAIT = 3.0
        LT.IDLE_SCALE = 0.01
        self.route = sr

    def tearDown(self):
        tk.route, tk.time, LT.IDLE_SCALE = self._route, self._time, self._scale
        tk.STEP_GAP, tk.TEAM_WAIT = self._gap, self._tw

    def test_send_maps_realm_payload_to_legend_frame(self):
        c = FakeLC(LEAD, "Lead")
        t = LT.LegendTower(c)
        t.send(0x14, b"\x08\x00" + struct.pack("<H", 3))
        t.send(0x20, b"\x02\x00\x08")
        t.send(0x14, b"\x06\x00")
        self.assertEqual(c.sent, [(0x14, 0x08, b"\x03\x00"), (0x20, 0x02, b"\x08"), (0x14, 0x06, b"")])

    def test_party_tracking_and_invite_accept(self):
        c = FakeLC(MEM, "Mem")
        t = LT.LegendTower(c, member=True)
        t.accept_from.add(LEAD)
        c.feed(pkt(0x0D, 0x09, struct.pack("<q", 999)))
        self.assertEqual(c.sent, [])                              # người lạ: không nhận
        c.feed(pkt(0x0D, 0x09, struct.pack("<q", LEAD)))
        self.assertEqual(c.sent, [(0x0D, 0x08, b"\x01" + struct.pack("<q", LEAD))])
        c.feed(pkt(0x0D, 0x05, struct.pack("<qq", LEAD, MEM)))
        self.assertEqual(t.party_members, [struct.pack("<q", LEAD), struct.pack("<q", MEM)])
        self.assertEqual(t.party_leader, struct.pack("<q", LEAD))
        c.feed(pkt(0x0D, 0x04, struct.pack("<q", LEAD) + bytes(4)))
        self.assertEqual(t.party_members, [])

    def test_appear_names_and_scene(self):
        c = FakeLC(LEAD, "Lead")
        t = LT.LegendTower(c)
        c.feed(pkt(0x07, 0x00, struct.pack("<qHHH", LEAD, 12922, 10, 20)))
        c.feed(appear(MEM, 12922, 5, 6, "Vô Kỵ"))
        self.assertEqual(t.current_map, 12922)
        self.assertEqual(tk.find_entity(t, "vô kỵ"), struct.pack("<q", MEM))
        self.assertTrue(t._entity_is_visible_on_current_scene(struct.pack("<q", MEM))[0])
        c.feed(appear(LEAD, 12922, 10, 20, "Đội Trưởng"))
        self.assertEqual(t.char_name, "Đội Trưởng")

    def test_pets_stash(self):
        srv = FakeServer(self.route)
        c = srv.add(FakeLC(LEAD, "Lead"))
        t = LT.LegendTower(c)
        c.feed(pets_pkt([(1, 10001, [1, 1, 1]), (2, 10002, [1, 1, 1])]))
        self.assertEqual(tk.carried_pets(t), [(1, 10001), (2, 10002)])
        left = tk.stash_all_pets(t, say=lambda m: None)
        self.assertEqual(left, 0)
        self.assertIn((0x0F, 0x0A, b"\x01"), c.sent)

    def test_invite_refused_shows_server_reason(self):
        c = FakeLC(LEAD, "Lead")
        t = LT.LegendTower(c)
        c.feed(pkt(0x07, 0x00, struct.pack("<qHHH", LEAD, 12922, 10, 20)))
        c.feed(appear(MEM, 12922, 5, 6, "Vô Kỵ"))
        g = tk.Gather(t, ["Vô Kỵ"], say=lambda m: None)
        g.tick()
        self.assertIn((0x0D, 0x07, struct.pack("<q", MEM)), c.sent)
        c.feed(pkt(0x0D, 0x0D, b"\x08"))                                   # người đó đang trong tổ đội phó bản
        m = g.members()[0]
        self.assertFalse(m["ok"])
        self.assertIn("tổ đội phó bản", m["state"])
        nm = "Vô Kỵ".encode("utf-8")
        c.feed(pkt(0x0D, 0x0A, b"\x02" + bytes([len(nm)]) + nm))           # từ chối
        self.assertIn("từ chối", g.members()[0]["state"])
        self.assertFalse(g.full())

    def test_gather_asks_player_list_when_name_not_seen(self):
        """Mở kết nối khi đã đứng trên tầng: server chưa gửi S:003-000 của người đứng sẵn -> xin lại bằng C:012-001
        rồi mời ngay khi thấy."""
        c = FakeLC(LEAD, "Lead")
        t = LT.LegendTower(c, label="Lead")
        c.feed(pkt(0x07, 0x00, struct.pack("<qHHH", LEAD, 12928, 10, 20)))
        orig = c.send

        def send(op, sub, body=b""):
            orig(op, sub, body)
            if (op, sub) == (0x0C, 0x01):
                c.feed(appear(MEM, 12928, 5, 6, "NghichThien"))
            elif (op, sub) == (0x0D, 0x07):
                c.feed(pkt(0x0D, 0x05, struct.pack("<qq", LEAD, MEM)))
        c.send = send
        g = tk.Gather(t, ["NghichThien"], say=lambda m: None)
        logs = []
        LT.gather(t, g, {}, threading.Event(), {}, True, threading.Event(), logs.append)
        self.assertIn((0x0C, 0x01, b""), c.sent)
        self.assertIn((0x0D, 0x07, struct.pack("<q", MEM)), c.sent)
        self.assertTrue(any("đủ đội" in m for m in logs))

    def test_unknown_map_never_goes_to_lobby(self):
        """Không biết đang ở map nào (server không trả lời) -> dừng, không chọn hoạt động 2K (sẽ về lại tầng 1)."""
        c = FakeLC(LEAD, "Lead")
        t = LT.LegendTower(c, label="Lead")
        orig = LT.ask_scene
        LT.ask_scene = lambda tt, wait=3.0: (tt.scene_resume(), tt.current_map)[1]
        try:
            st, logs = {}, []
            self.assertFalse(LT.enter(t, threading.Event(), st, logs.append))
        finally:
            LT.ask_scene = orig
        self.assertNotIn(0x4D, [x[0] for x in c.sent])
        self.assertEqual([x[:2] for x in c.sent].count((0x0C, 0x01)), 3)    # hỏi server 3 lần
        self.assertIn("chưa biết đang đứng ở map nào", st["state"])

    def test_known_floor_resumes_without_lobby(self):
        c = FakeLC(LEAD, "Lead")
        t = LT.LegendTower(c, label="Lead")
        c.feed(pkt(0x07, 0x00, struct.pack("<qHHH", LEAD, 12923, 10, 20)))
        logs = []
        self.assertTrue(LT.enter(t, threading.Event(), {}, logs.append))
        self.assertNotIn(0x4D, [x[0] for x in c.sent])
        self.assertTrue(any("leo tiếp từ đây" in m for m in logs))

    def test_not_joined_when_bot_is_member_of_other_team(self):
        """Tab đội trưởng đang là thành viên đội người khác: không được báo 'đã vào đội', phải rời đội trước."""
        srv = FakeServer(self.route)
        c = srv.add(FakeLC(LEAD, "Lead"))
        t = LT.LegendTower(c, label="Lead")
        c.feed(pkt(0x0D, 0x05, struct.pack("<qq", MEM, LEAD)))            # MEM (người ngoài) là đội trưởng của mình
        srv.teams.update({MEM: MEM, LEAD: MEM})
        g = tk.Gather(t, ["Vô Kỵ"], say=lambda m: None)
        t.entity_names[struct.pack("<q", MEM)] = {"Vô Kỵ"}
        self.assertTrue(g.members()[0]["ok"])                              # trạng thái cũ (lỗi) trước khi rời
        st, stop, go = {}, threading.Event(), threading.Event()
        go.set()
        LT.run_leader(t, stop, st, go, {"max_fails": 1, "names": ["Vô Kỵ"]}, say=lambda m: None)
        self.assertIn((0x0D, 0x04, struct.pack("<q", MEM)), c.sent)
        self.assertNotIn(LEAD, srv.teams)
        self.assertFalse(st["members"][0]["ok"])
        t.detach()

    def test_member_offline_or_alone_disbands(self):
        c = FakeLC(LEAD, "Lead")
        t = LT.LegendTower(c)
        c.feed(pkt(0x0D, 0x05, struct.pack("<qq", LEAD, MEM)))
        self.assertEqual(len(t.party_members), 2)
        c.feed(pkt(0x01, 0x01, struct.pack("<q", MEM)))                   # thoát game
        self.assertEqual(t.party_members, [])
        self.assertIsNone(t.party_leader)
        c.feed(pkt(0x0D, 0x06, struct.pack("<qB", LEAD, 2) + struct.pack("<qq", MEM, 1003)))
        c.feed(pkt(0x0D, 0x04, struct.pack("<q", MEM) + bytes(4)))
        self.assertEqual(len(t.party_members), 2)                          # còn 1003
        c.feed(pkt(0x0D, 0x04, struct.pack("<q", 1003) + bytes(4)))
        self.assertEqual(t.party_members, [])                              # chỉ còn đội trưởng -> giải tán

    def test_two_people_take_all_pets_out_of_cart(self):
        srv = FakeServer(self.route)
        c = srv.add(FakeLC(LEAD, "Lead"))
        m = srv.add(FakeLC(MEM, "Mem"))
        t, b = LT.LegendTower(c, label="Lead"), LT.LegendTower(m, label="Mem", member=True)
        c.feed(pets_pkt([(1, 10001, [1, 1, 1])]))
        m.feed(pets_pkt([]))
        cart = b"".join(struct.pack("<BHBI", i, 10010 + i, lv, 100) + b"\x01x" for i, lv in ((1, 5), (2, 50), (3, 9), (4, 30), (5, 70)))
        c.feed(pkt(0x0F, 0x0A, cart))
        m.feed(pkt(0x0F, 0x0A, cart[:2 * 10]))
        self.assertEqual(t.cart[5], (10015, 70))
        for x in (c, m):
            x.feed(pkt(0x0D, 0x05, struct.pack("<qq", LEAD, MEM)))
        st = {}
        LT.arrange_pets(t, [b], "cart", threading.Event(), st, lambda s: None)
        took = [x[2][0] for x in c.sent if x[:2] == (0x0F, 0x0B)]
        self.assertEqual(took, [5, 2, 4])                                  # 1 con mang theo + 3 con cấp cao nhất
        self.assertNotIn((0x0F, 0x0A), [x[:2] for x in c.sent])            # 2 người: không cất xe ngựa
        self.assertEqual(sorted(x[2][0] for x in m.sent if x[:2] == (0x0F, 0x0B)), [1, 2])
        self.assertEqual(len(tk.carried_pets(t)), 4)

    def test_three_people_cart_mode_stashes(self):
        c = FakeLC(LEAD, "Lead")
        t = LT.LegendTower(c, label="Lead")
        c.feed(pets_pkt([(1, 10001, [1, 1, 1]), (2, 10002, [1, 1, 1])]))
        c.feed(pkt(0x0D, 0x06, struct.pack("<qB", LEAD, 2) + struct.pack("<qq", MEM, 1003)))
        stash = []
        orig = tk.stash_all_pets
        tk.stash_all_pets = lambda cl, stop=None, say=None: stash.append(cl) or 0
        try:
            LT.arrange_pets(t, [], "cart", threading.Event(), {}, lambda s: None)
            self.assertEqual(stash, [t])
            stash.clear()
            LT.arrange_pets(t, [], "use", threading.Event(), {}, lambda s: None)
            self.assertEqual(stash, [])
        finally:
            tk.stash_all_pets = orig

    def test_solo_full_climb(self):
        srv = FakeServer(self.route, lose_first={(12934, 2)})
        c = srv.add(FakeLC(LEAD, "Lead"))
        t = LT.LegendTower(c, label="Lead")
        st, stop, go = {}, threading.Event(), threading.Event()
        logs = []
        done, why = LT.run_leader(t, stop, st, go, {"max_fails": 3}, say=logs.append)
        self.assertTrue(done, why)
        self.assertEqual(t.current_map, tk.EXIT_MAP)
        self.assertIn((0x4D, 0x03, b"\x01\x00"), c.sent)
        fights = sum(1 for f in self.route for s in f["steps"] if s["act"] == "fight")
        self.assertEqual(len(srv.beaten), fights)
        self.assertEqual(srv.fights, fights + 1)                   # 1 trận thua đánh lại
        self.assertIn((0x14, 0x09, bytes([30])), c.sent)           # trả mã NPC chuyển tầng
        self.assertEqual([h["scene"] for h in st["history"]], [12922, 12923, 12934, 12939, 12959])
        t.detach()

    def test_party_leader_and_member_tab(self):
        srv = FakeServer(self.route)
        lc = srv.add(FakeLC(LEAD, "Lead"))
        mc = srv.add(FakeLC(MEM, "Mem"))
        lead = LT.LegendTower(lc, label="Lead")
        mem = LT.LegendTower(mc, label="Mem", member=True)
        stop, done = threading.Event(), threading.Event()
        mst = {}
        th = threading.Thread(target=LT.run_member, args=(mem, lead, stop, done, mst, {}),
                              kwargs={"say": lambda m: None}, daemon=True)
        th.start()
        st = {}
        ok, why = LT.run_leader(lead, threading.Event(), st, threading.Event(), {"max_fails": 3},
                                bots=[mem], say=lambda m: None)
        done.set()
        th.join(5)
        self.assertTrue(ok, why)
        self.assertEqual(srv.invites, [MEM])
        self.assertEqual(mem.current_map, tk.EXIT_MAP)             # đi theo đội trưởng tới cuối
        self.assertTrue(mem.fighter.battles > 0)
        self.assertTrue(mc.commands())                             # thành viên tự ra lệnh đánh trong trận
        self.assertTrue(st["members"][0]["ok"])
        self.assertIn((0x0D, 0x04, struct.pack("<q", LEAD)), mc.sent)   # xong thì rời đội


if __name__ == "__main__":
    unittest.main()
