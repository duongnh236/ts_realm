"""Tự đánh phó bản đội TS Legend (realm/legend_team.py).

Server giả phát lại kịch bản PB 14 "Ngày Tàn Hoạn Quan" từ capture 09/12/2026 11:27 (tests/data/legend_pb14.json,
sinh bằng scripts/make_team_fixture.py): chỉ chạy tiếp khi bot nói đúng NPC / vào đúng vùng theo thứ tự của capture
và đứng đủ gần (xa thì trả S:14-08 như server thật); cửa dịch chuyển xử lý chung theo bản đồ.
"""
import json
import math
import os
import socket
import struct
import sys
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from realm import legend_lohk as L, legend_pb as P, legend_team as T  # noqa: E402
import test_legend_lohk as TL  # noqa: E402

PID = 0x2264
ME = struct.pack("<q", PID)
FIX = json.load(open(os.path.join(HERE, "data", "legend_pb14.json")))
# trigger client gửi trong capture (bỏ lần nói hụt vì đứng xa), cửa dịch chuyển 2 / 4 / 6 xen giữa
CAPTURE_TRIGGERS = [(0x14, 0x01, 1), (0x14, 0x08, 2), (0x14, 0x01, 5), (0x14, 0x08, 4), (0x14, 0x01, 20),
                    (0x14, 0x08, 8), (0x14, 0x08, 6), (0x14, 0x01, 31)]


class PB14Server:
    def __init__(self, sweep_mark=False):
        self.got, self.errors = [], []
        self.scene = T.Scene(62011)
        self.pos = (550, 2940)
        self.block, self.seg, self.queue = -1, 0, []
        self.cmds = 0
        self.done = False
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(2)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def send(self, op, sub, body=b""):
        if (op, sub) == (0x07, 0x00) and body[:8] == ME:
            x, y = struct.unpack_from("<HH", body, 10)
            self.pos = (x, y)
        self.c.sendall(L.frame(op, sub, body))

    def send_raw(self, hexs):
        b = bytes.fromhex(hexs)
        self.send(b[0], b[1], b[3:])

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
                try:
                    self.on(p[6], p[7], p[9:])
                except Exception as e:          # lỗi server giả -> báo test
                    self.errors.append("server lỗi: %r" % e)

    def emit_seg(self):
        segs = FIX["blocks"][self.block]["segs"]
        if self.seg < len(segs):
            for h in segs[self.seg]["pk"]:
                self.send_raw(h)
            self.seg += 1

    def on(self, op, sub, body):
        self.got.append((op, sub, body))
        if (op, sub) == (1, 0):
            self.send(1, 2, b"\x00\x01\x00\x01\x00" + ME + bytes(10))
            self.send(0x5C, 2, TL.full(0xFF8B)[9:])
            self.send(0x23, 5, struct.pack("<II", 5000, 0))
        elif (op, sub) == (0x2F, 0x05):
            self.send(0x2F, 0x05, b"\x09")
        elif (op, sub) == (0x2F, 0x02):
            self.send(0x2F, 0x02, b"\x00")
        elif (op, sub) == (0x2F, 0x0C):
            self.send(0x2F, 0x0B, ME + b"\x01")
            self.send(0x18, 0x01, bytes.fromhex("a43001"))
            self.send(0x18, 0x01, bytes.fromhex("a63001"))
            self.send(0x2F, 0x14, bytes.fromhex("0e00"))
            self.send(0x07, 0x00, ME + struct.pack("<HHH", 62011, 550, 2940))
        elif (op, sub) == (0x06, 0x01):
            x, y = struct.unpack_from("<HH", body, 1)
            if math.dist((x, y), self.pos) > 100:
                self.errors.append("bước đi quá dài %s -> %s" % (self.pos, (x, y)))
            if not self.scene.free(T.blk((x, y))):
                self.errors.append("đi vào ô vật cản %s" % ((x, y),))
            self.pos = (x, y)
        elif (op, sub) in ((0x14, 0x01), (0x14, 0x08)):
            tid = struct.unpack_from("<H", body)[0]
            if sub == 0x08 and self.scene.warp(tid):
                if not self.scene.in_door(self.pos, tid):
                    self.errors.append("vào cửa %d khi đứng ngoài %s" % (tid, self.pos))
                    self.send(0x14, 0x08, b"\x00")
                    return
                w = self.scene.warp(tid)
                self.send(0x14, 0x01, bytes.fromhex("0000000102070300000000000000000000"[:30]))
                self.send(0x14, 0x07)
                self.send(0x07, 0x00, ME + struct.pack("<HHH", 62011, w[0], w[1]))
                self.send(0x14, 0x08, b"\x00")
                self.queue.append("warp")
                return
            nb = self.block + 1
            if nb >= len(FIX["blocks"]):
                self.errors.append("trigger thừa %02x-%02x %d" % (op, sub, tid))
                return
            want = FIX["blocks"][nb]["trigger"]
            if [op, sub, body.hex()] != want:
                self.errors.append("sai thứ tự: gửi %02x-%02x %d, capture là %s" % (op, sub, tid, want))
                self.send(0x14, 0x08, b"\x00")
                return
            if sub == 0x01:
                npc = self.scene.npcs[tid]["pos"]
                far = math.dist(self.pos, npc) > 100
            else:
                far = not self.scene.in_door(self.pos, tid)
            if far:                                          # như server thật: xa thì thôi
                self.send(0x14, 0x08, b"\x00")
                return
            self.block, self.seg = nb, 0
            self.emit_seg()
        elif (op, sub) == (0x14, 0x06):
            if self.queue:
                self.queue.pop(0)
                self.send(0x14, 0x08, b"\x00")
                return
            segs = FIX["blocks"][self.block]["segs"] if self.block >= 0 else []
            if self.seg < len(segs) and segs[self.seg]["wait"] == "1406":
                self.emit_seg()
            else:
                self.errors.append("C:14-06 thừa (khối %d đoạn %d)" % (self.block, self.seg))
        elif (op, sub) == (0x32, 0x01):
            self.cmds += 1
            segs = FIX["blocks"][self.block]["segs"]
            w = segs[self.seg]["wait"] if self.seg < len(segs) else None
            if w and w.startswith("3201x") and self.cmds >= int(w[5:]):
                self.cmds = 0
                self.emit_seg()
        elif (op, sub) == (0x0D, 0x04):
            self.done = True
            self.send(0x2F, 0x0A, ME + b"\x03")


