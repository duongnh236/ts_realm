"""TS Legend: Boss + Ải truyền thuyết — đánh hết lượt trong ngày, thua quá số lần cài đặt thì dừng.

Giao thức (capture PCAPdroid 09/12/2026 20:14 "đánh boss" và 20:28 "ải truyền thuyết", cổng 6613):
cả hai là phó bản (op 0x2f = Dungeon) mã ngoài Dungeon_C.dat của client, mở bằng bảng riêng của server.

  * Mở bảng: C:02-02 lệnh chat ``/ดันรางวัล`` (gửi y như client) + C:2f-01 -> S:02-0a chữ dạng
    ``EK1|…#K2|…#D1|…#B201|0:1#B211|0:1#…#B251|0:3`` (ngăn bằng 0x1e, 0x1f). ``B<mã>|đã qua:tối đa``.
    Boss = mã 211-216 (cặp với B201-206), Ải truyền thuyết = mã 231-235 (cặp với B221-225), mỗi mã 1 lượt / ngày.
    B241, B251 (0:3) chưa rõ là gì.
  * Vào: C:2f-02 ``u16 mã, u8 0`` -> S:2f-02 ``u8 kq`` (0 = vào) + S:2f-14 ``u16 mã``; client gửi C:0c-01, C:07-01.
    Không có bước sự kiện: S:0b-fa (đội hình) tới luôn, đánh như trận thường (AUTO thông minh / đánh thường).
  * Hết trận: S:0b-00 rồi S:2f-0c ``u8 kq, u16 mã, u8 n, n×{u16 đồ, u32 số}``: kq 0 = thắng (4 món), 1 = thua.
  * Rời: C:0d-04 ``i64 roleId`` -> S:2f-0a, về map cũ.
  * Thua KHÔNG mất lượt (capture: boss 211/212/213/215/216 thua, B21x vẫn 0:1; thắng 214 -> B204, B214 = 1:1).
    Ải: thắng 231, 232, 233 liên tiếp -> B231/B221, B232/B222, B233/B223 = 1:1.

Bot: mỗi vòng đánh 1 lần mỗi mã còn lượt (giống người chơi đánh lần lượt từng boss); thắng thì mã đó xong,
thua thì cộng 1 lần thua và để vòng sau đánh lại; dừng khi hết mã còn lượt hoặc tổng số lần thua chạm giới hạn.
"""
from __future__ import annotations

import re
import struct
import threading
import time

from . import legend_lohk as L
from . import legend_pb as P

# C:02-02 y như client gửi khi mở bảng (kênh 0x14 + UTF-16 "/ดันรางวัล")
PANEL_CMD = bytes.fromhex("142f00140e310e190e230e320e070e270e310e250e0000")

MODES = {
    "boss": {"name": "Boss", "ids": list(range(211, 217)), "label": "Boss %d", "base": 210, "icon": "👹"},
    "legend": {"name": "Ải truyền thuyết", "ids": list(range(231, 236)), "label": "Ải %d", "base": 230, "icon": "🏯"},
}
ENTER_FAIL = dict(P.RESULT)


def stage_name(mode, did):
    m = MODES[mode]
    return m["label"] % (did - m["base"])


def parse_panel(pkt):
    """S:02-0a chữ bảng thưởng -> {mã: (đã qua, tối đa)} hoặc None."""
    if len(pkt) < 12 or pkt[6] != 0x02 or pkt[7] != 0x0A or b"B2" not in pkt:
        return None
    raw = bytes(pkt[9:])
    i = raw.find(b"EK1")
    if i < 0:
        i = raw.find(b"B2")
    raw = re.sub(rb"\x00.", b"", raw[i:], flags=re.S)       # gói dài: chữ chia đoạn, đầu đoạn 00 + độ dài
    out = {}
    for k, a, b in re.findall(rb"B(\d+)\x1f(\d+):(\d+)", raw):
        out[int(k)] = (int(a), int(b))
    return out or None


