"""Cầu nối app cho 📅 Phó bản tuần TS Legend: PB tuần thường (phòng, realm/legend_week.py) rồi liền tới PB tuần đặc biệt
(lập tổ đội bằng party_api, đánh bằng legend_events.run_bachchien).

    week_start(tab, user, pw, opts) -> {"ok"}
        opts: {normal: bool, special: bool, names: [người mời vào phòng ≤ 4], recruit: bool (rao kênh thế giới),
               max_losses, smart, party: {names: [tên ở tab 👥 Tổ đội], bots: bool, place, invite_order}}
    week_go(tab)            -> đang chờ phòng / tổ đội: vào luôn với người đã có
    week_stop(tab)
    week_status(tab, since) -> {"running", "next", "lines", "week": {phase, steps, room, members, normal, special, …}}
"""
from __future__ import annotations

import json
import threading
import time

from . import boss_api
from . import legend_session as sess
from . import legend_week as W
from .tower2k import norm

_RUNS = {}
_LOCK = threading.Lock()
MAX_LINES = 300
STEPS = (("normal", "PB tuần thường"), ("party", "Lập tổ đội"), ("special", "PB tuần đặc biệt"))


class _Run:
    def __init__(self, tab, role="leader"):
        self.tab, self.role = str(tab), role
        self.tap = False                # game 2.7: chạy bằng cách bấm (tap_week)
        self.lines, self.base = [], 0
        self.running = True
        self.stop = threading.Event()
        self.go = threading.Event()
        self.st = {}                    # trạng thái phần đang chạy (boss_api._run_mode cũng ghi vào đây)
        self.parts = {}                 # "normal" / "special" -> trạng thái
        self.steps = {k: "" for k, _ in STEPS}
        self.phase = ""
        self.members = []               # lập tổ đội: [{name, state, ok}]
        self.note = ""
        self.error = ""

    def add(self, msg):
        line = time.strftime("%H:%M:%S ") + str(msg)
        from . import legend_log
        legend_log.write("TUẦN", line)
        with _LOCK:
            self.lines.append(line)
            if len(self.lines) > MAX_LINES:
                drop = len(self.lines) - MAX_LINES
                del self.lines[:drop]
                self.base += drop


def _j(o):
    return json.dumps(o, ensure_ascii=False)


def busy(tab):
    """Đang chạy trên tab? Lúc đang nhờ party_api lập tổ đội thì tab thuộc về party_api -> False."""
    r = _RUNS.get(str(tab))
    return r is not None and r.running and r.phase != "party"


def _busy_other(tab):
    from . import daily_api, ltk_api
    r = daily_api._RUNS.get(str(tab))
    if r is not None and r.running:
        return "Daily"
    return "2K" if ltk_api.busy(tab) else ltk_api._busy_other(tab)


def _names(raw):
    out = []
    for n in raw or []:
        n = str(n or "").strip()
        if n and norm(n) not in {norm(x) for x in out}:
            out.append(n)
    return out[:4]


def _party_lead(tab):
    """Đội trưởng của tổ đội vừa lập ở tab 👥 Tổ đội (gói tổ đội đã qua trước khi PB tuần bắt đầu nghe)."""
    from . import party_api
    p = party_api._RUNS.get(tab)
    t = p.tower if p is not None else None
    return t.teams.get(t.me) if t is not None else None


def _guests(r, c, names, smart):
    """Tên trong danh sách trùng nhân vật ở tab bot khác đang rảnh -> tab đó tự vào phòng. -> ({tên: mã}, [(run, Guest)])"""
    want = {norm(n): n for n in names}
    ids, out = {}, []
    for tab, g in list(sess._SESS.items()):
        nm = want.get(norm(getattr(g, "char_name", "") or ""))
        if not nm or g is c or not g.alive or not g.player_id:
            continue
        ids[nm] = g.player_id
        why = "PB tuần" if busy(tab) else _busy_other(tab)
        if why:
            r.add("⚠️ Tab của %s đang chạy %s -> không tự vào phòng được" % (nm, why))
            continue
        run = _Run(tab, "guest")
        run.phase, run.note = "guest", "Chờ lời mời vào phòng"
        _RUNS[str(tab)] = run
        out.append((run, W.Guest(g, c.player_id, smart=smart, log=run.add)))
        r.add("🤖 %s là tab bot trong app -> tự vào phòng + tự đánh" % nm)
    return ids, out


