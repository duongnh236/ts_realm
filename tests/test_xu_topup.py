"""Nạp / mua xu đỏ Lò Hoàng Kim (sellId 44) với server giả, theo UIPoke.lua + Logic/UISell.lua."""
import json
import os
import socket
import struct
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from realm import legend_lohk as L, legend_session as sess, lohk_api as A  # noqa: E402
import test_legend_lohk as T  # noqa: E402


def thing(iid, qty):
    """ThingData 36 byte như client H5 (mã u16, số lượng i32, ...)."""
    return struct.pack("<Hi", iid, qty) + bytes(30)


def wire(op, sub, body):
    return L.frame(op, sub, body)


class XuServer:
    """Đăng nhập -> bảng Lò, xu 10, vàng 1000, túi có 50 Xu Đỏ ở ô 3. Trả lời sellId 44 như server thật."""

    def __init__(self, xu=10, gold=1000, bag_xu=50, fail_reason=None):
        self.xu, self.gold, self.bag_xu, self.fail = xu, gold, bag_xu, fail_reason
        self.got = []
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(2)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        c, _ = self.srv.accept()
        buf = bytearray()
        args = b""
        while True:
            try:
                d = c.recv(65536)
            except OSError:
                return
            if not d:
                return
            buf += bytes(x ^ L.XOR for x in d)
            for p in L.split_frames(buf):
                op, sub, body = p[6], p[7], p[9:]
                self.got.append((op, sub, body))
                if op == 1 and sub == 0:
                    c.sendall(L.frame(0x5C, 2, bytes(T.full(0xFF8B)[9:])))
                    c.sendall(wire(0x5C, 1, struct.pack("<H", self.xu)))
                    c.sendall(wire(0x23, 5, struct.pack("<II", self.gold, 0)))
                    items = [(1, thing(0x1234, 2))] + ([(3, thing(L.XU_ITEM, self.bag_xu))] if self.bag_xu else [])
                    c.sendall(wire(0x17, 5, b"\x00" + struct.pack("<H", len(items))
                                   + b"".join(bytes([i]) + t for i, t in items)))
                elif op == 0x54 and sub == 1 and struct.unpack_from("<H", body)[0] == L.XU_SELL:
                    args = body[2:]
                    if self.fail:
                        c.sendall(wire(0x54, 1, struct.pack("<HBBI", L.XU_SELL, 0, self.fail, 0)))
                    elif len(args) == 2:                      # nạp từ túi
                        n = struct.unpack("<H", args)[0]
                        c.sendall(wire(0x54, 1, struct.pack("<HBHH", L.XU_SELL, 255, L.XU_ITEM, n)))
                    else:                                     # mua: 0, số
                        n = struct.unpack("<HH", args)[1]
                        c.sendall(wire(0x54, 1, struct.pack("<HBI", L.XU_SELL, 1, n * L.XU_PRICE)))
                elif op == 0x54 and sub == 2:
                    kind, sell = body[0], struct.unpack_from("<H", body, 1)[0]
                    if kind == 1:                             # dùng vật phẩm: ô túi + args
                        slot, n = body[3], struct.unpack_from("<H", body, 4)[0]
                        assert slot == 3 and body[4:] == args
                        self.bag_xu -= n
                        c.sendall(wire(0x17, 9, bytes([3]) + struct.pack("<i", n)))
                    else:                                     # trả vàng: args
                        assert body[3:] == args
                        n = struct.unpack_from("<H", body, 5)[0]
                        self.gold -= n * L.XU_PRICE
                        c.sendall(wire(0x23, 5, struct.pack("<II", self.gold, 0)))
                    self.xu += n
                    c.sendall(wire(0x5C, 1, struct.pack("<H", self.xu)))
                    c.sendall(wire(0x54, 2, struct.pack("<HB", sell, 1)))


def client(srv):
    c = L.LegendClient(host="127.0.0.1", port=srv.port, log=lambda m: None)
    c.connect("u", "p")
    c.wait(lambda: c.gold is not None and c.items, 3)
    return c


