import json
import tempfile
import threading
import unittest
from unittest import mock

from realm import soul_api as A
from realm import legend_soul as S
from tests.test_legend_soul import FakeServer, rsoul


def _nap(s):
    # không dùng time.sleep: test_realm thay time.sleep bằng hàm rỗng cho cả tiến trình
    threading.Event().wait(s)


class Api(unittest.TestCase):
    def test_load_bag_protect_compound(self):
        d = tempfile.mkdtemp()
        fs = FakeServer([rsoul(i, 59500 + i) for i in range(1, 7)] + [rsoul(60, 59562)])
        with mock.patch.object(A, "_runtime_dir", return_value=d), \
                mock.patch.object(S.SoulClient.__init__, "__defaults__", ("127.0.0.1", fs.port, print)):
            self.assertTrue(json.loads(A.soul_load("t1", "u", "p"))["ok"])
            for _ in range(50):
                if json.loads(A.soul_status("t1"))["loaded"]:
                    break
                _nap(0.1)
            bag = json.loads(A.soul_bag("t1"))
            self.assertEqual(bag["count"], 7)
            self.assertEqual(bag["souls"][0]["quality"], 2)           # lam đứng đầu
            A.soul_protect("t1", "1", "true")
            self.assertTrue(json.loads(A.soul_start("t1", json.dumps({"qualities": [0], "delay": 0})))["ok"])
            for _ in range(50):
                st = json.loads(A.soul_status("t1"))
                if not st["running"]:
                    break
                _nap(0.1)
            self.assertEqual(st["rounds"], 1)                        # 5 trắng còn ghép được (1 đã giữ)
            self.assertIn("hết bộ 3", st["reason"])
            A.soul_logout("t1")

    def test_keep_lists_accept_names(self):
        r = A._rules("tn", {"keep_ids": "quan vu, 59501", "keep_skills": "%s" % S.skill_name(11025).upper()})
        self.assertEqual(r["protect_ids"], {59580, 59501})
        self.assertIn(11025, r["protect_skills"])
        self.assertEqual(A._ids_or_names("khong co ten nay", {1: "A"}), set())

    def test_catalog(self):
        c = json.loads(A.soul_catalog())
        self.assertEqual(len(c["souls"]), 94)
        self.assertEqual(c["souls"][0]["quality"], 3)                # tím trước
        names = [k["name"] for k in c["skills"]]
        self.assertEqual(len(names), len(set(names)))                # gộp theo tên
        self.assertEqual(sum(len(k["ids"]) for k in c["skills"]),
                         sum(1 for v in S.soul_data()["skills"].values() if (v or "").strip()))
        self.assertIn(11025, next(k["ids"] for k in c["skills"] if k["name"] == S.skill_name(11025)))


if __name__ == "__main__":
    unittest.main()
