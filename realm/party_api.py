"""Cầu nối app cho 👥 Tổ đội TS Legend (realm/legend_party.py): chỉ lập tổ đội, không chạy phó bản / sự kiện.

    party_start(leader_tab, user, pw, member_tabs_json, opts_json) -> {"ok"}
        opts: {names: [tên người ngoài ≤ 4], invite_order: "names_first"|"bots_first", auto_start: bool,
               place: "home" (nhà Cửu Sỏi) | "here" (tại chỗ), smart: bool}
    party_go(tab)                 -> đang mời: chốt đội với người đã vào
    party_stop(tab)               -> dừng (đội trưởng: cả các tab thành viên của mình)
    party_status(tab, since)      -> {"running", "role", "next", "lines", "party": {phase, state, members, party_size,
                                      scene, in_battle, leader}}
Đội trưởng xong việc khi đủ đội (tab rảnh để chạy phó bản / sự kiện); tab thành viên chạy tiếp (nhận mời, tự đánh)
tới khi bấm Dừng.
"""
from __future__ import annotations

import json
import threading
import time

from . import legend_party as LP
from . import legend_session as sess
from . import legend_tower2k as LT

_RUNS = {}
_LOCK = threading.Lock()
MAX_LINES = 300


class _Run:
    def __init__(self, tab, role):
        self.tab, self.role = str(tab), role
        self.lines, self.base = [], 0
        self.running = True
        self.stop = threading.Event()
        self.go = threading.Event()
        self.st = {"phase": "gather", "state": "Đang chuẩn bị", "members": [], "at": time.time()}
        self.tower = None
        self.members = []
        self.leader = ""
        self.error = ""

    def add(self, msg):
        msg = str(msg).replace("2K: ", "👥 ")
        line = time.strftime("%H:%M:%S ") + msg
        from . import legend_log
        legend_log.write("TEAM", line)
        with _LOCK:
            self.lines.append(line)
            if len(self.lines) > MAX_LINES:
                drop = len(self.lines) - MAX_LINES
                del self.lines[:drop]
                self.base += drop


def _j(o):
    return json.dumps(o, ensure_ascii=False)


def busy(tab):
    r = _RUNS.get(str(tab))
    return r is not None and r.running


def _busy_other(tab):
    """Việc khác đang chạy trên tab (dùng chung kết nối) -> tên việc, không thì None."""
    try:
        from . import ltk_api, boss_api
        if ltk_api.busy(tab):
            return "2K"
        if boss_api.busy(tab):
            return "Boss / Ải / sự kiện"
        return ltk_api._busy_other(tab)
    except Exception:
        return None


def _label(c, tab):
    return getattr(c, "char_name", None) or getattr(c, "user", "") or str(tab)


def _tap_start(tab, opts):
    """Game 2.7: mời bằng cách bấm trong bảng Đội, ngay chỗ đội trưởng đang đứng (realm/tap_party.py)."""
    from . import tap_daily
    names = [str(n).strip() for n in opts.get("names") or [] if str(n or "").strip()]
    if sess.alive(tab) is None:
        return {"ok": False, "error": "chưa thấy game nối server"}
    if not names:
        return {"ok": False, "error": "nhập tên người cần mời (game 2.7 không mời tab bot được)"}
    if len(names) > 4:
        return {"ok": False, "error": "tổ đội tối đa 5 người"}
    if busy(tab):
        return {"ok": False, "error": "đang lập tổ đội rồi, Dừng trước"}
    r = _Run(tab, "leader")
    out = tap_daily.start_for(r, {}, ["party"], status=r.st, go=r.go, names=names)
    if out["ok"]:
        _RUNS[tab] = r
    return out


