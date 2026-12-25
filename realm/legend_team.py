"""TS Legend: tự đánh phó bản đội 1 mình (mỗi tab / tài khoản tự tạo phòng riêng, không cần mời).

Cách làm giống AutoDungeon của TSCC, nhưng ở mức gói tin: đi theo bước nhiệm vụ của chính game.
  * Dungeon_C.dat: missionFlag của PB = id nhiệm vụ (Mark_C.dat).
  * MarkStep_C.dat: mỗi bước nhiệm vụ có đích: scene, toạ độ, loại sự kiện (1 = nói NPC, 2 = cửa / vùng) và id
    NPC / cửa trong scene (giống MarkManager.Navigation của client).
  * maps/<scene>.json (web-assets H5): lưới đi (ô 20px, '1' = vật cản), cửa (ô, đích dịch chuyển), NPC (toạ độ).
  Sinh sẵn vào realm/legend_team.json bằng scripts/gen_legend_team.py.

Giao thức (capture 09/12/2026 11:27, PB 14 "Ngày Tàn Hoạn Quan", op/sub viết hex như trên dây):
  * C:2f-02 ``u16 id, 0`` tạo phòng -> S:2f-02 ``00``; C:2f-0c bắt đầu -> S:2f-0b ``i64 roleId, 01``,
    S:18-01 ``u16 nhiệm vụ, u8 +1`` (nhận nhiệm vụ PB, bước 1), S:2f-14 ``u16 id``, S:07-00 ``i64 roleId, u16 scene,
    u16 x, u16 y`` (vào map) -> C:0c-01 (đổi map xong), C:07-01.
  * Đi bộ: C:06-01 ``u8 hướng (0 lên, 1 trái-lên, 2 trái … 7 phải-lên), u16 x, u16 y`` (~0.4s / ~90px).
  * Nói NPC: C:20-02 ``08`` (đứng) + C:14-01 ``u16 id NPC trong scene``; vào cửa / vùng: C:14-08 ``u16 id cửa``.
    Xa quá (~>100px) thì server trả ngay S:14-08 ``00`` (không có gì xảy ra).
  * Sự kiện: S:14-01..06 ``kq, u16 nhóm, u8 thứ tự, u8 kiểu, …`` -> client trả C:14-06 (đi tiếp); kiểu 3 = vào trận
    (S:0b-fa…, đánh như PB đơn, xong trận server gửi tiếp S:14-01). S:14-07 đổi cảnh (kèm S:07-00), S:14-08 hết sự kiện,
    S:14-11 hỏi lựa chọn -> C:14-09 ``u8``. S:18-01 tăng bước nhiệm vụ; S:16-02 ``u16 id, u16 x, u16 y`` NPC di chuyển.
  * Hết PB: S:18-04 ``u16 nhiệm vụ`` + S:2f-0c thưởng -> C:0d-04 ``i64 roleId`` -> S:2f-0a.
"""
from __future__ import annotations

import heapq
import json
import math
import os
import struct
import time

CELL = 20
# PB chỉ có 1 NPC ngay chỗ vào, nói chuyện chọn "đánh" rồi server tự nối các trận: không cần bản đồ / bước nhiệm vụ.
# PB 60 "Bình Định Khăn Vàng", capture VPN 21/12 18:36: C:2f-02 ``3c 00 00`` -> C:2f-0c -> S:07-00 map 62018
# (590,340), S:18-01 13179 + 13181 (cờ ngày +1 ngay lúc vào) -> bước 2 bước, C:20-02 08 + C:14-01 NPC 1 -> S:14-01 kiểu 6
# (hỏi lựa chọn) -> C:14-09 ``1e`` (30 = dòng đầu) + C:14-06 -> 4 trận liền (10 quái mỗi trận, S:14-01 kiểu 3 tự tới)
# -> S:14-08, S:2f-0c thưởng -> C:0d-04.
SIMPLE = {
    60: {"name": "Bình Định Khăn Vàng", "mission": 13179, "scene": 62018, "walk": [(590, 336), (590, 317)],
         "npc": 1, "choice": 30, "fights": 4},
}
TALK_RANGE = (40, 25, 15)          # bán kính đứng nói NPC, thu nhỏ dần nếu server chê xa
_DATA = None


