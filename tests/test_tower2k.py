"""Kiểm tra luồng 2K (realm/tower2k.py) không cần server."""
import os
import sys
import threading
import unittest
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from realm import tower2k as tk  # noqa: E402
from realm.tower2k_route import ROUTE  # noqa: E402

tk.STEP_GAP = 0
import time as _time  # noqa: E402
import time  # noqa: E402
tk.time = NS(time=_time.time, sleep=lambda s: None)   # test chạy ngay, không ngủ (chỉ trong tower2k)


class FakeClient:
    def __init__(self, scene=12924):
        self.running = True
        self.current_map = scene
        self.pos = (170, 1610)
        self.sent = []
        self.state = NS(in_battle=False, quest_mode=False, active_pet_id=0, allies={})
        self.entity_names = {}
        self.party_members = []
        self.party_leader = None
        self.self_entity = b"\x01" * 8
        self.event_dang_mo = False
        self._gate_choice_pending = False
        self._label = "lead"
        self.flee_mode = True
        self.on_send = None

    def send(self, op, body):
        self.sent.append((op, bytes(body)))
        if self.on_send:
            self.on_send(op, bytes(body))

    def move_to(self, x, y):
        self.sent.append((0x06, (x, y)))
        self.pos = (x, y)
        return True

    def in_combat(self, idle_secs=1.0):
        return False

    def _wait_combat_clear(self, idle=1.0, cap=90.0):
        return True

    def scene_resume(self):
        pass

    def refresh_server_position(self, m):
        return False

    def _entity_is_visible_on_current_scene(self, ent):
        return True, ""

    def invite_entity(self, ent):
        self.sent.append((0x0D, b"\x07\x00" + ent))


class RouteTest(unittest.TestCase):
    def test_route_is_one_chain_to_city(self):
        scenes = [f["scene"] for f in ROUTE]
        self.assertEqual(scenes[0], tk.ENTRY_MAP)
        self.assertEqual(scenes[-1], 12959)
        for a, b in zip(ROUTE, ROUTE[1:]):
            last = a["steps"][-1]
            self.assertIn(last["act"], ("gate", "npc"))
            self.assertEqual(last["to"], b["scene"], a["scene"])
        self.assertEqual(ROUTE[-1]["steps"][-1], dict(ROUTE[-1]["steps"][-1], act="npc", to=tk.EXIT_MAP))
        self.assertEqual(tk.floor_no(12924), (1, 32))
        self.assertEqual(tk.floor_no(12959), (32, 32))
        self.assertEqual(tk.floor_no(12922)[0], 0)

    def test_boss_floors_use_npc_with_choice(self):
        npc = {f["scene"]: s for f in ROUTE for s in f["steps"] if s["act"] == "npc"}
        self.assertEqual(sorted(npc), [12934, 12939, 12949, 12954, 12959])
        self.assertEqual(npc[12934]["npc"], 2)
        self.assertEqual(npc[12939]["npc"], 4)
        self.assertTrue(all(s["code"] == 30 for s in npc.values()))

    def test_normal_floor_three_fights_then_gate(self):
        f = next(f for f in ROUTE if f["scene"] == 12930)
        self.assertEqual([(s["act"], s["idx"]) for s in f["steps"]],
                         [("fight", 4), ("fight", 5), ("fight", 6), ("gate", 3)])