class Runner:
    """Gắn vào 1 LegendClient đã đăng nhập (dùng chung kết nối Lật ô / Hồn / PB / 2K)."""

    def __init__(self, client, mode="boss", smart=True, log=print):
        self.c = client
        self.mode = mode
        self.log = log
        self.panel = None
        self.panel_at = 0.0
        self.d = P.Dungeon(client, log=log)
        from .legend_smartai import Fighter       # luôn có: bật / tắt AUTO thông minh lúc đang chạy (client.live_smart)
        self.fighter = self.d.ai = Fighter(client, smart=smart,
                                           log=lambda m: log("  🧠 " + m) if self.fighter.smart else None)
        client.listeners.append(self._on)

    def detach(self):
        try:
            self.c.listeners.remove(self._on)
        except ValueError:
            pass
        self.d.detach()
        if self.fighter is not None:
            self.fighter.detach()

    def _on(self, pkt):
        p = parse_panel(pkt)
        if p:
            self.panel, self.panel_at = p, time.time()

    def refresh(self, timeout=5):
        """Mở bảng để lấy số lượt mỗi mã. -> dict hoặc None (server không gửi)."""
        t0 = time.time()
        self.c.send(0x02, 0x02, PANEL_CMD)
        self.c.send(0x2F, 0x01)
        end = t0 + timeout
        while time.time() < end and self.c.alive:
            if self.panel_at >= t0:
                return self.panel
            time.sleep(0.1)
        return None

    def fight(self, did, should_stop, timeout=420):
        """Vào 1 mã rồi đánh tới khi S:2f-0c. -> {code, rewards, error, secs}."""
        d = self.d
        d.ev.clear()
        d.turns, d.battle = 0, False
        t0 = time.time()
        self.c.send(0x2F, 0x02, struct.pack("<HB", did, 0))
        r = d._take("2f02", 8)
        if r is None:
            return {"code": None, "error": "server không trả lời khi vào"}
        if r["code"] != 0:
            return {"code": "enter", "enter": r["code"], "error": ENTER_FAIL.get(r["code"], "mã %s" % r["code"])}
        time.sleep(0.8)
        self.c.send(0x0C, 0x01)
        self.c.send(0x07, 0x01)
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            if should_stop() and not d.battle:
                d._leave()
                return {"code": None, "error": "đã dừng giữa chừng"}
            for i, (k, v) in enumerate(d.ev):
                if k == "2f0a" and not d.battle:      # bị đưa ra khỏi ải trước khi có kết quả (vd bấm thoát trong game)
                    del d.ev[i]
                    return {"code": None, "retry": True, "error": "bị đưa ra khỏi ải trước khi xong (có ai bấm thoát?)"}
                if k == "2f0c":
                    del d.ev[i]
                    time.sleep(1.0)
                    d._leave(result=True)
                    return {"code": v["code"], "rewards": v.get("rewards") or [], "turns": d.turns,
                            "secs": int(time.time() - t0), "error": ""}
            time.sleep(0.1)
        d._leave()
        return {"code": None, "error": "quá %ds chưa xong trận" % timeout}


def _bag_qty(client, iid):
    return sum(q for it, q in list((getattr(client, "items", None) or {}).values()) if it == iid)