def party_start(leader_tab, user="", pw="", member_tabs_json="[]", opts_json="{}"):
    leader_tab = str(leader_tab)
    try:
        opts = json.loads(opts_json or "{}")
    except ValueError:
        opts = {}
    if sess.locked(leader_tab):                                 # game 2.7: bot bấm trong game
        return _j(_tap_start(leader_tab, opts))
    try:
        mem_tabs = [str(t) for t in json.loads(member_tabs_json or "[]") if str(t) != leader_tab]
    except ValueError:
        mem_tabs = []
    for t in [leader_tab] + mem_tabs:
        if busy(t):
            return _j({"ok": False, "error": "tab %s đang lập tổ đội rồi — Dừng trước" % t})
        other = _busy_other(t)
        if other:
            return _j({"ok": False, "error": "tab %s đang chạy %s — dừng trước" % (t, other)})
    names = [str(n).strip() for n in (opts.get("names") or []) if str(n or "").strip()]
    if len(mem_tabs) + len(names) > 4:
        return _j({"ok": False, "error": "tổ đội tối đa 5 người: bớt tab hoặc tên (đang %d + %d)"
                   % (len(mem_tabs), len(names))})
    for t in mem_tabs:
        if sess.alive(t) is None:
            return _j({"ok": False, "error": "tab %s chưa đăng nhập TS Legend" % t})
    if sess.alive(leader_tab) is None and not (user and pw):
        return _j({"ok": False, "error": "nhập tài khoản + mật khẩu TS Legend"})
    opts["names"] = names
    smart = opts.get("smart", True) is not False
    lead = _Run(leader_tab, "leader")
    mems = [_Run(t, "member") for t in mem_tabs]
    lead.members = mems
    for r in [lead] + mems:
        _RUNS[r.tab] = r

    def member_work(r, leader_id, leader_name):
        t = None
        try:
            c = sess.alive(r.tab)
            t = r.tower = LT.LegendTower(c, label=_label(c, r.tab), smart=smart, member=True, log=r.add)
            r.leader = leader_name
            LP.run_member(t, leader_id, leader_name, r.stop, r.st, opts,
                          leader_alive=lambda: bool(getattr(lead.tower, "running", False)), say=r.add)
        except Exception as e:
            r.error = str(e)
            r.add("Lỗi: %s" % e)
            r.st.update(phase="stopped", state="Lỗi: %s" % e)
        finally:
            if t is not None:
                t.detach()
            r.running = False

    def work():
        t = None
        try:
            c = sess.alive(leader_tab)
            if c is None:
                c = sess.connect(leader_tab, user, pw, log=lead.add)
            t = lead.tower = LT.LegendTower(c, label=_label(c, leader_tab), smart=smart, log=lead.add)
            bots = []
            for r in mems:
                if sess.alive(r.tab) is None:
                    r.running = False
                    continue
                threading.Thread(target=member_work, args=(r, c.player_id, t._label), daemon=True,
                                 name="party-%s" % r.tab).start()
                for _ in range(50):
                    if r.tower is not None:
                        break
                    time.sleep(0.1)
                if r.tower is not None:
                    bots.append(r.tower)
            lead.add("👥 Lập tổ đội ở %s%s%s" % (
                "nhà Cửu Sỏi" if (opts.get("place") or "home") == "home" else "tại chỗ",
                (" · tab bot: " + ", ".join(b._label for b in bots)) if bots else "",
                (" · người ngoài: " + ", ".join(names)) if names else ""))
            ok, why = LP.run_leader(t, lead.stop, lead.st, lead.go, opts, bots=bots, say=lead.add)
            if not ok:
                lead.add("👥 Kết thúc: %s" % why)
                for r in mems:                  # chưa lập xong đội: thành viên cũng dừng
                    r.stop.set()
        except Exception as e:
            lead.error = str(e)
            lead.add("Lỗi: %s" % e)
            lead.st.update(phase="stopped", state="Lỗi: %s" % e)
            for r in mems:
                r.stop.set()
        finally:
            if t is not None:
                t.detach()
            lead.running = False

    threading.Thread(target=work, daemon=True, name="party-%s" % leader_tab).start()
    return _j({"ok": True})


def party_go(tab):
    r = _RUNS.get(str(tab))
    if r is None or not r.running or r.role != "leader":
        return _j({"ok": False, "error": "chưa bấm Lập đội"})
    r.go.set()
    return _j({"ok": True})


def party_stop(tab):
    r = _RUNS.get(str(tab))
    if r is not None:
        r.stop.set()
        for m in r.members:
            m.stop.set()
        r.add("👥 Đang dừng…")
    return _j({"ok": True})


def party_status(tab, since=0):
    tab = str(tab)
    r = _RUNS.get(tab)
    c = sess.get(tab)
    alive = c is not None and c.alive
    if r is None:
        return _j({"running": False, "next": 0, "lines": [], "connected": alive, "party": None,
                   "scene": getattr(c, "scene", None) if alive else None})
    since = int(since or 0)
    with _LOCK:
        lines = r.lines[max(0, since - r.base):]
        nxt = r.base + len(r.lines)
    st = dict(r.st)
    t = r.tower
    if t is not None:
        st["party_size"] = len(t.party_members) or 1
        st["in_battle"] = bool(t.fighter.battle)
        st.setdefault("scene", getattr(t.lc, "scene", None))
    st["leader"] = r.leader
    st["bots"] = [{"tab": m.tab, "running": m.running, "state": m.st.get("state", "")} for m in r.members]
    return _j({"running": r.running, "role": r.role, "next": nxt, "lines": lines, "error": r.error,
               "connected": alive, "party": st})
