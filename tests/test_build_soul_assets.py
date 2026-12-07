import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import build_soul_assets as B  # noqa: E402

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "android", "app", "src", "main", "assets")


class SkillIcons(unittest.TestCase):
    def test_skill_icon_files_prefers_custom_png(self):
        names = ["data/tex/pmg/icon_sk11025.tsg", "data/tex/pmg/icon_sk12001.tsg",
                 "data/custom/tex/icon_sk12001.png", "data/custom/tex/icon_sk14112.png",
                 "data/tex/pmg/5976.tsg", "data/tex/pmg/icon_skx.tsg"]
        self.assertEqual(B.skill_icon_files(names), {11025: "data/tex/pmg/icon_sk11025.tsg",
                                                     12001: "data/custom/tex/icon_sk12001.png",
                                                     14112: "data/custom/tex/icon_sk14112.png"})

    def test_png_roundtrip_header(self):
        p = B.png(2, 1, bytes([255, 0, 0, 255, 0, 255, 0, 128]))
        self.assertTrue(p.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertIn(b"IHDR", p)

    @unittest.skipUnless(os.path.isdir(os.path.join(ASSETS, "skill_icons")), "chưa tạo hình skill")
    def test_generated_skill_icons(self):
        files = os.listdir(os.path.join(ASSETS, "skill_icons"))
        self.assertGreaterEqual(len(files), 400)
        self.assertIn("11025.png", files)


if __name__ == "__main__":
    unittest.main()
