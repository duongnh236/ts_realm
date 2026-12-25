"""TS Legend: 🎁 Quà bạn bè (nhận + tặng hết) và nhận đồ đính kèm trong thư — cả bot lẫn 📡 Game thật (VPN).

Giao thức (pcap VPN 14–16/12/2026, cổng 6613; số trong ngoặc là thập phân như pcap_frames):

  * S:0e-05 (014-005) danh sách bạn: u16 n × {uid u64, u8 độ dài tên, tên utf8, u16 cấp, 5×u8, u32, u32, u8 online,
    u16 thân mật, u8 cờ quà, f64 đăng nhập, f64 đăng xuất}. Lúc đăng nhập gửi cả danh sách, sau đó từng bạn (n = 1).
  * S:0e-0c (014-012) đổi cờ quà: u8 n × {uid u64, u8 cờ}.  S:0e-0d (014-013) thân mật: uid u64, u16.
    S:0e-0f (014-015) kết quả nhận quà: u8 (1 = được).
  * Cờ quà: 1 = mình đã tặng hôm nay · 2 = bạn đã tặng mình (chờ nhận) · 4 = mình đã nhận. Sang ngày mới thì về 0.
  * C:0e-12 (014-018) TẶNG HẾT: u8 n + n × uid u64 (bạn chưa có cờ 1; game gửi 15 bạn một lần).
  * C:0e-13 (014-019) NHẬN HẾT: u8 n + n × uid u64 (bạn có cờ 2, chưa có cờ 4).
  * Thư: S:53-01 (083-001) u32 n × {id u32, f64 giờ, u8 trạng thái (0 chưa đọc, 1 đã đọc, 2 đã lấy đồ), u16 độ dài,
    chữ, u8 số đồ đính kèm, mỗi món 36 byte}. Game lấy đồ: C:53-03 đọc [u32 1, id] -> S:53-04, C:53-01 lấy đồ
    [u32 1, id] -> S:17-08 đồ vào túi + S:53-02 [u32 1, id], (rồi C:53-02 xoá — bot không xoá).

  * S:0e-11 (014-017) chỉ gửi lúc đăng nhập, ngay sau danh sách bạn đầy đủ -> mốc "đã biết danh sách bạn".

Tự động (công tắc mỗi tài khoản, mặc định BẬT): vài giây (3–8) sau khi vào game, nếu còn quà chờ nhận / bạn chưa
tặng / thư có đồ thì nhận hết -> tặng hết -> lấy đồ trong thư. Trong ngày bạn nào tặng mới (S:0e-0c cờ 2) thì nhận tiếp.
Game thật: đợi ngoài trận và người chơi ngừng thao tác ~1,5 giây rồi mới chèn gói.
"""
from __future__ import annotations

import json
import os
import random
import struct
import threading
import time

OP_FRIEND = 0x0E
OP_MAIL = 0x53
GAVE, PENDING, GOT = 1, 2, 4
MAIL_REC = 36                 # byte mỗi món đính kèm trong thư
_LOCK = threading.Lock()
_CFG = {}                     # tab -> bool (tự nhận + tặng)


# ---------------------------------------------------------------- cài đặt (file, mỗi tab / tài khoản)
def _cfg_path():
    return os.path.join(os.environ.get("HOME") or ".", "legend_gifts.json")


def _load():
    if _CFG:
        return
    try:
        with open(_cfg_path(), encoding="utf-8") as f:
            _CFG.update({str(k): bool(v) for k, v in json.load(f).items()})
    except Exception:
        _CFG["_"] = True        # đánh dấu đã đọc


def auto_on(tab):
    with _LOCK:
        _load()
        return _CFG.get(str(tab), True)


def set_auto(tab, on):
    with _LOCK:
        _load()
        _CFG[str(tab)] = bool(on)
        try:
            with open(_cfg_path(), "w", encoding="utf-8") as f:
                json.dump({k: v for k, v in _CFG.items() if k != "_"}, f)
        except OSError:
            pass


# ---------------------------------------------------------------- đọc gói
def parse_friends(b):
    """Thân S:0e-05 (sau op, sub, 00) -> [(uid, tên, online, cờ)]."""
    out = []
    n, o = struct.unpack_from("<H", b)[0], 2
    for _ in range(n):
        uid = struct.unpack_from("<q", b, o)[0]
        ln = b[o + 8]
        o += 9
        name = bytes(b[o:o + ln]).decode("utf-8", "replace").lstrip("﻿")
        o += ln
        if o + 35 > len(b):
            break
        online, flag = b[o + 15], b[o + 18]
        o += 35
        out.append((uid, name, online, flag))
    return out


def parse_mails(b):
    """Thân S:53-01 -> [(id, trạng thái, số đồ đính kèm, chữ)]."""
    out = []
    n, o = struct.unpack_from("<I", b)[0], 4
    for _ in range(n):
        if o + 15 > len(b):
            break
        mid, _t, st, ln = struct.unpack_from("<IdBH", b, o)
        o += 15
        text = bytes(b[o:o + ln]).decode("utf-8", "replace").lstrip("﻿")
        o += ln
        if o >= len(b):
            break
        na = b[o]
        o += 1 + na * MAIL_REC
        out.append((mid, st, na, text))
    return out