class PetTest(unittest.TestCase):
    def test_pets_per_member(self):
        self.assertEqual(tk.pets_per_member(1), [9])
        self.assertEqual(tk.pets_per_member(3), [3, 2, 2])      # capture 27/11 party 3
        self.assertEqual(tk.pets_per_member(4), [2, 2, 1, 1])   # capture 29/11 party 4
        self.assertEqual(tk.pets_per_member(5), [1] * 5)

    def test_stash_follow_pet_last_after_recall(self):
        c = FakeClient()
        c.state.active_pet_id = 45270
        c._realm_pet_slots = [(1, 45270), (2, 12002), (3, 14748)]

        def on_send(op, body):
            if op == 0x0F:
                c._realm_pet_slots = [x for x in c._realm_pet_slots if x[0] != body[2]]
        c.on_send = on_send
        left = tk.stash_all_pets(c, say=lambda m: None)
        self.assertEqual(left, 0)
        self.assertEqual(c.sent, [(0x0F, b"\x0a\x00\x02"), (0x0F, b"\x0a\x00\x03"),
                                  (0x13, b"\x02\x00"), (0x0F, b"\x0a\x00\x01")])

    def test_pet_count_zero_clears_slots(self):
        class Base:
            def _dispatch(self, op, pkt):
                pass
        cls = type("C", (Base,), {})
        tk.patch_client(cls)
        c = cls()
        c._realm_pet_slots = [(1, 5)]
        c._dispatch(0x0F, b"\xc0\x91\x0a\x00\x00\x00\x0f\x08\x00\x00")
        self.assertEqual(c._realm_pet_count, 0)
        self.assertEqual(tk.carried_pets(c), [])


class GatherTest(unittest.TestCase):
    def test_invite_by_name_unicode(self):
        c = FakeClient(12922)
        friend = b"\x05" * 8
        c.entity_names = {friend: {"Vô Kỵ"}}
        g = tk.Gather(c, ["  vô kỵ ", "Ai Đó"], [])
        g.tick()
        self.assertIn((0x0D, b"\x07\x00" + friend), c.sent)
        st = {m["name"]: m["state"] for m in g.members()}
        self.assertTrue(st["vô kỵ"].startswith("đã mời"))
        self.assertTrue(st["Ai Đó"].startswith("chưa thấy"))
        c.party_members = [c.self_entity, friend]
        self.assertTrue(g.members()[0]["ok"])
        self.assertFalse(g.full())

    def test_bot_member_on_other_map_not_invited(self):
        c = FakeClient(12922)
        b = NS(char_name="bot2", running=True, current_map=12921, self_entity=b"\x07" * 8)
        g = tk.Gather(c, [], [b])
        g.tick()
        self.assertEqual(c.sent, [])
        self.assertIn("đang tới", g.members()[0]["state"])
        b.current_map = 12922
        g.tick()
        self.assertEqual(c.sent, [(0x0D, b"\x07\x00" + b"\x07" * 8)])


class OrderTest(unittest.TestCase):
    """Mời lần lượt: vị trí trong đội = thứ tự vào, người trước được nhiều võ tướng hơn."""

    def setUp(self):
        self.clock = {"t": 1000.0}
        self.old = tk.time
        tk.time = NS(time=lambda: self.clock["t"], sleep=lambda s: None)
        self.c = FakeClient(12922)
        self.a, self.b = b"\x05" * 8, b"\x06" * 8
        self.c.entity_names = {self.a: {"An"}, self.b: {"Bình"}}
        self.bot = NS(char_name="bot2", running=True, current_map=12922, self_entity=b"\x07" * 8)

    def tearDown(self):
        tk.time = self.old

    def invited(self):
        return [b[2:] for op, b in self.c.sent if op == 0x0D]

    def test_names_in_field_order_then_bots(self):
        g = tk.Gather(self.c, ["An", "Bình"], [self.bot])
        g.tick()
        self.assertEqual(self.invited(), [self.a])          # chỉ mời ô 1, chờ An vào
        self.clock["t"] += 10
        g.tick()
        self.assertEqual(self.invited(), [self.a, self.a])  # mời lại An, chưa mời Bình
        self.c.party_members = [self.c.self_entity, self.a]
        g.tick()
        self.assertEqual(self.invited()[-1], self.b)
        self.c.party_members.append(self.b)
        g.tick()
        self.assertEqual(self.invited()[-1], self.bot.self_entity)
        self.c.party_members.append(self.bot.self_entity)
        m = g.members()
        self.assertEqual([x["pos"] for x in m], [2, 3, 4])
        self.assertIn("vị trí 2", m[0]["state"])
        self.assertTrue(g.full())

    def test_bots_first(self):
        g = tk.Gather(self.c, ["An"], [self.bot], bots_first=True)
        g.tick()
        self.assertEqual(self.invited(), [self.bot.self_entity])
        self.assertEqual([x["name"] for x in g.members()], ["bot2", "An"])

    def test_absent_member_is_skipped(self):
        self.c.entity_names = {self.b: {"Bình"}}           # An chưa tới
        g = tk.Gather(self.c, ["An", "Bình"], [])
        g.tick()
        self.assertEqual(self.invited(), [self.b])

    def test_moves_on_after_order_wait(self):
        g = tk.Gather(self.c, ["An", "Bình"], [])
        g.tick()
        self.clock["t"] += tk.ORDER_WAIT + 1               # An không đồng ý -> mời luôn Bình
        g.tick()
        self.assertEqual(self.invited()[-2:], [self.a, self.b])


