"""TS Legend: 👥 Tổ đội — chỉ lập tổ đội (mời tab bot + người ngoài theo tên) ở điểm tập trung. Chạy phó bản / sự kiện
thì do mục của phó bản / sự kiện đó quyết định (Boss · Ải, PB đội, …). 2K vẫn tự lập đội trong tháp như cũ.

Điểm tập trung mặc định = nhà Cửu Sỏi (map 12179): từ thành (map 12003) đi tới cửa 6 góc trên trái (~320, 175) ->
C:14-08 ``u16 6`` -> sang 12179 (470, 410). Capture VPN 14/12 08:54: người chơi tập trung ở đây rồi mời (C:0d-07),
server báo S:0d-0a đồng ý + S:0d-05 ``i64 đội trưởng, i64 thành viên``.
Đang ở map khác thì chưa có đường tự đi: bot chờ người chơi tự về thành / nhà Cửu Sỏi (tối đa ``WAIT_HOME`` giây).

Thành viên (tab bot): tự nhận lời mời của đội trưởng (C:0d-08), ở lại trong đội và tự đánh trận (AUTO) khi đội
trưởng dẫn vào phó bản / sự kiện, tới khi bấm Dừng hoặc ra khỏi đội quá ``OUT_GRACE`` giây.
"""
from __future__ import annotations

import math
import struct
import time

from . import tower2k as tk

HOME = 12179                       # nhà Cửu Sỏi
CITY = 12003                       # thành
DOOR = 6                           # C:14-08 u16 6 = cửa vào nhà Cửu Sỏi trong thành
# Đường đi trong thành tới cửa (capture a.pcap / pb17 / vpn 14/12), điểm cuối = trong vùng cửa
CITY_ROUTE = [(1210, 830), (1135, 778), (1061, 723), (987, 669), (913, 615), (838, 562), (763, 509), (691, 459),
              (614, 409), (533, 375), (449, 339), (383, 282), (344, 203), (318, 172)]
WAIT_HOME = 180.0                  # giây chờ người chơi tự về thành khi đang ở map lạ
OUT_GRACE = 600.0                  # thành viên: ra khỏi đội quá lâu (sau khi đã vào) thì dừng
JOIN_WAIT = 1800.0                 # thành viên: chờ được mời tối đa


def _alive(c, stop):
    return getattr(c, "alive", False) and not stop()


def _wait(c, cond, timeout, stop, sleep):
    end = time.time() + timeout
    while time.time() < end and _alive(c, stop):
        if cond():
            return True
        sleep(0.2)
    return cond()


def walk(c, pts, stop, sleep=time.sleep, log=print, warped=None):
    """Đi theo các điểm. VPN: game tự đi tới điểm cuối (tự gửi C:14-08 khi bước vào cửa); bot: bước ~85 px / 0,4 s."""
    from . import legend_walk as W
    from .legend_team import direction
    if not pts:
        return True
    vpn = bool(getattr(c, "vpn", False))
    if vpn and not getattr(c, "_walk_fallback", False):
        p = pts[-1]
        q = getattr(c, "pos", None) or pts[0]
        W.step(c, direction(q, p), p[0], p[1])
        W.arrive(c, p, timeout=25.0, near=40, sleep=sleep, log=log, warped=warped)
        if not getattr(c, "_walk_fallback", False):
            return True
    cur = getattr(c, "pos", None) or pts[0]
    for p in tk.resample(cur, pts, step=85):
        if not _alive(c, stop):
            return False
        if warped is not None and warped():
            return True
        W.step(c, direction(cur, p), p[0], p[1])
        if not vpn or getattr(c, "_walk_fallback", False):
            c.pos = p
        cur = p
        sleep(W.pace(0.4))
    return True


def _route_from(pos):
    """Phần đường CITY_ROUTE từ điểm gần chỗ đang đứng nhất."""
    if not pos:
        return list(CITY_ROUTE)
    k = min(range(len(CITY_ROUTE)), key=lambda i: math.dist(CITY_ROUTE[i], pos))
    return CITY_ROUTE[k:]


