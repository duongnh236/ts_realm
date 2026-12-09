"""Rút hồn (shop) + số xu + báo hồn hiếm + xuất/nhập danh sách giữ (tab Hồn TS Legend)."""
import json
import struct
import tempfile
import threading
import unittest
from unittest import mock

from realm import legend_soul as S
from realm import soul_api as A
from realm.legend_lohk import frame, split_frames
from tests.test_legend_soul import FakeServer, board_pkt, rsoul, soul, wire

# gói thật trong captures/PCAPdroid_09_thg 12_14_02_11.pcap (rút 10 lần bằng Xu Linh Hồn)
REAL_BUY = bytes.fromhex("050101" "02" "e180" "0a00" "0100" "00")
REAL_DRAW = bytes.fromhex("0a00" "a0e801000000" "a3e801000000" "42ff01000000" "a3e801000000" "a8e801000000"
                          "6fe801000000" "98e801000000" "41ff01000000" "a7e801000000" "ade801000000")


def raw(op, sub, body):
    return bytes(x ^ 0xAD for x in frame(op, sub, body))


def bag_pkt(coins):
    """S:023-005 kiểu TS Legend: [00][n u16] + bản ghi dài ngắn khác nhau + phần thừa ở cuối."""
    recs = b""
    for slot, (iid, q) in enumerate(coins):
        recs += bytes([slot + 3]) + struct.pack("<Hi", iid, q) + bytes(29 + slot * 3)
    return frame(0x17, 5, b"\x00" + struct.pack("<H", len(coins)) + recs + bytes(17))


class Parse(unittest.TestCase):
    def test_buy_body_matches_capture(self):
        self.assertEqual(S.gacha_body("gold", 10), REAL_BUY)
        # rút 1 lần xu vàng / 1 lần xu 7 màu: đúng byte trong capture 09/12 14:33 và 14:34
        self.assertEqual(S.gacha_body("gold", 1), bytes.fromhex("05010101e0800100010000"))
        self.assertEqual(S.gacha_body("rainbow", 1), bytes.fromhex("05010103778501000100" "00"))
        self.assertEqual(S.gacha_body("rainbow", 10), bytes.fromhex("05" "010104" "7885" "0a00" "0100" "00"))
        self.assertIn(("rainbow", 1), S.GACHA_VERIFIED)

    def test_draw_currency_mall(self):
        d = S.parse_draw(raw(0x17, 0x96, REAL_DRAW))
        self.assertEqual(len(d), 10)
        self.assertEqual(sum(q for i, q in d if i == S.COIN_GOLD), 1)
        self.assertEqual(sum(q for i, q in d if i == S.COIN_RAINBOW), 1)
        self.assertEqual(S.parse_currency(raw(0x23, 0x32, bytes.fromhex("0b05000000"))), (11, 5))
        self.assertEqual(S.parse_mall_result(raw(0x42, 3, bytes.fromhex("e18001"))), (32993, 1))
        self.assertEqual(S.parse_mall_msg(raw(0x42, 4, b"\x05")), 5)

    def test_bag_coins_variable_records(self):
        p = bytes(x ^ 0xAD for x in bag_pkt([(11, 3), (S.COIN_GOLD, 911), (7, 1), (S.COIN_RAINBOW, 4)]))
        self.assertEqual(S.find_bag_coins(p), {S.COIN_GOLD: (4, 911), S.COIN_RAINBOW: (6, 4)})


class Rare(unittest.TestCase):
    def test_keep_hit_and_alert(self):
        r = {"protect_ids": {59580}, "protect_skills": {999}}
        self.assertEqual(S.keep_hit(soul(1, 59501), r), "")
        self.assertIn("danh sách", S.keep_hit(soul(2, 59580), r))
        a = S.rare_alert(soul(3, 59501, skills=((999, 1),)), r, "rút")
        self.assertEqual((a["src"], a["sn"]), ("rút", "3"))
        self.assertIn("skill hiếm", a["reason"])

    def test_export_import_roundtrip(self):
        d = S.export_keep([11025, 999], [59580], [123456789012], {"qualities": [0, 1]})
        txt = json.dumps(d, ensure_ascii=False)
        r = S.import_keep(txt)
        self.assertEqual(r["keep_skills"], [999, 11025])
        self.assertEqual(r["keep_souls"], [59580])
        self.assertEqual(r["protect_sn"], [123456789012])
        self.assertEqual(r["options"], {"qualities": [0, 1]})
        self.assertEqual(d["keep_souls"][0]["name"], "Quan Vũ")
        with self.assertRaises(ValueError):
            S.import_keep('{"x": 1}')