class NpcTest(unittest.TestCase):
    def test_talk_presses_until_choice_then_answers(self):
        c = FakeClient(12934)
        pages = {"n": 0}

        def on_send(op, body):
            if op == 0x14 and body[:2] == b"\x01\x00":
                c.event_dang_mo = True
            elif op == 0x14 and body == b"\x06\x00":
                assert not c._gate_choice_pending, "bấm thoại lúc server đang hỏi = bị kick"
                pages["n"] += 1
                if pages["n"] == 3:
                    c._gate_choice_pending = True
            elif op == 0x14 and body[:2] == b"\x09\x00":
                c.current_map = 12935
        c.on_send = on_send
        ok = tk.talk_npc(c, 2, 30, 12935, threading.Event())
        self.assertTrue(ok)
        self.assertEqual(c.sent[0], (0x20, b"\x02\x00\x08"))
        self.assertEqual(c.sent[1], (0x14, b"\x01\x00\x02\x00"))
        self.assertIn((0x14, b"\x09\x00\x1e"), c.sent)
        self.assertFalse(c._in_scene_gate)


def appear(ent, name, scene):
    """Gói S:003-000 tối giản như ``parse_appear_name`` đọc (tên UTF-8 ở body[46])."""
    nb = name.encode("utf-8")
    body = bytearray(47 + len(nb))
    body[2:10] = ent
    body[21:23] = int(scene).to_bytes(2, "little")
    body[46] = len(nb)
    body[47:] = nb
    return b"\xc0\x91" + (7 + len(body)).to_bytes(2, "little") + b"\x00\x00\x03" + bytes(body)