def _do_normal(r, c, o):
    from . import vpn_tap
    names = _names(o.get("names"))
    smart = o["smart"]
    lead = _party_lead(r.tab)
    ids, guests = _guests(r, c, names, smart)
    vpn = bool(getattr(c, "vpn", False))
    if vpn:                                 # game thật: không để game tự rời PB / mở phòng khác giữa chừng
        vpn_tap.block([0x0D04, 0x2F02, 0x2F0A, 0x2F0C])
        r.add("📡 Game thật: lệnh tạo / rời phòng của game bị chặn trong lúc bot chạy PB tuần")
    try:
        W.run_normal(c, names, r.go, recruit=o.get("recruit", True) is not False, max_losses=o["max_losses"],
                     smart=smart, log=r.add, should_stop=r.stop.is_set, state=r.st, party_lead=lead, extra_ids=ids)
    finally:
        if vpn:
            vpn_tap.block([])
        for run, g in guests:
            g.detach()
            run.running = False
    return r.st.get("state", "")


def _do_party(r, o, user, pw):
    """Lập tổ đội bằng party_api với tên + tab bot của tab 👥 Tổ đội. -> "" khi đủ đội, không thì lý do."""
    from . import ltk_api, party_api
    p = o.get("party") or {}
    names = _names(p.get("names")) or _names(o.get("names"))
    mem = []
    if p.get("bots"):
        for t in json.loads(ltk_api.ltk_tabs())["tabs"]:
            if t["tab"] == r.tab or t["busy"] or busy(t["tab"]) or len(mem) + len(names) >= 4:
                continue
            if norm(t["name"]) in {norm(n) for n in names}:
                names = [n for n in names if norm(n) != norm(t["name"])]     # tab bot tự nhận lời mời
            mem.append(t["tab"])
    if not names and not mem:
        return "chưa có tên nào để mời vào tổ đội"
    r.add("👥 Mời vào tổ đội: %s" % ", ".join(names + ["tab " + t for t in mem]))
    opts = {"names": names, "smart": o["smart"], "place": p.get("place") or "home",
            "invite_order": p.get("invite_order") or "names_first"}
    res = json.loads(party_api.party_start(r.tab, user, pw, _j(mem), _j(opts)))
    if not res.get("ok"):
        return res.get("error") or "không lập được tổ đội"
    run, sent = party_api._RUNS[r.tab], 0
    while True:
        alive = run.running
        with party_api._LOCK:
            new = run.lines[max(0, sent - run.base):]
            sent = run.base + len(run.lines)
        for ln in new:
            r.add(ln[9:])                   # bỏ giờ của party_api, add() ghi giờ mới
        r.members = list(run.st.get("members") or [])
        r.note = run.st.get("state", "")
        if not alive:
            break
        if r.go.is_set():
            r.go.clear()
            party_api.party_go(r.tab)
        if r.stop.is_set():
            run.stop.set()
        time.sleep(0.5)
    return "" if run.st.get("phase") == "done" else (run.st.get("state") or "chưa lập được tổ đội")


