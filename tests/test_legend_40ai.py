"""🌌 40 ải đặc biệt (Đường Địa Ngục / Đường Thiên Giới): hộp thoại chọn đường mới (capture VPN 19/12/2026 19:04–19:31)."""
import time
import unittest

from realm import legend_events as E

# Chữ hộp thoại đúng như S:02-0a trong legend_vpn_20261219_174701.pcap (parse_msg)
PICK = ("\x01M40 Ải Đặc Biệt: Đường Địa Ngục / Đường Thiên Giới\nĐịa Ngục T5+T7 · Thiên Giới T3+T7 · 08:00-23:00\n"
        "Hôm nay mở cả hai đường, chọn đường đi\x1eĐường Địa Ngục 40 ải\x1f/40พิเศษ hell\x1eĐường Thiên Giới 40 ải\x1f"
        "/40พิเศษ heaven\x1eĐóng\x1f")
PICK_T3 = ("\x01M40 Ải Đặc Biệt: Đường Địa Ngục / Đường Thiên Giới\nĐịa Ngục T5+T7 · Thiên Giới T3+T7 · 08:00-23:00\n"
           "Hôm nay mở Đường Thiên Giới, chọn đường đi\x1eĐường Thiên Giới 40 ải\x1f/40พิเศษ heaven\x1eĐóng\x1f")
HELL = ("\x01MĐường Địa Ngục 40 ải\nĐịa Ngục T5+T7 · Thiên Giới T3+T7 · 08:00-23:00 · Đang mở\nTầng tiếp: 1/40 · Hôm nay "
        "đã qua 0 tầng\nLv15 trở lên · Tổ đội 1-5, đội trưởng bắt đầu · Thưởng tầng mỗi ngày 1 lần (đường nào cũng được)"
        "\x1eTự đánh\x1f/40พิเศษ hell ออโต้\x1eĐánh từng lượt\x1f/40พิเศษ hell รอบ\x1eXem thưởng từng tầng\x1f/40พิเศษ hell "
        "รางวัล\x1eSang Đường Thiên Giới 40 ải\x1f/40พิเศษ heaven\x1eVề thành\x1f/40พิเศษ ออก\x1eĐóng\x1f")
HELL_DONE = ("\x01MĐường Địa Ngục 40 ải\nĐịa Ngục T5+T7 · Thiên Giới T3+T7 · 08:00-23:00 · Đang mở\nHôm nay đã qua đủ 40 "
             "tầng!\nLv15 trở lên · Tổ đội 1-5, đội trưởng bắt đầu · Thưởng tầng mỗi ngày 1 lần (đường nào cũng được)\x1e"
             "Xem thưởng từng tầng\x1f/40พิเศษ hell รางวัล\x1eSang Đường Thiên Giới 40 ải\x1f/40พิเศษ heaven\x1eVề thành\x1f"
             "/40พิเศษ ออก\x1eĐóng\x1f")
HEAVEN_OLD = ("\x01MĐường Thiên Giới 40 ải\nTầng tiếp: 7/40 · Hôm nay đã qua 6 tầng\x1eTự đánh\x1f/40พิเศษ heaven ออโต้"
              "\x1eĐánh từng lượt\x1f/40พิเศษ heaven รอบ\x1eVề thành\x1f/40พิเศษ ออก\x1eĐóng\x1f")


class ParseTest(unittest.TestCase):
    def test_hop_thoai_chon_duong(self):
        self.assertEqual([("hell", "/40พิเศษ hell"), ("heaven", "/40พิเศษ heaven")], E.parse_tt_pick(PICK))
        self.assertIsNone(E.parse_tt(PICK))                 # hộp thoại chọn đường không phải hộp thoại tầng
        self.assertIsNone(E.parse_tt_pick(HELL))

    def test_duong_dia_nguc(self):
        m = E.parse_tt(HELL)
        self.assertEqual((1, 0, False, "hell"), (m["next"], m["done"], m["all"], m["way"]))
        self.assertEqual(["/40พิเศษ hell ออโต้"], m["auto"])
        self.assertEqual("/40พิเศษ ออก", m["out"])
        d = E.parse_tt(HELL_DONE)
        self.assertTrue(d["all"])
        self.assertEqual([], d["auto"])

    def test_duong_thien_gioi_cu_van_doc_duoc(self):
        m = E.parse_tt(HEAVEN_OLD)
        self.assertEqual((7, 6, "heaven"), (m["next"], m["done"], m["way"]))