class GachaServer(FakeServer):
    """FakeServer + túi đồ có xu + rút hồn như capture: trừ xu trong túi, tiền tệ 10, hồn mới, kết quả."""

    def __init__(self, bag, gold=25, rare_at=None):
        self.gold = gold
        self.cur = 0
        self.rare_at = rare_at
        self.draws = 0
        super().__init__(bag)

    def serve(self):
        c, _ = self.srv.accept()
        buf = bytearray()
        while True:
            try:
                d = c.recv(65536)
            except OSError:
                return
            if not d:
                return
            buf += bytes(x ^ 0xAD for x in d)
            for p in split_frames(buf):
                op, sub, body = p[6], p[7], p[9:]
                self.got.append((op, sub, body))
                if op == 1 and sub == 0:
                    c.sendall(board_pkt())
                    c.sendall(frame(0x5C, 1, struct.pack("<H", 100)))
                    c.sendall(bag_pkt([(S.COIN_GOLD, self.gold)]))
                    c.sendall(frame(0x23, 0x32, struct.pack("<BI", 10, 0)))
                    c.sendall(frame(0x23, 0x32, struct.pack("<BI", 11, 4)))
                    c.sendall(wire(8, struct.pack("<H", len(self.bag)) + b"".join(self.bag) + b"\x01"))
                elif op == 0x42 and sub == 1:
                    idx, sell, price = struct.unpack_from("<xxxBHH", body)
                    need = price - self.cur
                    if need > self.gold:
                        c.sendall(frame(0x42, 3, struct.pack("<HB", sell, 2)))
                        continue
                    self.gold -= need
                    self.draws += 1
                    c.sendall(frame(0x17, 9, bytes([3]) + struct.pack("<i", need)))
                    drop = 1 if self.draws == 1 else 0
                    self.cur = drop
                    c.sendall(frame(0x23, 0x32, struct.pack("<BI", 10, drop)))
                    souls = []
                    for i in range(price - drop):
                        self.next_sn += 1
                        sk = ((999, 1),) if self.rare_at == (self.draws, i) else ((11025, 1),)
                        souls.append(rsoul(self.next_sn, 59501 + i, skills=sk))
                    c.sendall(wire(8, struct.pack("<H", len(souls)) + b"".join(souls) + b"\x02"))
                    items = [(59501 + i, 1) for i in range(price - drop)] + [(S.COIN_GOLD, 1)] * drop
                    c.sendall(frame(0x17, 0x96, struct.pack("<H", len(items)) + b"".join(struct.pack("<HI", *x) for x in items)))
                    c.sendall(frame(0x42, 3, struct.pack("<HB", sell, 1)))
                elif op == S.OP and sub == 7:
                    c.sendall(wire(7, body))


class Live(unittest.TestCase):
    def test_draw_coins_rare_and_stop_when_out_of_coins(self):
        fs = GachaServer([rsoul(1, 59501)], gold=25, rare_at=(2, 3))
        c = S.SoulClient(host="127.0.0.1", port=fs.port, log=lambda m: None)
        c.connect("u", "p", timeout=5)
        c.wait(lambda: c.coins()["known"] and c.coins()["rainbow"] == 4, 3)
        self.assertEqual(c.coins()["gold"], 25)
        self.assertEqual(c.coins()["rainbow"], 4)
        logs = []
        st = S.run_draw(c, "gold", 10, 5, {"protect_skills": {999}, "auto_lock": True}, delay=0, log=logs.append)
        # 25 xu: lượt 1 trả 10 (rơi 1 xu), lượt 2 trả 9 -> còn 6 xu, lượt 3 không đủ 10
        self.assertEqual(st["draws"], 2)
        self.assertIn("hết", st["reason"])
        self.assertEqual(st["coin_drop"]["gold"], 1)
        self.assertEqual(st["souls_got"], 19)
        self.assertEqual(c.coins()["gold"], 6)
        self.assertEqual(len(st["rare"]), 1)
        self.assertEqual(st["rare"][0]["src"], "rút")
        self.assertTrue(any("HỒN HIẾM" in m for m in logs))
        self.assertEqual(sum(1 for o, s, _ in fs.got if o == S.OP and s == 7), 1)      # tự khoá hồn hiếm
        self.assertEqual(sum(1 for o, s, _ in fs.got if o == 0x42), 2)
        c.close()


def _nap(s):
    threading.Event().wait(s)


class Api(unittest.TestCase):
    def test_api_draw_status_export_import(self):
        d = tempfile.mkdtemp()
        fs = GachaServer([rsoul(1, 59501)], gold=30, rare_at=(1, 0))
        with mock.patch.object(A, "_runtime_dir", return_value=d), \
                mock.patch.object(S.SoulClient.__init__, "__defaults__", ("127.0.0.1", fs.port, print)):
            self.assertTrue(json.loads(A.soul_load("g1", "u", "p"))["ok"])
            for _ in range(50):
                if json.loads(A.soul_status("g1"))["loaded"]:
                    break
                _nap(0.1)
            opts = {"coin": "gold", "n": 10, "times": 1, "keep_skills": "999", "delay": 0}
            self.assertTrue(json.loads(A.soul_draw("g1", json.dumps(opts)))["ok"])
            for _ in range(50):
                st = json.loads(A.soul_status("g1"))
                if not st["running"]:
                    break
                _nap(0.1)
            self.assertEqual((st["mode"], st["draws"], st["rare_count"]), ("rút", 1, 1))
            self.assertEqual(st["coins"]["gold"], 21)
            A.soul_protect("g1", "777", "true")
            ex = json.loads(A.soul_export("g1", json.dumps({"keep_skills": "999,11025", "keep_ids": "59580"})))
            self.assertTrue(ex["name"].endswith(".json"))
            imp = json.loads(A.soul_import("g2", ex["text"]))
            self.assertEqual((imp["keep_skills"], imp["keep_souls"], imp["protected"]), ([999, 11025], [59580], 1))
            self.assertIn(777, A._load_protect("g2"))
            self.assertFalse(json.loads(A.soul_import("g2", "không phải json"))["ok"])
            A.soul_logout("g1")


if __name__ == "__main__":
    unittest.main()
