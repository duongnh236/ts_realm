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
        real = L.LegendClient
        L.LegendClient = lambda log=print: fake
        fake.connect = lambda *a: None
        fake.close = lambda: None
        try:
            # client giả không đi qua connect -> run() gọi connect vì client=None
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
            L.LegendClient = real

    def test_logout(self):
        r = A._Run()
        closed = []
        r.client = type("C", (), {"close": lambda self: closed.append(1)})()
        A._RUNS["t3"] = r
        self.assertTrue(json.loads(A.lohk_logout("t3"))["ok"])
        self.assertTrue(r.stop.is_set())
        self.assertEqual(closed, [1])
        self.assertIn("Đã đăng xuất", json.loads(A.lohk_status("t3", 0))["lines"][-1])

    def test_needs_password(self):
        self.assertFalse(json.loads(A.lohk_start("t2", "u", ""))["ok"])


if __name__ == "__main__":
    unittest.main()
