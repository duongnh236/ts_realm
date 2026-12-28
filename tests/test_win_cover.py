"""Game chạy dạng cửa sổ, mở app khác: bot vẫn chạm chỗ game còn hở, không chạm chỗ app khác đè (android WinCover.java)."""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "cần JDK")
class WinCoverJavaTest(unittest.TestCase):
    def test_win_cover(self):
        out = tempfile.mkdtemp()
        try:
            src = [os.path.join(ROOT, "android/app/src/main/java/com/fen/tsrealm/WinCover.java"),
                   os.path.join(ROOT, "tests/java/WinCoverTest.java")]
            c = subprocess.run(["javac", "-encoding", "UTF-8", "-d", out] + src, capture_output=True, text=True)
            self.assertEqual(0, c.returncode, c.stderr)
            r = subprocess.run(["java", "-Dfile.encoding=UTF-8", "-cp", out, "com.fen.tsrealm.WinCoverTest"],
                               capture_output=True, text=True)
            self.assertEqual(0, r.returncode, r.stdout + r.stderr)
        finally:
            shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