class ClimbTest(unittest.TestCase):
    def _client(self, scene):
        c = FakeClient(scene)

        def gate(x, y, idx, timeout=60, expected_map=None):
            c.current_map = expected_map
            c.pos = None
            return True
        c._enter_gate = gate
        return c

    def test_retry_lost_fight_then_go_up(self):
        c = self._client(12958)
        results = iter(["won", "lost", "lost", "won", "won"] + ["won"] * 10)
        cl = tk.Climb(c, threading.Event(), heal_party=lambda: None, max_fails=10)
        cl._fight = lambda step: next(results)

        def npc(client, npc, code, to, stop, timeout=45):
            client.current_map = to
            return True
        orig = tk.talk_npc
        tk.talk_npc = npc
        try:
            done, why = cl.run()
        finally:
            tk.talk_npc = orig
        self.assertTrue(done, why)
        self.assertEqual(c.current_map, tk.EXIT_MAP)
        self.assertEqual([h["scene"] for h in cl.st["history"]], [12958, 12959])
        self.assertEqual(cl.st["phase"], "done")

    def test_stop_after_max_fails(self):
        c = self._client(12930)
        cl = tk.Climb(c, threading.Event(), heal_party=lambda: None, max_fails=10)
        n = {"k": 0}

        def fight(step):
            n["k"] += 1
            return "lost"
        cl._fight = fight
        done, why = cl.run()
        self.assertFalse(done)
        self.assertEqual(n["k"], 10)
        self.assertIn("đứng tại chỗ", why)
        self.assertEqual(c.current_map, 12930)      # không đi đâu cả

    def _climb_two(self, answer):
        """Leo 12927 -> 12928; ``answer(map, idx)`` trả kết quả từng lần bấm điểm."""
        c = self._client(12927)
        c.resumes = 0
        c.gates = []

        def gate(x, y, idx, timeout=60, expected_map=None):
            c.gates.append(c.current_map)
            c.current_map = expected_map if c.current_map == 12927 else 12999
            return True

        def resume():
            c.resumes += 1
        c._enter_gate, c.scene_resume = gate, resume
        cl = tk.Climb(c, threading.Event(), max_fails=10)
        log = []
        cl._fight = lambda step: log.append((c.current_map, step["idx"])) or answer(c, step["idx"])
        cl.run()
        return c, [i for m, i in log if m == 12928]

    def test_fresh_floor_point_not_open_resumes_and_retries_in_place(self):
        c, seen = self._climb_two(lambda c, idx: None if c.current_map == 12928 and not c.resumes else "won")
        self.assertEqual(seen, [3, 3, 4, 5])           # bấm lại tại chỗ, không bỏ qua
        self.assertEqual(c.gates, [12927, 12928])      # không thử cổng hụt lần nào

    def test_fresh_floor_without_any_fight_does_not_wait_at_gate(self):
        state = {"n": 0}

        def answer(c, idx):
            if c.current_map != 12928:
                return "won"
            state["n"] += 1
            return None if state["n"] <= 5 else "won"  # cả vòng đầu không mở (3 lần điểm đầu + 2 điểm sau)
        c, seen = self._climb_two(answer)
        self.assertEqual(seen, [3, 3, 3, 4, 5, 3, 4, 5])
        self.assertEqual(c.gates, [12927, 12928])

    def test_resumed_mid_floor_still_skips_cleared_points(self):
        c = self._client(12927)
        seen = []

        def gate(x, y, idx, timeout=60, expected_map=None):
            c.current_map = 12999
            return True
        c._enter_gate = gate
        cl = tk.Climb(c, threading.Event(), max_fails=10)
        cl._fight = lambda step: seen.append(step["idx"])
        cl.run()
        self.assertEqual(seen, [3, 4, 5])              # chạy lại giữa tầng: điểm đã đánh thì bỏ qua ngay

    def test_waits_for_team_on_new_floor_before_walking(self):
        c = self._client(12927)
        a, b = b"A" * 8, b"B" * 8
        c.party_members = [c.self_entity, a, b]
        c._realm_names = {a: "Vô Kỵ", b: "mizu"}
        order = []

        def gate(x, y, idx, timeout=60, expected_map=None):
            c.current_map = expected_map if c.current_map == 12927 else 12999
            if c.current_map == 12928:
                def arrive():
                    time.sleep(0.3)
                    order.append("a vào")
                    tk._remember_appear(c, appear(a, "Vô Kỵ", 12928))
                    time.sleep(0.3)
                    order.append("b vào")
                    tk._remember_appear(c, appear(b, "mizu", 12928))
                threading.Thread(target=arrive, daemon=True).start()
            return True
        c._enter_gate = gate
        cl = tk.Climb(c, threading.Event(), max_fails=10)
        cl._fight = lambda step: order.append(("đánh", c.current_map)) or "won"
        cl.run()
        i = order.index(("đánh", 12928))
        self.assertEqual(order[i - 2:i], ["a vào", "b vào"])        # đủ người mới đi đánh

    def test_wait_team_gives_up_and_names_who_is_late(self):
        c = FakeClient(12930)
        a = b"A" * 8
        c.party_members = [c.self_entity, a]
        c._realm_names = {a: "Vô Kỵ"}
        self.assertEqual(tk.wait_team(c, 12930, time.time(), timeout=0.3), ["Vô Kỵ"])
        c.party_members = [c.self_entity]
        self.assertEqual(tk.wait_team(c, 12930, time.time(), timeout=5), [])

    def test_gate_fail_rewalks_floor(self):
        c = self._client(12925)
        tries = {"n": 0}

        def gate(x, y, idx, timeout=60, expected_map=None):
            tries["n"] += 1
            if tries["n"] < 2:
                return False
            c.current_map = 12999      # ra khỏi tuyến -> Climb dừng
            return True
        c._enter_gate = gate
        cl = tk.Climb(c, threading.Event(), max_fails=10)
        fights = []
        cl._fight = lambda step: fights.append(step["idx"]) or "won"
        done, why = cl.run()
        self.assertEqual(tries["n"], 2)
        self.assertEqual(fights, [3, 4, 5, 3, 4, 5])
        self.assertFalse(done)



