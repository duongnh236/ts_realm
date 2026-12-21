"""⏩ Chạy lần lượt nhiều event trong một lượt (realm/boss_api.run_chain + boss_start với opts.chain)."""
import json
import os
import shutil
import tempfile
import time
import unittest

from realm import boss_api as BA

VN = 7 * 3600


def at(hh, mm, day=19):
    """Giờ VN ngày 19/12/2026 (thứ 7) -> epoch."""
    return time.mktime((2026, 12, day, hh, mm, 0, 0, 0, 0)) - time.timezone - VN


class Clock:
    def __init__(self, t):
        self.t = t

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def item(mode, start="08:00", end="23:00"):
    return {"mode": mode, "title": BA._title(mode), "start": start, "end": end}


class ChainTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        self.r = BA._Run()
        self.r.st = BA._new_state("dianguc", 3)
        self.clock = Clock(at(10, 0))
        self.ran = []

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self.old_home
        shutil.rmtree(self.home, ignore_errors=True)

    def run_chain(self, items, results, reconnect=lambda: True, alive=lambda: True, who="fen"):
        """results: mode -> list trạng thái trả lần lượt (hoặc hàm(should_stop) -> trạng thái)."""
        def run_item(it, should_stop):
            self.ran.append(it["mode"])
            v = results[it["mode"]]
            v = v.pop(0) if isinstance(v, list) else v
            if isinstance(v, Exception):
                raise v
            return v(should_stop) if callable(v) else v
        return BA.run_chain(self.r, items, run_item, reconnect, alive=alive, done=lambda: BA.done_today(who, self.clock.t),
                            mark=lambda m: BA.mark_done(who, m, self.clock.t), now=self.clock.now, sleep=self.clock.sleep)

    def test_thu_7_dia_nguc_roi_thien_duong(self):
        res = self.run_chain([item("dianguc"), item("thienduong")],
                             {"dianguc": "XONG — đã hạ Diêm Vương, qua đủ 18 tầng",
                              "thienduong": "XONG — đã hạ Ngọc Đế, qua đủ 18 tầng"})
        self.assertEqual(["dianguc", "thienduong"], self.ran)
        self.assertEqual(["done", "done"], [x["result"] for x in res])
        self.assertEqual({"dianguc", "thienduong"}, set(BA.done_today("fen", self.clock.t)))
        self.assertTrue(self.r.st["state"].startswith("XONG — chuỗi 2/2"))
        self.assertTrue(any("⏩ 2/2 18 Tầng Thiên Đường: ▶ bắt đầu" in ln for ln in self.r.lines))

    def test_thua_du_gioi_han_van_sang_event_ke(self):
        res = self.run_chain([item("dianguc"), item("thienduong"), item("loidai")],
                             {"dianguc": "dừng: đã thua 3 lần (giới hạn 3)", "thienduong": RuntimeError("hỏng gói"),
                              "loidai": "XONG — đã qua đủ 40 tầng"})
        self.assertEqual(["dianguc", "thienduong", "loidai"], self.ran)
        self.assertEqual(["fail", "fail", "done"], [x["result"] for x in res])
        self.assertEqual({"loidai"}, set(BA.done_today("fen", self.clock.t)))

    def test_bam_dung_la_dung_ca_chuoi(self):
        def stop_here(should_stop):
            self.r.stop.set()
            self.assertTrue(should_stop())
            return "dừng theo yêu cầu"
        res = self.run_chain([item("dianguc"), item("thienduong")], {"dianguc": stop_here, "thienduong": "XONG"})
        self.assertEqual(["dianguc"], self.ran)
        self.assertEqual(["stopped", "stopped"], [x["result"] for x in res])
        self.assertIn("đã dừng theo yêu cầu", self.r.st["state"])

    def test_xong_hom_nay_roi_thi_bo_qua(self):
        BA.mark_done("fen", "dianguc", self.clock.t)
        res = self.run_chain([item("dianguc"), item("thienduong")], {"dianguc": "XONG", "thienduong": "XONG — Ngọc Đế"})
        self.assertEqual(["thienduong"], self.ran)
        self.assertEqual("skip", res[0]["result"])
        # tài khoản khác / ngày khác không bị bỏ qua
        self.assertEqual({}, BA.done_today("nick2", self.clock.t))
        self.assertEqual({}, BA.done_today("fen", self.clock.t + 86400))

    def test_het_gio_bo_qua_chua_toi_gio_thi_cho(self):
        self.clock.t = at(18, 50)
        res = self.run_chain([item("loidai", "08:00", "12:00"), item("thiengioi", "19:00", "23:00")],
                             {"loidai": "XONG", "thiengioi": "XONG — hôm nay đã qua đủ 40 tầng"})
        self.assertEqual(["thiengioi"], self.ran)            # 40 NPC đã đóng 12:00, Thiên Giới chờ tới 19:00 rồi chạy
        self.assertEqual(["skip", "done"], [x["result"] for x in res])
        self.assertGreaterEqual(BA._vn_min(self.clock.t), 19 * 60)
        self.assertTrue(any("chờ tới 19:00" in ln for ln in self.r.lines))

    def test_dung_khi_dang_cho(self):
        self.clock.t = at(7, 0)

        def sleep(s):
            self.r.stop.set()
        res = BA.run_chain(self.r, [item("dianguc")], lambda it, ss: "XONG", lambda: True,
                           now=self.clock.now, sleep=sleep)
        self.assertEqual("stopped", res[0]["result"])

    def test_toi_gio_dong_giua_chung_sang_event_ke(self):
        self.clock.t = at(22, 50)

        def long_run(should_stop):
            self.assertFalse(should_stop())
            self.clock.t = at(23, 1)                        # event đóng 23:00 trong lúc đánh
            self.assertTrue(should_stop())
            return "dừng theo yêu cầu"
        res = self.run_chain([item("dianguc"), item("tower", "", "")], {"dianguc": long_run, "tower": "XONG — đã tới tầng 100"})
        self.assertEqual(["timeout", "done"], [x["result"] for x in res])
        self.assertEqual(["dianguc", "tower"], self.ran)

    def test_mat_ket_noi_dang_nhap_lai_roi_chay_tiep_dung_event(self):
        logins = []
        res = self.run_chain([item("dianguc"), item("thienduong")],
                             {"dianguc": ["mất kết nối", "XONG — Diêm Vương"], "thienduong": "XONG"},
                             reconnect=lambda: logins.append(1) or True)
        self.assertEqual(["dianguc", "dianguc", "thienduong"], self.ran)
        self.assertEqual(["done", "done"], [x["result"] for x in res])
        self.assertEqual(1, len(logins))

    def test_khong_dang_nhap_lai_duoc_thi_dung_ca_chuoi(self):
        res = self.run_chain([item("dianguc"), item("thienduong")], {"dianguc": "mất kết nối", "thienduong": "XONG"},
                             reconnect=lambda: False)
        self.assertEqual(["dianguc"], self.ran)
        self.assertEqual(["disconnect", "stopped"], [x["result"] for x in res])
        self.assertIn("không đăng nhập lại được", self.r.st["state"])

    def test_loi_ma_ket_noi_rot_cung_tinh_mat_ket_noi(self):
        up = [True]

        def drop(should_stop):
            up[0] = False
            raise RuntimeError("socket closed")
        res = self.run_chain([item("dianguc")], {"dianguc": [drop, "XONG"]},
                             reconnect=lambda: up.__setitem__(0, True) or True, alive=lambda: up[0])
        self.assertEqual(["dianguc", "dianguc"], self.ran)
        self.assertEqual("done", res[0]["result"])