class Parse(unittest.TestCase):
    def test_bag_packets(self):
        p = bytes(x ^ L.XOR for x in wire(0x17, 5, b"\x00" + struct.pack("<H", 2) + b"\x01" + thing(5, 7)
                                         + b"\x04" + thing(L.XU_ITEM, 99)))
        self.assertEqual(L.parse_bag_all(p), {1: (5, 7), 4: (L.XU_ITEM, 99)})
        p = bytes(x ^ L.XOR for x in wire(0x17, 8, b"\x02" + thing(L.XU_ITEM, 3) + b"\x01"))
        self.assertEqual(L.parse_bag_set(p), (2, L.XU_ITEM, 3))
        p = bytes(x ^ L.XOR for x in wire(0x17, 9, b"\x02" + struct.pack("<i", 1)))
        self.assertEqual(L.parse_bag_del(p), (2, 1))

    def test_uisell(self):
        p = bytes(x ^ L.XOR for x in wire(0x54, 1, struct.pack("<HBHH", 44, 255, L.XU_ITEM, 9)))
        self.assertEqual(L.parse_uisell(p), {"sub": 1, "sell": 44, "kind": 255, "item": L.XU_ITEM, "count": 9})
        p = bytes(x ^ L.XOR for x in wire(0x54, 2, struct.pack("<HBBI", 44, 0, 5, 0)))
        self.assertEqual(L.parse_uisell(p)["reason"], 5)


class Topup(unittest.TestCase):
    def test_login_shows_money_and_bag(self):
        s = XuServer()
        c = client(s)
        self.assertEqual((c.counter, c.gold, c.xu_in_bag()), (10, 1000, 50))
        c.close()

    def test_bag_first_then_gold(self):
        s = XuServer()
        c = client(s)
        r = c.topup(20)                                        # auto: túi có xu -> dùng túi
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["source"], r["added"], c.counter, c.xu_in_bag()), ("bag", 20, 30, 30))
        self.assertIn((0x54, 1, struct.pack("<HH", 44, 20)), s.got)
        self.assertIn((0x54, 2, struct.pack("<BHBH", 1, 44, 3, 20)), s.got)
        r = c.topup(5, "gold")
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["price"], c.counter, c.gold), (45, 35, 955))
        self.assertIn((0x54, 2, struct.pack("<BHHH", 2, 44, 0, 5)), s.got)
        c.close()

    def test_price_limit_and_cap(self):
        s = XuServer(xu=990, bag_xu=0)
        c = client(s)
        r = c.topup(500, "gold", max_price=50)                 # chỉ còn chỗ 9 xu = 81 vàng > 50
        self.assertFalse(r["ok"])
        self.assertIn("vượt giới hạn", r["error"])
        self.assertEqual(c.counter, 990)
        r = c.topup(500, "auto")
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["source"], r["count"], c.counter), ("gold", 9, 999))
        self.assertIn("đầy", c.topup(1)["error"])
        c.close()

    def test_server_refuses(self):
        s = XuServer(bag_xu=0, fail_reason=5)
        c = client(s)
        r = c.topup(10, "gold")
        self.assertFalse(r["ok"])
        self.assertIn("không đủ tiền", r["error"])
        self.assertIn("không có Xu Đỏ", c.topup(10, "bag")["error"])
        c.close()


class AutoTopupInRun(unittest.TestCase):
    def test_run_tops_up_when_out_of_xu(self):
        L._sleep = lambda *_: None
        c = T.FakeClient([T.full(0xFF8B)] * 3, {})
        c.counter = 2                                          # đủ lật ô 1 (1 xu), ô 2 cần 3
        calls = []

        def topup(cost):
            calls.append(cost)
            c.counter += 100
            return 100
        st = L.run("u", "p", {0xFF8B}, max_refresh=1, client=c, log=lambda *_: None, topup=topup)
        self.assertEqual(calls, [3])
        self.assertEqual(st["xu_added"], 100)
        self.assertEqual(st["xu_spent"], 2 + 100 - c.counter)


class Api(unittest.TestCase):
    def test_status_and_topup_via_shared_session(self):
        s = XuServer()
        c = client(s)
        sess._SESS["tx"] = c
        try:
            st = json.loads(A.lohk_status("tx", 0))
            self.assertEqual((st["connected"], st["xu_now"], st["gold_now"], st["xu_bag"]), (True, 10, 1000, 50))
            self.assertTrue(json.loads(A.lohk_topup("tx", "15", "bag", ""))["ok"])
            for _ in range(100):
                if not json.loads(A.lohk_status("tx", 0))["topup_busy"]:
                    break
                threading.Event().wait(0.05)
            st = json.loads(A.lohk_status("tx", 0))
            self.assertEqual((st["xu_now"], st["xu_bag"]), (25, 35))
            self.assertTrue(any("Đã nạp 15 xu đỏ" in x for x in st["lines"]))
        finally:
            sess.close("tx")


if __name__ == "__main__":
    unittest.main()