class RunnerTest(unittest.TestCase):
    def test_leader_gathers_names_then_climbs(self):
        from realm import features
        c = FakeClient(12003)
        c.state.realm_mode = None
        c.state.support_combat = False
        friend = b"\x05" * 8

        def go_to_event(ev):
            c.current_map = 12922
            c.entity_names = {friend: {"Bạn"}}
            return True
        c.go_to_event = go_to_event
        cfg = NS(event_hom_nay=lambda k: {"dest_map": 12922})
        stop = threading.Event()
        r = features.Runner(c, cfg, {"tower2k": {"names": ["Bạn"], "pet_mode": "use"}}, stop)
        r._loadout_on = lambda mode: False
        r._loadout_off = lambda mode, sw: None
        r._heal_party = lambda: None
        seen = {}

        def fake_run(self):
            seen["members"] = list(self.st["members"])
            return True, "xong"
        orig_run, orig_tick = tk.Climb.run, tk.Gather.tick

        def tick(self):
            orig_tick(self)
            c.party_members = [c.self_entity, friend]   # bạn bấm đồng ý
        tk.Climb.run, tk.Gather.tick = fake_run, tick
        try:
            self.assertTrue(r.tower2k())
        finally:
            tk.Climb.run, tk.Gather.tick = orig_run, orig_tick
        self.assertIn((0x0D, b"\x07\x00" + friend), c.sent)
        self.assertTrue(seen["members"][0]["state"].startswith("đã vào đội"))
        self.assertIsNone(c.state.realm_mode)


class EnterFailTest(unittest.TestCase):
    def _runner(self, notice=None, map_after=12003):
        from realm import features
        c = FakeClient(12003)
        c.realm_notice_seq = 4
        c.realm_notices = [(4, 0, "cũ")]

        def go_to_event(ev):
            c.current_map = map_after
            if notice:
                c.realm_notices.append((5, 0, notice))
                c.realm_notice_seq = 5
            return False
        c.go_to_event = go_to_event
        cfg = NS(event_hom_nay=lambda k: {"dest_map": 12922})
        return c, features.Runner(c, cfg, {"tower2k": {}}, threading.Event())

    def test_shows_server_notice_not_fixed_hours(self):
        c, r = self._runner(notice="Hôm nay bạn đã tham gia rồi")
        self.assertFalse(r.tower2k())
        self.assertIn("Hôm nay bạn đã tham gia rồi", c._tower2k["state"])
        self.assertNotIn("08:00", c._tower2k["state"])

    def test_no_notice_says_where_it_is(self):
        from realm import features
        c, r = self._runner(map_after=12921)
        orig = features.in_window
        features.in_window = lambda win, now=None: True
        try:
            self.assertFalse(r.tower2k())
        finally:
            features.in_window = orig
        self.assertIn("sảnh 12921", c._tower2k["state"])

    def test_lobby_walks_captured_path_then_event_gate(self):
        c, r = self._runner(map_after=12921)
        gates = []

        def event_gate(x, y, idx, dest, max_transit=22):
            gates.append((x, y, idx, dest))
            c.current_map = dest
            return True
        c._event_gate = event_gate
        self.assertTrue(r._tower2k_enter({"dest_map": 12922}, {}))
        self.assertEqual(gates, [(384, 420, 2, 12922)])
        moves = [b for op, b in c.sent if op == 0x06]
        self.assertEqual(moves[-1], (384, 420))             # tới đúng cổng trong capture

    def test_already_in_lobby_skips_event_select(self):
        c, r = self._runner()
        c.current_map = 12921
        c.go_to_event = lambda ev: self.fail("đang ở sảnh thì không chọn lại sự kiện")
        c._event_gate = lambda x, y, idx, dest, max_transit=22: setattr(c, "current_map", dest) or True
        self.assertTrue(r._tower2k_enter({"dest_map": 12922}, {}))
        self.assertEqual(c.current_map, 12922)



