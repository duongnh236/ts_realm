"""📆 Bảng Hoạt động: nút Đi ngay cho event bot làm được (realm/event_schedule.py + android EventBoard.java)."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from realm import event_schedule as es

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ModeTest(unittest.TestCase):
    def test_modes_da_lam(self):
        for name, mode in (("40 NPC", "loidai"), ("Boss TG", "world"), ("Boss Đặc Biệt (nhiều cấp)", "bossdb"),
                           ("Vượt Tam Giới 20 Cửa", "tamgioi"), ("Tháp Luân Hồi", "tower"),
                           ("Vực Sâu Địa Tầng", "vucsau"), ("Đường Thiên Giới 40 ải", "thiengioi"),
                           ("Bách Chiến Đặc Biệt", "bcdb"), ("Nhị Kiều", "2k")):
            self.assertEqual(mode, es._mode(name), name)

    def test_chua_lam_khong_co_nut(self):
        for name in ("Đại Chiến Nuốt Chửng", "Đấu Trường Đỉnh Cao", "Loạn Đấu", "Đấu Trường Tử Thần", "Tiên Đấu",
                     "Công Thành › Lang Gia"):
            self.assertIsNone(es._mode(name), name)


@unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "cần JDK")
class EventBoardJavaTest(unittest.TestCase):
    def test_event_board(self):
        out = tempfile.mkdtemp()
        try:
            src = [os.path.join(ROOT, "android/app/src/main/java/com/fen/tsrealm/EventBoard.java"),
                   os.path.join(ROOT, "tests/java/EventBoardTest.java")]
            c = subprocess.run(["javac", "-encoding", "UTF-8", "-d", out] + src, capture_output=True, text=True)
            self.assertEqual(0, c.returncode, c.stderr)
            r = subprocess.run(["java", "-Dfile.encoding=UTF-8", "-cp", out, "com.fen.tsrealm.EventBoardTest"],
                               capture_output=True, text=True)
            self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        finally:
            shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
