"""Phó bản đơn TS Legend (realm/legend_pb.py) — gói mẫu từ capture 09/12/2026 11:21 (PB 3), tên nhân vật đã đổi."""
import os
import socket
import struct
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from realm import legend_lohk as L, legend_pb as P  # noqa: E402
import test_legend_lohk as T  # noqa: E402

PID = 0x2264
ROSTER = bytes.fromhex(
    "0bfa006812000101642200000000000000000000000000000000030283090000d401000083090000d40100005f0000010a5465"
    "7374506c6179657201015f00000000000000000900c916831a1c2753090000000002020465f5054dac5a9c5d05c95e205db8"
    "60115cfd5b00000000000104c2b1000000000000c2b164220000000000000203910c000069060000910c0000690600008e0000"
    "08000104ceb1000000000000ceb164220000000000000201990900002b060000990900002b06000093000003000104cdb10000"
    "00000000cdb164220000000000000204430f0000e1050000430f0000e105000093000007000104cfb1000000000000cfb16422"
    "000000000000020078100000ed03000078100000ed0300008e0000010001077045000000000000704500000000000000000002"
    "932600002c010000932600002c0100005f000004")
END = bytes.fromhex("2f0c000003000441ff05000000b8ff1e000000c47e0100000084ffd0070000")
SWEEP_OK = bytes.fromhex("2f05000003000341ff02000000b8ff1e000000c47e01000000")


def pkt(body):
    """thân từ op (op sub 00 ...) -> khung đã giải XOR như LegendClient._on nhận."""
    return b"\xc0\x91" + struct.pack("<H", 6 + len(body)) + b"\x00\x00" + body


class Parse(unittest.TestCase):
    def test_roster_from_capture(self):
        r = P.parse_roster(pkt(ROSTER), PID)
        # đúng 5 nguồn lệnh client gửi trong capture (nhân vật 3-2 + 4 đồ đệ hàng 2), quái 0-2
        self.assertEqual(sorted(r["mine"]), [(2, 0), (2, 1), (2, 3), (2, 4), (3, 2)])
        self.assertEqual(r["foes"], [(0, 2)])

    def test_end_and_sweep(self):
        e = P.parse_result(pkt(END), 0x0C)
        self.assertEqual((e["code"], e["id"]), (0, 3))
        self.assertEqual(e["rewards"], [(0xFF41, 5), (0xFFB8, 30), (0x7EC4, 1), (0xFF84, 2000)])
        s = P.parse_result(pkt(SWEEP_OK), 0x05)
        self.assertEqual((s["code"], s["id"], len(s["rewards"])), (0, 3, 3))
        self.assertEqual(P.parse_result(pkt(bytes.fromhex("2f050009")), 0x05)["code"], 9)
        self.assertEqual(P.parse_result(pkt(bytes.fromhex("2f040000")), 0x04)["code"], 0)

    def test_command_layout(self):
        class R:
            def randint(self, a, b):
                return b
        # C:32-01 capture: 03 02 00 02 15 27 aa c9 (nguồn, đích, skill, 2 byte kiểm)
        self.assertEqual(P.command((3, 2), (0, 2), 0x2715, R()), bytes.fromhex("030200021527dcff"))


class Server:
    """Server giả: PB 3 hợp cấp (lượt miễn phí chưa có dấu quét -> phải đánh), mua tối đa 3 lượt giá 50/100/150."""

    def __init__(self):
        self.got = []
        self.free, self.mark, self.bought, self.gold = 1, False, 0, 1000
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(2)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def send(self, op, sub, body=b""):
        self.c.sendall(L.frame(op, sub, body))

    def serve(self):
        self.c, _ = self.srv.accept()
        buf = bytearray()
        while True:
            try:
                d = self.c.recv(65536)
            except OSError:
                return
            if not d:
                return
            buf += bytes(x ^ L.XOR for x in d)
            for p in L.split_frames(buf):
                self.on(p[6], p[7], p[9:])

    def on(self, op, sub, body):
        self.got.append((op, sub, body))
        if (op, sub) == (1, 0):
            self.send(1, 2, b"\x00\x01\x00\x01\x00" + struct.pack("<q", PID) + bytes(10))
            self.send(0x5C, 2, T.full(0xFF8B)[9:])
            self.send(0x23, 5, struct.pack("<II", self.gold, 0))
        elif (op, sub) == (0x2F, 0x05):
            did = struct.unpack_from("<H", body)[0]
            if did != 3:
                self.send(0x2F, 0x05, b"\x02")
            elif self.free <= 0:
                self.send(0x2F, 0x05, b"\x04")
            elif not self.mark:
                self.send(0x2F, 0x05, b"\x09")
            else:
                self.free -= 1
                self.send(0x2F, 0x05, SWEEP_OK[3:])
        elif (op, sub) == (0x2F, 0x02):
            self.free -= 1
            self.send(0x2F, 0x02, b"\x00")
            self.send(0x2F, 0x14, b"\x03\x00")
        elif (op, sub) == (0x14, 0x08):
            self.send(0x14, 0x01, bytes(15))              # bước sự kiện -> client bấm 14-06
        elif (op, sub) == (0x14, 0x06):
            self.send(0x0B, 0xFA, ROSTER[3:])
            self.send(0x34, 0x01)
        elif (op, sub) == (0x32, 0x01):
            if sum(1 for g in self.got if g[:2] == (0x32, 1)) == 5:     # 5 lệnh của lượt -> thắng
                self.send(0x0B, 0x00, struct.pack("<q", PID) + b"\x00\x00")
                self.mark = True
                self.send(0x2F, 0x0C, END[3:])
        elif (op, sub) == (0x0D, 0x04):
            self.send(0x2F, 0x0A, struct.pack("<q", PID) + b"\x03")
        elif (op, sub) == (0x54, 0x01):
            if self.bought >= 3:
                self.send(0x54, 1, struct.pack("<HBB", 13, 0, 11) + bytes(4))
            else:
                self.send(0x54, 1, struct.pack("<HBI", 13, 1, 50 * (self.bought + 1)))
        elif (op, sub) == (0x54, 0x02):
            self.bought += 1
            self.free += 1
            self.gold -= 50 * self.bought
            self.send(0x23, 5, struct.pack("<II", self.gold, 0))
            self.send(0x2F, 0x04, b"\x00")
            self.send(0x54, 2, struct.pack("<HB", 13, 1))


