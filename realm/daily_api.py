"""Tab 📋 Daily TS Legend: chạy lần lượt các việc hằng ngày đã có sẵn bot (PB đơn, PB đội, Ải truyền thuyết, Boss,
Boss thế giới) bằng chính pb_api / boss_api, theo dõi từng việc + từng mục con, cuối cùng nhận quà nhiệm vụ hằng ngày.

    daily_start(tab, user, pw, opts) -> {"ok"}  opts: {steps: [khoá...], pb_mode, pb_buy, smart, max_losses, wb_goal,
                                                      claim: bool (nhận quà nhiệm vụ khi xong)}
    daily_stop(tab)                  -> {"ok"}
    daily_claim(tab)                 -> {"ok"}  nhận quà 9 nhiệm vụ hằng ngày (chạy nền)
    daily_status(tab, since)         -> {"running", "next", "lines", "steps": [{key, title, state, note, items: [{name,
                                         state, done}]}], "missions": [...], "claim": {...}}

Nhiệm vụ hằng ngày (bảng 9 ô, JiugonggeMission_C.dat nhóm 101, tên ở TextData_C.dat 21345..21353):
  C:05b-03 [01 00][ô 1..9][mã nhiệm vụ u16 47..55] = nhận quà 1 ô  ->  S:05b-03 [01][01 00][ô]  (pcap 15/12 09:54)
  S:05b-01 lúc đăng nhập: nhóm 1 = 9 x [mã u16][u32][cờ u8] (cờ chưa rõ nghĩa: đã nhận quà?).
"""
from __future__ import annotations

import json
import struct
import threading
import time

from . import legend_session as sess

MAX_LINES = 300
_RUNS = {}
_LOCK = threading.Lock()

STEPS = [
    ("pb_solo", "🏰 Phó bản đơn"),
    ("pb_team", "🏰 Phó bản đội"),
    ("legend", "🏯 Ải truyền thuyết"),
    ("boss", "👹 Boss"),
    ("world", "🌍 Boss thế giới"),
]
TITLES = dict(STEPS)

# ô 1..9 của bảng nhiệm vụ hằng ngày: (mã nhiệm vụ, tên, số lần cần)
MISSIONS = [
    (47, "Hoàn thành phó bản đơn", 2), (48, "Đánh Boss Thế Giới", 1), (49, "Tặng quà cho bạn", 3),
    (50, "Rút thẻ", 1), (51, "Hoàn thành phó bản đội", 1), (52, "Rút võ tướng", 1),
    (53, "Hợp vật phẩm", 1), (54, "Vận tiêu", 1), (55, "Chiến đấu", 50),
]
# việc bot chưa làm được (chưa có file quay): hiện trong danh sách để người chơi tự làm
MANUAL = {49: "chưa có gói tặng quà — tự làm trong game", 54: "chưa có gói vận tiêu — tự làm trong game",
          50: "tự làm trong game", 52: "tự làm trong game", 53: "dùng ⚗ Hợp đồ hoặc tự làm trong game"}


def _j(o):
    return json.dumps(o, ensure_ascii=False)


class _Run:
    def __init__(self):
        self.lines, self.base = [], 0
        self.running = False
        self.claiming = False
        self.stop = threading.Event()
        self.steps = {}
        self.order = []
        self.current = ""
        self.claim = {}
        self.day = ""

    def add(self, msg):
        line = time.strftime("%H:%M:%S ") + str(msg)
        try:
            from . import legend_log
            legend_log.write("Daily", line)
        except Exception:
            pass
        with _LOCK:
            self.lines.append(line)
            if len(self.lines) > MAX_LINES:
                drop = len(self.lines) - MAX_LINES
                del self.lines[:drop]
                self.base += drop


def _run(tab):
    tab = str(tab)
    r = _RUNS.get(tab)
    today = time.strftime("%Y-%m-%d")
    if r is None or (r.day != today and not r.running):       # sang ngày mới: làm lại từ đầu
        r = _Run()
        r.day = today
        r.order = [k for k, _ in STEPS]
        for k, t in STEPS:
            r.steps[k] = {"key": k, "title": t, "state": "chưa chạy", "note": "", "items": _items_before(k)}
        _RUNS[tab] = r
    return r


def _items_before(key):
    """Danh sách mục con (chưa chạy) để dropdown có sẵn tên trước khi chạy."""
    try:
        if key in ("pb_solo", "pb_team"):
            from . import legend_pb as P
            return [{"name": P.dname(i), "state": "chưa chạy", "done": False}
                    for i in P.ids_for("solo" if key == "pb_solo" else "team")]
        if key in ("legend", "boss"):
            from . import legend_boss as B
            m = B.MODES[key]
            return [{"name": m["label"] % (i - m["base"]), "state": "chưa chạy", "done": False} for i in m["ids"]]
        if key == "world":
            return [{"name": "Đánh Boss thế giới", "state": "chưa chạy", "done": False}]
    except Exception:
        pass
    return []