def go_home(c, stop, log=print, sleep=time.sleep, label=""):
    """Tới nhà Cửu Sỏi. -> True nếu đã đứng trong 12179."""
    tag = ("[%s] " % label) if label else ""
    if getattr(c, "scene", None) is None:
        c.send(0x0C, 0x01)
        c.send(0x07, 0x01)
        _wait(c, lambda: getattr(c, "scene", None) is not None, 4.0, stop, sleep)
    sc = getattr(c, "scene", None)
    if sc == HOME:
        return True
    if sc != CITY:
        log("%s👥 đang ở map %s — bot chưa có đường tự đi tới nhà Cửu Sỏi: về thành (map %d) hoặc tự đi vào nhà "
            "Cửu Sỏi, bot chờ %d phút" % (tag, sc, CITY, int(WAIT_HOME // 60)))
        _wait(c, lambda: getattr(c, "scene", None) in (CITY, HOME), WAIT_HOME, stop, sleep)
        sc = getattr(c, "scene", None)
        if sc == HOME:
            return True
        if sc != CITY:
            log("%s👥 chưa về thành / nhà Cửu Sỏi (đang ở map %s)" % (tag, sc))
            return False
        sleep(1.5)
    log("%s👥 đi tới nhà Cửu Sỏi" % tag)
    for attempt in range(2):
        if not _alive(c, stop):
            return False
        walk(c, _route_from(getattr(c, "pos", None)), stop, sleep=sleep, log=log,
             warped=lambda: getattr(c, "scene", None) == HOME)
        game_walks = getattr(c, "vpn", False) and not getattr(c, "_walk_fallback", False)
        if game_walks and _wait(c, lambda: getattr(c, "scene", None) == HOME, 2.5, stop, sleep):
            break                                         # VPN: game tự gửi C:14-08 khi bước vào cửa
        c.send(0x14, 0x08, struct.pack("<H", DOOR))       # game không tự vào cửa (bot / VPN đi lệch) -> tự gửi
        if _wait(c, lambda: getattr(c, "scene", None) == HOME, 6.0, stop, sleep):
            break
    if getattr(c, "scene", None) != HOME:
        log("%s👥 chưa vào được nhà Cửu Sỏi (đang ở map %s, %s)" % (tag, getattr(c, "scene", None),
                                                                 getattr(c, "pos", None)))
        return False
    if not getattr(c, "vpn", False):
        sleep(1.0)
        c.send(0x0C, 0x01)
        c.send(0x07, 0x01)
    log("%s👥 đã tới nhà Cửu Sỏi" % tag)
    return True


def run_leader(t, stop, st, go, opts, bots=(), say=print, sleep=time.sleep):
    """Đội trưởng: tới điểm tập trung, mời bot + tên người ngoài tới khi đủ (hoặc Chạy luôn), rồi xong (giữ tổ đội).
    ``t`` = legend_tower2k.LegendTower. -> (đủ đội?, lý do)."""
    c = t.lc
    stop_fn = stop.is_set
    place = opts.get("place") or "home"
    st.update(phase="gather", state="Đi tới điểm tập trung", place=place)
    if place == "home" and not go_home(c, stop_fn, log=say, sleep=sleep, label=t._label):
        if not _alive(c, stop_fn):
            return False, "dừng"
        say("[%s] 👥 tập trung tại chỗ (map %s)" % (t._label, getattr(c, "scene", None)))
    t.current_map = getattr(c, "scene", t.current_map)
    lead = t.teams.get(t.me)
    if lead is not None and lead != t.me:
        say("[%s] 👥 đang ở trong đội người khác -> rời đội để tự lập đội" % t._label)
        t.leave_party()
        sleep(1.0)
    for b in bots:
        b.accept_from.add(t.me)
    names = [str(n).strip() for n in (opts.get("names") or []) if str(n or "").strip()]
    room = tk.PARTY_MAX - 1 - len(bots)
    if len(names) > room:
        say("👥 tổ đội tối đa 5 người -> bỏ bớt tên: %s" % ", ".join(names[room:]))
        names = names[:max(0, room)]
    g = tk.Gather(t, names, bots, say=say, bots_first=opts.get("invite_order") == "bots_first")
    auto = opts.get("auto_start", True) is not False
    st["state"] = "Đang mời vào đội"
    say("[%s] 👥 tập trung ở map %s — mời %s" % (t._label, t.current_map,
                                                 ", ".join(m["name"] for m in g.members()) or "(không ai)"))
    asked = time.time()
    while _alive(c, stop_fn):
        t.current_map = getattr(c, "scene", t.current_map)
        st["members"] = g.members()
        st["party_size"] = len(t.party_members) or 1
        if not (names or bots):
            break
        if g.full():
            if auto:
                say("[%s] 👥 đủ đội (%d người)" % (t._label, len(t.party_members) or 1))
                break
            st["state"] = "Đủ đội — bấm Xong để chốt"
        if go.is_set():
            say("[%s] 👥 bấm Xong -> chốt đội %d người" % (t._label, len(t.party_members) or 1))
            break
        unseen = [nm for nm in g.names if tk.find_entity(t, nm) is None]
        if unseen and time.time() - asked >= 20.0:
            asked = time.time()
            t.scene_resume()                      # xin lại danh sách người chơi quanh đây
        g.tick()
        sleep(1.0)
    st["members"] = g.members()
    st["party_size"] = len(t.party_members) or 1
    if not _alive(c, stop_fn):
        st.update(phase="stopped", state="Dừng lúc đang mời")
        return False, "dừng lúc đang mời"
    names_in = [m["name"] for m in st["members"] if m["ok"]]
    st.update(phase="done", state="Đã lập đội %d người — chạy phó bản / sự kiện ở mục của nó" % st["party_size"])
    say("[%s] 👥 xong: đội %d người%s — giữ tổ đội, giờ chạy phó bản / sự kiện ở mục của nó (Boss · Ải, PB …)"
        % (t._label, st["party_size"], (" (" + ", ".join(names_in) + ")") if names_in else ""))
    return True, "đã lập đội"


def run_member(t, leader_id, leader_name, stop, st, opts, leader_alive=lambda: True, say=print, sleep=time.sleep):
    """Thành viên: tới điểm tập trung, nhận lời mời của đội trưởng, ở lại trong đội + tự đánh trận tới khi dừng."""
    c = t.lc
    stop_fn = stop.is_set
    t.accept_from.add(leader_id)
    st.update(phase="member", state="Đi tới điểm tập trung")
    if (opts.get("place") or "home") == "home":
        go_home(c, stop_fn, log=say, sleep=sleep, label=t._label)
    t.current_map = getattr(c, "scene", t.current_map)
    lead = t.teams.get(t.me)
    if lead is not None and lead != leader_id:
        say("[%s] 👥 đang ở đội khác -> rời đội để vào đội %s" % (t._label, leader_name))
        t.leave_party()
    st["state"] = "Chờ %s mời vào đội" % leader_name
    t0, joined, out_since = time.time(), False, None
    while _alive(c, stop_fn):
        t.current_map = getattr(c, "scene", t.current_map)
        st["scene"] = t.current_map
        if t.teams.get(t.me) == leader_id:
            if not joined:
                say("[%s] 👥 đã vào đội %s — ở lại trong đội, tự đánh khi vào trận" % (t._label, leader_name))
            joined, out_since = True, None
            st["state"] = "Trong đội %s%s" % (leader_name, " · đang đánh" if t.fighter.battle else "")
        elif joined:
            out_since = out_since or time.time()
            st["state"] = "Ra khỏi đội — chờ mời lại"
            if time.time() - out_since > float(opts.get("out_grace") or OUT_GRACE):
                say("[%s] 👥 ra khỏi đội quá %d phút -> dừng" % (t._label, int(OUT_GRACE // 60)))
                break
        elif time.time() - t0 > JOIN_WAIT:
            say("[%s] 👥 chờ mời quá %d phút -> dừng" % (t._label, int(JOIN_WAIT // 60)))
            break
        if not joined and not leader_alive():
            say("[%s] 👥 đội trưởng mất kết nối -> dừng" % t._label)
            break
        sleep(1.0)
    st.update(phase="stopped", state="Đã dừng")
    return joined
