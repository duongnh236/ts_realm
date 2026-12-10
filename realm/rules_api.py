"""Cầu nối app cho đội hình + rule AUTO TS Legend (realm/legend_rules.py), dùng chung kết nối TS Legend của tab.

    lg_roster(tab)                -> {"ok", "nv": {...}, "pets": [...], "cart": [...], "follow", "max", "deploy": {...}}
    lg_rules_set(tab, rules_json) -> {"ok"}  rules: {"nv"|"<mã võ tướng>": {"mode", "skills": [...]}}
    lg_deploy(tab, keys_json)     -> {"ok"}  keys: ["c<ô>" đang mang | "x<ô xe>" trong xe ngựa], tối đa 4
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
    other = _busy(tab)
    if other:
        return _j({"ok": False, "error": "đang chạy %s — dừng trước rồi đổi đội hình" % other})
    if (_DEPLOY.get(tab) or {}).get("running"):
        return _j({"ok": False, "error": "đang đổi đội hình"})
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