def _pb_items(st):
    out = []
    for did, row in sorted((st.get("dungeons") or {}).items()):
        n = row.get("swept", 0) + row.get("fought", 0)
        note = row.get("note") or ""
        out.append({"name": row.get("name") or str(did), "done": n > 0,
                    "state": ("✓ xong: quét %d, đánh %d" % (row.get("swept", 0), row.get("fought", 0)) if n
                              else (note or "không đánh được"))
                             + ((", mua %d lượt" % row["bought"]) if row.get("bought") else "")})
    return out


def _boss_items(st):
    out = []
    for did, row in sorted((st.get("stages") or {}).items()):
        done, mx = row.get("done", 0), row.get("max", 0)
        name = row.get("name") or row.get("label") or str(did)
        ok = mx and done >= mx
        out.append({"name": name, "done": bool(ok),
                    "state": ("✓ xong %d/%d" % (done, mx)) if ok else ("bỏ qua" if row.get("skip")
                                                                     else "%d/%d" % (done, mx))})
    return out


def _merge(old, new):
    """Giữ thứ tự + các mục chưa chạy của danh sách cũ, thay mục cùng tên bằng trạng thái mới."""
    by = {it["name"]: it for it in new}
    out = [by.pop(it["name"], it) for it in old]
    return out + list(by.values())


def _wait(sub, r, key, is_boss):
    """Đợi run của pb_api / boss_api xong, cập nhật mục con trong lúc chạy."""
    step = r.steps[key]
    while True:
        run = sub._RUNS.get(r.tab)
        if run is not None:
            st = run.st or {}
            items = _boss_items(st) if is_boss else _pb_items(st)
            if items:
                step["items"] = _merge(step["items"], items)
            if is_boss:
                step["note"] = st.get("state") or ""
                if key == "world":
                    step["items"] = [{"name": "Đánh Boss thế giới", "done": st.get("fights", 0) > 0,
                                      "state": "%d trận, thắng %d" % (st.get("fights", 0), st.get("wins", 0))}]
            else:
                step["note"] = "dùng %d lượt, mua %d" % (st.get("runs", 0), st.get("bought", 0))
            if not run.running:
                return run
        if r.stop.is_set():
            sub.boss_stop(r.tab) if is_boss else sub.pb_stop(r.tab)
        time.sleep(1.5)


def _do_step(r, key, user, pw, o):
    from . import boss_api, pb_api
    step = r.steps[key]
    step["state"] = "đang chạy"
    r.current = key
    r.add("▶ %s" % step["title"])
    smart = o.get("smart", True) is not False
    if key in ("pb_solo", "pb_team"):
        opts = {"kind": "solo" if key == "pb_solo" else "team", "mode": o.get("pb_mode", "sweep"),
                "buy": bool(o.get("pb_buy", False)), "smart": smart,
                "max_gold": o.get("max_gold", ""), "max_buys": o.get("max_buys", "")}
        res = json.loads(pb_api.pb_start(r.tab, user, pw, json.dumps(opts)))
        sub, is_boss = pb_api, False
    else:
        opts = {"mode": key, "smart": smart, "max_losses": o.get("max_losses", 3)}
        if key == "world":
            opts.update(wb_goal=o.get("wb_goal", 0), pet=o.get("pet", 0), wb_rules=o.get("wb_rules") or {})
        res = json.loads(boss_api.boss_start(r.tab, user, pw, json.dumps(opts)))
        sub, is_boss = boss_api, True
    if not res.get("ok"):
        step["state"] = "lỗi"
        step["note"] = res.get("error", "")
        r.add("❌ %s: %s" % (step["title"], step["note"]))
        return
    run = _wait(sub, r, key, is_boss)
    err = getattr(run, "error", "")
    if r.stop.is_set():
        step["state"] = "đã dừng"
    elif err:
        step["state"] = "lỗi"
        step["note"] = err
    else:
        step["state"] = "xong"
        for it in step["items"]:
            if not it.get("done") and it.get("state") == "chưa chạy":
                it["state"] = "không có lượt / không vào được"
    r.add("%s %s — %s%s" % ("✅" if step["state"] == "xong" else "⏹", step["title"], step["state"],
                            (" (%s)" % step["note"]) if step["note"] else ""))