class FakeClient:
    def __init__(self, old_server=False, pick=PICK):
        self.listeners = []
        self.alive = True
        self.scene = 12001
        self.sent = []
        self.old = old_server
        self.pick = pick
        self.w = None

    def send(self, op, sub, body=b""):
        self.sent.append((op, sub, bytes(body)))
        if op == 0x4D:
            if self.old:                                     # server cũ: sang map Thiên Giới luôn + hộp thoại
                self.scene = 60962
                self.w.msgs.append((time.time(), 0, HEAVEN_OLD))
            else:
                self.w.msgs.append((time.time(), 0, self.pick))


class FakeCtx:
    def __init__(self, c):
        self.c = c
        self.w = E._Watch(c)
        c.w = self.w
        self.said, self.logs, self.maps = [], [], 0
        self.stop = lambda: False
        self.log = self.logs.append
        self.sleep = lambda s: None

    def say(self, cmd):
        self.said.append(cmd)
        if cmd == "/40พิเศษ hell":
            self.c.scene = 60961
            self.w.msgs.append((time.time(), 0, HELL))
        elif cmd == "/40พิเศษ heaven":
            self.c.scene = 60962
            self.w.msgs.append((time.time(), 0, HEAVEN_OLD))

    def wait_scene(self, cond, timeout):
        return cond(self.c.scene)

    def after_map(self):
        self.maps += 1


def menu(k, s):
    return s.startswith("\x01M") and E.parse_tt(s) is not None


class EnterTest(unittest.TestCase):
    def test_chon_dia_nguc(self):
        ctx = FakeCtx(FakeClient())
        cmd = [""]
        m, why = E._tt_enter(ctx, "hell", cmd, menu, timeout=2)
        self.assertEqual("", why)
        self.assertEqual(["/40พิเศษ hell"], ctx.said)
        self.assertEqual(60961, ctx.c.scene)
        self.assertEqual("hell", m["way"])
        self.assertEqual("/40พิเศษ hell", cmd[0])
        self.assertEqual((0x4D, 0x03, b"\x0a\x01"), ctx.c.sent[0])
        self.assertEqual(1, ctx.maps)

    def test_chon_thien_gioi(self):
        ctx = FakeCtx(FakeClient())
        m, why = E._tt_enter(ctx, "heaven", [""], menu, timeout=2)
        self.assertEqual(["/40พิเศษ heaven"], ctx.said)
        self.assertEqual("heaven", m["way"])

    def test_tu_chon_lay_duong_dau(self):
        ctx = FakeCtx(FakeClient())
        m, why = E._tt_enter(ctx, "", [""], menu, timeout=2)
        self.assertEqual(["/40พิเศษ hell"], ctx.said)        # T7 đường đầu = Địa Ngục

    def test_duong_chua_mo_thi_di_duong_dang_mo(self):
        ctx = FakeCtx(FakeClient(pick=PICK_T3))
        m, why = E._tt_enter(ctx, "hell", [""], menu, timeout=2)
        self.assertEqual(["/40พิเศษ heaven"], ctx.said)
        self.assertTrue(any("chưa mở" in x for x in ctx.logs))

    def test_server_cu_sang_map_luon(self):
        ctx = FakeCtx(FakeClient(old_server=True))
        m, why = E._tt_enter(ctx, "", [""], menu, timeout=2)
        self.assertEqual("", why)
        self.assertEqual([], ctx.said)
        self.assertEqual(7, m["next"])

    def test_khong_co_gi_thi_bao_loi(self):
        c = FakeClient()
        c.send = lambda op, sub, body=b"": None
        ctx = FakeCtx(c)
        m, why = E._tt_enter(ctx, "hell", [""], menu, timeout=0.2)
        self.assertIsNone(m)
        self.assertIn("chưa vào được 40 ải đặc biệt", why)


if __name__ == "__main__":
    unittest.main()