def run(client, mode="boss", ids=None, max_losses=3, smart=True, log=print, should_stop=lambda: False,
        state=None, sleep=time.sleep):
    """Đánh hết lượt của ``mode`` ("boss" | "legend"). Trả ``state``:
    {mode, state, fights, wins, losses, max_losses, stages: {mã: {...}}, rewards: {đồ: số}, items: [...]}."""
    m = MODES[mode]
    st = state if state is not None else {}
    st.update(mode=mode, title=m["name"], state="Đang mở bảng", fights=0, wins=0, losses=0,
              max_losses=max_losses, stages={}, rewards={}, items=[], current=None, why="")
    ids = list(ids or m["ids"])
    for did in ids:
        st["stages"][did] = {"name": stage_name(mode, did), "done": 0, "max": 1, "fights": 0, "wins": 0,
                             "losses": 0, "note": ""}
    rn = Runner(client, mode, smart=smart, log=log)
    st["_runner"] = rn

    def items():
        st["items"] = [{"id": i, "name": L.item_name(i), "got": q, "bag": _bag_qty(client, i)}
                       for i, q in sorted(st["rewards"].items(), key=lambda kv: -kv[1])]

    def sync(panel):
        for did in ids:
            if panel and did in panel:
                a, b = panel[did]
                row = st["stages"][did]
                if row["wins"]:                    # bảng chưa kịp cập nhật: thắng rồi thì coi như xong
                    a = max(a, b)
                row.update(done=a, max=b)

    def left():
        return [did for did in ids if st["stages"][did]["done"] < st["stages"][did]["max"]
                and not st["stages"][did].get("skip")]

    def done(why):
        st["why"] = why
        st["state"] = why
        st["current"] = None
        items()
        log("===== %s: %s — %d trận, thắng %d, thua %d =====" % (m["name"].upper(), why, st["fights"], st["wins"],
                                                              st["losses"]))
        if st["items"]:
            log("🎁 Đồ nhận: " + ", ".join("%s x%d" % (x["name"], x["got"]) for x in st["items"]))
        return st

    try:
        panel = rn.refresh()
        if panel is None:
            log("⚠️ server chưa gửi bảng lượt — cứ thử đánh, hết lượt server sẽ báo")
        sync(panel)
        todo = left()
        log("%s %s: còn lượt %s · thua tối đa %s" % (
            m["icon"], m["name"], ", ".join(stage_name(mode, x) for x in todo) or "không còn",
            max_losses if max_losses else "∞"))
        rnd = 0
        while not should_stop():
            todo = left()
            if not todo:
                return done("XONG — hết lượt trong ngày")
            rnd += 1
            for did in todo:
                if should_stop():
                    break
                if st["max_losses"] and st["losses"] >= st["max_losses"]:
                    return done("dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
                row = st["stages"][did]
                name = row["name"]
                st["current"] = did
                st["state"] = "Đang đánh %s (vòng %d)" % (name, rnd)
                log("⚔️ %s: vào đánh (vòng %d)…" % (name, rnd))
                r = rn.fight(did, should_stop)
                if r["code"] == "enter":
                    row["note"] = r["error"]
                    row["skip"] = True
                    if r["enter"] == 4:
                        row["done"] = row["max"]
                    log("⏭ %s: không vào được — %s" % (name, r["error"]))
                    continue
                if r["code"] is None and r.get("retry") and not should_stop():
                    log("↩️ %s: %s — vào lại" % (name, r["error"]))
                    sleep(2.0)
                    r = rn.fight(did, should_stop)
                if r["code"] is None:
                    row["note"] = r["error"]
                    log("❌ %s: %s" % (name, r["error"]))
                    if not client.alive:
                        return done("mất kết nối")
                    if should_stop():
                        break
                    row["skip"] = True
                    continue
                st["fights"] += 1
                row["fights"] += 1
                if r["code"] == 0:
                    st["wins"] += 1
                    row["wins"] += 1
                    row["done"] = row["max"]
                    for iid, q in r["rewards"]:
                        st["rewards"][iid] = st["rewards"].get(iid, 0) + q
                    items()
                    log("✅ THẮNG %s (%d lượt, %ds) — thưởng %s" % (name, r.get("turns", 0), r.get("secs", 0),
                                                                    P._fmt(r["rewards"])))
                else:
                    st["losses"] += 1
                    row["losses"] += 1
                    if mode == "boss":               # boss đã đánh thua: đánh lại cũng không có quà -> bỏ qua con này
                        row["skip"] = True
                        row["note"] = "đã thua — không đánh lại"
                    log("💀 THUA %s (%d lượt, %ds) — thua %d/%s" % (name, r.get("turns", 0), r.get("secs", 0),
                                                                    st["losses"], st["max_losses"] or "∞"))
                    if mode == "boss":
                        log("⏭ %s: đã thua — bỏ qua, không đánh lại (đánh lại cũng không có quà)" % name)
                sleep(1.5)
                p2 = rn.refresh()
                if p2:
                    sync(p2)
            if st["max_losses"] and st["losses"] >= st["max_losses"]:
                return done("dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
        return done("dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return done("lỗi: %s" % e)
    finally:
        rn.detach()
        st.pop("_runner", None)