def appear_pkt(ent, name, scene=12922):
    """S:003-000 PlayerAppear như capture 29/11: tên UTF-8, độ dài ở body[46]."""
    body = bytearray(46)
    body[2:10] = ent
    body[21:23] = scene.to_bytes(2, "little")
    raw = name.encode("utf-8")
    body += bytes([len(raw)]) + raw + b"\x01\x00\x7f\x46" + bytes(20)
    return b"\xc0\x91" + (7 + len(body)).to_bytes(2, "little") + b"\x00\x00\x03" + bytes(body)


class NameTest(unittest.TestCase):
    def test_real_capture_bytes_vo_ky(self):
        body_tail = bytes.fromhex("0856c3b4204be1bbb501007f46")
        pkt = appear_pkt(b"\xa4\xce\xdf\x4c\x83\x8d\x03\x00", "x")
        pkt = pkt[:7 + 46] + body_tail + bytes(20)
        ent, name, scene = tk.parse_appear_name(pkt)
        self.assertEqual(name, "Vô Kỵ")
        self.assertEqual(scene, 12922)

    def test_dispatch_fixes_names_then_gather_finds_friend(self):
        class Base:
            def _dispatch(self, op, pkt):
                pass
        cls = type("C2", (Base,), {})
        tk.patch_client(cls)
        c = FakeClient(12922)
        c.__class__ = type("FC", (FakeClient, cls), {})
        c.char_name = "\u1302"
        friend = b"\x05" * 8
        c._dispatch(0x03, appear_pkt(friend, "Vô Kỵ"))
        c._dispatch(0x03, appear_pkt(c.self_entity, "NhịDươngGia"))
        self.assertEqual(c.char_name, "NhịDươngGia")
        g = tk.Gather(c, ["vô kỵ", "Ai Đó"], [])
        g.tick()
        self.assertIn((0x0D, b"\x07\x00" + friend), c.sent)
        st = {m["name"]: m["state"] for m in g.members()}
        self.assertIn("bot đang thấy: Vô Kỵ", st["Ai Đó"])



class WalkTest(unittest.TestCase):
    def test_resample_merges_tiny_steps_and_keeps_hops_short(self):
        path = [[1484, 489], [1422, 480], [1417, 478], [1395, 472], [1390, 473], [1300, 484], [1295, 482]]
        pts = tk.resample((1484, 489), path)
        self.assertEqual(pts[-1], (1295, 482))
        self.assertLess(len(pts), len(path))                # 7 điểm (có điểm cách 5) -> 2 bước
        prev = (1484, 489)
        for p in pts:
            self.assertLessEqual(((p[0] - prev[0]) ** 2 + (p[1] - prev[1]) ** 2) ** .5, tk.STEP_LEN + 1)
            prev = p

    def test_walk_waits_by_distance(self):
        c = FakeClient()
        c.pos = (0, 0)
        slept = []
        old_time, old_gap = tk.time, tk.STEP_GAP
        tk.time, tk.STEP_GAP = NS(time=_time.time, sleep=slept.append), 0.45
        try:
            tk.walk(c, [[140, 0], [280, 0], [300, 0]], threading.Event())
        finally:
            tk.time, tk.STEP_GAP = old_time, old_gap
        self.assertAlmostEqual(slept[0], 140 / tk.WALK_SPEED, places=2)
        self.assertAlmostEqual(slept[2], max(0.08, 20 / tk.WALK_SPEED), places=2)



class DialogTrackTest(unittest.TestCase):
    def test_dialog_packets_in_tower_update_fight_marker(self):
        class Base:
            def _dispatch(self, op, pkt):
                pass
        cls = type("C3", (Base,), {})
        tk.patch_client(cls)
        c = cls()
        c.current_map = 12938
        c._last_dialog_evt = 0.0
        c._dispatch(0x14, b"\xc0\x91\x0b\x00\x00\x00\x14\x01\x00\x00\x00")
        self.assertGreater(c._last_dialog_evt, 0)
        c.current_map = 12001                     # ngoài tháp: để ts_bot tự lo
        c._last_dialog_evt = 0.0
        c._dispatch(0x14, b"\xc0\x91\x0b\x00\x00\x00\x14\x01\x00\x00\x00")
        self.assertEqual(c._last_dialog_evt, 0.0)



