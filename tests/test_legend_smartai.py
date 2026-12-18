"""AUTO thông minh (realm/legend_smartai.py): chia dame trong lượt + bỏ khống chế / buff ở trận dễ."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from realm import legend_smartai as AI  # noqa: E402

SINGLE, AOE, CC, SHIELD = 10006, 10008, 13046, 10010     # Địa Nha, Phi Sa Tẩu Thạch, Vô Tận Lam Phong, Kết Giới


def unit(col, row, hp, maxhp, kind=3, rid=10004, lv=30, **kw):
    return AI.Unit(col=col, row=row, kind=kind, rid=rid, master=0, hp=hp, maxhp=maxhp, sp=200, maxsp=200, lv=lv,
                   el=1, **kw)


def team():
    me = unit(0, 2, 1000, 1000, kind=1, rid=1, mine=True, main=True, ally=True)
    pet = unit(1, 2, 1000, 1000, kind=4, rid=10001, mine=True, ally=True)
    return me, pet


def ai_with(dmg, team_dmg=None):
    ai = AI.SmartAI()
    ai.turn = 1
    ai.raw = lambda u, sid, bump=False: (5, dmg.get(sid, 0), 0) if sid in dmg else (0, 0.0, 0)
    ai.team_dmg = team_dmg
    return ai


class SpreadDamage(unittest.TestCase):
    def test_measured_damage_finishes_two_targets_not_one(self):
        me, pet = team()
        foes = [unit(2, r, h, m) for r, (h, m) in enumerate([(3000, 3000), (655, 1000), (3000, 3000),
                                                              (252, 2000), (3000, 3000)])]
        units = [me, pet] + foes
        ai = ai_with({SINGLE: 700})
        a = ai.decide(me, [SINGLE], units)
        b = ai.decide(pet, [SINGLE], units)
        self.assertEqual({a[1].pos, b[1].pos}, {(2, 1), (2, 3)})

    def test_booking_resets_next_turn(self):
        me, pet = team()
        units = [me, pet, unit(2, 0, 500, 500), unit(2, 4, 3000, 3000)]
        ai = ai_with({SINGLE: 700})
        ai.decide(me, [SINGLE], units)
        self.assertTrue(ai.booked)
        ai.turn = 2
        self.assertEqual(ai.decide(me, [SINGLE], units)[1].pos, (2, 0))

    def test_all_booked_dead_still_attacks(self):
        me, pet = team()
        units = [me, pet, unit(2, 2, 300, 1000)]
        ai = ai_with({SINGLE: 700})
        ai.decide(me, [SINGLE], units)
        sid, tgt, _ = ai.decide(pet, [SINGLE], units)
        self.assertEqual((sid, tgt.pos), (SINGLE, (2, 2)))

    def test_no_measurement_prefers_lower_hp_on_tie(self):
        me, _ = team()
        units = [me, unit(2, 0, 3000, 3000), unit(2, 1, 1500, 3000), unit(2, 2, 3000, 3000)]
        self.assertEqual(ai_with({}).decide(me, [SINGLE], units)[1].pos, (2, 1))

    def test_spread_off_keeps_focus(self):
        me, pet = team()
        units = [me, pet, unit(2, 1, 655, 1000), unit(2, 3, 252, 2000)]
        ai = ai_with({SINGLE: 700})
        ai.cfg["spread_damage"] = False
        a, b = ai.decide(me, [SINGLE], units), ai.decide(pet, [SINGLE], units)
        self.assertEqual(a[1].pos, b[1].pos)


class EasyFight(unittest.TestCase):
    def weak(self):
        me, pet = team()
        return me, pet, [me, pet] + [unit(2, r, 500, 500, lv=10) for r in range(5)]

    def test_easy_fight_attacks_instead_of_cc_and_shield(self):
        me, pet, units = self.weak()
        ai = ai_with({AOE: 400}, team_dmg=2000)
        self.assertEqual(ai.decide(me, [CC, SHIELD, AOE], units)[0], AOE)
        self.assertEqual(ai.decide(pet, [CC, SHIELD, AOE], units)[0], AOE)

    def test_unknown_damage_keeps_old_order(self):
        me, _, units = self.weak()
        self.assertEqual(ai_with({AOE: 400}, team_dmg=None).decide(me, [CC, SHIELD, AOE], units)[0], CC)

    def test_hard_fight_keeps_control(self):
        me, _, units = self.weak()
        self.assertEqual(ai_with({AOE: 400}, team_dmg=300).decide(me, [CC, SHIELD, AOE], units)[0], CC)

    def test_boss_never_easy(self):
        me, _ = team()
        units = [me, unit(2, 2, 100, 100000, kind=AI.BOSS_KINDS[0])]
        self.assertFalse(ai_with({AOE: 400}, team_dmg=99999).easy(units))


class FighterTeamDamage(unittest.TestCase):
    def test_team_dmg_needs_every_unit_measured(self):
        f = AI.Fighter.__new__(AI.Fighter)
        me, pet = team()
        rows = {("nv", SINGLE): (3, 700.0, 0)}
        f.raw = lambda u, sid, bump=False: rows.get(("nv" if u.main else u.npc, sid), (0, 0.0, 0))
        f.skills_of = lambda u: [SINGLE]
        foes = [unit(2, 0, 500, 500)]
        self.assertIsNone(f._team_dmg([me, pet], foes))
        rows[(10001, AI.ATTACK)] = (3, 200.0, 0)
        self.assertEqual(f._team_dmg([me, pet], foes), 900.0)


if __name__ == "__main__":
    unittest.main()


class LearnPersist(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, AI.LEARN_FILE)
        self._old = AI.learn_path
        AI.learn_path = lambda: self.path

    def tearDown(self):
        AI.learn_path = self._old

    def client(self, pid=77):
        from types import SimpleNamespace as NS
        return NS(player_id=pid, listeners=[], last_pkts={}, rules={}, send=lambda *a: None)

    def test_round_trip_keeps_keys_and_other_players(self):
        AI.save_learn(1, {("nv", SINGLE): [3, 2100, 3], (10001, AI.ATTACK, "mob"): [5, 900, 5]})
        AI.save_learn(2, {("nv", AOE): [4, 1600, 12]})
        self.assertEqual(AI.load_learn(1), {("nv", SINGLE): [3, 2100, 3], (10001, AI.ATTACK, "mob"): [5, 900, 5]})
        self.assertEqual(AI.load_learn(2), {("nv", AOE): [4, 1600, 12]})

    def test_corrupt_file_ignored(self):
        with open(self.path, "w") as f:
            f.write("{hỏng")
        self.assertEqual(AI.load_learn(1), {})
        self.assertTrue(AI.save_learn(1, {("nv", SINGLE): [3, 2100, 3]}))
        self.assertEqual(len(AI.load_learn(1)), 1)

    def test_fighter_saves_after_battle_and_next_run_loads(self):
        c = self.client()
        f = AI.Fighter(c, smart=True)
        f._start([unit(0, 2, 1000, 1000, kind=1, rid=77), unit(2, 2, 500, 500)])
        f._learn(f.units[(0, 2)], SINGLE, [(2, 2, 0, [(AI.HP, -700)])])
        f.units[(2, 2)].hp = 0
        f._end()
        c2 = self.client()                     # lần chạy sau: client mới, bộ nhớ trống
        f2 = AI.Fighter(c2, smart=True)
        f2._start([unit(0, 2, 1000, 1000, kind=1, rid=77), unit(2, 2, 500, 500)])
        self.assertEqual(c2.dmg_learn[("nv", SINGLE)], [1, 700, 1])
        self.assertEqual(f2.raw(f2.units[(0, 2)], SINGLE)[:2], (1, 700.0))

    def test_other_character_not_loaded(self):
        AI.save_learn(1, {("nv", SINGLE): [3, 2100, 3]})
        c = self.client(pid=2)
        f = AI.Fighter(c, smart=True)
        f._start([unit(0, 2, 1000, 1000, kind=1, rid=2), unit(2, 2, 500, 500)])
        self.assertFalse(getattr(c, "dmg_learn", {}))

    def test_cap_halves_but_keeps_average(self):
        c = self.client()
        f = AI.Fighter(c, smart=True)
        f._start([unit(0, 2, 1000, 1000, kind=1, rid=77), unit(2, 2, 99999, 99999)])
        me = f.units[(0, 2)]
        for _ in range(AI.LEARN_CAP + 5):
            f._learn(me, SINGLE, [(2, 2, 0, [(AI.HP, -500)])])
        n, dmg, hits = c.dmg_learn[("nv", SINGLE)]
        self.assertLessEqual(n, AI.LEARN_CAP)
        self.assertAlmostEqual(dmg / hits, 500.0)
