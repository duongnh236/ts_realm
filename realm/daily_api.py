"""Tab 📋 Daily TS Legend: chạy lần lượt các việc hằng ngày đã có sẵn bot (PB đơn, PB đội, Ải truyền thuyết, Boss,
Boss thế giới) bằng chính pb_api / boss_api, theo dõi từng việc + từng mục con, cuối cùng nhận quà nhiệm vụ hằng ngày.

    daily_start(tab, user, pw, opts) -> {"ok"}  opts: {steps: [khoá...], pb_mode, pb_buy, smart, max_losses, wb_goal,
                                                      claim: bool (nhận quà nhiệm vụ khi xong)}
    daily_stop(tab)                  -> {"ok"}
    daily_claim(tab)                 -> {"ok"}  nhận quà 9 nhiệm vụ hằng ngày (chạy nền)
    daily_status(tab, since)         -> {"running", "next", "lines", "steps": [{key, title, state, note, items: [{name,
                                         state, done}]}], "missions": [...], "claim": {...}}

Nhiệm vụ hằng ngày (bảng 9 ô, JiugonggeMission_C.dat nhóm 101, tên ở TextData_C.dat 21345..21353):
  C:05b-02 [n][n x (nhóm u16 = 1, ô 1..9, mã u16 47..55)] = nhận quà ("nhận hết")  ->  S:05b-02 [01][01 00][ô] mỗi ô
  nhận được (pcap 15/12 10:23). C:05b-03 [01 00][ô][mã] cũng có trả lời cùng dạng (09:54), nghĩa chưa rõ.
  S:05b-01 lúc đăng nhập: nhóm 1 = 9 x [mã u16][u32][cờ u8], cờ 1 = đã nhận quà (pcap VPN 14-16/12) -> hiện ngay khi
  đăng nhập (legend_lohk.parse_jiugongge). PB đơn / đội đã đi hôm nay: S:18-06 (legend_pb.daily_used).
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
    ("pb_khan", "🏯 Bình Định Khăn Vàng"),
    ("guild", "🏯 Phó bản Bang Hội (Boss quân đoàn)"),
    ("legend", "🏯 Ải truyền thuyết"),
    ("boss", "👹 Boss"),
    ("world", "🌍 Boss thế giới"),
    ("bossdb", "💀 Boss đặc biệt"),
    ("escort", "🐎 Vận tiêu (phái khiển)"),
]
TITLES = dict(STEPS)
PB_KIND = {"pb_solo": "solo", "pb_team": "team", "pb_khan": "chain"}      # khoá việc -> loại PB (legend_pb.ids_for)

# ô 1..9 của bảng nhiệm vụ hằng ngày: (mã nhiệm vụ, tên, số lần cần)
MISSIONS = [
    (47, "Hoàn thành phó bản đơn", 2), (48, "Đánh Boss Thế Giới", 1), (49, "Tặng quà cho bạn", 3),
    (50, "Rút thẻ", 1), (51, "Hoàn thành phó bản đội", 1), (52, "Rút võ tướng", 1),
    (53, "Hợp vật phẩm", 1), (54, "Vận tiêu", 1), (55, "Chiến đấu", 50),
]
# việc bot chưa làm được (chưa có file quay): hiện trong danh sách để người chơi tự làm
MANUAL = {49: "bot tự tặng (🎁 Quà bạn bè bên dưới)", 54: "bot làm ở bước 🐎 Vận tiêu (phái khiển)",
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
        if key in PB_KIND:
            from . import legend_pb as P
            return [{"name": P.dname(i), "state": "chưa chạy", "done": False}
                    for i in P.ids_for(PB_KIND[key])]
        if key in ("legend", "boss"):
            from . import legend_boss as B
            m = B.MODES[key]
            return [{"name": m["label"] % (i - m["base"]), "state": "chưa chạy", "done": False} for i in m["ids"]]
        if key == "world":
            return [{"name": "Đánh Boss thế giới", "state": "chưa chạy", "done": False}]
        if key == "escort":
            return [{"name": "Nhận thưởng chuyến đã xong", "state": "chưa chạy", "done": False},
                    {"name": "Phái võ tướng rảnh đi tiếp", "state": "chưa chạy", "done": False}]
        if key == "guild":
            return [{"name": "Boss quân đoàn", "state": "chưa chạy", "done": False}]
        if key == "bossdb":
            return [{"name": "Đánh 1 trận Boss đặc biệt ×10", "state": "chưa chạy", "done": False}]
    except Exception:
        pass
    return []


def _pb_items(st):
    out = []
    for did, row in sorted((st.get("dungeons") or {}).items()):
        n = row.get("swept", 0) + row.get("fought", 0)
        if row.get("lost"):                         # PB 60: thắng / thua từng lượt
            out.append({"name": row.get("name") or str(did), "done": n > 0,
                        "state": "thắng %d lượt, thua %d lượt" % (n, row["lost"])})
            continue
        note = row.get("note") or ""
        out.append({"name": row.get("name") or str(did), "done": n > 0 or bool(row.get("used")),
                    "state": ("✓ xong: quét %d, đánh %d" % (row.get("swept", 0), row.get("fought", 0)) if n
                              else "✓ đã đi hôm nay (trước khi bot chạy)" if row.get("used")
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
    if key == "escort":
        took, sent = _dispatch(r)
        step["state"] = "xong"
        step["items"] = [{"name": "Nhận thưởng chuyến đã xong", "done": True,
                          "state": "nhận %d chuyến" % took if took else "chưa có chuyến nào xong"},
                         {"name": "Phái võ tướng rảnh đi tiếp", "done": True,
                          "state": "phái %d võ tướng" % sent if sent else "không còn chỗ / võ tướng rảnh"}]
        r.add("✅ %s — nhận %d, phái %d" % (step["title"], took, sent))
        return
    if key == "guild":
        _guild(r, step, smart)
        return
    if key == "bossdb":
        ok, why = _boss_special(r, smart)
        step["state"] = "xong" if ok else "lỗi"
        step["note"] = why
        step["items"] = [{"name": "Đánh 1 trận Boss đặc biệt ×10", "done": ok, "state": why}]
        r.add("%s %s — %s" % ("✅" if ok else "❌", step["title"], why))
        return
    if key in PB_KIND:
        # mặc định cố định (tab 🏰 Phó bản đã gộp vào Daily): quét trước, chưa quét được thì đánh; hết lượt thì mua
        # tới khi server báo đã mua tối đa; thiếu vàng thì legend_pb dừng cả lượt chạy.
        opts = {"kind": PB_KIND[key], "mode": o.get("pb_mode", "sweep"),
                "buy": key != "pb_khan" and bool(o.get("pb_buy", True)), "smart": smart,
                "max_gold": o.get("max_gold", ""), "max_buys": o.get("max_buys", ""), "khan_runs": o.get("khan_runs", 1)}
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


def _tap_start(opts_json):
    from . import tap_daily, vpn_tap
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    if tap_daily.running():
        return _j({"ok": False, "error": "Daily đang chạy rồi"})
    ok, msg = tap_daily.toggle(vpn_tap._TAP, tap_daily.options(o), wait=True)
    # Android 8-10 đang hỏi quyền nhìn màn hình thì đừng mở game đè lên hộp hỏi: ShotActivity mở sau khi cho phép
    return _j({"ok": ok, "error": "" if ok else msg, "open_game": ok and tap_daily.running()})


def daily_start(tab, user, pw, opts_json="{}"):
    tab = str(tab)
    if sess.locked(tab):                                        # game 2.7: bot tự bấm trong game (tap_daily)
        return _tap_start(opts_json)
    if tab == "VPN" and sess.alive(tab) is None:
        return _j({"ok": False, "error": "Chưa thấy game nối server: bật VPN rồi đăng nhập game, xong bấm lại"})
    r = _run(tab)
    if r.running or r.claiming:
        return _j({"ok": False, "error": "Daily đang chạy rồi"})
    from . import boss_api, pb_api
    if boss_api.busy(tab) or (pb_api._RUNS.get(tab) and pb_api._RUNS[tab].running):
        return _j({"ok": False, "error": "tab đang chạy Phó bản / Boss — dừng trước"})
    from . import week_api
    if week_api.busy(tab):
        return _j({"ok": False, "error": "tab đang chạy PB tuần — dừng trước"})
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
    if str(tab) == "VPN":
        from . import tap_daily
        if tap_daily.running():
            tap_daily.toggle(None)
            return _j({"ok": True})
    if r:
        r.stop.set()
        r.add("Đang dừng (xong trận / lượt đang chạy rồi dừng)…")
    return _j({"ok": True})


def _listen(c, ops):
    got = []

    def on(pkt):
        if len(pkt) >= 9 and (pkt[6], pkt[7]) in ops:
            got.append(((pkt[6], pkt[7]), bytes(pkt[9:])))

    c.listeners.append(on)
    return got, on


def _wait_for(got, n0, op, secs):
    end = time.time() + secs
    while time.time() < end:
        for k, b in got[n0:]:
            if k == op:
                return b
        time.sleep(0.1)
    return None


def _claim(r):
    """Nhận quà bảng nhiệm vụ hằng ngày như nút "nhận hết" của game: C:05b-02 [n][n x (nhóm u16, ô u8, mã u16)].
    Server trả S:05b-02 [01][nhóm u16][ô] cho từng ô nhận được (pcap 15/12 10:23: nhận ô 8 Vận tiêu, 10:26 ô 7);
    ô chưa xong / đã nhận thì im."""
    c = sess.alive(r.tab)
    if c is None:
        r.add("❌ Nhận quà: chưa kết nối")
        return
    r.claiming = True
    r.claim = {"sent": len(MISSIONS), "ok": list(r.claim.get("ok", [])) if r.claim.get("day") == r.day else [],
               "t": time.strftime("%H:%M:%S"), "day": r.day}
    got, on = _listen(c, {(0x5B, 0x02), (0x5B, 0x03)})
    try:
        r.add("🎁 Nhận quà nhiệm vụ hằng ngày (9 ô)…")
        body = bytes([len(MISSIONS)]) + b"".join(struct.pack("<HBH", 1, idx, mid)
                                                for idx, (mid, _n, _k) in enumerate(MISSIONS, 1))
        c.send(0x5B, 0x02, body)
        time.sleep(3.0)
        names = {idx: (mid, name) for idx, (mid, name, _k) in enumerate(MISSIONS, 1)}
        new = 0
        for _op, b in got:
            if len(b) >= 4 and b[0] == 1 and b[3] in names:
                mid, name = names[b[3]]
                if mid not in r.claim["ok"]:
                    r.claim["ok"].append(mid)
                    new += 1
                r.add("  ✓ nhận quà: %s" % name)
        r.add("🎁 Nhận được %d ô mới (tổng hôm nay %d/9)%s" % (
            new, len(r.claim["ok"]), "" if new else " — ô nào chưa xong hoặc đã nhận rồi thì server không trả"))
    except Exception as e:
        r.add("❌ Nhận quà lỗi: %s" % e)
    finally:
        try:
            c.listeners.remove(on)
        except ValueError:
            pass
        r.claiming = False


BOSS_SPECIAL_CMD = "/บอสพิเศษ เริ่ม 10"     # pcap 15/12 10:24: "Boss đặc biệt" cấp ×10, 3 lượt/ngày, thắng thua đều được


def _guild(r, step, smart):
    """🏯 Boss quân đoàn (legend_guild): đánh nốt số lượt còn lại hôm nay."""
    from . import legend_guild as G
    c = sess.alive(r.tab)
    if c is None:
        step["state"], step["note"] = "lỗi", "chưa kết nối"
        r.add("❌ %s: chưa kết nối" % step["title"])
        return
    st = G.run(c, smart=smart, log=r.add, should_stop=r.stop.is_set)
    step["note"] = st["why"]
    step["items"] = _guild_items(st["runs"], st)
    step["state"] = "đã dừng" if r.stop.is_set() and st["runs"] < G.MAX_RUNS else "lỗi" if st["error"] else "xong"
    r.add("%s %s — %s" % ("✅" if step["state"] == "xong" else "⏹", step["title"], step["note"]))


def _guild_items(n, st=None):
    s = "đã đi %d/3 lượt hôm nay" % n
    if st:
        s += " (thắng %d, thua %d)" % (st["wins"], st["losses"])
    return [{"name": "Boss quân đoàn", "done": n >= 3, "state": s}]


def _boss_special(r, smart=True):
    """Đánh 1 trận Boss đặc biệt (lệnh chat như game). Thua cũng tính. -> (được?, ghi chú)."""
    c = sess.alive(r.tab)
    if c is None:
        return False, "chưa kết nối"
    from . import legend_events as E
    st = {}
    ctx = E._Ctx(c, st, smart, r.add, r.stop.is_set, time.sleep)
    try:
        t0 = time.time()
        n0 = ctx.fighter.battles
        ctx.say(BOSS_SPECIAL_CMD)
        if not ctx.wait_start(n0, timeout=15.0):
            why = ctx.w.reply(t0)
            return False, "không vào được trận" + ((" — server: " + why[:120]) if why else " (hết lượt hôm nay?)")
        r.add("  ⚔ vào trận Boss đặc biệt, đánh tới hết trận…")
        ctx.wait_end()
        return True, "đã đánh 1 trận"
    finally:
        ctx.detach()


def _ole_now():
    return time.time() / 86400.0 + 25569.0          # ngày kiểu OLE (UTC), server gửi giờ dạng này


def _dispatch(r):
    """Vận tiêu = Phái khiển võ tướng (pcap 15/12 10:23 + 10:32): C:056-001 mở bảng -> S:01f-06 danh sách võ tướng
    (n x 14 byte: [ô u8][mã 7 byte][u16][3 byte][đang đi u8]) + S:056-003 các chuyến đang đi
    ([n] + n x 21 byte: [chỗ u8][bắt đầu f64][xong f64][u8][ô võ tướng u8][u16]) + S:056-006 [số chỗ];
    xong giờ thì C:056-005 [chỗ] nhận thưởng ("Nhận 500 bạc", "Phái khiển xong: … nhận EXP"); C:056-002 [ô võ tướng]
    = phái đi (8 tiếng). Bot không mua tăng tốc (C:054-002 loại 9, tốn 100). -> (nhận, phái)."""
    c = sess.alive(r.tab)
    if c is None:
        r.add("❌ Vận tiêu: chưa kết nối")
        return 0, 0
    got, on = _listen(c, {(0x1F, 0x06), (0x56, 0x03), (0x56, 0x06), (0x56, 0x02), (0x56, 0x05)})
    took = sent = 0
    try:
        c.send(0x56, 0x01, b"")
        slots_b = _wait_for(got, 0, (0x56, 0x06), 4.0)
        time.sleep(0.3)
        heroes = next((b for k, b in got if k == (0x1F, 0x06) and len(b) >= 14), b"")
        trips = next((b for k, b in got if k == (0x56, 0x03)), b"")
        slots = slots_b[0] if slots_b else 0
        busy, done = set(), []
        n = trips[0] if trips else 0
        for k in range(n):
            o = 1 + 21 * k
            if o + 21 > len(trips):
                break
            slot = trips[o]
            end = struct.unpack_from("<d", trips, o + 9)[0]
            hero = trips[o + 18]
            if end <= 0:
                continue
            busy.add(hero)
            if end <= _ole_now():
                done.append(slot)
            else:
                r.add("  ⏳ chỗ %d: võ tướng ô %d còn %.0f phút" % (slot, hero, (end - _ole_now()) * 1440))
        for slot in done:
            n0 = len(got)
            c.send(0x56, 0x05, bytes([slot]))
            b = _wait_for(got, n0, (0x56, 0x05), 4.0)
            ok = bool(b) and b[0] == 1
            took += ok
            r.add("  %s nhận thưởng vận tiêu chỗ %d" % ("✓" if ok else "✗", slot))
            time.sleep(0.8)
        free = max(0, slots - (len(busy) - len(done)))
        idle = [heroes[i] for i in range(0, len(heroes) - 13, 14) if heroes[i + 13] == 0 and heroes[i] not in busy]
        r.add("🐎 Vận tiêu: %d chỗ, đang đi %d, nhận %d, còn trống %d, %d võ tướng rảnh"
              % (slots, len(busy) - len(done), took, free, len(idle)))
        for hero in idle[:free]:
            if r.stop.is_set():
                break
            n0 = len(got)
            c.send(0x56, 0x02, bytes([hero]))
            b = _wait_for(got, n0, (0x56, 0x02), 4.0)
            ok = bool(b) and b[0] == 1
            sent += ok
            r.add("  %s phái võ tướng ô %d đi vận tiêu" % ("✓" if ok else "✗", hero))
            time.sleep(1.0)
    except Exception as e:
        r.add("❌ Vận tiêu lỗi: %s" % e)
    finally:
        try:
            c.listeners.remove(on)
        except ValueError:
            pass
    return took, sent


def daily_claim(tab):
    tab = str(tab)
    if sess.locked(tab):
        return _j({"ok": False, "error": "Game 2.7 tự nhận quà ngay khi xong từng nhiệm vụ, khỏi bấm"})
    r = _run(tab)
    r.tab = tab
    if r.claiming:
        return _j({"ok": False, "error": "đang nhận quà"})
    if sess.alive(tab) is None:
        return _j({"ok": False, "error": "chưa kết nối TS Legend"})
    threading.Thread(target=_claim, args=(r,), daemon=True).start()
    return _j({"ok": True})


SERVER_IDLE = ("chưa chạy", "đã đi hết hôm nay")


def _server_view(r, c):
    """Trước khi chạy: điền trạng thái PB đơn / đội theo dữ liệu server lúc đăng nhập (S:18-06, legend_pb.daily_used),
    để đăng nhập máy mới vẫn thấy PB nào hôm nay đã đi (trước đây chỉ nhớ trong app -> máy mới hiện chưa đi hết)."""
    if c is None or r.running:
        return
    if getattr(c, "signed", False) and getattr(c, "player_id", None):       # game 2.7: Daily chạy ở cửa sổ nổi (tap_daily)
        from . import tap_count
        for key, rows in tap_count.view(c).items():
            step = r.steps.get(key)
            if step is None or not rows:
                continue
            n, most = tap_count.total(rows)
            step["items"] = [{"name": name, "done": a is not None and a >= b,
                              "state": ("chưa rõ" if a is None else "đã đi %d/%d lượt" % (a, b)) + ((" · " + note) if note else "")}
                             for name, a, b, note in rows]
            step["state"] = "chưa rõ" if n == "?" else "xong" if n >= most else "đã đi %d/%d lượt" % (n, most)
            step["note"] = "Đếm theo game thật. Lượt đi trước khi bật VPN có thể thiếu"
        return
    from . import legend_guild as G
    from . import legend_pb as P
    g = r.steps.get("guild")
    if g is not None and g["state"] in SERVER_IDLE:
        n = G.runs_today(c)
        g["state"] = "đã đi hết hôm nay" if n >= G.MAX_RUNS else "chưa chạy"
        g["items"] = _guild_items(n)
        g["note"] = "3 lượt mỗi ngày. Vào trận chỉ có 1 võ tướng, bot tự gọi thêm mỗi lượt 1 con cho đủ 4"
    for key, kind in PB_KIND.items():
        step = r.steps.get(key)
        if step is None or step["state"] not in SERVER_IDLE:
            continue
        used = P.daily_used(c, P.ids_for(kind), one_per_flag=True)
        if not used:
            continue
        step["items"] = [{"name": P.dname(i), "done": u, "state": ("✓ đã đi hôm nay" if u else "chưa đi")
                          + ((" (%d/%d lượt)" % (min(P.runs_done(c, i) or 0, P.daily_max(i)), P.daily_max(i)))
                             if P.daily_max(i) > 1 else "")} for i, u in used.items()]
        n = sum(1 for u in used.values() if u)
        step["state"] = "đã đi hết hôm nay" if n == len(used) else "chưa chạy"
        lv = getattr(c, "level", None)
        if key == "pb_khan":
            step["items"] = [dict(it, done=(P.runs_done(c, i) or 0) > 0, state="đã đi %d lượt hôm nay" % (P.runs_done(c, i) or 0))
                             for it, i in zip(step["items"], used)]
            step["note"] = "Đi đúng số lượt đã nhập ở dòng Khăn Vàng"
            continue
        step["note"] = "Theo server lúc đăng nhập%s: đã đi %d/%d PB — bấm ▶ thì bot chỉ đi PB chưa đi, PB đã đi thì " \
                       "chỉ mua thêm lượt" % ((" (nhân vật cấp %d)" % lv) if lv else "", n, len(used))


def daily_status(tab, since=0):
    tab = str(tab)
    r = _run(tab)
    since = int(since or 0)
    with _LOCK:
        lines = r.lines[max(0, since - r.base):]
        nxt = r.base + len(r.lines)
    c = sess.get(tab)
    try:
        _server_view(r, c)
    except Exception:
        pass
    ok = set(r.claim.get("ok", []))
    jgg = getattr(c, "jgg", None) or {}
    ok |= {mid for mid, got in jgg.items() if got}         # ô đã nhận quà (server gửi lúc đăng nhập, S:05b-01)
    missions = [{"id": mid, "name": name, "need": n, "claimed": mid in ok, "manual": MANUAL.get(mid, "")}
                for mid, name, n in MISSIONS]
    tap = False
    if str(tab) == "VPN":
        from . import tap_daily
        tap = tap_daily.running()
    return _j({"running": r.running or tap, "claiming": r.claiming, "current": r.current, "next": nxt, "lines": lines,
               "steps": [r.steps[k] for k in r.order], "missions": missions, "claim": r.claim,
               "connected": sess.alive(tab) is not None})
