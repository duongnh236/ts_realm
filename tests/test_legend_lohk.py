"""Test Lò Hoàng Kim TS Legend (gói mẫu lấy từ capture 06/12 00:27)."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from realm import legend_lohk as L  # noqa: E402


def plain(op, sub, body=b""):
    return b"\xc0\x91" + struct.pack("<H", 9 + len(body)) + b"\x00\x00" + bytes([op, sub, 0]) + body


def board(entries, pos=None):
    """pos: {stt quà: ô đã lật ra quà đó} (bảng đã lật dở)."""
    pos = pos or {}
    body = bytes([len(entries)])
    for idx, tier, item, qty in entries:
        body += bytes([idx, tier]) + struct.pack("<HI", item, qty) + bytes([pos.get(idx, 0)]) + b"\x01\x00"
    return plain(0x5C, 0x02, body)


def full(top_item, qty=60, pos=None):
    es = [(1, 4, top_item, qty)] + [(i, 1, 0xB485, 10) for i in range(2, 26)]
    return board(es, pos)


class Parse(unittest.TestCase):
    def test_flip_packet_bytes(self):
        # C:092-003 ô 9 đúng như capture (đã XOR)
        self.assertEqual(bytes(b ^ 0xAD for b in L.frame(0x5C, 3, b"\x09")),
                         bytes.fromhex("c0910a0000005c030009"))

    def test_login_layout(self):
        raw = bytes(b ^ 0xAD for b in L.login_packet("abc", "xy"))
        self.assertEqual(raw[6:9], b"\x01\x00\x00")
        self.assertEqual(raw[9:18], L.LOGIN_HEAD)
        self.assertEqual(raw[18:22], b"\x03abc")
        self.assertEqual(raw[22:25], b"\x02xy")
        self.assertTrue(raw.endswith(L.LOGIN_TAIL))
        self.assertEqual(struct.unpack_from("<H", raw, 2)[0], len(raw))

    def test_board_from_capture(self):
        pkt = plain(0x5C, 0x02, bytes.fromhex("02" "01048bff3c00000000" "0100" "02038bff0a00000000" "0100"))
        b = L.parse_board(pkt)
        self.assertEqual(b[0], {"idx": 1, "tier": 4, "item": 0xFF8B, "qty": 60, "pos": 0})
        self.assertEqual(L.top_prize(b)["qty"], 60)

    def test_flip_counter_sell(self):
        self.assertEqual(L.parse_flip(plain(0x5C, 3, bytes.fromhex("011709"))), (True, 23, 9))
        self.assertEqual(L.parse_counter(plain(0x5C, 1, bytes.fromhex("c403"))), 964)
        self.assertEqual(L.parse_sell(plain(0x54, 1, bytes.fromhex("2e000105000000")), 1), (True, 5))
        self.assertEqual(L.parse_sell(plain(0x54, 2, bytes.fromhex("2e0001")), 2), (True, None))

    def test_gold(self):
        # S:035-005 capture: 9202 lúc đăng nhập, 9197 sau lần làm mới đầu
        self.assertEqual(L.parse_gold(plain(0x23, 5, bytes.fromhex("f223000000000000"))), 9202)
        self.assertEqual(L.parse_gold(plain(0x23, 5, bytes.fromhex("ed23000000000000"))), 9197)
        self.assertIsNone(L.parse_gold(plain(0x23, 6, bytes.fromhex("ed23000000000000"))))

    def test_split_frames(self):
        buf = bytearray(b"\x01" + plain(0x0A, 0) + plain(0x5C, 1, b"\xc4\x03")[:5])
        self.assertEqual(L.split_frames(buf), [plain(0x0A, 0)])
        buf += plain(0x5C, 1, b"\xc4\x03")[5:]
        self.assertEqual(L.parse_counter(L.split_frames(buf)[0]), 964)


class FakeClient:
    def __init__(self, boards, prize_at):
        self.boards = list(boards)
        self.board = L.parse_board(self.boards.pop(0))
        self.counter = 964
        self.prize_at = prize_at       # ô -> stt quà
        self.flipped = []
        self.refreshed = 0
        self._n = len(L.opened_tiles(self.board))   # giá lật = số ô đã mở * 2 + 1 (UIPoke.lua)

    def super_refresh(self, max_price=None):
        if not self.boards:
            raise RuntimeError("không đủ vàng")
        self.refreshed += 1
        self.board = L.parse_board(self.boards.pop(0))
        self._n = len(L.opened_tiles(self.board))
        return 5

    prize_for = staticmethod(lambda n: 2)

    def flip(self, tile):
        self.flipped.append(tile)
        self.counter -= 2 * self._n + 1
        self._n += 1
        return True, self.prize_for(len(self.flipped)), tile


def quiet(*_):
    pass


class Run(unittest.TestCase):
    def setUp(self):
        L._sleep = lambda *_: None

    def test_flip_fail_packet(self):
        self.assertEqual(L.parse_flip(plain(0x5C, 3, b"\x02\x03")), (False, 3, 0))
        b = L.parse_board(full(0xFF8B, pos={2: 7, 5: 11}))
        self.assertEqual(L.opened_tiles(b), {7, 11})

    def test_skip_tiles_opened_before(self):
        c = FakeClient([full(0xFF8B, pos={i: i + 1 for i in range(2, 24)})], {})   # 22 ô đã lật: 3..24
        st = L.run("u", "p", {0xFF8B}, max_refresh=0, flips_per_board=3, client=c, log=quiet)
        self.assertEqual(sorted(c.flipped), [1, 2, 25])          # chỉ lật ô chưa lật
        self.assertEqual(c.counter, 964 - (45 + 47 + 49))         # giá theo số ô đã lật trên bảng
        self.assertEqual(len(st["flips"]), 3)

    def test_server_says_tile_already_opened(self):
        c = FakeClient([full(0xFF8B)], {})
        orig = FakeClient.flip.__get__(c)
        bad = set()

        def flip(tile):
            if len(bad) < 2 and tile not in bad:                  # 2 ô đầu: server báo đã lật
                bad.add(tile)
                c.flipped.append(tile)
                return False, 3, 0
            return orig(tile)
        c.flip = flip
        st = L.run("u", "p", {0xFF8B}, max_refresh=0, flips_per_board=3, client=c, log=quiet)
        self.assertEqual(len(st["flips"]), 3)                     # vẫn lật đủ 3 ô, không dừng
        self.assertEqual(len(set(c.flipped)), len(c.flipped))     # không lật lại ô nào
        self.assertTrue(bad.isdisjoint(f["tile"] for f in st["flips"]))

    def test_board_full_and_other_errors(self):
        c = FakeClient([full(0xFF8B), full(0x6450)], {})
        c.flip = lambda tile: (False, 5, 0)
        st = L.run("u", "p", {0xFF8B}, max_refresh=1, client=c, log=quiet)
        self.assertEqual(c.refreshed, 1)                          # hết ô -> làm mới, không báo lỗi
        c = FakeClient([full(0xFF8B)], {})
        c.flip = lambda tile: (False, 6, 0)
        self.assertIn("không hợp lệ", L.run("u", "p", {0xFF8B}, client=c, log=quiet)["reason"])

    def test_low_tier_same_item_is_not_special(self):
        # capture thật: cùng bảng có Làm Mới Hoàng Kim x60 (hạng 4) và x10 (hạng 3)
        es = [(1, 4, 0xFF8B, 60), (2, 3, 0xFF8B, 10)] + [(i, 1, 0xB485, 10) for i in range(3, 26)]
        c = FakeClient([board(es), full(0x6450)], {})
        c.prize_for = lambda n: 2 if n == 1 else 3              # lần 1 trúng x10, rồi quà thường
        st = L.run("u", "p", prize=0xFF8B, prize_tier=4, target_item=0xFF8B, max_refresh=1, flips_per_board=3,
                   client=c, log=quiet)
        self.assertEqual(st["won_top"], 0)                      # x10 không phải giải đặc biệt
        self.assertEqual(st["wins"], [])
        self.assertEqual(len([f for f in st["flips"] if f["board"] == 1]), 3)   # vẫn lật tiếp bảng đó
        self.assertEqual(st["got"], 10)                         # vẫn cộng vào số Làm Mới Hoàng Kim
        c = FakeClient([board(es)], {})
        c.prize_for = lambda n: 1
        st = L.run("u", "p", prize=0xFF8B, prize_tier=4, target_item=0xFF8B, max_refresh=0, client=c, log=quiet)
        self.assertEqual((st["won_top"], st["wins"][0]["qty"], len(c.flipped)), (1, 60, 1))

    def test_board_with_only_low_tier_prize_is_skipped(self):
        es = [(1, 4, 0x6450, 1), (2, 3, 0xFF8B, 10)] + [(i, 1, 0xB485, 10) for i in range(3, 26)]
        c = FakeClient([board(es), full(0x6450)], {})
        L.run("u", "p", prize=0xFF8B, prize_tier=4, target_item=0xFF8B, max_refresh=1, client=c, log=quiet)
        self.assertEqual(c.flipped, [])

    def test_skip_board_when_prize_already_opened(self):
        c = FakeClient([full(0xFF8B, pos={1: 4}), full(0x6450)], {})
        L.run("u", "p", {0xFF8B}, max_refresh=1, client=c, log=quiet)
        self.assertEqual(c.flipped, [])
        self.assertEqual(c.refreshed, 1)

    def test_skip_unwanted_boards_then_flip_three(self):
        c = FakeClient([full(0x6450), full(0xB687), full(0xFF8B), full(0x6450)], {})
        st = L.run("u", "p", {0xFF8B}, max_refresh=3, client=c, log=quiet)
        self.assertEqual(c.refreshed, 3)
        self.assertEqual(len(c.flipped), 3)          # chỉ lật bảng có Hoàng Kim = ff8b
        self.assertEqual(st["boards"], 1)
        self.assertEqual(st["gold_spent"], 15)
        self.assertEqual(st["xu_spent"], 9)
        self.assertIn("làm mới", st["reason"])

    def test_target_tickets(self):
        c = FakeClient([full(0xFF8B, 60)] * 30, {})
        c.prize_for = lambda n: 1 if n % 2 == 0 else 2     # cứ lần lật thứ 2 trúng Hoàng Kim
        st = L.run("u", "p", target_qty=120, client=c, log=quiet)
        self.assertEqual(st["got"], 120)
        self.assertEqual(st["won_top"], 2)
        self.assertEqual(len(c.flipped), 4)
        self.assertEqual(c.refreshed, 1)                   # trúng thì làm mới, đủ thì dừng luôn
        self.assertIn("đủ 120", st["reason"])
        self.assertEqual(len(st["wins"]), 2)
        self.assertEqual(st["wins"][0]["qty"], 60)
        self.assertIn("Giải đặc biệt: 2 lần", L.summary(st))

    def test_live_state_and_quiet_log(self):
        lines, live = [], {}
        c = FakeClient([full(0x6450)] * 45 + [full(0xFF8B)], {})
        c.prize_for = lambda n: 1
        L.run("u", "p", target_qty=60, client=c, log=lines.append, state=live, quiet_refresh=True)
        self.assertEqual(live["refresh"], 45)
        self.assertEqual(len(live["wins"]), 1)
        refresh_lines = [x for x in lines if x.startswith("Làm mới")]
        self.assertEqual(len(refresh_lines), 3)        # #20, #40 và #45 (bảng đạt)

    def test_gold_limit(self):
        c = FakeClient([full(0x6450)] * 10, {})
        st = L.run("u", "p", max_gold=12, client=c, log=quiet)
        self.assertEqual(c.refreshed, 2)
        self.assertIn("12 vàng", st["reason"])

    def test_stop_when_gold_low(self):
        c = FakeClient([full(0x6450)] * 10, {})
        c.gold = 12
        orig = c.super_refresh

        def sr(max_price=None):
            c.gold -= 5
            return orig(max_price)
        c.super_refresh = sr
        st = L.run("u", "p", client=c, log=quiet)
        self.assertEqual(c.refreshed, 2)
        self.assertIn("hết vàng (còn 2", st["reason"])
        self.assertIn("Vàng: tiêu 10, còn 2", L.summary(st))

    def test_server_refuses_refresh(self):
        c = FakeClient([full(0x6450)], {})
        st = L.run("u", "p", client=c, log=quiet)
        self.assertIn("hết vàng", st["reason"])

    def test_out_of_xu(self):
        c = FakeClient([full(0xFF8B)] * 10, {})
        c.counter = 12                                     # đủ 1 bảng (9), bảng 2 lật 1 ô (1) còn 2 < 3
        st = L.run("u", "p", client=c, log=quiet)
        self.assertEqual(len(c.flipped), 4)
        self.assertIn("hết xu đỏ", st["reason"])
        self.assertEqual(st["xu_spent"], 10)
        self.assertIn("Xu đỏ: tiêu 10, còn 2", L.summary(st))
        self.assertIn("Quà đã nhận:\n  - %s x40 (4 lần)" % L.item_name(0xB485), L.summary(st))

    def test_xu_limit(self):
        c = FakeClient([full(0xFF8B)] * 10, {})
        st = L.run("u", "p", max_points=20, client=c, log=quiet)
        self.assertEqual(len(c.flipped), 7)
        self.assertIn("20 xu", st["reason"])

    def test_prize_low_tier_flips_and_counts(self):
        # Làm Mới Hoàng Kim nằm ở hạng 3 (stt 2): bảng có món này thì lật, trúng là giải đặc biệt
        with_ticket = board([(1, 4, 0x6450, 1), (2, 3, 0xFF8B, 10)] + [(i, 1, 0xB485, 10) for i in range(3, 26)])
        c = FakeClient([full(0x6450), with_ticket, full(0x6450)], {})
        c.prize_for = lambda n: 2
        seen = []
        st = L.run("u", "p", prize=0xFF8B, target_qty=10, client=c, log=quiet, on_board=seen.append)
        self.assertEqual(c.refreshed, 1)                   # bảng đầu không có vé -> làm mới
        self.assertEqual(len(c.flipped), 1)                # bảng 2 trúng vé ngay lần lật 1
        self.assertEqual(st["got"], 10)
        self.assertEqual(len(st["wins"]), 1)
        self.assertEqual(st["wins"][0]["item"], 0xFF8B)
        self.assertIn("đủ 10", st["reason"])
        self.assertEqual(len(seen), 2)
        self.assertIn(L.item_name(0xFF8B), L.summary(st))

    def test_prize_tier4_not_special(self):
        # chọn Phiếu Rút Thẻ: trúng Hoàng Kim (hạng 4) không tính là giải đặc biệt, không dừng bảng
        b = board([(1, 4, 0x6450, 1), (2, 2, 0xFF88, 5)] + [(i, 1, 0xB485, 10) for i in range(3, 26)])
        c = FakeClient([b, full(0x6450)], {})
        c.prize_for = lambda n: 1
        st = L.run("u", "p", prize=0xFF88, client=c, log=quiet)
        self.assertEqual(len(c.flipped), 3)
        self.assertEqual(st["wins"], [])
        self.assertEqual(st["won_top"], 0)

    def test_any_counts_wins(self):
        c = FakeClient([full(0x6450)] * 5, {})
        c.prize_for = lambda n: 1
        st = L.run("u", "p", set(), target_item=None, target_qty=2, client=c, log=quiet)
        self.assertEqual(st["got"], 2)
        self.assertEqual(len(st["wins"]), 2)
        self.assertEqual(len(c.flipped), 2)

    def test_log_file(self):
        import tempfile, json
        fd, path = tempfile.mkstemp()
        os.close(fd)
        c = FakeClient([full(0xFF8B)], {})
        c.prize_for = lambda n: 1
        L.run("u", "p", target_qty=60, client=c, log=quiet, log_file=path)
        with open(path) as f:
            rows = [json.loads(x) for x in f]
        os.remove(path)
        self.assertEqual(rows[0]["won"], 1)
        self.assertEqual(len(rows[0]["board"]), 25)


if __name__ == "__main__":
    unittest.main()