class ItemsTest(unittest.TestCase):
    def test_chi_giu_che_do_chay_duoc_khong_trung(self):
        got = BA._chain_items(json.dumps([{"mode": "dianguc", "start": "08:00", "end": "23:00"}, {"mode": "world"},
                                          {"mode": "2k"}, "thienduong", {"mode": "dianguc"}, {"mode": "bossdb"}, 5]))
        self.assertEqual(["dianguc", "thienduong"], [x["mode"] for x in got])
        self.assertEqual("18 Tầng Thiên Đường", got[1]["title"])

    def test_phase(self):
        self.assertEqual("wait", BA._phase(item("dianguc"), at(7, 59)))
        self.assertEqual("open", BA._phase(item("dianguc"), at(8, 0)))
        self.assertEqual("closed", BA._phase(item("dianguc"), at(23, 0)))
        self.assertEqual("open", BA._phase(item("tower", "", ""), at(3, 0)))
        self.assertEqual("open", BA._phase(item("x", "22:00", "02:00"), at(1, 0)))

    def test_kind(self):
        self.assertEqual("done", BA._kind("XONG — tuần này đã qua đủ 40 ải"))
        self.assertEqual("stopped", BA._kind("dừng theo yêu cầu"))
        self.assertEqual("disconnect", BA._kind("mất kết nối"))
        self.assertEqual("fail", BA._kind("dừng: tầng 3 ải 1 không vào được trận"))


