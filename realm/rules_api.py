"""Cầu nối app cho đội hình + rule AUTO TS Legend (realm/legend_rules.py), dùng chung kết nối TS Legend của tab.

    lg_roster(tab)                -> {"ok", "nv": {...}, "pets": [...], "cart": [...], "follow", "max", "deploy": {...}}
    lg_rules_set(tab, rules_json) -> {"ok"}  rules: {"nv"|"<mã võ tướng>": {"mode", "skills": [...]}}
    lg_deploy(tab, keys_json)     -> {"ok"}  keys: ["n<mã võ tướng>"] đang mang hoặc trong xe ngựa, tối đa 4
"""
from __future__ import annotations

import json
import threading
import time

from . import legend_rules as R
from . import legend_session as sess

_DEPLOY = {}


def _j(o):
    return json.dumps(o, ensure_ascii=False)


def _busy(tab):
    try:
        from . import ltk_api
        if ltk_api.busy(tab):
            return "2K"
        o = ltk_api._busy_other(tab)
        if o:
            return o
    except Exception:
        pass
    return None


def lg_roster(tab):
    tab = str(tab)
    c = sess.alive(tab)
    d = _DEPLOY.get(tab) or {}
    if c is None:
        return _j({"ok": False, "error": "chưa đăng nhập TS Legend", "deploy": d})
    out = R.roster(c)
    out.update(ok=True, deploy=d, busy=_busy(tab) or "")
    return _j(out)


def lg_rules_set(tab, rules_json="{}"):
    try:
        rules = json.loads(rules_json or "{}")
    except ValueError:
        return _j({"ok": False, "error": "rule hỏng"})
    R.set_rules(tab, rules, sess.alive(tab))
    return _j({"ok": True})


def lg_deploy(tab, keys_json="[]"):
    tab = str(tab)
    c = sess.alive(tab)
    if c is None:
        return _j({"ok": False, "error": "chưa đăng nhập TS Legend"})
    # Đổi ra trận được cả lúc bot đang chạy: ngoài trận gửi ngay, trong trận gọi thêm ngay + cho nghỉ sau trận
    # (legend_rules.set_lineup). Bấm liên tục thì lần sau thay lần trước.
    try:
        keys = [str(k) for k in json.loads(keys_json or "[]")]
    except ValueError:
        keys = []
    if len(keys) > R.MAX_CARRY:
        return _j({"ok": False, "error": "tối đa %d võ tướng ra trận" % R.MAX_CARRY})
    st = {"running": True, "lines": [], "ok": None, "at": time.time()}
    _DEPLOY[tab] = st

    def say(m):
        st["lines"].append(time.strftime("%H:%M:%S ") + m)

    c.deploy_log = say

    def work():
        try:
            ok, msg = R.deploy(c, keys, log=say)
            st["ok"] = ok
            say(("✅ " if ok else "⚠️ ") + msg)
        except Exception as e:
            st["ok"] = False
            say("Lỗi: %s" % e)
        finally:
            st["running"] = False

    threading.Thread(target=work, daemon=True, name="deploy-%s" % tab).start()
    return _j({"ok": True})


def lg_live_set(tab, opts_json="{}"):
    """App đổi setting lúc bot đang chạy -> áp dụng ngay, không cần dừng.
    opts: {smart: bool (AUTO thông minh), max_losses: n (Boss · Ải), max_fails: n (2K, cả tab bot đi cùng)}."""
    tab = str(tab)
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        return _j({"ok": False, "error": "setting hỏng"})
    done = []
    tabs = [tab]
    try:
        from . import ltk_api
        r = ltk_api._RUNS.get(tab)
        if r is not None and r.running:
            tabs += [m.tab for m in r.members]
            if "max_fails" in o and r.tower is not None and getattr(r.tower, "climb", None) is not None:
                n = max(1, int(str(o["max_fails"]).strip() or 1))
                r.tower.climb.max_fails = n
                r.st["max_fails"] = n
                done.append("2K thua tối đa %d" % n)
    except Exception:
        pass
    try:
        from . import boss_api
        r = boss_api._RUNS.get(tab)
        if r is not None and r.running and "max_losses" in o:
            n = max(0, int(str(o["max_losses"]).strip() or 0))
            r.st["max_losses"] = n
            done.append("Boss thua tối đa %s" % (n or "∞"))
    except Exception:
        pass
    if "smart" in o:
        for t in tabs:
            c = sess.alive(t)
            if c is not None:
                c.live_smart = bool(o["smart"])
        done.append("AUTO thông minh " + ("bật" if o["smart"] else "tắt"))
    return _j({"ok": True, "done": done})
