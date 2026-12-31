"""Dữ liệu bản đồ cho Đi farm (realm/farm.py): danh sách bãi quái, địa hình và đường đi giữa các map.

* Bãi quái: ``train_maps.json`` của ts_bot (``config.TRAIN_MAPS``: map -> safe[i] cạnh mobs[i]).
* Địa hình ``gamedata/Ground.mmg`` + cổng ``world_nav.json``: trên máy tính nằm sẵn cạnh dữ liệu ts_bot. Trong app
  chúng chỉ có trong APK, ts_bot lại mở như file thường nên luôn báo "khong nap duoc Ground.mmg" (log 29/11) và
  không tự tìm đường được -> lần đầu đi farm chép ra ``files/farm_data`` (bản mới của app thì chép lại).
  Đối chiếu file quay đi tay 2K 29/11: 607/608 điểm nằm trên ô đi được, tức địa hình khớp TS Realm.

Dữ liệu này chỉ bật cho LUỒNG đang đi farm (``using()``): 40 NPC / Boss / 2K ở tab khác vẫn đi như cũ.
"""
from __future__ import annotations

import contextlib
import logging
import os
import threading

log = logging.getLogger("bot")

GROUND, NAV = "gamedata/Ground.mmg", "world_nav.json"
_tls = threading.local()
_lock = threading.Lock()
_data = {"ground": None, "router": None}


# ---- danh sách bãi quái ----
def maps():
    """[{id, name, group, spots, lo, hi, soul}] xếp theo cấp quái, chỉ map có bãi quái."""
    from train_bot import config, train_pick
    out = []
    for mid, m in (getattr(config, "TRAIN_MAPS", None) or {}).items():
        mobs = m.get("mobs") or []
        if not mobs:
            continue
        name = str(m.get("name") or "Map %s" % mid).strip()
        lo, hi = train_pick.map_level_range(name) or (0, 0)
        out.append({"id": int(mid), "name": name, "group": m.get("group") or "", "spots": len(mobs),
                    "lo": lo, "hi": hi, "soul": bool(train_pick.is_soul_map(name))})
    out.sort(key=lambda r: (r["lo"], r["hi"], r["name"]))
    return out


def spots(map_id):
    """[(điểm an toàn, điểm quái)] của map; map không có trong bảng -> []."""
    from train_bot import config
    m = (getattr(config, "TRAIN_MAPS", None) or {}).get(int(map_id or 0)) or {}
    safe, mobs = list(m.get("safe") or []), list(m.get("mobs") or [])
    return [(tuple(safe[i]) if i < len(safe) else None, tuple(p)) for i, p in enumerate(mobs)]


def map_name(map_id):
    from train_bot import config
    m = (getattr(config, "TRAIN_MAPS", None) or {}).get(int(map_id or 0)) or {}
    if m.get("name"):
        return str(m["name"])
    try:
        from . import tower2k
        name = str(tower2k.scene_name(map_id))
    except Exception:
        name = ""
    return "map %s" % map_id if not name or name.isdigit() else name


# ---- chép dữ liệu ra khỏi APK ----
def _extract(name, folder):
    """Chép ``train_bot_data/<name>`` trong APK ra ``folder``; trả đường dẫn. Đã chép đúng bản app này thì thôi."""
    from com.chaquo.python import Python
    from java import jarray, jbyte, jclass
    ctx = Python.getPlatform().getApplication()
    stamp = str(ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0).lastUpdateTime)
    dst = os.path.join(folder, os.path.basename(name))
    mark = dst + ".stamp"
    if os.path.isfile(dst) and os.path.isfile(mark):
        with open(mark, encoding="utf-8") as f:
            if f.read().strip() == stamp:
                return dst
    os.makedirs(folder, exist_ok=True)
    tmp = dst + ".tmp"
    src = ctx.getAssets().open("train_bot_data/" + name)
    try:
        out = jclass("java.io.FileOutputStream")(tmp)
        try:
            buf = jarray(jbyte)(1 << 20)
            while True:
                n = src.read(buf)
                if n < 0:
                    break
                out.write(buf, 0, n)
        finally:
            out.close()
    finally:
        src.close()
    os.replace(tmp, dst)
    with open(mark, "w", encoding="utf-8") as f:
        f.write(stamp)
    log.info("Farm: đã chép %s (%d KB) để tìm đường", name, os.path.getsize(dst) // 1024)
    return dst


def _path(name, configured):
    if configured and os.path.isfile(configured):
        return configured
    from train_bot import _appdir
    return _extract(name, os.path.join(_appdir.app_dir(), "farm_data"))


def load():
    """Nạp địa hình + đường đi (một lần cho cả app). Trả None nếu xong, hoặc chuỗi lý do lỗi."""
    from train_bot import client as cm, config
    with _lock:
        _install(cm)
        if _data["ground"] is not None and _data["router"] is not None:
            return None
        try:
            from train_bot import pathfind
            from train_bot.smart_route import SmartRouteCache, SmartWorldRouter
            from train_bot.world_nav import WorldNavStore
            ground = pathfind.GroundMapStore(_path(GROUND, getattr(config, "GROUND_MAP_PATH", "")))
            nav = WorldNavStore(_path(NAV, getattr(config, "WORLD_NAV_PATH", "")))
            _data["router"] = SmartWorldRouter(nav, ground, SmartRouteCache(config.SMART_ROUTE_CACHE_PATH))
            _data["ground"] = ground
        except Exception as exc:
            log.warning("Farm: không nạp được bản đồ địa hình: %s", exc)
            return "không nạp được bản đồ địa hình (%s)" % exc
    return None


def _install(cm):
    """``_ground_store`` / ``_smart_world_router`` của ts_bot trả dữ liệu ở trên, chỉ trong luồng đang farm."""
    if getattr(cm, "_realm_farm_map", False):
        return
    old_ground, old_router = cm._ground_store, cm._smart_world_router
    cm._ground_store = lambda: _data["ground"] if getattr(_tls, "on", False) else old_ground()
    cm._smart_world_router = lambda: _data["router"] if getattr(_tls, "on", False) else old_router()
    cm._realm_farm_map = True


@contextlib.contextmanager
def using():
    _tls.on = True
    try:
        yield
    finally:
        _tls.on = False