class Run(unittest.TestCase):
    def test_free_fight_then_buy_and_sweep_until_max(self):
        s = Server()
        c = L.LegendClient("127.0.0.1", s.port, log=lambda *a: None)
        c.connect("u", "p", timeout=3)
        self.addCleanup(c.close)
        self.assertEqual(c.player_id, PID)
        lines = []
        st = P.run(c, ids=[2, 3], log=lines.append, sleep=lambda x: None)
        row = st["dungeons"][3]
        self.assertEqual((row["fought"], row["swept"], row["bought"], row["gold"]), (1, 3, 3, 300))
        self.assertEqual(st["dungeons"][2]["note"], P.RESULT[2])
        self.assertEqual(st["rewards"][0xFF41], 5 + 3 * 2)
        sent = [(op, sub, b) for op, sub, b in s.got]
        # đúng byte như client trong capture
        self.assertIn((0x2F, 0x02, bytes.fromhex("030000")), sent)
        self.assertIn((0x14, 0x08, bytes.fromhex("0200")), sent)
        self.assertIn((0x54, 0x01, bytes.fromhex("0d000300")), sent)
        self.assertIn((0x54, 0x02, bytes.fromhex("020d000300")), sent)
        self.assertIn((0x0D, 0x04, struct.pack("<q", PID)), sent)
        cmds = [b for op, sub, b in sent if (op, sub) == (0x32, 1)]
        self.assertEqual(sorted(b[:2] for b in cmds), [b"\x02\x00", b"\x02\x01", b"\x02\x03", b"\x02\x04", b"\x03\x02"])
        for b in cmds:
            self.assertEqual(b[2:6], b"\x00\x02" + struct.pack("<H", P.ATTACK))
            self.assertTrue(1 <= b[6] <= 220)
        self.assertIn("đã mua tối đa", st["dungeons"][3]["note"])

    def test_budget_stops_buying(self):
        s = Server()
        s.mark = True
        c = L.LegendClient("127.0.0.1", s.port, log=lambda *a: None)
        c.connect("u", "p", timeout=3)
        self.addCleanup(c.close)
        st = P.run(c, ids=[3], max_gold=120, log=lambda *a: None, sleep=lambda x: None)
        row = st["dungeons"][3]
        self.assertEqual((row["swept"], row["bought"], st["gold"]), (2, 1, 50))     # 50 ok, 100 > 70 còn lại
        self.assertEqual(st["why"], "hết ngân sách vàng")

    def test_no_buy(self):
        s = Server()
        s.mark = True
        c = L.LegendClient("127.0.0.1", s.port, log=lambda *a: None)
        c.connect("u", "p", timeout=3)
        self.addCleanup(c.close)
        st = P.run(c, ids=[3], buy=False, log=lambda *a: None, sleep=lambda x: None)
        self.assertEqual((st["dungeons"][3]["swept"], st["bought"]), (1, 0))
        self.assertFalse([g for g in s.got if g[0] == 0x54])


TEAM_SWEEP = bytes.fromhex("2f0500000100086a8801000000e6ea01000000e7ea0100000041ff0a000000b8ff32000000657d01000000f97d01"
                           "0000005f8503000000")


