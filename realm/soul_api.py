"""Cầu nối app cho tab Hồn TS Legend (legend_soul), cùng kiểu lohk_api.

    soul_load(tab, user, pw)               -> {"ok"}  đăng nhập, đọc túi hồn (chạy nền)
    soul_bag(tab, opts_json)               -> {"ok", "souls": [...] (tím->trắng), "album": [...], "count", "by_quality"}
    soul_start(tab, opts_json)             -> {"ok"}  opts: {qualities:[0,1,2], max, keep_skills, keep_ids,
                                                              full_slots, auto_lock, delay}
                                              keep_skills / keep_ids: mã hoặc tên, cách bằng dấu phẩy
    soul_stop(tab) / soul_logout(tab)      -> {"ok"}
    soul_protect(tab, sn, on)              -> {"ok"}  đánh dấu / bỏ đánh dấu hồn hiếm (runtime/soul_protect_<tab>.json)
    soul_lock(tab, sn, on)                 -> {"ok"}  khoá / mở khoá trong game (C:120-007)
    soul_catalog()                         -> {"skills": [{id, ids, name}], "souls": [{id, name, quality}]}  cho ô tìm kiếm
    soul_draw(tab, opts_json)              -> {"ok"}  rút hồn: opts {coin: "gold"|"rainbow", n: 1|10, times, keep_skills, keep_ids, auto_lock}
    soul_auto(tab, opts_json)              -> {"ok"}  quay xu tới đầy túi -> ghép hết -> lặp tới hết xu
    soul_export(tab, opts_json)            -> {"ok", "name", "text"}  danh sách giữ (skill, hồn, hồn đánh dấu hiếm) dạng JSON
    soul_import(tab, text)                 -> {"ok", "keep_skills", "keep_souls", "protected", "options"}
    soul_status(tab, since)                -> {"running", "mode", "loading", "loaded", "alive", "next", "lines", "rounds", "up",
                                               "draws", "souls_got", "coin_drop", "coins", "rare", "reason", "error"}
"""
from __future__ import annotations

import json
import os
import threading
import time

from . import legend_session as sess
from . import legend_soul as S

_RUNS = {}
_LOCK = threading.Lock()
MAX_LINES = 400


class _Tab:
    def __init__(self, tab=""):
        self.tab = str(tab)
        self.lines, self.base = [], 0
        self.loading = self.running = False
        self.stop = threading.Event()
        self.live = {}
        self.rare = []            # hồn hiếm ghép / rút ra trong phiên này (mới nhất cuối)
        self.mode = ""            # "ghép" / "rút"
        self.error = ""

    @property
    def client(self):
        """Kết nối TS Legend chung của tab (legend_session), dùng chung với Lật ô."""
        return sess.get(self.tab)

    def add(self, msg):
        with _LOCK:
            self.lines.append(time.strftime("%H:%M:%S ") + str(msg))
            if len(self.lines) > MAX_LINES:
                d = len(self.lines) - MAX_LINES
                del self.lines[:d]
                self.base += d


def _j(o):
    return json.dumps(o, ensure_ascii=False)


def _runtime_dir():
    try:
        from . import android_api
        return android_api._SETTINGS.get("runtime_dir") or "."
    except Exception:
        return "."


def _protect_path(tab):
    return os.path.join(_runtime_dir(), "soul_protect_%s.json" % tab)


def _load_protect(tab):
    try:
        with open(_protect_path(tab), encoding="utf-8") as f:
            return set(int(x) for x in json.load(f))
    except (OSError, ValueError, TypeError):
        return set()


def _save_protect(tab, sns):
    try:
        with open(_protect_path(tab), "w", encoding="utf-8") as f:
            json.dump(sorted(str(x) for x in sns), f)
    except OSError:
        pass


def _tab(tab):
    t = _RUNS.get(str(tab))
    if t is None:
        t = _RUNS[str(tab)] = _Tab(tab)
    return t


def _fold(t):
    import unicodedata
    t = unicodedata.normalize("NFD", str(t).replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in t if not unicodedata.combining(ch)).lower().strip()