class Data(unittest.TestCase):
    def test_tables(self):
        d = T.data()
        self.assertEqual(sorted(map(int, d["dungeons"])), [1, 14, 15, 16, 17, 38, 61])
        pb = d["dungeons"]["14"]
        self.assertEqual((pb["mission"], pb["scene"]), (0x30A4, 62011))
        # đích các bước = đúng NPC / vùng client nói / vào trong capture
        tg = [(s["ek"], s["ei"]) for _, s in sorted(pb["steps"].items(), key=lambda x: int(x[0]))]
        self.assertEqual(tg, [(1, 1), (1, 1), (1, 5), (1, 5), (1, 20), (1, 20), (2, 8), (2, 8), (1, 31)])

    def test_paths_use_same_doors_as_capture(self):
        sc = T.Scene(62011)

        def doors(start, goal):
            return [a for k, a in sc.path(start, goal) if k == "door"]
        near = lambda p: (lambda b: math.dist(T.center(b), p) <= 60)  # noqa: E731
        self.assertEqual(doors((550, 2940), near((450, 2000))), [2])
        self.assertEqual(doors((470, 1970), near((650, 300))), [4])
        self.assertEqual(doors((640, 360), lambda b: sc.door_at(b) == 8), [])
        self.assertEqual(doors((1110, 690), near((2630, 320))), [6])

    def test_direction(self):
        self.assertEqual([T.direction((0, 0), p) for p in
                          [(0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1)]], list(range(8)))

    def test_roster_from_team_capture(self):
        b = next(bytes.fromhex(h) for blk in FIX["blocks"] for s in blk["segs"] for h in s["pk"]
                 if h.startswith("0bfa"))
        r = P.parse_roster(b"\xc0\x91" + struct.pack("<H", 6 + len(b)) + b"\x00\x00" + b, PID)
        self.assertEqual(sorted(r["mine"]), [(2, 0), (2, 1), (2, 3), (2, 4), (3, 2)])
        self.assertTrue(r["foes"])


class Replay(unittest.TestCase):
    def _client(self, s):
        c = L.LegendClient("127.0.0.1", s.port, log=lambda *a: None)
        c.connect("u", "p", timeout=3)
        self.addCleanup(c.close)
        return c

    def test_pb14_matches_capture(self):
        s = PB14Server()
        c = self._client(s)
        d = P.Dungeon(c, log=lambda *a: None)
        tr = T.TeamRun(d, log=lambda *a: None, step_delay=0, sleep=lambda x: None)
        try:
            r = tr.run(14, timeout=60)
        finally:
            tr.detach()
            d.detach()
        self.assertEqual(s.errors, [])
        self.assertEqual(r["code"], 0, r)
        self.assertEqual(len(r["rewards"]), 8)
        sent = [(op, sub, struct.unpack_from("<H", b)[0]) for op, sub, b in tr.triggers if op == 0x14]
        self.assertEqual(sent, CAPTURE_TRIGGERS)
        self.assertEqual(tr.triggers[0], (0x2F, 0x02, bytes.fromhex("0e0000")))
        self.assertTrue(s.done)                                   # đã rời PB (C:0d-04)
        self.assertGreaterEqual(d.turns, 5)                       # 5 trận, mỗi trận >= 1 lượt


if __name__ == "__main__":
    unittest.main()
