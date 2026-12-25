"""Một kết nối TS Legend cho mỗi tab, dùng chung cho Lật ô (lohk_api) và Hồn (soul_api).

Hai kết nối cùng tài khoản thì server đá nhau, nên đăng nhập một lần (màn đăng nhập TS Legend) rồi
cả hai tab dùng lại kết nối này.
"""
from __future__ import annotations

import threading

from . import legend_soul as S

_SESS = {}
_LOCK = threading.Lock()


def get(tab):
    """Kết nối của tab (có thể đã rớt), hoặc None."""
    return _SESS.get(str(tab))


def alive(tab):
    c = get(tab)
    return c if c is not None and c.alive else None


LOCKED = "🔒 game bản 2.7 không cho bot gửi lệnh nên mục này chưa chạy được ở chế độ VPN (mới có 🧠 AUTO đánh trận; ⚙ Tự cài phím và 📋 Daily trên bảng nổi trong game)"


def locked(tab):
    """Tab là game thật (VPN) bản khoá gói tin: việc nào cần gửi lệnh thì báo ngay, không chạy rồi ghi "xong" oan."""
    return bool(getattr(alive(tab), "signed", False))


def connect(tab, user, pw, log=print):
    """Đăng nhập mới (đóng kết nối cũ của tab nếu có)."""
    close(tab)
    c = S.SoulClient(log=log)
    c.tab = str(tab)                 # 🎁 quà bạn bè tự chạy theo cài đặt của tab (legend_gifts)
    c.connect(user, pw)
    c.user = user
    try:
        from .legend_rules import rules_for
        c.rules = rules_for(tab)
    except Exception:
        pass
    with _LOCK:
        _SESS[str(tab)] = c
    return c


def close(tab):
    with _LOCK:
        c = _SESS.get(str(tab))
        if c is not None and getattr(c, "vpn", False):   # kết nối của app game (VPN): giữ, không ngắt
            return
        c = _SESS.pop(str(tab), None)
    if c is not None:
        c.close()
