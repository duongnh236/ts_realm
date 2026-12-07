import socket
import struct
import threading
import unittest

from realm import legend_soul as S
from realm.legend_lohk import frame, split_frames


def rsoul(sn, sid, skills=((11025, 1),), lock=0, equip=0, lv=1, star=0):
    sk = list(skills) + [(0, 0)] * (4 - len(skills))
    b = struct.pack("<qHBHHB", sn, sid, 3, equip, lv, star) + struct.pack("<6H", *[10] * 6) + struct.pack("<6H", *[0] * 6)
    for k, l in sk:
        b += struct.pack("<HB", k, l)
    return b + bytes([lock])


def board_pkt():
    recs = b"".join(struct.pack("<BBHIBH", i, 4 if i == 1 else 1, 0xFF8B, 1, 0, 1) for i in range(1, 26))
    return frame(0x5C, 2, bytes([25]) + recs)


def wire(sub, body):
    return frame(S.OP, sub, body)


def pkt(sub, body):
    raw = frame(S.OP, sub, body)
    return bytes(x ^ 0xAD for x in raw)


class Parse(unittest.TestCase):
    def test_rsoul_size_and_fields(self):
        b = rsoul(123456789012, 59577, skills=((11025, 2), (11026, 1)), lock=1, equip=46490, star=3)
        self.assertEqual(len(b), S.SOUL_REC)
        s = S.parse_soul(b)
        self.assertEqual((s["sn"], s["id"], s["equip"], s["star"]), (123456789012, 59577, 46490, 3))
        self.assertEqual([k["id"] for k in s["skills"]], [11025, 11026])
        self.assertTrue(s["locked"])
        self.assertEqual(s["quality"], 3)               # Lưu Bị = tím (soul_data.json)

    def test_bag_delete_lock_error(self):
        body = struct.pack("<H", 2) + rsoul(1, 59501) + rsoul(2, 59542) + b"\x01"
        souls, src = S.parse_bag(pkt(8, body))
        self.assertEqual(([s["id"] for s in souls], src), ([59501, 59542], 1))
        self.assertEqual(S.parse_delete(pkt(9, struct.pack("<Hqq", 2, 5, 6) + b"\x02")), [5, 6])
        self.assertEqual(S.parse_lock(pkt(7, struct.pack("<Bq", 1, 9))), (True, 9))
        self.assertEqual(S.parse_error(pkt(0xFF, b"\x0e")), 14)
        self.assertEqual(S.compound_body([1, 2, 3]), struct.pack("<3q", 1, 2, 3))

    def test_names(self):
        self.assertEqual(S.soul_name(59580), "Quan Vũ")
        self.assertEqual(S.soul_quality(59501), 0)


def soul(sn, sid, **kw):
    return S.parse_soul(rsoul(sn, sid, **kw))


class Rules(unittest.TestCase):
    def test_rare_rules(self):
        r = {"protect_sn": {7}, "protect_skills": {999}, "full_slots": True, "keep_purple": True}
        self.assertIn("khoá", S.is_rare(soul(1, 59501, lock=1), r))
        self.assertIn("mang", S.is_rare(soul(1, 59501, equip=5), r))
        self.assertIn("hiếm", S.is_rare(soul(7, 59501), r))
        self.assertIn("skill hiếm", S.is_rare(soul(2, 59501, skills=((999, 1),)), r))
        self.assertIn("đủ 2 ô", S.is_rare(soul(3, 59542, skills=((1, 1), (2, 1))), r))
        self.assertEqual(S.is_rare(soul(4, 59542, skills=((1, 1),)), r), "")
        self.assertIn("tím", S.is_rare(soul(5, 59577), r))
        self.assertEqual(S.is_rare(soul(5, 59577), dict(r, keep_purple=False)), "")

    def test_pick_triple_same_quality_lowest_first(self):
        bag = [soul(1, 59542), soul(2, 59543), soul(3, 59544), soul(4, 59501), soul(5, 59502),
               soul(6, 59503, lock=1), soul(7, 59504)]
        t = S.pick_triple(bag, [0, 1], {})
        self.assertEqual(sorted(s["sn"] for s in t), [4, 5, 7])     # trắng trước, bỏ hồn khoá
        self.assertIsNone(S.pick_triple(bag[:2], [1], {}))

    def test_collection_order(self):
        bag = [soul(1, 59501), soul(2, 59577), soul(3, 59562), soul(4, 59542)]
        self.assertEqual([s["quality"] for s in S.collection(bag)], [3, 2, 1, 0])
        al = S.album(bag)
        self.assertEqual(len(al), 94)
        self.assertEqual(al[0]["quality"], 3)
        self.assertEqual(next(a for a in al if a["id"] == 59577)["count"], 1)


class FakeServer:
    """Server giả: gửi túi hồn sau đăng nhập, ghép -> hồn mới (+ S:120-009), khoá -> S:120-007."""

    def __init__(self, bag):
        self.bag = bag
        self.next_sn = 1000
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.got = []
        threading.Thread(target=self.serve, daemon=True).start()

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
                if op == 1 and sub == 0:            # như server thật: bảng Lò + xu đỏ, rồi túi hồn
                    c.sendall(board_pkt())
                    c.sendall(frame(0x5C, 1, struct.pack("<H", 100)))
                    b = struct.pack("<H", len(self.bag)) + b"".join(self.bag) + b"\x01"
                    c.sendall(wire(8, b))
                elif op == S.OP and sub == 2:
                    sns = struct.unpack("<3q", body)
                    if len(set(sns)) < 3:
                        c.sendall(wire(0xFF, b"\x0d"))
                        continue
                    self.next_sn += 1
                    c.sendall(wire(2, rsoul(self.next_sn, 59542, skills=((11025, 1), (11026, 1)))))
                    c.sendall(wire(9, struct.pack("<H3q", 3, *sns) + b"\x00"))
                elif op == S.OP and sub == 7:
                    c.sendall(wire(7, body))


class Live(unittest.TestCase):
    def test_compound_loop_and_autolock(self):
        bag = [rsoul(i, 59501 + i) for i in range(1, 7)] + [rsoul(50, 59577)]
        fs = FakeServer(bag)
        c = S.SoulClient(host="127.0.0.1", port=fs.port, log=lambda m: None)
        c.connect("u", "p", timeout=5)
        self.assertEqual(len(c.bag()), 7)
        st = S.run_compound(c, [0, 1], {"full_slots": True, "keep_purple": True, "auto_lock": True},
                            delay=0, log=lambda m: None)
        self.assertEqual(st["rounds"], 2)                 # 6 trắng -> 2 lục (đủ 2 ô = hiếm, bị khoá, không ghép tiếp)
        self.assertEqual(st["up"], 2)
        self.assertEqual(sum(1 for o, s, _ in fs.got if o == S.OP and s == 7), 2)
        self.assertTrue(all(s["locked"] for s in c.bag() if s["quality"] == 1))
        self.assertEqual(len(c.bag()), 3)                 # 2 lục + 1 tím
        c.close()


if __name__ == "__main__":
    unittest.main()
