"""TS Legend: Linh Hồn (靈魂) — đọc túi hồn, bộ sưu tập, tự ghép hồn theo phẩm chất, khoá hồn hiếm.

Giao thức (opcode 120 = 0x78) lấy từ client Lua TS Online H5 trong offline_core.pak của TS Control
Center (Logic/Soul.lua, UI/UISoul.lua, UI/UISoulInfo.lua, Data/SoulThing.lua). Khung gói, XOR, đăng
nhập dùng chung với legend_lohk.

  rSoul (53 byte): SN i64 | mã hồn u16 | hệ u8 | võ tướng đang mang u16 (0 = trong túi) | cấp u16 |
                   sao u8 | 6 x u16 chỉ số gốc | 6 x u16 chỉ số thêm | 4 x {skill u16, cấp u8} | khoá u8 (bit0)
  S:120-008  túi hồn: Count u16 + Count x rSoul + nguồn u8 (1 đăng nhập, 2 quay, 3 thư, 4 GM)
  S:120-009  xoá hồn: Count u16 + Count x SN i64 + nguồn u8
  C:120-002  ghép: SN1 i64 + SN2 i64 + SN3 i64   (3 hồn cùng phẩm, không khoá; miễn phí)
  S:120-002  kết quả ghép: rSoul (hồn mới). Client tự xoá 3 hồn nguyên liệu.
  C:120-007  khoá: flag u8 (0 mở, 1 khoá) + SN i64  ->  S:120-007 flag u8 + SN i64
  S:120-255  lỗi: mã u8 (3 hồn đang khoá, 13 nguyên liệu trùng, 14 khác phẩm chất, ...)

Phẩm chất: 0 trắng, 1 xanh lục, 2 xanh lam, 3 tím. Ghép 3 hồn cùng phẩm -> 1 hồn, cơ hội lên phẩm:
trắng 25%, lục 5%, lam 1%, tím 0% (soulDatas.compoundHigherProb). TS Control Center (autoPickCompound3)
chỉ ghép hồn cùng phẩm, không khoá, không phải tím.

Ô skill: ô 1 luôn có; ô 2 lục 20% / lam+tím 100%; ô 3 lam 15% / tím 100%; ô 4 chỉ tím 10%.
=> "đủ ô" (lục 2, lam 3, tím 4 skill) là hồn hiếm.

Chạy trên Mac:
    python3 -m realm.legend_soul --user TEN --list
    python3 -m realm.legend_soul --user TEN --compound 0,1 --max 50
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import socket
import struct
import sys
import threading
import time

from .legend_lohk import HOST, PORT, LegendClient, frame, login_packet, split_frames  # noqa: F401

OP = 0x78
_SHOP_OPS = {(0x23, 0x32), (0x17, 0x05), (0x17, 0x08), (0x17, 0x09), (0x17, 0x96), (0x42, 0x03), (0x42, 0x04)}
SOUL_REC = 53
QUALITY_NAMES = {0: "Trắng", 1: "Xanh lục", 2: "Xanh lam", 3: "Tím"}
UP_CHANCE = {0: 25, 1: 5, 2: 1, 3: 0}
FULL_SLOTS = {1: 2, 2: 3, 3: 4}          # số skill tối đa có thể ra theo phẩm (trắng chỉ 1)
ELEM = {0: "", 1: "Địa", 2: "Thủy", 3: "Hỏa", 4: "Phong", 7: "Quang", 8: "Ám"}
ERRORS = {
    1: "không có hồn này", 2: "không có hồn này", 3: "hồn đang khoá", 4: "đang đào mỏ",
    5: "đang tẩy luyện", 11: "mã hồn sai", 13: "nguyên liệu trùng nhau", 14: "khác phẩm chất",
    15: "xoá thất bại", 18: "thiếu vật phẩm", 21: "túi hồn đầy", 255: "lỗi server",
}


# ---------------------------------------------------------------- dữ liệu tên/hình
_DATA = None


def soul_data():
    """{"souls": {id: {name, quality, icon}}, "skills": {id: name}} từ realm/soul_data.json."""
    global _DATA
    if _DATA is None:
        _DATA = {"souls": {}, "skills": {}}
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "soul_data.json")
        try:
            with open(p, encoding="utf-8") as f:
                raw = json.load(f)
            _DATA = {"souls": {int(k): v for k, v in raw.get("souls", {}).items()},
                     "skills": {int(k): v for k, v in raw.get("skills", {}).items()}}
        except (OSError, ValueError):
            pass
    return _DATA


def soul_name(sid):
    s = soul_data()["souls"].get(sid)
    return s["name"] if s else "Hồn %d" % sid


def soul_quality(sid, default=0):
    s = soul_data()["souls"].get(sid)
    return s["quality"] if s else default


def skill_name(kid):
    return soul_data()["skills"].get(kid) or "Skill %d" % kid


# ---------------------------------------------------------------- giải gói
def parse_soul(b, off=0):
    """rSoul -> dict. Phẩm chất lấy từ bảng tên (server không gửi)."""
    if len(b) - off < SOUL_REC:
        raise ValueError("rSoul thiếu byte")
    sn, sid, elem, equip, lv, star = struct.unpack_from("<qHBHHB", b, off)
    base = list(struct.unpack_from("<6H", b, off + 16))
    now = list(struct.unpack_from("<6H", b, off + 28))
    skills = []
    p = off + 40
    for _ in range(4):
        kid, klv = struct.unpack_from("<HB", b, p)
        p += 3
        if kid:
            skills.append({"id": kid, "lv": klv})
    lock = b[p]
    return {"sn": sn, "id": sid, "elem": elem, "equip": equip, "lv": lv, "star": star,
            "base": base, "now": now, "skills": skills, "locked": bool(lock & 1),
            "quality": soul_quality(sid)}


def body_of(pkt, sub):
    if len(pkt) >= 9 and pkt[6] == OP and pkt[7] == sub:
        return pkt[9:]
    return None


def parse_bag(pkt):
    """S:120-008 -> (list hồn, nguồn) hoặc None."""
    b = body_of(pkt, 8)
    if b is None or len(b) < 2:
        return None
    n = struct.unpack_from("<H", b, 0)[0]
    if len(b) < 2 + n * SOUL_REC:
        return None
    out = [parse_soul(b, 2 + i * SOUL_REC) for i in range(n)]
    src = b[2 + n * SOUL_REC] if len(b) > 2 + n * SOUL_REC else 0
    return out, src


def parse_delete(pkt):
    b = body_of(pkt, 9)
    if b is None or len(b) < 2:
        return None
    n = struct.unpack_from("<H", b, 0)[0]
    if len(b) < 2 + 8 * n:
        return None
    return [struct.unpack_from("<q", b, 2 + 8 * i)[0] for i in range(n)]


def parse_compound(pkt):
    b = body_of(pkt, 2)
    if b is None or len(b) < SOUL_REC:
        return None
    return parse_soul(b)


def parse_lock(pkt):
    b = body_of(pkt, 7)
    if b is None or len(b) < 9:
        return None
    return bool(b[0] & 1), struct.unpack_from("<q", b, 1)[0]


def parse_error(pkt):
    b = body_of(pkt, 0xFF)
    return b[0] if b else None


# ---------------------------------------------------------------- rút hồn (shop 抽卡) + xu
# Capture 09/12 (rút 10 lần bằng Xu Linh Hồn): C:066-001 05 01 01 02 | e1 80 (32993) | 0a 00 (giá 10) | 01 00 | 00
#   -> S:023-009 trừ Xu Linh Hồn trong túi (phần còn thiếu), S:035-050 tiền tệ 10 = 10 rồi về số xu rơi ra,
#      S:120-008 hồn mới (nguồn 2), S:023-150 danh sách vật phẩm rút được, S:066-003 [sellId][1 = được].
# Xu rơi ra khi rút không vào túi mà vào tiền tệ: 10 = Xu Linh Hồn (xu vàng), 11 = Xu Linh Hồn Huyễn Sắc (xu 7 màu).
COIN_GOLD, COIN_RAINBOW = 65345, 65346          # vật phẩm Xu Linh Hồn / Xu Linh Hồn Huyễn Sắc
CUR_OF = {"gold": 10, "rainbow": 11}
ITEM_OF = {"gold": COIN_GOLD, "rainbow": COIN_RAINBOW}
COIN_NAMES = {"gold": "Xu vàng (Xu Linh Hồn)", "rainbow": "Xu 7 màu (Xu Linh Hồn Huyễn Sắc)"}
# (loại xu, số lần) -> (vị trí trong trang shop, sellId, giá). Xu vàng x1/x10 và 7 màu x1 khớp capture;
# 7 màu x10 (34168) suy từ bảng shop GS_C theo cùng mẫu. Xu 7 màu chỉ nằm ở tiền tệ 11, không có trong túi.
GACHA = {("gold", 1): (1, 32992, 1), ("gold", 10): (2, 32993, 10),
         ("rainbow", 1): (3, 34167, 1), ("rainbow", 10): (4, 34168, 10)}
GACHA_VERIFIED = {("gold", 1), ("gold", 10), ("rainbow", 1)}   # capture 09/12 14:02 + 14:33; 7 màu x10 suy theo mẫu xu vàng
MALL_ERRORS = {1: "server bận, thử lại sau", 2: "shop đang bảo trì", 3: "dữ liệu shop không khớp", 4: "hàng giới hạn đã hết",
               5: "túi không đủ chỗ", 6: "đang trong trận, không mua được", 7: "đã hết lượt mua", 8: "sai loại xu",
               9: "thiếu dấu gói thưởng", 10: "món này đang đóng", 11: "dấu mua không khớp", 12: "ngoài giờ bán"}


def gacha_body(coin, n):
    idx, sell, price = GACHA[(coin, int(n))]
    return struct.pack("<BBBBHHHB", 5, 1, 1, idx, sell, price, 1, 0)


def parse_currency(pkt):
    """S:035-050 -> (loại tiền tệ, giá trị)."""
    if len(pkt) >= 14 and pkt[6] == 0x23 and pkt[7] == 0x32:
        return pkt[9], struct.unpack_from("<I", pkt, 10)[0]
    return None


def parse_draw(pkt):
    """S:023-150 -> [(mã vật phẩm, số lượng)]."""
    if len(pkt) < 11 or pkt[6] != 0x17 or pkt[7] != 0x96:
        return None
    n = struct.unpack_from("<H", pkt, 9)[0]
    if len(pkt) < 11 + 6 * n:
        return None
    return [struct.unpack_from("<HI", pkt, 11 + 6 * i) for i in range(n)]


def parse_mall_result(pkt):
    """S:066-003 -> (sellId, kết quả: 1 được, 2 không đủ tiền)."""
    if len(pkt) >= 12 and pkt[6] == 0x42 and pkt[7] == 3:
        return struct.unpack_from("<H", pkt, 9)[0], pkt[11]
    return None


def parse_mall_msg(pkt):
    if len(pkt) >= 10 and pkt[6] == 0x42 and pkt[7] == 4:
        return pkt[9]
    return None


def find_bag_coins(pkt):
    """S:023-005 (túi lúc đăng nhập) -> {mã xu: (ô, số lượng)}.

    Bản ghi trong túi TS Legend dài ngắn khác nhau nên không cắt theo cỡ cố định: tìm [ô][mã u16][số lượng i32]
    của 2 loại xu, lấy chỗ khớp đầu tiên có số lượng hợp lý."""
    if len(pkt) < 12 or pkt[6] != 0x17 or pkt[7] != 0x05:
        return None
    b = pkt[9:]
    out = {}
    for iid in (COIN_GOLD, COIN_RAINBOW):
        key = struct.pack("<H", iid)
        i = b.find(key, 4)
        while i >= 0:
            if i + 6 <= len(b):
                q = struct.unpack_from("<i", b, i + 2)[0]
                if 0 < q <= 10000000:
                    out[iid] = (b[i - 1], q)
                    break
            i = b.find(key, i + 1)
    return out


def compound_body(sns):
    return struct.pack("<3q", *sns)


def lock_body(lock, sn):
    return struct.pack("<Bq", 1 if lock else 0, sn)


# ---------------------------------------------------------------- luật chọn
def is_rare(s, rules):
    """Lý do giữ hồn (chuỗi) hoặc "" nếu được phép ghép.

    rules: {"protect_sn": set, "protect_ids": set (mã hồn), "protect_skills": set (mã skill),
            "skill_q": {mã skill: tập phẩm} (skill hiếm chỉ tính khi hồn thuộc các phẩm này),
            "full_slots": bool, "min_star": int, "keep_purple": bool}
    """
    if s.get("locked"):
        return "đang khoá trong game"
    if s.get("equip"):
        return "đang mang trên võ tướng"
    if s["sn"] in rules.get("protect_sn", ()):
        return "đã đánh dấu hiếm"
    if s["id"] in rules.get("protect_ids", ()):
        return "hồn trong danh sách giữ"
    hit = skill_hits(s, rules)
    if hit:
        return "có skill hiếm: " + ", ".join(skill_name(k) for k in sorted(hit))
    ks = {k["id"] for k in s.get("skills", ())}
    q = s.get("quality", 0)
    if rules.get("full_slots", True) and q in FULL_SLOTS and len(ks) >= FULL_SLOTS[q]:
        return "đủ %d ô skill" % FULL_SLOTS[q]
    if rules.get("keep_purple", True) and q >= 3:
        return "hồn tím"
    ms = rules.get("min_star") or 0
    if ms and s.get("star", 0) >= ms:
        return "%d sao" % s["star"]
    if s.get("lv", 1) > 1:
        return "đã cường hoá cấp %d" % s["lv"]
    return ""


def skill_hits(s, rules):
    """Skill hiếm hồn này có, tính cả điều kiện màu: rules["skill_q"] = {mã skill: tập phẩm} — skill có điều kiện
    chỉ tính là hiếm khi hồn thuộc một trong các phẩm đó (vd chỉ giữ khi hồn Lam / Tím). Không có = mọi màu."""
    ks = {k["id"] for k in s.get("skills", ())} & set(rules.get("protect_skills", ()))
    cond = rules.get("skill_q") or {}
    q = s.get("quality", 0)
    return {k for k in ks if k not in cond or q in cond[k]}


def parse_skill_q(text):
    """"12037:12,13043:8" (mã:bit phẩm, bit0 trắng .. bit3 tím) -> {12037: {2, 3}, 13043: {3}}. Bỏ mục đủ 4 màu."""
    out = {}
    for tok in str(text or "").replace(";", ",").split(","):
        a, _, b = tok.strip().partition(":")
        if a.strip().isdigit() and b.strip().isdigit():
            m = int(b) & 15
            if m not in (0, 15):
                out[int(a)] = {q for q in range(4) if m >> q & 1}
    return out


def keep_hit(s, rules):
    """Hồn nằm trong danh sách giữ (mã hồn hoặc skill hiếm) -> lý do, không thì "". Dùng để báo hồn hiếm."""
    if s["id"] in rules.get("protect_ids", ()):
        return "hồn trong danh sách giữ"
    hit = skill_hits(s, rules)
    if hit:
        return "skill hiếm: " + ", ".join(skill_name(k) for k in sorted(hit))
    return ""


def rare_alert(s, rules, src):
    """Bản ghi báo hồn hiếm cho app (None nếu không hiếm). src: "ghép" / "rút"."""
    why = keep_hit(s, rules)
    if not why:
        return None
    d = to_json(s)
    d.update(reason=why, src=src, t=time.strftime("%H:%M:%S"))
    return d


def pick_triple(souls, qualities, rules):
    """Chọn 3 hồn cùng phẩm (phẩm thấp nhất trước, ưu tiên hồn ít skill / sao thấp). None nếu hết."""
    for q in sorted(qualities):
        pool = [s for s in souls if s.get("quality") == q and not is_rare(s, rules)]
        if len(pool) >= 3:
            pool.sort(key=lambda s: (len(s.get("skills", ())), s.get("star", 0), s.get("lv", 0), s["sn"]))
            return pool[:3]
    return None


def collection(souls):
    """Bộ sưu tập: sắp tím -> lam -> lục -> trắng, rồi theo mã hồn, sao, số skill."""
    return sorted(souls, key=lambda s: (-s.get("quality", 0), s["id"], -s.get("star", 0),
                                         -len(s.get("skills", ())), s["sn"]))


def album(souls):
    """Đếm theo mã hồn: [{id, name, quality, count}] cho cả 94 hồn (count 0 = chưa có)."""
    cnt = {}
    for s in souls:
        cnt[s["id"]] = cnt.get(s["id"], 0) + 1
    ids = set(soul_data()["souls"]) | set(cnt)
    rows = [{"id": i, "name": soul_name(i), "quality": soul_quality(i), "count": cnt.get(i, 0)} for i in ids]
    rows.sort(key=lambda r: (-r["quality"], r["id"]))
    return rows


def describe(s):
    sk = ", ".join("%s Lv%d" % (skill_name(k["id"]), k["lv"]) for k in s.get("skills", ())) or "không skill"
    star = (" %d★" % s["star"]) if s.get("star") else ""
    return "[%s] %s%s (%s)" % (QUALITY_NAMES.get(s.get("quality"), "?"), soul_name(s["id"]), star, sk)


def to_json(s, rules=None):
    d = dict(s)
    d["sn"] = str(s["sn"])                       # i64: giữ dạng chuỗi cho Java/JS
    d["name"] = soul_name(s["id"])
    d["quality_name"] = QUALITY_NAMES.get(s.get("quality"), "?")
    d["skills"] = [{"id": k["id"], "lv": k["lv"], "name": skill_name(k["id"])} for k in s.get("skills", ())]
    if rules is not None:
        d["keep"] = is_rare(s, rules)
    return d


# ---------------------------------------------------------------- client
class SoulClient(LegendClient):
    """Một kết nối TS Legend dùng chung cho Lật ô (LegendClient) và Hồn (gói 120)."""

    def __init__(self, host=HOST, port=PORT, log=print):
        super().__init__(host, port, log)
        self.souls = {}           # sn -> soul (túi + đang mang)
        self.got_bag = False
        self.currency = {}        # S:035-050: loại -> giá trị (10 xu vàng rơi ra, 11 xu 7 màu)
        self.coin_bag = {}        # mã xu -> [ô, số lượng] trong túi đồ

    def connect(self, account, password, timeout=15, soul_wait=5):
        """Đăng nhập (chờ bảng Lò như LegendClient) rồi chờ thêm túi hồn S:120-008, không có cũng không lỗi."""
        super().connect(account, password, timeout)
        if not self.wait(lambda: self.got_bag, soul_wait):
            self.log("⚠️ server chưa gửi túi hồn (S:120-008) sau đăng nhập")

    def _on(self, pkt):
        super()._on(pkt)
        if len(pkt) >= 9 and (pkt[6] == OP or (pkt[6], pkt[7]) in _SHOP_OPS):
            self.on_packet(pkt)

    def coins(self):
        """{"gold": n, "rainbow": n, ...}: số xu trong túi + số xu đang giữ ở tiền tệ (xu rơi ra khi rút)."""
        with self.cv:
            out = {}
            for k in ("gold", "rainbow"):
                bag = (self.coin_bag.get(ITEM_OF[k]) or [None, 0])[1]
                cur = self.currency.get(CUR_OF[k], 0)
                out[k] = bag + cur
                out[k + "_bag"] = bag
                out[k + "_cur"] = cur
            out["known"] = bool(self.coin_bag) or bool(self.currency)
            return out

    def _on_shop(self, pkt):
        cur = parse_currency(pkt)
        if cur is not None:
            self.currency[cur[0]] = cur[1]
            return
        coins = find_bag_coins(pkt)
        if coins is not None:
            self.coin_bag = {k: list(v) for k, v in coins.items()}
            return
        if len(pkt) >= 14 and pkt[6] == 0x17 and pkt[7] == 0x09:       # trừ vật phẩm: ô + số lượng
            slot, q = pkt[9], struct.unpack_from("<i", pkt, 10)[0]
            for v in self.coin_bag.values():
                if v[0] == slot:
                    v[1] = max(0, v[1] - q)
            return
        if len(pkt) >= 17 and pkt[6] == 0x17 and pkt[7] == 0x08:       # đặt vật phẩm vào ô
            slot, iid = pkt[9], struct.unpack_from("<H", pkt, 10)[0]
            q = struct.unpack_from("<i", pkt, 12)[0]
            for k, v in list(self.coin_bag.items()):
                if v[0] == slot and k != iid:
                    del self.coin_bag[k]
            if iid in (COIN_GOLD, COIN_RAINBOW):
                self.coin_bag[iid] = [slot, q]
            return
        d = parse_draw(pkt)
        if d is not None:
            self.events.append(("draw", d))
            return
        r = parse_mall_result(pkt)
        if r is not None:
            self.events.append(("mall", r))
            return
        m = parse_mall_msg(pkt)
        if m is not None:
            self.events.append(("mall_msg", m))

    def on_packet(self, pkt):
        if len(pkt) < 9:
            return
        if pkt[6] != OP:
            if (pkt[6], pkt[7]) in _SHOP_OPS:
                with self.cv:
                    self._on_shop(pkt)
                    self.cv.notify_all()
            return
        with self.cv:
            bag = parse_bag(pkt)
            if bag is not None:
                souls, src = bag
                if src == 1 and not self.got_bag:
                    self.souls = {}
                for s in souls:
                    self.souls[s["sn"]] = s
                self.got_bag = True
                self.events.append(("bag", souls))
                if src == 2:
                    self.events.append(("drawn", souls))
            dels = parse_delete(pkt)
            if dels is not None:
                for sn in dels:
                    self.souls.pop(sn, None)
            new = parse_compound(pkt)
            if new is not None:
                self.events.append(("compound", new))
            lk = parse_lock(pkt)
            if lk is not None:
                flag, sn = lk
                if sn in self.souls:
                    self.souls[sn]["locked"] = flag
                self.events.append(("lock", lk))
            err = parse_error(pkt)
            if err is not None:
                self.events.append(("error", err))
            self.cv.notify_all()

    def _take_any(self, kinds, timeout):
        found = []

        def ready():
            for i, e in enumerate(self.events):
                if e[0] in kinds:
                    found.append(self.events.pop(i))
                    return True
            return False

        self.wait(ready, timeout)
        return found[0] if found else None

    def bag(self):
        with self.cv:
            return list(self.souls.values())

    def compound(self, triple, timeout=8):
        """Ghép 3 hồn. Trả (hồn mới, None) hoặc (None, lỗi)."""
        with self.cv:
            self.events = [e for e in self.events if e[0] not in ("compound", "error")]
        self.send(OP, 2, compound_body([s["sn"] for s in triple]))
        ev = self._take_any(("compound", "error"), timeout)
        if ev is None:
            return None, "không thấy server trả lời"
        if ev[0] == "error":
            return None, ERRORS.get(ev[1], "mã lỗi %d" % ev[1])
        new = ev[1]
        with self.cv:
            for s in triple:
                self.souls.pop(s["sn"], None)
            self.souls[new["sn"]] = new
        return new, None

    def draw(self, coin, n, timeout=10):
        """Rút hồn 1 hoặc 10 lần bằng xu vàng / xu 7 màu. Trả (dict kết quả, None) hoặc (None, lỗi).

        Kết quả: {"items": [(mã, sl)], "souls": [hồn mới], "coins": {"gold": n, "rainbow": n} (xu rơi ra)}."""
        with self.cv:
            self.events = [e for e in self.events if e[0] not in ("draw", "drawn", "mall", "mall_msg", "error")]
        self.send(0x42, 0x01, gacha_body(coin, n))
        sell = GACHA[(coin, int(n))][1]
        got = {}

        def ready():
            for e in list(self.events):
                if e[0] in ("draw", "mall_msg", "error") or (e[0] == "mall" and e[1][0] == sell):
                    got[e[0]] = e[1]
                    self.events.remove(e)
            return "draw" in got or "mall_msg" in got or "error" in got or ("mall" in got and got["mall"][1] != 1)

        self.wait(ready, timeout)
        if "mall_msg" in got:
            return None, MALL_ERRORS.get(got["mall_msg"], "shop báo lỗi %d" % got["mall_msg"])
        if "mall" in got and got["mall"][1] != 1:
            return None, "không đủ xu" if got["mall"][1] == 2 else "shop từ chối (mã %d)" % got["mall"][1]
        if "error" in got and "draw" not in got:     # pcap 15/12 14:05: S:120-255 [ff] + "ยระเป๋าวิญญาณเต็ม"
            return None, BAG_FULL if got["error"] == 0xFF else ERRORS.get(got["error"], "server báo lỗi %d" % got["error"])
        if "draw" not in got:
            return None, "không thấy server trả kết quả rút"
        items = got["draw"]
        self.wait(lambda: any(e[0] == "drawn" for e in self.events), 1.5)     # hồn mới (S:120-008) đi trước/sau
        souls = []
        with self.cv:
            for e in [e for e in self.events if e[0] == "drawn"]:
                souls.extend(e[1])
                self.events.remove(e)
        drop = {"gold": sum(q for i, q in items if i == COIN_GOLD), "rainbow": sum(q for i, q in items if i == COIN_RAINBOW)}
        return {"items": items, "souls": souls, "coins": drop}, None

    def set_lock(self, sn, lock=True, timeout=6):
        with self.cv:
            self.events = [e for e in self.events if e[0] not in ("lock", "error")]
        self.send(OP, 7, lock_body(lock, sn))
        ev = self._take_any(("lock", "error"), timeout)
        return ev is not None and ev[0] == "lock"


# ---------------------------------------------------------------- chạy ghép
def run_compound(client, qualities, rules, max_rounds=None, delay=0.8, stop=None, log=print, state=None):
    """Ghép tới khi hết bộ 3 / đủ max_rounds / stop.set(). Trả dict tổng kết."""
    st = {"rounds": 0, "up": 0, "used": {0: 0, 1: 0, 2: 0, 3: 0}, "made": [], "error": "", "reason": ""}
    if state is not None:
        state.update(st)
        st = state
    rare = st.setdefault("rare", [])
    qualities = sorted(set(int(q) for q in qualities))
    log("Ghép phẩm: %s" % ", ".join(QUALITY_NAMES[q] for q in qualities))
    while True:
        if stop is not None and stop.is_set():
            st["reason"] = "đã dừng"
            break
        if max_rounds and st["rounds"] >= max_rounds:
            st["reason"] = "đủ %d lần ghép" % max_rounds
            break
        if not client.alive:
            st["reason"] = "mất kết nối"
            break
        triple = pick_triple(client.bag(), qualities, rules)
        if not triple:
            st["reason"] = "hết bộ 3 hồn cùng phẩm có thể ghép"
            break
        q = triple[0]["quality"]
        new, err = client.compound(triple)
        if err:
            st["error"] = err
            st["reason"] = "server báo lỗi: " + err
            log("❌ " + err)
            break
        st["rounds"] += 1
        st["used"][q] += 3
        up = new["quality"] > q
        st["up"] += 1 if up else 0
        st["made"].append(to_json(new))
        log("%s %s + %s + %s → %s" % ("⬆️" if up else "•", soul_name(triple[0]["id"]),
                                     soul_name(triple[1]["id"]), soul_name(triple[2]["id"]), describe(new)))
        alert = rare_alert(new, rules, "ghép")
        if alert:
            rare.append(alert)
            log("🌟 HỒN HIẾM khi ghép: %s — %s" % (describe(new), alert["reason"]))
        reason = is_rare(new, rules)
        if (reason.startswith(("có skill", "đủ ", "hồn trong")) and not new.get("locked")
                and rules.get("auto_lock", True)):
            if client.set_lock(new["sn"], True):
                log("🔒 khoá %s (%s)" % (soul_name(new["id"]), reason))
        time.sleep(delay)
    log("Xong: %d lần ghép, %d lần lên phẩm — %s" % (st["rounds"], st["up"], st["reason"]))
    return st


def run_draw(client, coin, n, times, rules, delay=1.0, stop=None, log=print, state=None):
    """Rút hồn ``times`` lượt (mỗi lượt 1 hoặc 10 lần) bằng xu vàng / 7 màu. Báo hồn hiếm, tự khoá nếu bật."""
    st = state if state is not None else {}
    st.update({"draws": 0, "souls_got": 0, "coin_drop": {"gold": 0, "rainbow": 0}, "spent": 0,
               "by_quality": {0: 0, 1: 0, 2: 0, 3: 0}, "error": "", "reason": ""})
    rare = st.setdefault("rare", [])
    n = 10 if int(n) >= 10 else 1
    times = max(1, int(times or 1))
    if (coin, n) not in GACHA_VERIFIED:
        log("ℹ️ Rút %d lần bằng %s: gói tin suy từ bảng shop, chưa thấy trong file quay — nếu server từ chối thì "
            "quay giúp 1 lần rút này bằng PCAPdroid" % (n, COIN_NAMES[coin]))
    log("Rút hồn: %d lượt × %d lần bằng %s" % (times, n, COIN_NAMES[coin]))
    while True:
        if stop is not None and stop.is_set():
            st["reason"] = "đã dừng"
            break
        if st["draws"] >= times:
            st["reason"] = "đủ %d lượt rút" % times
            break
        if not client.alive:
            st["reason"] = "mất kết nối"
            break
        have = client.coins()
        if have.get("known") and have[coin] < n:
            st["reason"] = "hết %s (còn %d, cần %d)" % (COIN_NAMES[coin], have[coin], n)
            break
        res, err = client.draw(coin, n)
        if err == BAG_FULL:
            st["full"] = True
            st["reason"] = BAG_FULL + " — ghép bớt rồi rút tiếp (nút 🔁 Quay + ghép FULL làm tự động)"
            log("🎒 " + st["reason"])
            break
        if err:
            st["error"] = err
            st["reason"] = "server báo lỗi: " + err
            log("❌ " + err)
            break
        st["draws"] += 1
        st["spent"] += n
        st["souls_got"] += len(res["souls"])
        for k in ("gold", "rainbow"):
            st["coin_drop"][k] += res["coins"][k]
        for sl in res["souls"]:
            st["by_quality"][sl.get("quality", 0)] = st["by_quality"].get(sl.get("quality", 0), 0) + 1
        qs = ", ".join("%d %s" % (sum(1 for x in res["souls"] if x.get("quality") == q), QUALITY_NAMES[q])
                       for q in (3, 2, 1, 0) if any(x.get("quality") == q for x in res["souls"]))
        extra = []
        if res["coins"]["gold"]:
            extra.append("+%d xu vàng" % res["coins"]["gold"])
        if res["coins"]["rainbow"]:
            extra.append("+%d xu 7 màu" % res["coins"]["rainbow"])
        log("🎲 Lượt %d: %d hồn (%s)%s" % (st["draws"], len(res["souls"]), qs or "—",
                                          ("  ·  " + ", ".join(extra)) if extra else ""))
        for sl in res["souls"]:
            alert = rare_alert(sl, rules, "rút")
            if alert:
                rare.append(alert)
                log("🌟 HỒN HIẾM khi rút: %s — %s" % (describe(sl), alert["reason"]))
                if rules.get("auto_lock", True) and not sl.get("locked") and client.set_lock(sl["sn"], True):
                    log("🔒 khoá %s" % soul_name(sl["id"]))
        time.sleep(delay)
    log("Xong rút: %d lượt, %d hồn, xu rơi ra +%d vàng +%d 7 màu — %s"
        % (st["draws"], st["souls_got"], st["coin_drop"]["gold"], st["coin_drop"]["rainbow"], st["reason"]))
    return st


# ---------------------------------------------------------------- quay + ghép tự động
BAG_FULL = "túi hồn đầy (255 hồn)"
BAG_CAP = 255     # pcap 15/12: 255 hồn trong túi (không tính hồn đang mang) thì rút tiếp bị S:120-255


def bag_free(client, cap=BAG_CAP):
    return cap - sum(1 for s in client.bag() if not s.get("equip"))


def run_auto(client, coins, qualities, rules, cap=BAG_CAP, delay=0.8, stop=None, log=print, state=None):
    """Quay xu tới đầy túi hồn -> ghép tới khi hết bộ 3 -> quay tiếp ... tới khi hết xu (theo thứ tự ``coins``,
    vd ["gold", "rainbow"]) hoặc túi đầy mà không ghép thêm được."""
    st = state if state is not None else {}
    st.update({"cycles": 0, "draws": 0, "souls_got": 0, "rounds": 0, "up": 0, "spent": 0,
               "coin_drop": {"gold": 0, "rainbow": 0}, "error": "", "reason": ""})
    st.setdefault("rare", [])
    coins = [c for c in coins if c in COIN_NAMES] or ["gold"]
    log("🔁 Quay + ghép tự động: %s, túi tối đa %d hồn" % (" rồi ".join(COIN_NAMES[c] for c in coins), cap))

    def stopped():
        return stop is not None and stop.is_set()

    while not stopped():
        if not client.alive:
            st["reason"] = "mất kết nối"
            break
        have = client.coins()
        coin = next((c for c in coins if not have.get("known") or have.get(c, 0) >= 1), None)
        if coin is None:
            st["reason"] = "hết xu (%s)" % ", ".join("%s còn %d" % (COIN_NAMES[c].split(" (")[0], have.get(c, 0))
                                                     for c in coins)
            break
        st["cycles"] += 1
        # 1) quay tới khi túi đầy hoặc hết xu loại này
        drew = 0
        while not stopped() and client.alive:
            free = bag_free(client, cap)
            have = client.coins()
            left = have.get(coin, 0) if have.get("known") else 10
            n = 10 if free >= 10 and left >= 10 else 1
            if free < n or left < n:
                break
            sub = {"rare": st["rare"]}
            run_draw(client, coin, n, 1, rules, delay=delay, stop=stop, log=log, state=sub)
            if sub.get("full"):
                break
            if sub.get("error") or not sub.get("draws"):
                if sub.get("error"):
                    log("⚠️ quay dừng: %s (túi còn %d chỗ)" % (sub["error"], bag_free(client, cap)))
                break
            drew += 1
            st["draws"] += 1
            st["spent"] += sub.get("spent", 0)
            st["souls_got"] += sub.get("souls_got", 0)
            for k in ("gold", "rainbow"):
                st["coin_drop"][k] += sub["coin_drop"][k]
        if stopped():
            break
        # 2) ghép tới khi hết bộ 3
        sub = {"rare": st["rare"]}
        run_compound(client, qualities, rules, delay=delay, stop=stop, log=log, state=sub)
        st["rounds"] += sub.get("rounds", 0)
        st["up"] += sub.get("up", 0)
        if sub.get("error"):
            st["error"] = sub["error"]
            st["reason"] = "ghép lỗi: " + sub["error"]
            break
        log("🔁 Vòng %d: quay %d lượt, ghép %d lần, túi còn %d chỗ" % (st["cycles"], drew, sub.get("rounds", 0),
                                                                     bag_free(client, cap)))
        if drew == 0 and not sub.get("rounds"):
            have = client.coins()
            if have.get("known") and have.get(coin, 0) >= 1 and bag_free(client, cap) < 1:
                st["reason"] = "túi hồn đầy mà không còn bộ 3 nào ghép được (hồn giữ / khoá chiếm chỗ)"
            else:
                st["reason"] = "không quay / ghép thêm được"
            break
    if stopped() and not st["reason"]:
        st["reason"] = "đã dừng"
    log("Xong quay + ghép: %d vòng, %d lượt quay, %d hồn, %d lần ghép — %s"
        % (st["cycles"], st["draws"], st["souls_got"], st["rounds"], st["reason"]))
    return st


# ---------------------------------------------------------------- xuất / nhập danh sách giữ
EXPORT_FORMAT = "tsrealm-soul-keep"


def export_keep(keep_skills, keep_ids, protect_sn=(), extra=None):
    """Dict JSON để lưu ra file: mã + tên (để đọc được), mang sang máy khác nạp lại."""
    d = {"format": EXPORT_FORMAT, "version": 1, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
         "keep_skills": [{"id": k, "name": skill_name(k)} for k in sorted(set(keep_skills))],
         "keep_souls": [{"id": k, "name": soul_name(k)} for k in sorted(set(keep_ids))],
         "protect_sn": sorted(str(x) for x in protect_sn)}
    if extra:
        d["options"] = extra
    return d


def import_keep(data):
    """Đọc dict/chuỗi JSON đã xuất -> {"keep_skills": [mã], "keep_souls": [mã], "protect_sn": [int], "options": {}}."""
    if isinstance(data, (str, bytes)):
        data = json.loads(data)
    if not isinstance(data, dict) or data.get("format") != EXPORT_FORMAT:
        raise ValueError("không phải file danh sách giữ hồn của app")

    def ids(key):
        out = []
        for x in data.get(key) or []:
            v = x.get("id") if isinstance(x, dict) else x
            try:
                out.append(int(v))
            except (TypeError, ValueError):
                pass
        return out

    sns = []
    for x in data.get("protect_sn") or []:
        try:
            sns.append(int(x))
        except (TypeError, ValueError):
            pass
    return {"keep_skills": ids("keep_skills"), "keep_souls": ids("keep_souls"), "protect_sn": sns,
            "options": data.get("options") or {}}


def _ints(text):
    out = set()
    for t in str(text or "").replace(";", ",").split(","):
        t = t.strip()
        if t.isdigit():
            out.add(int(t))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="TS Legend: túi hồn / ghép hồn")
    ap.add_argument("--user", required=True)
    ap.add_argument("--list", action="store_true", help="in bộ sưu tập rồi thoát")
    ap.add_argument("--compound", default="", help="phẩm chất cần ghép, vd 0,1 (0 trắng 1 lục 2 lam 3 tím)")
    ap.add_argument("--max", type=int, default=0, help="số lần ghép tối đa")
    ap.add_argument("--keep-skills", default="", help="mã skill hiếm cần giữ, vd 11025,11026")
    ap.add_argument("--keep-ids", default="", help="mã hồn cần giữ, vd 59577,59580")
    a = ap.parse_args(argv)
    pw = os.environ.get("TSL_PASS") or getpass.getpass("Mật khẩu TS Legend: ")
    c = SoulClient()
    c.connect(a.user, pw)
    rules = {"protect_skills": _ints(a.keep_skills), "protect_ids": _ints(a.keep_ids), "full_slots": True,
             "keep_purple": 3 not in _ints(a.compound)}
    for s in collection(c.bag()):
        k = is_rare(s, rules)
        print(describe(s) + (("  [giữ: %s]" % k) if k else ""))
    if a.compound and not a.list:
        run_compound(c, _ints(a.compound), rules, max_rounds=a.max or None)
    c.close()


if __name__ == "__main__":
    sys.exit(main())