class ResumeTest(unittest.TestCase):
    def test_stopped_on_floor_gathers_there_and_climbs_from_there(self):
        from realm import features
        c = FakeClient(12938)
        c.state.realm_mode = None
        c.state.support_combat = False
        friend = b"\x05" * 8
        c.entity_names = {friend: {"Bạn"}}
        c.go_to_event = lambda ev: self.fail("đang trong tháp thì không về điểm đầu")
        cfg = NS(event_hom_nay=lambda k: {"dest_map": 12922})
        r = features.Runner(c, cfg, {"tower2k": {"names": ["Bạn"]}}, threading.Event())
        r._loadout_on = lambda mode: False
        r._loadout_off = lambda mode, sw: None
        r._heal_party = lambda: None
        seen = {}

        def fake_run(self):
            seen["map"] = self.c.current_map
            return True, "xong"
        orig_run, orig_tick = tk.Climb.run, tk.Gather.tick

        def tick(self):
            orig_tick(self)
            c.party_members = [c.self_entity, friend]
        tk.Climb.run, tk.Gather.tick = fake_run, tick
        try:
            self.assertTrue(r.tower2k())
        finally:
            tk.Climb.run, tk.Gather.tick = orig_run, orig_tick
        self.assertEqual(seen["map"], 12938)
        self.assertIn((0x0D, b"\x07\x00" + friend), c.sent)   # mời ngay tại tầng 15
        self.assertTrue(c._tower2k["resume"])



class BossWaitTest(unittest.TestCase):
    def test_waits_on_team_page_instead_of_giving_up(self):
        c = FakeClient(12939)
        clock = {"t": 1000.0}
        old = tk.time
        tk.time = NS(time=lambda: clock["t"], sleep=lambda s: clock.__setitem__("t", clock["t"] + s))
        presses = {"n": 0}

        def on_send(op, body):
            if body == b"\x06\x00":
                presses["n"] += 1
                if presses["n"] == 1:                  # trang 2 = loại 5: chờ cả đội
                    c._tk_page_type, c._tk_page_at = 5, clock["t"]
                if clock["t"] > 1030:                  # đội đồng ý sau ~30 s -> vào trận
                    c.state.in_battle = True
        c.on_send = on_send
        try:
            ok = tk.dialog_until_battle(c, cap_n=15, gap=0.7)
        finally:
            tk.time = old
        self.assertTrue(ok)
        self.assertGreater(clock["t"], 1030)

    def test_normal_dialog_still_gives_up_after_cap(self):
        c = FakeClient(12930)
        old = tk.time
        tk.time = NS(time=_time.time, sleep=lambda s: None)
        try:
            self.assertFalse(tk.dialog_until_battle(c, cap_n=15, gap=0.7))
        finally:
            tk.time = old
        self.assertEqual(len([1 for op, b in c.sent if b == b"\x06\x00"]), 15)



class AfterFightDialogTest(unittest.TestCase):
    def _run(self, c, open_until):
        clock = {"t": 1000.0}
        old = tk.time
        tk.time = NS(time=lambda: clock["t"], sleep=lambda s: clock.__setitem__("t", clock["t"] + s))

        def on_send(op, body):
            if body == b"\x06\x00" and clock["t"] >= open_until:   # animation xong -> 0d đóng thoại
                tk._track_dialog(c, b"\xc0\x91\x09\x00\x00\x00\x14\x0d\x00")
        c.on_send = on_send
        try:
            return tk.close_dialog(c), clock["t"]
        finally:
            tk.time = old

    def test_waits_through_dragon_animation(self):
        c = FakeClient(12939)
        tk._track_dialog(c, bytes.fromhex("c0911800000014010000000001010302000000000000e04c"))
        self.assertTrue(c._tk_dialog_open)
        ok, t = self._run(c, open_until=1017)          # capture: ~17 s mới bấm qua được
        self.assertTrue(ok)
        self.assertFalse(c._tk_dialog_open)
        self.assertGreaterEqual(t, 1017)

    def test_closed_dialog_returns_at_once(self):
        c = FakeClient(12939)
        c._tk_dialog_open = False
        ok, t = self._run(c, open_until=0)
        self.assertTrue(ok)
        self.assertEqual(c.sent, [])

    def test_gives_up_after_wait(self):
        c = FakeClient(12939)
        c._tk_dialog_open = True
        ok, t = self._run(c, open_until=10 ** 9)
        self.assertFalse(ok)
        self.assertLessEqual(t, 1000 + tk.AFTER_WAIT + tk.BOSS_PRESS_GAP)