def _ids_or_names(text, table):
    """"11025, Hỏa Long" -> {11025, <mã các mục tên Hỏa Long>}. table: {mã: tên}; không phân biệt dấu/hoa."""
    out = set()
    for tok in str(text or "").replace(";", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        if tok.isdigit():
            out.add(int(tok))
            continue
        f = _fold(tok)
        out |= {k for k, v in table.items() if _fold(v) == f}
    return out


def _rules(tab, o=None):
    o = o or {}
    qs = set(int(q) for q in o.get("qualities", [0, 1, 2]))
    d = S.soul_data()
    return {"protect_sn": _load_protect(tab),
            "protect_ids": _ids_or_names(o.get("keep_ids", ""), {k: v["name"] for k, v in d["souls"].items()}),
            "protect_skills": _ids_or_names(o.get("keep_skills", ""), d["skills"]),
            "skill_q": S.parse_skill_q(o.get("skill_q", "")),
            "full_slots": bool(o.get("full_slots", True)), "auto_lock": bool(o.get("auto_lock", True)),
            "keep_purple": 3 not in qs}


def soul_load(tab, user, pw):
    t = _tab(tab)
    if t.loading or t.running:
        return _j({"ok": False, "error": "đang bận"})
    vc = sess.alive(tab)
    vpn = vc is not None and getattr(vc, "vpn", False)    # chế độ Game thật: không đăng nhập lại, đọc túi game nhận
    if (not user or not pw) and not vpn:
        return _j({"ok": False, "error": "nhập tài khoản + mật khẩu TS Legend"})
    t.loading, t.error = True, ""

    def work():
        try:
            c = vc if vpn else sess.connect(tab, user, pw, log=t.add)   # đăng nhập lại: kết nối chung của tab
            if c.got_bag:
                t.add("Đã đọc túi hồn: %d hồn" % len(c.bag()))
            else:
                t.add("Đăng nhập được nhưng server chưa gửi túi hồn (S:120-008)")
        except Exception as e:
            t.error = str(e)
            t.add("❌ " + str(e))
        finally:
            t.loading = False

    threading.Thread(target=work, daemon=True).start()
    return _j({"ok": True})


def soul_bag(tab, opts_json="{}"):
    t = _tab(tab)
    if not t.client:
        return _j({"ok": False, "error": "chưa đăng nhập"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    rules = _rules(tab, o)
    souls = t.client.bag()
    prot = rules["protect_sn"]
    out = []
    for s in S.collection(souls):
        d = S.to_json(s, rules)
        d["protected"] = s["sn"] in prot
        out.append(d)
    by_q = {q: sum(1 for s in souls if s.get("quality") == q and not s.get("equip")) for q in range(4)}
    return _j({"ok": True, "souls": out, "album": S.album(souls), "count": len(souls), "by_quality": by_q})


def soul_start(tab, opts_json="{}"):
    t = _tab(tab)
    if t.running:
        return _j({"ok": False, "error": "đang ghép rồi"})
    if not t.client or not t.client.alive:
        return _j({"ok": False, "error": "chưa đăng nhập / mất kết nối, bấm Tải túi hồn trước"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    qs = [int(q) for q in o.get("qualities", [0, 1, 2])]
    if not qs:
        return _j({"ok": False, "error": "chọn ít nhất 1 phẩm chất"})
    rules = _rules(tab, o)
    try:
        mx = int(o.get("max") or 0) or None
    except (TypeError, ValueError):
        mx = None
    t.running, t.error, t.mode = True, "", "ghép"
    t.stop.clear()
    t.live = {"rare": t.rare}

    def work():
        try:
            S.run_compound(t.client, qs, rules, max_rounds=mx, delay=float(o.get("delay", 0.8)), stop=t.stop,
                           log=t.add, state=t.live)
        except Exception as e:
            t.error = str(e)
            t.add("❌ " + str(e))
        finally:
            t.running = False

    threading.Thread(target=work, daemon=True).start()
    return _j({"ok": True})


def soul_draw(tab, opts_json="{}"):
    t = _tab(tab)
    if t.running:
        return _j({"ok": False, "error": "đang chạy rồi, dừng trước"})
    if not t.client or not t.client.alive:
        return _j({"ok": False, "error": "chưa đăng nhập / mất kết nối, bấm Tải túi hồn trước"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    coin = o.get("coin") if o.get("coin") in ("gold", "rainbow") else "gold"
    try:
        n = 10 if int(o.get("n") or 1) >= 10 else 1
        times = max(1, int(o.get("times") or 1))
    except (TypeError, ValueError):
        n, times = 1, 1
    rules = _rules(tab, o)
    t.running, t.error, t.mode = True, "", "rút"
    t.stop.clear()
    t.live = {"rare": t.rare}

    def work():
        try:
            S.run_draw(t.client, coin, n, times, rules, delay=float(o.get("delay", 1.0)), stop=t.stop, log=t.add,
                       state=t.live)
        except Exception as e:
            t.error = str(e)
            t.add("❌ " + str(e))
        finally:
            t.running = False

    threading.Thread(target=work, daemon=True).start()
    return _j({"ok": True})


def soul_auto(tab, opts_json="{}"):
    """Quay xu tới đầy túi -> ghép hết -> quay tiếp tới hết xu. opts: {coins: ["gold", "rainbow"], qualities, cap, ...}."""
    t = _tab(tab)
    if t.running:
        return _j({"ok": False, "error": "đang chạy rồi, dừng trước"})
    if not t.client or not t.client.alive:
        return _j({"ok": False, "error": "chưa đăng nhập / mất kết nối, bấm Tải túi hồn trước"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    qs = [int(q) for q in o.get("qualities", [0, 1, 2])]
    if not qs:
        return _j({"ok": False, "error": "chọn ít nhất 1 phẩm chất để ghép"})
    coins = [c for c in (o.get("coins") or ["gold", "rainbow"]) if c in ("gold", "rainbow")]
    if not coins:
        return _j({"ok": False, "error": "chọn ít nhất 1 loại xu"})
    try:
        cap = max(20, min(1000, int(o.get("cap") or S.BAG_CAP)))
    except (TypeError, ValueError):
        cap = S.BAG_CAP
    rules = _rules(tab, o)
    t.running, t.error, t.mode = True, "", "quay + ghép"
    t.stop.clear()
    t.live = {"rare": t.rare}

    def work():
        try:
            S.run_auto(t.client, coins, qs, rules, cap=cap, delay=float(o.get("delay", 0.8)), stop=t.stop,
                       log=t.add, state=t.live)
        except Exception as e:
            t.error = str(e)
            t.add("❌ " + str(e))
        finally:
            t.running = False

    threading.Thread(target=work, daemon=True).start()
    return _j({"ok": True})


def soul_export(tab, opts_json="{}"):
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    d = S.soul_data()
    skills = _ids_or_names(o.get("keep_skills", ""), d["skills"])
    ids = _ids_or_names(o.get("keep_ids", ""), {k: v["name"] for k, v in d["souls"].items()})
    opts = {k: o[k] for k in ("qualities", "full_slots", "auto_lock", "max", "skill_q") if k in o}
    data = S.export_keep(skills, ids, _load_protect(tab), opts)
    name = "hon_giu_%s.json" % time.strftime("%Y%m%d_%H%M%S")
    return _j({"ok": True, "name": name, "text": json.dumps(data, ensure_ascii=False, indent=1),
               "skills": len(skills), "souls": len(ids), "protected": len(data["protect_sn"])})


def soul_import(tab, text):
    try:
        r = S.import_keep(text)
    except (ValueError, TypeError) as e:
        return _j({"ok": False, "error": "file không đọc được: %s" % e})
    if r["protect_sn"]:
        _save_protect(tab, _load_protect(tab) | set(r["protect_sn"]))
    return _j({"ok": True, "keep_skills": r["keep_skills"], "keep_souls": r["keep_souls"],
               "protected": len(r["protect_sn"]), "options": r["options"]})


def soul_stop(tab):
    _tab(tab).stop.set()
    return _j({"ok": True})


def soul_logout(tab):
    t = _tab(tab)
    t.stop.set()
    sess.close(tab)
    return _j({"ok": True})


def soul_protect(tab, sn, on=True):
    p = _load_protect(tab)
    sn = int(sn)
    if str(on).lower() in ("1", "true", "yes"):
        p.add(sn)
    else:
        p.discard(sn)
    _save_protect(tab, p)
    return _j({"ok": True, "protected": sorted(str(x) for x in p)})


def soul_lock(tab, sn, on=True):
    t = _tab(tab)
    if not t.client or not t.client.alive:
        return _j({"ok": False, "error": "chưa đăng nhập"})
    ok = t.client.set_lock(int(sn), str(on).lower() in ("1", "true", "yes"))
    return _j({"ok": ok, "error": "" if ok else "server không xác nhận khoá"})


def soul_catalog():
    """Mọi skill (gộp theo tên: "ids" = mọi mã cùng tên) + 94 hồn, để app làm ô chọn có tìm kiếm."""
    d = S.soul_data()
    by_name = {}
    for k in sorted(d["skills"]):
        name = (d["skills"][k] or "").strip()
        if name:
            by_name.setdefault(name, []).append(k)
    skills = [{"id": ids[0], "ids": ids, "name": n} for n, ids in by_name.items()]
    skills.sort(key=lambda x: _fold(x["name"]))
    souls = [{"id": k, "name": v["name"], "quality": v["quality"]}
             for k, v in sorted(d["souls"].items(), key=lambda kv: (-kv[1]["quality"], kv[0]))]
    return _j({"ok": True, "skills": skills, "souls": souls})


def soul_status(tab, since=0):
    t = _tab(tab)
    try:
        since = int(since)
    except (TypeError, ValueError):
        since = 0
    with _LOCK:
        start = max(0, since - t.base)
        lines = t.lines[start:]
        nxt = t.base + len(t.lines)
    lv = t.live or {}
    c = t.client
    coins = None
    if c is not None and hasattr(c, "coins"):
        try:
            coins = c.coins()
        except Exception:
            coins = None
    return _j({"running": t.running, "mode": t.mode, "loading": t.loading,
               "loaded": bool(c and c.got_bag), "alive": bool(c and c.alive),
               "next": nxt, "lines": lines, "rounds": lv.get("rounds", 0), "up": lv.get("up", 0),
               "draws": lv.get("draws", 0), "souls_got": lv.get("souls_got", 0), "cycles": lv.get("cycles", 0),
               "coin_drop": lv.get("coin_drop", {"gold": 0, "rainbow": 0}), "coins": coins,
               "rare": t.rare[-50:], "rare_count": len(t.rare),
               "reason": lv.get("reason", ""), "error": t.error})