def _work(r, user, pw, o):
    def client():
        c = sess.alive(r.tab)
        return c if c is not None else sess.connect(r.tab, user, pw, log=r.add)

    def begin(phase, **st):
        r.phase, r.note = phase, ""
        r.st = st
        r.steps[phase] = "run"
        r.go.clear()
        if phase in ("normal", "special"):
            r.parts[phase] = r.st

    def end(state):
        ok = str(state).startswith("XONG")
        r.steps[r.phase] = "done" if ok else "stop" if r.stop.is_set() else "fail"
        return ok

    c = client()
    if o["normal"]:
        begin("normal", max_losses=o["max_losses"])
        if not end(_do_normal(r, c, o)):
            return "PB tuần thường " + r.st.get("state", "")
    if not o["special"]:
        return "XONG phó bản tuần"
    if r.stop.is_set():
        return "dừng theo yêu cầu"
    c = client()
    left = W.special_left(c)
    if left is not None and left[0] > left[1]:
        r.steps["party"], r.steps["special"] = "skip", "done"
        r.add("✅ PB tuần đặc biệt: tuần này đã qua đủ %d ải" % left[1])
        return "XONG phó bản tuần"
    r.add("⏩ Tới PB tuần đặc biệt: lập tổ đội trước")
    begin("party")
    why = _do_party(r, o, user, pw)
    end("" if why else "XONG")
    if why:
        return "tổ đội: " + why
    c = client()
    begin("special")
    r.st.update(boss_api._new_state("bcdb", o["max_losses"]))
    try:
        boss_api._run_mode(r, c, "bcdb", {}, o["max_losses"], o["smart"], r.stop.is_set)
    finally:                                # thả tab bot trong đội (tổ đội trong game vẫn giữ)
        from . import party_api
        for m in party_api._RUNS[r.tab].members:
            m.stop.set()
    ok = end(r.st.get("state", ""))
    return "XONG phó bản tuần" if ok else "PB tuần đặc biệt " + r.st.get("state", "")


def _tap_start(tab, opts_json):
    """Game 2.7: bot bấm trong game (tap_week). Đặc biệt đi trước vì cần tổ đội đang có; thường cần rời tổ đội nên đi sau."""
    from . import tap_daily
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    normal, special = o.get("normal", True) is not False, o.get("special", True) is not False
    if not (normal or special):
        return _j({"ok": False, "error": "chọn PB tuần thường hoặc đặc biệt"})
    r = _Run(tab)
    r.tap = True
    r.st["state"] = "Đang mở bảng Phó bản"
    r.steps.update(normal="run" if normal else "skip", party="skip", special="run" if special else "skip")
    more = {"status": r.st, "go": r.go, "names": _names(o.get("names"))}
    if special:
        r.parts["special"] = r.st
        r.add("👥 PB tuần đặc biệt đi với tổ đội đang có trong game, fen phải là đội trưởng")
    if normal:
        r.parts["normal"] = more["normal_status"] = {} if special else r.st
        r.add("🚪 PB tuần thường%s: %s" % (" đi sau" if special else "", "đợi " + ", ".join(more["names"]) if more["names"] else "đi 1 mình"))
    r.phase = "special" if special else "normal"
    out = tap_daily.start_for(r, o, ["week"] * special + ["week_normal"] * normal, **more)
    if out["ok"]:
        _RUNS[tab] = r
    return _j(out)


def _tap_phase(r):
    """Lượt chạy bằng cách bấm đang ở phần nào: phần đặc biệt đi trước, phần thường bắt đầu ghi ải thì chuyển."""
    if r.phase == "special" and (r.parts.get("normal") or {}).get("stages"):
        r.steps["special"] = _tap_state(r, "special")
        r.phase = "normal"


def _tap_state(r, k):
    p = _part(r.parts[k])
    return "done" if r.parts[k].get("stages") and p["done"] >= p["total"] else "stop" if r.stop.is_set() else "fail"


def _tap_end(r):
    """Lượt chạy bằng cách bấm vừa xong: chuyển trạng thái cho app."""
    for k in r.parts:
        r.steps[k] = _tap_state(r, k)
    r.phase = ""
    r.note = "XONG phó bản tuần" if all(r.steps[k] == "done" for k in r.parts) else r.st.get("state", "")