def data():
    global _DATA
    if _DATA is None:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "legend_team.json")
        with open(p, encoding="utf-8") as f:
            _DATA = json.load(f)
    return _DATA


def known(did):
    return did in SIMPLE or str(did) in data()["dungeons"]


def scene_of(did):
    """Map của PB đội ``did``, None khi chưa biết."""
    return (SIMPLE.get(did) or data()["dungeons"].get(str(did)) or {}).get("scene")


def blk(p):
    return max(1, math.ceil(p[0] / CELL)), max(1, math.ceil(p[1] / CELL))


def center(b):
    return b[0] * CELL - CELL // 2, b[1] * CELL - CELL // 2


def direction(a, b):
    """Hướng mặt (EFaceDirection) khi đi từ a tới b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == 0 and dy == 0:
        return 4
    ang = math.degrees(math.atan2(-dx, -dy)) % 360          # 0 = lên, 90 = trái, 180 = xuống, 270 = phải
    return int(((ang + 22.5) % 360) // 45)


class Scene:
    def __init__(self, sid):
        s = data()["scenes"][str(sid)]
        self.id = int(sid)
        self.grid = s["grid"]
        self.h, self.w = len(self.grid), len(self.grid[0])
        self.doors = {d["id"]: d for d in s["doors"]}
        self.npcs = {int(k): v for k, v in s["npcs"].items()}
        self._door_at = {}
        for d in s["doors"]:
            x, y, w, h = d["cells"]
            for bx in range(x, x + w):
                for by in range(y, y + h):
                    self._door_at[(bx, by)] = d["id"]

    def free(self, b):
        # '1' = vật cản; '0' và '2' đều đi được ('2' = vùng riêng, vd sân boss Nghiêm Bạch Hổ PB 17 — trước coi là
        # vật cản nên bước cuối "không tìm được đường tới NPC 41" rồi bỏ PB khi chưa hết ải)
        return 1 <= b[0] <= self.w and 1 <= b[1] <= self.h and self.grid[b[1] - 1][b[0] - 1] != "1"

    def door_at(self, b):
        return self._door_at.get(b)

    def in_door(self, p, did):
        return self.door_at(blk(p)) == did

    def warp(self, did):
        """Đích dịch chuyển trong cùng scene của cửa, hoặc None."""
        t = self.doors.get(did, {}).get("to")
        return (t[1], t[2]) if t and t[0] == self.id else None

    def path(self, start, goal, limit=60000):
        """Dijkstra trên lưới 8 hướng (không cắt góc). Cửa dịch chuyển trong scene là cạnh nhảy; cửa ra khỏi PB bị
        chặn; cửa / vùng sự kiện (không có đích) đi qua bình thường (chỉ kích hoạt khi gửi C:14-08). -> [("walk", [ô…]), ("door", id), …] hoặc None."""
        s0 = blk(start)
        if goal(s0):
            return []
        if not self.free(s0):                           # vị trí lệch vào ô vật cản (làm tròn / vừa dịch chuyển): ô trống gần nhất
            near = [(abs(dx) + abs(dy), (s0[0] + dx, s0[1] + dy)) for dx in range(-3, 4) for dy in range(-3, 4)]
            near = [b for _, b in sorted(near) if self.free(b)]
            if near:
                s0 = near[0]
        dist, prev = {s0: 0.0}, {}
        q = [(0.0, s0)]
        seen = 0
        while q:
            d0, cur = heapq.heappop(q)
            if d0 > dist.get(cur, 1e18):
                continue
            seen += 1
            if seen > limit:
                break
            if goal(cur) and cur != s0:
                return self._unwind(prev, cur)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if not dx and not dy:
                        continue
                    nb = (cur[0] + dx, cur[1] + dy)
                    if not self.free(nb):
                        continue
                    if dx and dy and not (self.free((cur[0] + dx, cur[1])) and self.free((cur[0], cur[1] + dy))):
                        continue
                    cost = 1.414 if dx and dy else 1.0
                    did = self.door_at(nb)
                    if did is not None and not goal(nb) and self.doors[did].get("to"):
                        w = self.warp(did)
                        if w is None:
                            continue                                  # cửa ra khỏi PB: tránh
                        tb = blk(w)
                        if tb == cur or dist.get(tb, 1e18) <= d0 + cost + 8:
                            continue
                        dist[tb] = d0 + cost + 8
                        prev[tb] = (cur, ("door", did, nb))
                        heapq.heappush(q, (dist[tb], tb))
                        continue
                    nd = d0 + cost
                    if nd < dist.get(nb, 1e18):
                        dist[nb] = nd
                        prev[nb] = (cur, None)
                        heapq.heappush(q, (nd, nb))
        return None

    @staticmethod
    def _unwind(prev, end):
        seq, cur = [], end
        while cur in prev:
            p, how = prev[cur]
            seq.append((cur, how))
            cur = p
        seq.reverse()
        out, walk = [], []
        for cell, how in seq:
            if how is None:
                walk.append(cell)
            else:
                walk.append(how[2])                     # bước vào ô cửa rồi gửi C:14-08
                out.append(("walk", walk))
                out.append(("door", how[1]))
                walk = []
        if walk:
            out.append(("walk", walk))
        return out


def waypoints(cells, start=None, step=85):
    """Điểm gửi C:06-01 dọc đường: mỗi điểm cách điểm trước ≤ ``step`` px (client: ~90px / 0.4s) + điểm cuối."""
    pts, last, prev = [], start, None
    for c in cells:
        p = center(c)
        if last is not None and prev is not None and math.dist(last, p) > step:
            pts.append(prev)
            last = prev
        if last is None:
            last = p
            pts.append(p)
        prev = p
    if prev is not None and (not pts or pts[-1] != prev):
        pts.append(prev)
    return pts


class TeamRun:
    """Tự đánh 1 lượt PB đội. Gắn vào ``legend_pb.Dungeon`` (dùng phần đánh trận + rời PB của nó)."""

    def __init__(self, dungeon, log=print, step_delay=0.4, sleep=time.sleep):
        self.d = dungeon
        self.c = dungeon.c
        self.log = log
        self.step_delay = step_delay
        self.sleep = sleep
        self.scene_id = getattr(self.c, "scene", None)
        q = getattr(self.c, "pos", None)
        self.pos = tuple(q) if q else None
        # bước nhiệm vụ giữ trên kết nối: bấm Dừng (đứng tại chỗ trong PB) rồi Bắt đầu lại thì chạy tiếp được
        if not isinstance(getattr(self.c, "_lg_missions", None), dict):
            self.c._lg_missions = {}
        self.missions, self.npcpos = self.c._lg_missions, {}
        self.busy, self.ends, self.evts, self.warps = False, 0, 0, 0
        self.choice = None                      # mã lựa chọn C:14-09 khi server hỏi (sự kiện kiểu 6)
        self.fights = 0                         # số trận sự kiện đã vào (S:14-01 kiểu 3)
        self.last_pkt = time.time()
        self.moves = []                         # (x, y) đã gửi, cho test / nhật ký
        self.triggers = []                      # (op, sub, body) đã gửi
        self.c.listeners.append(self.on_packet)

    def detach(self):
        try:
            self.c.listeners.remove(self.on_packet)
        except ValueError:
            pass

    # ------------------------------------------------------------ gói từ luồng đọc
    def on_packet(self, pkt):
        op, sub = pkt[6], pkt[7]
        b = pkt[9:]
        if op == 0x07 and sub == 0x00 and len(b) >= 14:
            if struct.unpack_from("<q", b)[0] == self.c.player_id:
                sid, x, y = struct.unpack_from("<HHH", b, 8)
                self.scene_id, self.pos = sid, (x, y)
                self.warps += 1
        elif op == 0x18 and sub == 0x01 and len(b) >= 3:
            m, inc = struct.unpack_from("<HB", b)
            self.missions[m] = min(255, self.missions.get(m, 0) + inc)
        elif op == 0x18 and sub == 0x02 and len(b) >= 3:
            m, dec = struct.unpack_from("<HB", b)
            self.missions[m] = max(0, self.missions.get(m, 0) - dec)
        elif op == 0x18 and sub == 0x04 and len(b) >= 2:
            self.missions.pop(struct.unpack_from("<H", b)[0], None)
        elif op == 0x18 and sub == 0x06 and len(b) >= 4:
            n = struct.unpack_from("<i", b)[0]
            self.missions.clear()
            for i in range(n):
                if len(b) >= 4 + 4 * i + 4:
                    _, m, st = struct.unpack_from("<BHB", b, 4 + 4 * i)
                    self.missions[m] = st
        elif op == 0x14 and 1 <= sub <= 6:
            self.busy = True
            self.evts += 1
            self.last_pkt = time.time()
            if len(b) > 4 and b[4] == 3:
                self.fights += 1
            if len(b) > 4 and b[4] == 6 and self.choice is not None:
                self.c.send(0x14, 0x09, bytes([self.choice]))
            from .legend_walk import bot_next
            if bot_next(self.c, b, self.log):                       # kiểu 3 = vào trận, không bấm tiếp; VPN: game tự bấm phần còn lại
                self.c.send(0x14, 0x06)
        elif op == 0x14 and sub == 0x08:
            self.busy = False
            self.ends += 1
            self.last_pkt = time.time()
        elif op == 0x14 and sub == 0x11:
            self.log("  ❓ sự kiện hỏi lựa chọn -> chọn 1")
            self.c.send(0x14, 0x09, b"\x01")
        elif op == 0x16 and sub == 0x02 and len(b) >= 6:
            nid, x, y = struct.unpack_from("<HHH", b)
            self.npcpos[nid] = (x, y)
        elif op in (0x0B, 0x34, 0x35):
            self.last_pkt = time.time()

    # ------------------------------------------------------------ thao tác
    def _send_trigger(self, op, sub, body):
        self.triggers.append((op, sub, body))
        self.c.send(op, sub, body)

    def _wait(self, cond, timeout):
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            if cond():
                return True
            time.sleep(0.03)
        return cond()

    def _wait_battle(self, should_stop):
        while self.d.battle and self.c.alive and not should_stop():
            time.sleep(0.1)

    def _walk(self, cells, should_stop):
        from . import legend_walk as W
        last = None
        self._walk_w0 = w0 = self.warps
        for p in waypoints(cells, self.pos):
            if should_stop() or not self.c.alive:
                return False
            if self.d.battle:                   # đụng quái giữa đường: đánh xong rồi đi tiếp
                self._wait_battle(should_stop)
                return False
            dr = direction(self.pos, p)
            W.step(self.c, dr, p[0], p[1])      # VPN: nhân vật trong game tự đi (thấy trên màn hình)
            self.moves.append(p)
            self.pos = p
            last = p
            self.sleep(W.pace(self.step_delay) if self.sleep is time.sleep else self.step_delay)
        if last is not None and W.is_vpn(self.c):
            # game tự đi; đi vào ô cửa thì game tự gửi C:014-008 và server dịch chuyển ngay (S:007-000 đã đặt
            # self.pos ở bên kia cửa) -> KHÔNG đợi tới ô cửa cũ, KHÔNG lấy lại vị trí cũ của game (trước bị ghi đè ->
            # tìm đường từ chỗ sai -> "không tìm được đường" / gửi cửa lần nữa bị kéo ngược lại)
            if self.warps == w0:
                v0 = self.evts
                W.arrive(self.c, last, log=self.log, warped=lambda: self.warps != w0,
                         busy=lambda: self.d.battle or self.busy or self.evts != v0)
            if self.warps == w0:
                q = getattr(self.c, "pos", None)
                if q is not None:
                    self.pos = tuple(q)
        return True

    def _door(self, did, should_stop):
        from .legend_walk import game_walks, is_vpn
        if is_vpn(self.c) and self.warps > getattr(self, "_walk_w0", self.warps):
            self._settle(should_stop)                   # game đã tự vào cửa lúc đi tới: xong, khỏi gửi lần nữa
            return True
        w0, e0 = self.warps, self.ends
        # VPN: game đi vào cửa thì tự gửi C:014-008 (MeetDoor) như người -> đợi chút, chưa thấy gì mới tự gửi
        if not (game_walks(self.c) and self._wait(lambda: self.warps > w0 or self.busy or self.ends > e0, 2.0)):
            self._send_trigger(0x14, 0x08, struct.pack("<H", did))
        ok = self._wait(lambda: self.warps > w0 or (self.ends > e0 and not self.busy), 8)
        self._settle(should_stop)
        return ok and self.warps > w0

    def _settle(self, should_stop, quiet=0.4, timeout=180):
        """Chờ sự kiện / trận kết thúc hẳn (không còn gói sự kiện trong ``quiet`` giây)."""
        end = time.time() + timeout
        while time.time() < end and self.c.alive and not should_stop():
            if self.d.battle or self.busy:
                if time.time() - self.last_pkt > 45 and not self.d.battle:
                    self.log("  ⚠️ sự kiện đứng 45s -> bấm tiếp")
                    self.c.send(0x14, 0x06)
                    self.last_pkt = time.time()
                time.sleep(0.05)
                continue
            if time.time() - self.last_pkt >= quiet:
                return True
            time.sleep(0.05)
        return False

    def go(self, sc, goal, should_stop, tries=4, warp_done=False):
        """Đi tới ô thoả ``goal`` (qua cửa dịch chuyển nếu cần). ``warp_done``: đích là ô cửa dịch chuyển -> game
        (VPN) tự bước vào và bị dịch chuyển đi coi như đã tới (khỏi quay lại cửa rồi bị kéo ngược)."""
        w_start = self.warps
        for _ in range(tries):
            if warp_done and self.warps > w_start:
                return True
            if goal(blk(self.pos)):
                return True
            route = sc.path(self.pos, goal)
            if route is None:
                # vị trí bot nhớ có thể đã sai (vừa qua cửa / game tự đi): hỏi lại server (C:007-001 -> S:007-000)
                w0 = self.warps
                self.c.send(0x07, 0x01)
                self._wait(lambda: self.warps > w0, 2.0)
                q = getattr(self.c, "pos", None)
                if self.warps == w0 and q is not None:
                    self.pos = tuple(q)
                route = sc.path(self.pos, goal)
                if route is None:
                    return False
            done = True
            for kind, arg in route:
                if kind == "walk":
                    if not self._walk(arg, should_stop):
                        done = False
                        break
                elif not self._door(arg, should_stop):
                    done = False
                    break
            if done and goal(blk(self.pos)):
                return True
            if should_stop():
                return False
        return goal(blk(self.pos))

    def run(self, did, should_stop=lambda: False, timeout=1800):
        """Tạo phòng 1 mình -> bắt đầu -> làm theo bước nhiệm vụ tới khi server báo hết PB -> rời.
        -> {"code", "rewards", "error", "turns"}"""
        info = SIMPLE.get(did) or data()["dungeons"].get(str(did))
        if info is None:
            return {"code": None, "error": "chưa có dữ liệu kịch bản PB %s" % did}
        steps = self._simple if did in SIMPLE else self._steps
        mf = info["mission"]
        d = self.d
        d.ev.clear()
        d.turns, d.battle = 0, False
        if self.scene_id == info["scene"]:
            # đang đứng trong PB này (lần trước bấm Dừng): không tạo phòng mới, chạy tiếp từ bước hiện tại
            self.log("  ▶️ đang ở trong %s -> chạy tiếp từ bước %s" % (info.get("name", did),
                                                                   self.missions.get(mf) or "?"))
            return steps(did, info, mf, should_stop, timeout)
        self.missions.pop(mf, None)
        self._send_trigger(0x2F, 0x02, struct.pack("<HB", did, 0))
        r = d._take("2f02", 8)
        if r is None:
            return {"code": None, "error": "server không trả lời khi tạo phòng"}
        if r["code"] != 0:
            from .legend_pb import RESULT
            return {"code": r["code"], "error": RESULT.get(r["code"], "mã %s" % r["code"])}
        self.sleep(0.6)
        w0 = self.warps
        self._send_trigger(0x2F, 0x0C, b"")
        if not self._wait(lambda: self.warps > w0 and self.scene_id == info["scene"], 25):
            d._leave()
            return {"code": None, "error": "bắt đầu phòng xong nhưng không vào được map PB"}
        return steps(did, info, mf, should_stop, timeout)

    def _simple(self, did, info, mf, should_stop, timeout):
        """PB 1 NPC (SIMPLE): nói NPC, chọn đánh, đánh hết các trận server tự nối. Thua -> {"lost": True}."""
        from . import legend_walk as W
        d = self.d
        self.c.send(0x0C, 0x01)
        self.c.send(0x07, 0x01)
        self.sleep(1.0)
        self.choice = info["choice"]
        self.fights, talks, quiet0, shown = 0, 0, None, 0
        end = time.time() + min(timeout, 1200)
        while time.time() < end and self.c.alive:
            got = self._end()
            if got is not None:
                self.c.send(0x0C, 0x01)                 # đổi map xong (về chỗ cũ), như client
                self.c.send(0x07, 0x01)
                got["fights"] = self.fights
                return got
            if should_stop():
                return {"code": None, "stopped": True, "error": "đã dừng — đứng tại chỗ trong PB, bấm Bắt đầu để chạy tiếp"}
            if self.scene_id != info["scene"]:          # bị đưa ra ngoài mà không có thưởng = thua
                if self._wait(self._has_end, 3):
                    continue
                self.c.send(0x0C, 0x01)
                self.c.send(0x07, 0x01)
                return {"code": None, "lost": True, "error": "bị đưa ra khỏi PB ở trận %d/%d" % (self.fights, info["fights"])}
            if d.battle or self.busy:
                quiet0 = None
                if d.battle and shown != self.fights and d.mine:
                    shown = self.fights
                    self.log("  ⚔️ trận %d/%d: bên mình ra %d (nhân vật + %d võ tướng), %d quái" % (
                        shown, info["fights"], len(d.mine), len(d.mine) - 1, len(d.foes)))
                if self.busy and not d.battle and time.time() - self.last_pkt > 45:
                    self.log("  ⚠️ sự kiện đứng 45s -> bấm tiếp")
                    self.c.send(0x14, 0x06)
                    self.last_pkt = time.time()
                time.sleep(0.1)
                continue
            if self.fights:                             # hết sự kiện mà chưa có gói kết thúc: đợi 10s rồi coi là thua
                quiet0 = quiet0 or time.time()
                if time.time() - quiet0 > 10:
                    d._leave()
                    return {"code": None, "lost": True, "error": "thua ở trận %d/%d" % (self.fights, info["fights"])}
                time.sleep(0.1)
                continue
            if talks >= 3:
                d._leave()
                return {"code": None, "error": "NPC %d không phản hồi" % info["npc"]}
            talks += 1
            for p in info["walk"] if talks == 1 else info["walk"][-1:]:
                W.step(self.c, direction(self.pos or p, p), p[0], p[1])
                self.moves.append(p)
                self.pos = p
                self.sleep(W.pace(self.step_delay) if self.sleep is time.sleep else self.step_delay)
            e0 = self.ends
            self.c.send(0x20, 0x02, b"\x08")
            self._send_trigger(0x14, 0x01, struct.pack("<H", info["npc"]))
            self._wait(lambda: self.busy or self.fights or self.ends > e0 or self._has_end(), 5)
        d._leave()
        return {"code": None, "error": "quá lâu chưa xong phó bản"}

    def _steps(self, did, info, mf, should_stop, timeout):
        d = self.d
        self.c.send(0x0C, 0x01)
        self.c.send(0x07, 0x01)
        self.sleep(0.8)
        sc = Scene(info["scene"])
        tries = {}
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            got = self._end()
            if got is not None:
                return got
            if should_stop():
                # Dừng = đứng tại chỗ trong PB (không rời); bấm Bắt đầu lại thì chạy tiếp
                return {"code": None, "stopped": True, "error": "đã dừng — đứng tại chỗ trong PB, bấm Bắt đầu để chạy tiếp"}
            if not self._settle(should_stop, timeout=5):
                continue
            got = self._end()
            if got is not None:
                return got
            step = self.missions.get(mf, 0)
            if not step:
                if not self._wait(lambda: self.missions.get(mf, 0) or self._has_end(), 10):
                    d._leave()
                    return {"code": None, "error": "không thấy bước nhiệm vụ PB (mã %d)" % mf}
                continue
            s = info["steps"].get(str(step))
            if s is None:
                d._leave()
                return {"code": None, "error": "bước nhiệm vụ %d không có trong dữ liệu" % step}
            n = tries[step] = tries.get(step, 0) + 1
            if n > 6 + (len(self._near_npcs(sc, s)) if s.get("ek") == 1 else 0):
                d._leave()
                return {"code": None, "error": "kẹt ở bước %d (%s %d): %s" % (
                    step, "NPC" if s["ek"] == 1 else "cửa", s["ei"], s.get("desc", "")[:60])}
            if self.scene_id != s["scene"] and s["scene"]:
                d._leave()
                return {"code": None, "error": "bước %d ở scene %d, chưa biết đường sang" % (step, s["scene"])}
            self._do(sc, s, n, should_stop)
        d._leave()
        return {"code": None, "error": "quá %ds chưa xong phó bản đội" % timeout}

    def _has_end(self):
        return any(k == "2f0c" for k, _ in self.d.ev)

    def _end(self):
        for i, (k, v) in enumerate(self.d.ev):
            if k == "2f0c":
                del self.d.ev[i]
                self.sleep(1.0)
                self.d._leave(result=True)
                return {"code": v["code"], "rewards": v["rewards"], "turns": self.d.turns,
                        "error": "" if v["code"] == 0 else "kết thúc với mã %s" % v["code"]}
        return None

    def _near_npcs(self, sc, s):
        """NPC khác quanh NPC của bước (cùng nhóm quân, <= 350px), gần trước."""
        nid = s["ei"]
        npc = sc.npcs.get(nid)
        tgt = self.npcpos.get(nid) or (tuple(npc["pos"]) if npc else tuple(s["pos"]))
        out = []
        for k, v in sc.npcs.items():
            p = self.npcpos.get(k) or tuple(v["pos"])
            if k != nid and math.dist(p, tgt) <= 350:
                out.append((math.dist(p, tgt), k))
        return [k for _, k in sorted(out)]

    def _do(self, sc, s, n, should_stop):
        if s["ek"] == 1:
            nid = s["ei"]
            # capture PB 17 12/12: bước 8 (NPC 35 Tôn Sách, 2410,1520) server trả S:020-008 00 cả 6 lần trong 2 giây
            # -> bot rời PB. Giờ: bị từ chối 3 lần thì đợi lâu hơn và thử lần lượt NPC cùng nhóm quanh đó
            # (Tôn Sách đi theo / quân Lưu Do), rồi mới coi là kẹt.
            if n > 3:
                alt = self._near_npcs(sc, s)
                if n - 4 < len(alt):
                    nid = alt[n - 4]
                    self.log("  NPC %d không phản hồi -> thử NPC %d gần đó" % (s["ei"], nid))
                self.sleep(2.0)
            npc = sc.npcs.get(nid)
            tgt = self.npcpos.get(nid) or (tuple(npc["pos"]) if npc else tuple(s["pos"]))
            rad = TALK_RANGE[min(n - 1, len(TALK_RANGE) - 1)]
            near = lambda b: math.dist(center(b), tgt) <= rad
            # capture PB 17 14/12: đứng cách NPC 35 50px, bán kính lần 2/3 là 40/25 nhưng "rad + 30" làm bot không
            # bước lại gần -> 3 lần đều bị từ chối, đi thử 13 NPC khác mất 50 giây; tới 22px thì nói được ngay
            slack = 30 if n == 1 else 0
            if math.dist(self.pos, tgt) > rad + slack and not self.go(sc, near, should_stop):
                self.log("  ⚠️ không tìm được đường tới NPC %d (%s)" % (nid, tgt))
                return
            e0 = self.ends
            self.c.send(0x20, 0x02, b"\x08")
            self._send_trigger(0x14, 0x01, struct.pack("<H", nid))
        elif s["ek"] == 2:
            did = s["ei"]
            if did not in sc.doors:
                self.log("  ⚠️ cửa %d không có trong bản đồ" % did)
                return
            inside = lambda b: sc.door_at(b) == did
            v0, e0, w0 = self.evts, self.ends, self.warps
            if not inside(blk(self.pos)) and not self.go(sc, inside, should_stop, warp_done=True):
                self.log("  ⚠️ không tìm được đường tới cửa %d (đang ở %s)" % (did, self.pos))
                return
            from .legend_walk import game_walks
            if game_walks(self.c) and self._wait(lambda: self.evts > v0 or self.ends > e0 or self.warps > w0
                                             or self.busy or self.d.battle, 2.0):
                self._settle(should_stop)               # game đi vào vùng thì tự kích hoạt: không gửi trùng
                return
            e0 = self.ends
            self._send_trigger(0x14, 0x08, struct.pack("<H", did))
        else:
            self.log("  ⚠️ bước nhiệm vụ kiểu %s chưa hỗ trợ" % s["ek"])
            self.sleep(2)
            return
        self._wait(lambda: self.ends > e0 or self.busy or self.d.battle or self._has_end(), 6)
        self._settle(should_stop)
