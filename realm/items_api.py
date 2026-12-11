"""Cầu nối app cho 🎒 Rương đồ + 👕 Tủ đồ TS Legend (realm/legend_items.py), dùng chung kết nối của tab (cả VPN).

    inv_state(tab)                     -> {"ok", "bag": [...], "char": {...}, "pets": [...], "log": [...], "busy"}
    inv_icons(tab, ids_json)           -> {"ok", "icons": {mã: đường dẫn png}}  (tạo dần trong nền)
    inv_equip(tab, unit, bag_slot)     -> {"ok"}  unit 0 = nhân vật, 1..4 = võ tướng
    inv_apply(tab, unit, items_json)   -> {"ok"}  thay cả bộ (chạy nền, xem "log" / "busy" ở inv_state)
"""
from __future__ import annotations

import json
import threading
import time

from . import legend_items as I
from . import legend_session as sess

_LOG = {}
_BUSY = {}
_ICON_Q = []
_ICON_LOCK = threading.Lock()
_ICON_THREAD = {"t": None}


def _j(o):
    return json.dumps(o, ensure_ascii=False)


def _add(tab, m):
    lst = _LOG.setdefault(tab, [])
    lst.append(time.strftime("%H:%M:%S ") + m)
    del lst[:-30]


def inv_state(tab):
    tab = str(tab)
    c = sess.alive(tab)
    if c is None:
        return _j({"ok": False, "error": "chưa kết nối TS Legend (đăng nhập / bật VPN trước)"})
    snap = I.snapshot(c)
    snap.update(ok=True, log=list(_LOG.get(tab) or [])[-8:], busy=bool(_BUSY.get(tab)),
                battle=bool((getattr(c, "roster", None) or {}).get("battle")))
    if not snap["bag"] and not snap["char"]["equip"]:
        snap["hint"] = "Chưa có dữ liệu túi đồ — đăng nhập lại (bot) hoặc vào game lại khi đang bật VPN"
    return _j(snap)


def _icon_worker():
    while True:
        with _ICON_LOCK:
            if not _ICON_Q:
                _ICON_THREAD["t"] = None
                return
            iid = _ICON_Q.pop(0)
        try:
            I.icon(iid)
        except Exception:
            pass


def inv_icons(tab, ids_json="[]"):
    try:
        ids = [int(x) for x in json.loads(ids_json or "[]")]
    except (ValueError, TypeError):
        ids = []
    out, todo = {}, []
    import os
    for iid in ids:
        z = I._pak()
        if not z:
            return _j({"ok": True, "icons": {}, "pak": False})
        ic = I._icon_map().get(iid)
        if not ic:
            continue
        p = os.path.join(I._ICON["dir"], "%d.png" % ic)
        if os.path.exists(p):
            out[str(iid)] = p
        else:
            todo.append(iid)
    if todo:
        with _ICON_LOCK:
            for iid in todo:
                if iid not in _ICON_Q:
                    _ICON_Q.append(iid)
            if _ICON_THREAD["t"] is None:
                t = threading.Thread(target=_icon_worker, daemon=True, name="item-icons")
                _ICON_THREAD["t"] = t
                t.start()
    return _j({"ok": True, "icons": out, "pak": True, "pending": len(todo)})


def inv_equip(tab, unit, bag_slot):
    tab = str(tab)
    c = sess.alive(tab)
    if c is None:
        return _j({"ok": False, "error": "chưa kết nối"})
    if (getattr(c, "roster", None) or {}).get("battle"):
        return _j({"ok": False, "error": "đang trong trận — đợi hết trận rồi thay"})
    I.equip(c, int(unit), int(bag_slot))
    return _j({"ok": True})


def inv_apply(tab, unit, items_json="[]"):
    tab = str(tab)
    c = sess.alive(tab)
    if c is None:
        return _j({"ok": False, "error": "chưa kết nối"})
    if _BUSY.get(tab):
        return _j({"ok": False, "error": "đang thay đồ"})
    if (getattr(c, "roster", None) or {}).get("battle"):
        return _j({"ok": False, "error": "đang trong trận — đợi hết trận rồi thay"})
    try:
        items = json.loads(items_json or "[]")
    except ValueError:
        items = []
    unit = int(unit)
    _BUSY[tab] = True

    def work():
        try:
            n, miss = I.apply_set(c, unit, items, log=lambda m: _add(tab, m))
            _add(tab, "✅ Thay xong %d món%s" % (n, (" · không thấy trong túi: " + ", ".join(miss)) if miss else
                                              "" if n else " (đang mặc đúng bộ rồi)"))
        except Exception as e:
            _add(tab, "Lỗi thay đồ: %s" % e)
        finally:
            _BUSY[tab] = False

    threading.Thread(target=work, daemon=True, name="inv-apply-%s" % tab).start()
    return _j({"ok": True})