def week_start(tab, user="", pw="", opts_json="{}"):
    tab = str(tab)
    if sess.locked(tab):
        return _tap_start(tab, opts_json)
    old = _RUNS.get(tab)
    if old is not None and old.running:
        return _j({"ok": False, "error": "PB tuần đang chạy rồi"})
    other = _busy_other(tab)
    if other:
        return _j({"ok": False, "error": "tab đang chạy %s — dừng trước" % other})
    if sess.alive(tab) is None and not (user and pw):
        return _j({"ok": False, "error": "nhập tài khoản + mật khẩu TS Legend"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    o["normal"], o["special"] = o.get("normal", True) is not False, o.get("special", True) is not False
    o["smart"] = o.get("smart", True) is not False
    try:
        o["max_losses"] = max(0, int(str(o.get("max_losses", 3)).strip() or 0))
    except ValueError:
        o["max_losses"] = 3
    if not (o["normal"] or o["special"]):
        return _j({"ok": False, "error": "chọn PB tuần thường hoặc đặc biệt"})
    if o["normal"] and not _names(o.get("names")):
        return _j({"ok": False, "error": "nhập tên người cần mời vào phòng"})
    r = _RUNS[tab] = _Run(tab)
    for k in r.steps:
        r.steps[k] = "" if (o["normal"] if k == "normal" else o["special"]) else "skip"

    def work():
        try:
            why = _work(r, user, pw, o)
        except Exception as e:
            r.error = str(e)
            why = "lỗi: %s" % e
            if r.phase:
                r.steps[r.phase] = "fail"
        r.note = "Đã dừng" if r.stop.is_set() and not why.startswith("XONG") else why
        r.add("===== 📅 %s =====" % r.note)
        r.phase = ""
        r.running = False

    threading.Thread(target=work, name="week-%s" % tab, daemon=True).start()
    return _j({"ok": True})


def week_go(tab):
    r = _RUNS.get(str(tab))
    if r is None or not r.running or r.phase not in ("normal", "party"):
        return _j({"ok": False, "error": "chỉ dùng lúc đang chờ phòng / tổ đội"})
    r.go.set()
    return _j({"ok": True})


def week_stop(tab):
    r = _RUNS.get(str(tab))
    if r is not None and r.running:
        r.stop.set()
        r.add("Đang dừng (đang trong trận thì đánh xong trận rồi dừng)…")
        from . import party_api
        p = party_api._RUNS.get(r.tab)
        for m in p.members if p is not None and r.role == "leader" else ():
            m.stop.set()
    return _j({"ok": True})


def _part(st):
    rows = st.get("stages") or {}
    return {"done": sum(1 for x in rows.values() if x["done"]), "total": len(rows) or 40, "current": st.get("current"),
            "state": st.get("state", ""), "wins": st.get("wins", 0), "losses": st.get("losses", 0),
            "max_losses": st.get("max_losses", 0)}


def week_status(tab, since=0):
    tab = str(tab)
    r = _RUNS.get(tab)
    c = sess.alive(tab)
    if r is None:
        done = W.done_stages(c) if c is not None else None
        return _j({"running": False, "next": 0, "lines": [], "connected": c is not None, "week": None,
                   "normal_done": len(done) if done is not None else None})
    if r.tap and r.running:
        _tap_phase(r)
    if r.tap and not r.running and r.phase:
        _tap_end(r)
    since = int(since or 0)
    with _LOCK:
        lines = r.lines[max(0, since - r.base):]
        nxt = r.base + len(r.lines)
    f = getattr(r.st.get("_runner"), "fighter", None)
    return _j({"running": r.running, "role": r.role, "next": nxt, "lines": lines, "error": r.error,
               "connected": c is not None,
               "week": {"phase": r.phase, "note": r.note or (r.parts.get(r.phase) or r.st).get("state", ""),
                        "steps": [{"id": k, "title": t, "state": r.steps[k]} for k, t in STEPS],
                        "room": list((r.parts.get("normal") or r.st).get("room") or []) if r.phase == "normal" else [],
                        "members": list(r.members) if r.phase == "party" else [],
                        "normal": _part(r.parts["normal"]) if "normal" in r.parts else None,
                        "special": _part(r.parts["special"]) if "special" in r.parts else None,
                        "in_battle": bool(f is not None and f.battle)}})