def daily_start(tab, user, pw, opts_json="{}"):
    tab = str(tab)
    r = _run(tab)
    if r.running or r.claiming:
        return _j({"ok": False, "error": "Daily đang chạy rồi"})
    from . import boss_api, pb_api
    if boss_api.busy(tab) or (pb_api._RUNS.get(tab) and pb_api._RUNS[tab].running):
        return _j({"ok": False, "error": "tab đang chạy Phó bản / Boss — dừng trước"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    keys = [k for k in (o.get("steps") or [k for k, _ in STEPS]) if k in TITLES]
    if not keys:
        return _j({"ok": False, "error": "chọn ít nhất 1 việc"})
    if o.get("fresh"):
        _RUNS.pop(tab, None)
        r = _run(tab)
    r.tab = tab
    r.order = [k for k, _ in STEPS]
    r.stop.clear()
    r.running = True
    for k in r.order:
        if k in keys and r.steps[k]["state"] != "xong":
            r.steps[k]["state"] = "chờ"
        elif k not in keys and r.steps[k]["state"] != "xong":
            r.steps[k]["state"] = "bỏ qua (không chọn)"

    def work():
        try:
            if sess.alive(tab) is None:
                sess.connect(tab, user, pw, log=r.add)
            r.add("📋 Daily: %s" % ", ".join(TITLES[k] for k in keys))
            for k in r.order:
                if r.stop.is_set():
                    break
                if k not in keys or r.steps[k]["state"] == "xong":
                    continue
                _do_step(r, k, user, pw, o)
            r.current = ""
            if not r.stop.is_set():
                left = [r.steps[k]["title"] for k in keys if r.steps[k]["state"] != "xong"]
                r.add("🎉 DONE — xong hết các việc Daily" if not left else "Daily xong, còn: " + ", ".join(left))
                if o.get("claim", True):
                    _claim(r)
        except Exception as e:
            r.add("❌ Lỗi: %s" % e)
        finally:
            r.current = ""
            r.running = False
            for k in r.order:
                if r.steps[k]["state"] in ("chờ", "đang chạy"):
                    r.steps[k]["state"] = "chưa chạy"

    threading.Thread(target=work, name="daily-%s" % tab, daemon=True).start()
    return _j({"ok": True})


def daily_stop(tab):
    r = _RUNS.get(str(tab))
    if r:
        r.stop.set()
        r.add("Đang dừng (xong trận / lượt đang chạy rồi dừng)…")
    return _j({"ok": True})


def _claim(r):
    """Nhận quà 9 ô nhiệm vụ hằng ngày (C:05b-03). Ô chưa xong server tự bỏ qua."""
    c = sess.alive(r.tab)
    if c is None:
        r.add("❌ Nhận quà: chưa kết nối")
        return
    got = []

    def on(pkt):
        if len(pkt) >= 13 and pkt[6] == 0x5B and pkt[7] == 0x03:
            got.append(bytes(pkt[9:]))

    r.claiming = True
    r.claim = {"sent": 0, "ok": [], "t": time.strftime("%H:%M:%S")}
    c.listeners.append(on)
    try:
        r.add("🎁 Nhận quà nhiệm vụ hằng ngày (9 ô)…")
        for idx, (mid, name, _n) in enumerate(MISSIONS, 1):
            n0 = len(got)
            c.send(0x5B, 0x03, struct.pack("<HBH", 1, idx, mid))
            r.claim["sent"] += 1
            end = time.time() + 2.0
            while time.time() < end and len(got) == n0:
                time.sleep(0.1)
            if len(got) > n0:
                body = got[-1]
                ok = body[0] == 1 if body else False
                if ok:
                    r.claim["ok"].append(mid)
                r.add("  %s %s" % ("✓ nhận" if ok else "· chưa nhận được (%s)" % body.hex(), name))
            else:
                r.add("  · %s: server không trả lời (chưa xong / đã nhận)" % name)
            time.sleep(0.3)
        r.add("🎁 Nhận quà xong: %d/%d ô" % (len(r.claim["ok"]), len(MISSIONS)))
    except Exception as e:
        r.add("❌ Nhận quà lỗi: %s" % e)
    finally:
        try:
            c.listeners.remove(on)
        except ValueError:
            pass
        r.claiming = False


def daily_claim(tab):
    tab = str(tab)
    r = _run(tab)
    r.tab = tab
    if r.claiming:
        return _j({"ok": False, "error": "đang nhận quà"})
    if sess.alive(tab) is None:
        return _j({"ok": False, "error": "chưa kết nối TS Legend"})
    threading.Thread(target=_claim, args=(r,), daemon=True).start()
    return _j({"ok": True})


def daily_status(tab, since=0):
    tab = str(tab)
    r = _run(tab)
    since = int(since or 0)
    with _LOCK:
        lines = r.lines[max(0, since - r.base):]
        nxt = r.base + len(r.lines)
    ok = set(r.claim.get("ok", []))
    missions = [{"id": mid, "name": name, "need": n, "claimed": mid in ok, "manual": MANUAL.get(mid, "")}
                for mid, name, n in MISSIONS]
    return _j({"running": r.running, "claiming": r.claiming, "current": r.current, "next": nxt, "lines": lines,
               "steps": [r.steps[k] for k in r.order], "missions": missions, "claim": r.claim,
               "connected": sess.alive(tab) is not None})
