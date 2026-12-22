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


def inv_icons(tab, ids_json="[]"):
    """-> {"ok", "pak": đường dẫn offline_core.pak, "icons": {mã món: số hình}} — app tự giải hình (Java, nhanh)."""
    try:
        ids = [int(x) for x in json.loads(ids_json or "[]")]
    except (ValueError, TypeError):
        ids = []
    z = I._pak()
    if not z:
        return _j({"ok": True, "icons": {}, "pak": ""})
    m = I._icon_map()
    return _j({"ok": True, "pak": z.filename, "icons": {str(i): m[i] for i in ids if m.get(i)}})


def inv_equip(tab, unit, bag_slot):
    tab = str(tab)
    c = sess.alive(tab)
    if c is None:
        return _j({"ok": False, "error": "chưa kết nối"})
    if (getattr(c, "roster", None) or {}).get("battle"):
        return _j({"ok": False, "error": "đang trong trận — đợi hết trận rồi thay"})
    if _BUSY.get(tab):
        return _j({"ok": False, "error": "đang thay đồ"})
    try:
        ok = I.equip_wait(c, int(unit), int(bag_slot))
    except Exception as e:                                  # VPN rớt / không chèn được gói
        return _j({"ok": False, "error": str(e)})
    return _j({"ok": True} if ok else {"ok": False, "error": "game không nhận lệnh mặc món này"})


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
            n, miss, refused = I.apply_set(c, unit, items, log=lambda m: _add(tab, m))
            m = "%s Thay xong %d món" % ("⚠️" if miss or refused else "✅", n)
            if miss:
                m += " · không thấy trong túi %d đang mở (thử đổi túi trong game): " % I.state(c)["bag_no"] + ", ".join(miss)
            if refused:
                m += " · game không nhận: " + ", ".join(refused)
            if not (n or miss or refused):
                m += " (đang mặc đúng bộ rồi)"
            _add(tab, m)
        except Exception as e:
            _add(tab, "Lỗi thay đồ: %s" % e)
        finally:
            _BUSY[tab] = False

    threading.Thread(target=work, daemon=True, name="inv-apply-%s" % tab).start()
    return _j({"ok": True})
