import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from realm import legend_lohk as L, lohk_api as A  # noqa: E402
import test_legend_lohk as T  # noqa: E402


class Api(unittest.TestCase):
    def test_start_status_stop(self):
        L._sleep = lambda *_: None
        import tempfile
        A._runtime_dir = tempfile.gettempdir
        fake = T.FakeClient([T.full(0xFF8B)] * 50, {})
        real = (A.sess.connect, A.sess.alive)
        A.sess.connect = lambda tab, u, p, log=print: fake      # đăng nhập qua kết nối chung của tab
        A.sess.alive = lambda tab: None
        fake.close = lambda: None
        try:
            r = json.loads(A.lohk_start("t1", "u", "p", json.dumps({"target": 60, "gold": 20, "per_board": 3})))
            self.assertTrue(r["ok"])
            for _ in range(100):
                s = json.loads(A.lohk_status("t1", 0))
                if not s["running"]:
                    break
                time.sleep(0.02)
            self.assertFalse(s["running"])
            self.assertIn("20 vàng", s["summary"])
            self.assertTrue(any("TỔNG" in x or "Dừng:" in x for x in s["lines"]))
            s2 = json.loads(A.lohk_status("t1", s["next"]))
            self.assertEqual(s2["lines"], [])
        finally:
            A.sess.connect, A.sess.alive = real

    def test_logout(self):
        r = A._Run()
        closed = []
        A._RUNS["t3"] = r
        A.sess._SESS["t3"] = type("C", (), {"close": lambda self: closed.append(1), "alive": False})()
        self.assertTrue(json.loads(A.lohk_logout("t3"))["ok"])
        self.assertTrue(r.stop.is_set())
        self.assertEqual(closed, [1])
        self.assertIn("Đã đăng xuất", json.loads(A.lohk_status("t3", 0))["lines"][-1])

    def test_prizes_list_and_seen(self):
        import tempfile
        d = tempfile.mkdtemp()
        A._runtime_dir = lambda: d
        rows = json.loads(A.lohk_prizes())
        ids = [r["id"] for r in rows]
        self.assertIn("ff8b", ids)
        self.assertTrue(all(r["tier"] == 4 for r in rows))       # chỉ quà từng ở ô Hoàng Kim
        self.assertNotIn("ff88", ids)                             # Phiếu Rút Thẻ mới thấy ở hạng 3
        A._record_seen([{"idx": 1, "tier": 4, "item": 0x1234, "qty": 1}, {"idx": 2, "tier": 4, "item": 0xFF88, "qty": 5}])
        rows = json.loads(A.lohk_prizes())
        self.assertIn("1234", [r["id"] for r in rows])
        self.assertIn("ff88", [r["id"] for r in rows])            # gặp ở hạng 4 thì có trong danh sách

    def test_start_with_prize(self):
        L._sleep = lambda *_: None
        import tempfile
        d = tempfile.mkdtemp()
        A._runtime_dir = lambda: d
        # Phiếu Rút Thẻ ở ô Hoàng Kim (hạng 4) mới là giải đặc biệt, x1 hạng 1 chỉ là quà thường
        b = T.board([(1, 4, 0xFF88, 5), (2, 3, 0x6450, 1), (3, 1, 0xFF88, 1)] + [(i, 1, 0xB485, 10) for i in range(4, 26)])
        fake = T.FakeClient([b] * 20, {})
        fake.prize_for = lambda n: 1
        real = (A.sess.connect, A.sess.alive)
        A.sess.connect = lambda tab, u, p, log=print: fake
        A.sess.alive = lambda tab: None
        fake.close = lambda: None
        try:
            self.assertTrue(json.loads(A.lohk_start("t4", "u", "p", json.dumps({"target": 10, "prize": "ff88"})))["ok"])
            for _ in range(100):
                s = json.loads(A.lohk_status("t4", 0))
                if not s["running"]:
                    break
                time.sleep(0.02)
            self.assertEqual(s["got"], 10)
            self.assertEqual(len(s["wins"]), 2)
            self.assertEqual(s["count_name"], L.item_name(0xFF88))
        finally:
            A.sess.connect, A.sess.alive = real

    def test_needs_password(self):
        self.assertFalse(json.loads(A.lohk_start("t2", "u", ""))["ok"])


if __name__ == "__main__":
    unittest.main()
