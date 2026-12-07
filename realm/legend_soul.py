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

from .legend_lohk import HOST, PORT, frame, login_packet, split_frames

OP = 0x78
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


def compound_body(sns):
    return struct.pack("<3q", *sns)


def lock_body(lock, sn):
    return struct.pack("<Bq", 1 if lock else 0, sn)


# ---------------------------------------------------------------- luật chọn
def is_rare(s, rules):
    """Lý do giữ hồn (chuỗi) hoặc "" nếu được phép ghép.

    rules: {"protect_sn": set, "protect_ids": set (mã hồn), "protect_skills": set (mã skill),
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
    ks = {k["id"] for k in s.get("skills", ())}
    hit = ks & set(rules.get("protect_skills", ()))
    if hit:
        return "có skill hiếm: " + ", ".join(skill_name(k) for k in sorted(hit))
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
class SoulClient:
    def __init__(self, host=HOST, port=PORT, log=print):
        self.host, self.port, self.log = host, port, log
        self.sock = None
        self.buf = bytearray()
        self.souls = {}           # sn -> soul (túi + đang mang)
        self.got_bag = False
        self.cv = threading.Condition()
        self.events = []
        self.alive = False

    def connect(self, account, password, timeout=15):
        self.sock = socket.create_connection((self.host, self.port), timeout=timeout)
        self.sock.settimeout(1.0)
        self.alive = True
        threading.Thread(target=self._reader, daemon=True).start()
        self.sock.sendall(login_packet(account, password))
        if not self.wait(lambda: self.got_bag, timeout):
            raise RuntimeError("không nhận được túi hồn sau đăng nhập (sai tài khoản/mật khẩu, hoặc "
                               "server chưa gửi S:120-008 — cần capture để kiểm tra)")
        self.send(0x0C, 0x01)
        self.send(0x01, 0x10)
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def close(self):
        self.alive = False
        try:
            self.sock and self.sock.close()
        except OSError:
            pass

    def send(self, op, sub, body=b""):
        self.sock.sendall(frame(op, sub, body))

    def _heartbeat(self):
        while self.alive:
            time.sleep(5)
            try:
                self.send(0x0A, 0x00)
            except OSError:
                self.alive = False

    def _reader(self):
        while self.alive:
            try:
                data = self.sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                break
            self.buf += bytes(b ^ 0xAD for b in data)
            for pkt in split_frames(self.buf):
                try:
                    self.on_packet(pkt)
                except Exception as e:              # gói lạ không được làm chết luồng đọc
                    self.log("⚠️ lỗi đọc gói %02x-%02x: %s" % (pkt[6], pkt[7], e))
        self.alive = False
        with self.cv:
            self.cv.notify_all()

    def on_packet(self, pkt):
        if len(pkt) < 9 or pkt[6] != OP:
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

    def wait(self, cond, timeout):
        end = time.time() + timeout
        with self.cv:
            while not cond():
                left = end - time.time()
                if left <= 0 or not self.alive:
                    return cond()
                self.cv.wait(min(left, 0.5))
            return True

    def _take(self, kinds, timeout):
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
        ev = self._take(("compound", "error"), timeout)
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

    def set_lock(self, sn, lock=True, timeout=6):
        with self.cv:
            self.events = [e for e in self.events if e[0] not in ("lock", "error")]
        self.send(OP, 7, lock_body(lock, sn))
        ev = self._take(("lock", "error"), timeout)
        return ev is not None and ev[0] == "lock"


# ---------------------------------------------------------------- chạy ghép
def run_compound(client, qualities, rules, max_rounds=None, delay=0.8, stop=None, log=print, state=None):
    """Ghép tới khi hết bộ 3 / đủ max_rounds / stop.set(). Trả dict tổng kết."""
    st = {"rounds": 0, "up": 0, "used": {0: 0, 1: 0, 2: 0, 3: 0}, "made": [], "error": "", "reason": ""}
    if state is not None:
        state.update(st)
        st = state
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
        reason = is_rare(new, rules)
        if (reason.startswith(("có skill", "đủ ", "hồn trong")) and not new.get("locked")
                and rules.get("auto_lock", True)):
            if client.set_lock(new["sn"], True):
                log("🔒 khoá %s (%s)" % (soul_name(new["id"]), reason))
        time.sleep(delay)
    log("Xong: %d lần ghép, %d lần lên phẩm — %s" % (st["rounds"], st["up"], st["reason"]))
    return st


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