class LossTest(unittest.TestCase):
    def test_own_side_dead(self):
        c = FakeClient()
        c.state.char = NS(hp=0, hp_max=2143)
        c.state.pet = NS(hp=0, hp_max=4240)
        self.assertTrue(tk.own_side_dead(c))
        c.state.pet.hp = 10
        self.assertFalse(tk.own_side_dead(c))

    def test_next_point_closed_means_previous_lost_then_retry(self):
        c = ClimbTest()._client(12938)
        cl = tk.Climb(c, threading.Event(), heal_party=lambda: None, max_fails=10)
        calls = []
        # log 29/11: idx5 "won" (thật ra thua) -> idx4 không mở -> đánh lại idx5 -> thắng thật
        script = iter(["won", None, "won", "won", "won"])

        def fight(step):
            calls.append(step["idx"])
            return next(script)
        cl._fight = fight
        f = next(x for x in tk.climb_floors() if x["scene"] == 12938)
        why = cl._do_floor(f)
        self.assertEqual(calls, [5, 4, 5, 4, 3])
        self.assertEqual(why, "next")


if __name__ == "__main__":
    unittest.main()


class RoundResetTest(unittest.TestCase):
    """Reset lượt 2 ở NPC Bắc Đẩu Tinh Quân (capture 03/12 16:36)."""

    def _client(self, notice):
        c = FakeClient(tk.ENTRY_MAP)
        c.realm_notices, c.realm_notice_seq = [], 0

        def say(text):
            c.realm_notice_seq += 1
            c.realm_notices.append((c.realm_notice_seq, 0.0, text))
        c.say = say
        if notice:
            say(notice)
        menu = bytes.fromhex("13000101012100020297") + "Lượt 1 đang ở tầng 33/33. Đi tiếp lượt 1 Đi lại từ đầu".encode()

        def on_send(op, body):
            if op == 0x14 and body == b"\x01\x00\x01\x00":
                c._tk_menu = (_time.time(), menu)
            if op == 0xE0:
                say("Đã sang lượt 2/2, tiến độ về tầng 1.")
        c.on_send = on_send
        return c

    def test_finished_round_one_resets_at_npc(self):
        c = self._client("Bạn đang ở lượt 1/2 (tầng 33/33, tính cả sảnh...")
        self.assertIsNone(tk.prepare_round(c, threading.Event(), 0))
        self.assertIn((0x14, b"\x01\x00\x01\x00"), c.sent)
        self.assertIn((0xE0, bytes.fromhex("130001020201")), c.sent)

    def test_unfinished_round_goes_straight_in(self):
        c = self._client("Bạn đang ở lượt 1/2 (tầng 15/33, ...")
        self.assertIsNone(tk.prepare_round(c, threading.Event(), 0))
        self.assertEqual(c.sent, [])

    def test_both_rounds_done_stops(self):
        c = self._client("Bạn đang ở lượt 2/2 (tầng 33/33, ...")
        self.assertIn("hết 2/2 lượt", tk.prepare_round(c, threading.Event(), 0))
        self.assertEqual(c.sent, [])

    def test_no_notice_no_npc(self):
        c = self._client(None)
        self.assertIsNone(tk.prepare_round(c, threading.Event(), 0))
        self.assertEqual(c.sent, [])

    def test_menu_packet_is_remembered(self):
        class Base:
            def _dispatch(self, op, pkt):
                pass
        cls = type("C9", (Base,), {})
        tk.patch_client(cls)
        c = cls()
        c._dispatch(0xE0, b"\xc0\x91\x0d\x00\x00\x00\xe0\x13\x00\x01\x01\x01")
        self.assertEqual(c._tk_menu[1][:2], b"\x13\x00")