class TeamServer(Server):
    """PB đội (capture 11:27): PB 1 có dấu quét, giá mua 100/200/300; PB 15 chưa đánh lần nào (mã 9) -> bot tạo
    phòng để tự đánh (server giả từ chối: mã 5)."""

    def on(self, op, sub, body):
        if (op, sub) == (0x2F, 0x05):
            self.got.append((op, sub, body))
            did = struct.unpack_from("<H", body)[0]
            if did == 15:
                self.send(0x2F, 0x05, b"\x09")
            elif did != 1:
                self.send(0x2F, 0x05, b"\x02")
            elif self.free <= 0:
                self.send(0x2F, 0x05, b"\x04")
            else:
                self.free -= 1
                self.send(0x2F, 0x05, TEAM_SWEEP[3:])
        elif (op, sub) == (0x2F, 0x02):
            self.got.append((op, sub, body))
            self.send(0x2F, 0x02, b"\x05")                # không vào được phòng
        elif (op, sub) == (0x54, 0x01) and self.bought < 3:
            self.got.append((op, sub, body))
            self.send(0x54, 1, struct.pack("<HBI", 13, 1, 100 * (self.bought + 1)))
        elif (op, sub) == (0x54, 0x02):
            self.got.append((op, sub, body))
            self.bought += 1
            self.free += 1
            self.send(0x2F, 0x04, b"\x00")
            self.send(0x54, 2, struct.pack("<HB", 13, 1))
        else:
            super().on(op, sub, body)


class Team(unittest.TestCase):
    def test_parse_team_sweep(self):
        r = P.parse_result(pkt(TEAM_SWEEP), 0x05)
        self.assertEqual((r["code"], r["id"], len(r["rewards"])), (0, 1, 8))

    def test_ids(self):
        self.assertEqual(P.ids_for("solo"), list(range(2, 14)))
        self.assertIn(1, P.ids_for("team"))
        self.assertIn(14, P.ids_for("team"))
        self.assertTrue(P.dname(14).startswith("[Đội] Ngày Tàn Hoạn Quan"))

    def test_team_sweep_buy_until_max_and_fight_unswept(self):
        s = TeamServer()
        c = L.LegendClient("127.0.0.1", s.port, log=lambda *a: None)
        c.connect("u", "p", timeout=3)
        self.addCleanup(c.close)
        st = P.run(c, ids=[1, 15, 16], log=lambda *a: None, sleep=lambda x: None)
        row = st["dungeons"][1]
        self.assertEqual((row["swept"], row["fought"], row["bought"], row["gold"]), (4, 0, 3, 600))
        self.assertEqual(st["dungeons"][15]["note"], P.RESULT[5])
        self.assertEqual(st["dungeons"][16]["note"], P.RESULT[2])
        sent = s.got
        self.assertIn((0x2F, 0x05, bytes.fromhex("0100")), sent)          # đúng byte capture
        self.assertIn((0x54, 0x01, bytes.fromhex("0d000100")), sent)
        self.assertIn((0x54, 0x02, bytes.fromhex("020d000100")), sent)
        self.assertEqual([g for g in sent if g[:2] == (0x2F, 0x02)], [(0x2F, 0x02, bytes.fromhex("0f0000"))])


if __name__ == "__main__":
    unittest.main()


class MultiTab(unittest.TestCase):
    """Mỗi tab = 1 tài khoản, chạy phó bản riêng cùng lúc (pb_api theo tab)."""

    def test_two_tabs_run_at_once(self):
        import json
        import time
        from realm import legend_session as sess, pb_api as A
        servers = {"a": TeamServer(), "b": TeamServer()}

        class Fake(L.LegendClient):
            def __init__(self, log=print):
                self._log = log

            def connect(self, user, pw, timeout=3):
                L.LegendClient.__init__(self, "127.0.0.1", servers[user].port, log=self._log)
                return L.LegendClient.connect(self, user, pw, timeout=timeout)

        old = sess.S.SoulClient
        sess.S.SoulClient = Fake
        self.addCleanup(setattr, sess.S, "SoulClient", old)
        self.addCleanup(sess.close, "tA")
        self.addCleanup(sess.close, "tB")
        opts = json.dumps({"ids": [1], "buy": True})
        self.assertTrue(json.loads(A.pb_start("tA", "a", "p", opts))["ok"])
        self.assertTrue(json.loads(A.pb_start("tB", "b", "p", opts))["ok"])
        end = time.time() + 30
        while time.time() < end and (A._RUNS["tA"].running or A._RUNS["tB"].running):
            time.sleep(0.1)
        for t in ("tA", "tB"):
            st = json.loads(A.pb_status(t, 0))
            self.assertFalse(st["running"])
            self.assertEqual((st["runs"], st["bought"], st["gold"]), (4, 3, 600), st["lines"])
        self.assertIsNot(sess.get("tA"), sess.get("tB"))