def track(c, pkt):
    """Gọi từ LegendClient._on (đã giữ c.cv) cho gói 0x0E / 0x53 của server."""
    if len(pkt) < 10:
        return
    op, sub, b = pkt[6], pkt[7], bytes(pkt[9:])
    fr = c.__dict__.setdefault("friends", {})
    if op == OP_FRIEND and sub == 0x05:
        for uid, name, online, flag in parse_friends(b):
            old = fr.get(uid)
            fr[uid] = {"name": name, "online": online, "flag": flag}
            if c.__dict__.get("_gift_list") and old is not None and flag & PENDING and not flag & GOT \
                    and not old["flag"] & PENDING:
                _kick(c, "new")
    elif op == OP_FRIEND and sub == 0x11:              # chỉ có lúc đăng nhập, ngay sau danh sách bạn đầy đủ
        if not c.__dict__.get("_gift_list"):
            c._gift_list = True
            _kick(c, "login")
    elif op == OP_FRIEND and sub == 0x0C and len(b) >= 1:
        n, o = b[0], 1
        newp = False
        for _ in range(n):
            if o + 9 > len(b):
                break
            uid, flag = struct.unpack_from("<qB", b, o)
            o += 9
            f = fr.setdefault(uid, {"name": "", "online": 0, "flag": 0})
            old = f["flag"]
            f["flag"] = flag
            if flag & PENDING and not flag & GOT and not old & PENDING:
                newp = True
            if old & GAVE and not flag & GAVE:          # sang ngày mới server xoá cờ
                newp = True
        if newp:
            _kick(c, "new")
    elif op == OP_FRIEND and sub == 0x0F and b:
        c.__dict__.setdefault("gift_ev", []).append(("recv", b[0]))
    elif op == OP_MAIL and sub == 0x01:
        mails = c.__dict__.setdefault("mails", {})
        try:
            for mid, st, na, text in parse_mails(b):
                mails[mid] = {"st": st, "n": na, "text": text}
        except struct.error:
            pass
    elif op == OP_MAIL and sub in (0x02, 0x03) and len(b) >= 8:       # 53-02 đã lấy đồ · 53-03 đã xoá
        mails = c.__dict__.setdefault("mails", {})
        n = struct.unpack_from("<I", b)[0]
        for i in range(min(n, (len(b) - 4) // 4)):
            mid = struct.unpack_from("<I", b, 4 + 4 * i)[0]
            if sub == 0x03:
                mails.pop(mid, None)
            elif mid in mails:
                mails[mid]["st"] = 2
            c.__dict__.setdefault("gift_ev", []).append(("mail", mid))


# ---------------------------------------------------------------- việc cần làm
def todo(c):
    fr = dict(getattr(c, "friends", None) or {})
    recv = [u for u, f in fr.items() if f["flag"] & PENDING and not f["flag"] & GOT]
    give = [u for u, f in fr.items() if not f["flag"] & GAVE]
    mails = [m for m, d in (getattr(c, "mails", None) or {}).items() if d["n"] > 0 and d["st"] != 2]
    return recv, give, sorted(mails)


def summary(c):
    fr = dict(getattr(c, "friends", None) or {})
    recv, give, mails = todo(c)
    return {"friends": len(fr), "gave": sum(1 for f in fr.values() if f["flag"] & GAVE),
            "got": sum(1 for f in fr.values() if f["flag"] & GOT), "pending": len(recv), "to_give": len(give),
            "mails": len(mails), "known": bool(getattr(c, "_gift_list", False))}


# ---------------------------------------------------------------- chạy
def _say(c, msg):
    tab = str(getattr(c, "tab", "") or "")
    try:
        from . import daily_api
        r = daily_api._run(tab)
        r.add(msg)
    except Exception:
        pass
    if getattr(c, "vpn", False):
        try:
            from . import vpn_tap
            if vpn_tap._TAP is not None:
                vpn_tap._TAP._line(msg)
        except Exception:
            pass
    _STATE.setdefault(tab, {})["last"] = time.strftime("%H:%M ") + msg


_STATE = {}                   # tab -> {"last": dòng cuối, "busy": bool}


def _busy_game(c):
    """Đang trong trận, hoặc (Game thật) người chơi vừa thao tác < 1,5 giây."""
    if (getattr(c, "roster", None) or {}).get("battle"):
        return True
    if getattr(c, "vpn", False) and time.time() - getattr(c, "last_game_act", 0) < 1.5:
        return True
    return False


def _wait_free(c, secs=600):
    end = time.time() + secs
    while time.time() < end:
        if not c.alive:
            return False
        if not _busy_game(c):
            return True
        time.sleep(1.0)
    return False


def _kick(c, why):
    """Hẹn chạy tự động sau 3–8 giây (1 luồng mỗi kết nối)."""
    if c.__dict__.get("_gift_timer"):
        return
    c._gift_timer = True

    def go():
        time.sleep(random.uniform(3, 8))
        c._gift_timer = False
        tab = getattr(c, "tab", None)
        if tab is None or not auto_on(tab):
            return
        if getattr(c, "vpn", False):
            from . import vpn_tap
            if not vpn_tap.may_auto(c):
                return
        recv, give, mails = todo(c)
        if why == "new":                       # trong ngày: bạn mới tặng / sang ngày mới -> không đụng thư
            mails = []
        if not (recv or give or mails):
            return
        run(c, auto=True, parts=(bool(recv), bool(give), bool(mails)))

    threading.Thread(target=go, daemon=True, name="legend-gifts").start()


def _chunks(xs, n=50):
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def _wait_ev(c, kind, n0, secs, want=None):
    end = time.time() + secs
    while time.time() < end and c.alive:
        evs = (getattr(c, "gift_ev", None) or [])[n0:]
        for k, v in evs:
            if k == kind and (want is None or v == want):
                return v
        time.sleep(0.1)
    return None


def run(c, auto=False, parts=(True, True, True)):
    """Nhận hết quà bạn -> tặng hết -> lấy đồ trong thư. Trả dòng tóm tắt."""
    tab = str(getattr(c, "tab", "") or "")
    st = _STATE.setdefault(tab, {})
    if st.get("busy"):
        return "đang chạy"
    st["busy"] = True
    try:
        if not _wait_free(c, 600 if auto else 120):
            return "bỏ qua (đang bận / mất kết nối)"
        recv, give, mails = todo(c)
        got = gave = took = 0
        if parts[0] and recv:
            for part in _chunks(recv):
                n0 = len(c.__dict__.setdefault("gift_ev", []))
                c.send(OP_FRIEND, 0x13, bytes([len(part)]) + struct.pack("<%dq" % len(part), *part))
                if _wait_ev(c, "recv", n0, 4) == 1:
                    got += len(part)
                time.sleep(0.5)
        if parts[1] and give:
            for part in _chunks(give):
                c.send(OP_FRIEND, 0x12, bytes([len(part)]) + struct.pack("<%dq" % len(part), *part))
                time.sleep(1.5)
            fr = getattr(c, "friends", None) or {}
            gave = sum(1 for u in give if (fr.get(u) or {}).get("flag", 0) & GAVE)
        if parts[2] and mails:
            for mid in mails:
                if not c.alive:
                    break
                one = struct.pack("<II", 1, mid)
                c.send(OP_MAIL, 0x03, one)
                time.sleep(0.4)
                n0 = len(c.__dict__.setdefault("gift_ev", []))
                c.send(OP_MAIL, 0x01, one)
                if _wait_ev(c, "mail", n0, 3, mid) is not None:
                    took += 1
                time.sleep(0.3)
        bits = []
        if recv and parts[0]:
            bits.append("Nhận quà %d bạn" % got if got else "Nhận quà: server không nhận (%d bạn)" % len(recv))
        if give and parts[1]:
            bits.append("Tặng quà %d bạn" % gave if gave else "Tặng quà: chưa thấy server báo (%d bạn)" % len(give))
        if mails and parts[2]:
            bits.append("Nhận %d thư quà" % took + ("" if took == len(mails) else " / %d" % len(mails)))
        if bits:
            msg = "🎁 " + " · ".join(bits)
        else:
            msg = "🎁 Quà bạn bè: hôm nay đã nhận + tặng hết, không có thư quà"
        if bits or not auto:
            _say(c, msg)
        return msg
    except Exception as e:
        _say(c, "🎁 lỗi quà bạn bè: %s" % e)
        return str(e)
    finally:
        st["busy"] = False


# ---------------------------------------------------------------- android_api
def gift_status(tab):
    from . import legend_session as sess
    tab = str(tab)
    c = sess.alive(tab)
    out = {"ok": True, "auto": auto_on(tab), "connected": c is not None,
           "busy": bool(_STATE.get(tab, {}).get("busy")), "last": _STATE.get(tab, {}).get("last", "")}
    if c is not None:
        out.update(summary(c))
    return json.dumps(out, ensure_ascii=False)


def gift_auto(tab, on="true"):
    set_auto(str(tab), str(on).lower() in ("1", "true", "yes", "on"))
    return gift_status(tab)


def gift_now(tab):
    """Nút 🎁 Nhận hết quà: nhận + tặng quà bạn bè + lấy đồ trong thư ngay (chạy nền)."""
    from . import legend_session as sess
    tab = str(tab)
    c = sess.alive(tab)
    if c is None:
        return json.dumps({"ok": False, "error": "chưa kết nối TS Legend"}, ensure_ascii=False)
    if not getattr(c, "_gift_list", False):
        return json.dumps({"ok": False, "error": "chưa nhận danh sách bạn (đăng nhập lại game)"}, ensure_ascii=False)
    if _STATE.get(tab, {}).get("busy"):
        return json.dumps({"ok": False, "error": "đang nhận / tặng quà"}, ensure_ascii=False)
    threading.Thread(target=run, args=(c,), daemon=True, name="legend-gifts-now").start()
    return json.dumps({"ok": True}, ensure_ascii=False)