class StartTest(unittest.TestCase):
    """boss_start(opts.chain) chạy cả chuỗi trên một luồng; danh sách rỗng / chỉ có event khác bảng thì báo lỗi."""

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        self.old = (BA.sess.alive, BA.sess.connect, BA._run_mode, BA._busy_other)
        self.ran = []

        class C:
            alive = True
            vpn = False
        BA.sess.alive = lambda tab: C()
        BA._busy_other = lambda tab: None

        def fake(r, c, mode, o, max_losses, smart, should_stop):
            self.ran.append((mode, max_losses, smart))
            r.st["state"] = "XONG — " + mode
            return r.st
        BA._run_mode = fake

    def tearDown(self):
        BA.sess.alive, BA.sess.connect, BA._run_mode, BA._busy_other = self.old
        BA._RUNS.pop("t9", None)
        if self.old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self.old_home
        shutil.rmtree(self.home, ignore_errors=True)

    def wait(self):
        for _ in range(200):
            if not BA.busy("t9"):
                return
            time.sleep(0.01)
        self.fail("chuỗi chưa xong")

    def test_chuoi_qua_boss_start(self):
        opts = {"mode": "chain", "smart": True, "max_losses": "2",
                "chain": [{"mode": "dianguc", "title": "18 Tầng Địa Ngục"}, {"mode": "thiengioi"}]}
        self.assertTrue(json.loads(BA.boss_start("t9", "Fen", "pw", json.dumps(opts)))["ok"])
        self.wait()
        self.assertEqual([("dianguc", 2, True), ("thiengioi", 2, True)], self.ran)  # thiengioi tự về 0 trong _run_mode
        st = json.loads(BA.boss_status("t9"))["boss"]
        self.assertEqual(2, st["chain"]["n"])
        self.assertEqual(["done", "done"], [x["result"] for x in st["chain"]["items"]])
        self.assertEqual({"dianguc", "thiengioi"}, set(json.loads(BA.boss_done_today("fen"))["done"]))

    def test_chuoi_rong(self):
        r = json.loads(BA.boss_start("t9", "Fen", "pw", json.dumps({"chain": [{"mode": "world"}, {"mode": "2k"}]})))
        self.assertFalse(r["ok"])
        self.assertFalse(BA.busy("t9"))

    def test_chay_le_xong_cung_ghi_xong_hom_nay(self):
        self.assertTrue(json.loads(BA.boss_start("t9", "Fen", "pw", json.dumps({"mode": "thienduong"})))["ok"])
        self.wait()
        self.assertIn("thienduong", json.loads(BA.boss_done_today("Fen"))["done"])


if __name__ == "__main__":
    unittest.main()
