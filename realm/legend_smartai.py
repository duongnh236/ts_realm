"""TS Legend: "AUTO thông minh" — tự chọn skill cho nhân vật + võ tướng trong trận, ở mức gói tin.

Bản Python của tsr_smartai.lua (commit e6f6008, chạy trong client H5 cũ), giờ đọc thẳng gói trận của server:

  * S:0b-fa (011-250) ``u8 địa hình, u16 sự kiện`` + n x RoleAppear; S:0b-05 (011-005) thêm người vào trận.
    RoleAppear (FightField.RoleAppear): u8 warType, u8 kind, i64 roleId, u16 mapNpcIdx, i64 masterId, u8 cột,
    u8 hàng, u32 maxHp, maxSp, hp, sp, u16 lv, u8 upgradeLv, u8 hệ; kind 1/2/9/28 (người) thêm dữ liệu ngoại hình
    (FightManager.ReciveFightAppearenceData), kind 4/29 (võ tướng) thêm L(1) + tên. Quái: roleId = mã NPC.
  * S:34-01 (052-001) bắt đầu đếm giờ lượt -> mỗi đơn vị của mình gửi C:32-01 (050-001)
    ``cột, hàng, cột đích, hàng đích, u16 skill, u8, u8``.
  * S:32-01 (050-001) kết quả: n x {u16 độ dài, cột, hàng, u16 skill, u8 sân, u8 số đích,
    số đích x {cột, hàng, kq, động tác, u8 n, n x {u8 thuộc tính, u32 giá trị, u8 dấu (0 +, 1 -)}}}.
    Thuộc tính (EAttribute): 25 HP, 26 SP, 205/206 HP/SP tối đa, 221 phong ấn, 222 biến hoá, 223 suy yếu, 225 cường.
  * S:33-01 (051-001) ``u8 hồi sinh`` + n x {cột, hàng, u8 thuộc tính, i32 giá trị} (đặt thẳng giá trị).
  * S:35-01 (053-001) hết trạng thái: n x {cột, hàng, u8 loại 1..5, u16 skill}; S:35-03 bị đánh bay;
    S:35-07 đổi ô; S:35-0e biến hình ``cột, hàng, u16 NPC`` (rồng ở 12939); S:0b-01 rời trận; S:0b-00 hết trận.
  * Skill nhân vật: S:08-0d (008-013) ``u8 hệ, u16 điểm, u16 n, n x {u16 skill, u8 cấp}``.
  * Võ tướng mang theo: S:0f-08 (015-008) -> cấp 3 skill (Role.FollowNpcAppear); danh sách skill theo mã NPC lấy
    từ Npc_C.dat (realm/legend_battle_db.json, sinh bởi scripts/gen_legend_battle_db.py).

Ưu tiên (giống bản Lua): hồi sinh > hồi máu (nhóm khi >= 2 người thấp máu) > giải trạng thái > phá phản đòn /
kết giới của địch > khống chế (khi đáng: boss hoặc nhiều quái) > khiên / buff (trận khó) > đánh: AoE khi trúng
>= 3 con, còn <= 2 con thì dồn skill mạnh nhất vào con ít máu. Tôn trọng SP. Lỗi gì cũng quay về đánh thường.
"""
from __future__ import annotations

import json
import os
import random
import struct
import threading
import time

ATTACK = 10000          # Đấu Vật (đánh thường, 0 SP)
DEFEND = 17001          # phòng thủ
HP, SP, MAXHP, MAXSP = 25, 26, 205, 206
def _hpsp(s):
    """Hồi HP + SP ngay (Skill_C w=14: Cam Lâm, Thanh Lưu, Miêu Thủy, Quang Tuyền Quán Chú). Pcap 15–16/12: 1 lần
    dùng S:32-01 cộng HP (+ SP) cho CẢ phe mình cùng lúc, không hồi theo lượt."""
    return bool(s) and s.get("w") == 14


def _team_heal(s):
    return bool(s) and (_hpsp(s) or s.get("n", 1) >= 3)


def _slot(s):
    """Ô hiệu ứng của skill hỗ trợ trên đích: khiên / kính (biến hoá 222), cường (225)."""
    return "vary" if (s.get("shield") or s.get("guard")) else "strong"


def _category(sid):
    try:
        from .legend_rules import category
        return category(sid)
    except Exception:
        s = skill(sid) or {}
        return "power" if s.get("atk") else "support"


def _short(u):
    """Tên ngắn của đơn vị cho log lý do."""
    n = getattr(u, "name", "") or ("NV" if getattr(u, "main", False) else "")
    if not n and getattr(u, "npc", 0):
        d = npc_info(u.npc)
        n = d[4] if d and len(d) > 4 and d[4] else ""
    return (n[:12] if n else "ô %s" % (getattr(u, "pos", ""),))


def _why_hp(u):
    return "hồi·%s HP %d%%" % (_short(u), round(u.pct * 100))


def _why_sp(u):
    return "hồi SP·%s %d%%" % (_short(u), round(u.sp * 100.0 / (u.maxsp or 1)))


def _pct(v, d):
    try:
        return max(5, min(100, int(v if v is not None else d))) / 100.0
    except (TypeError, ValueError):
        return d / 100.0


RULE_NAME = {"power": "Sức Mạnh", "effect": "Hiệu Ứng", "support": "Hỗ Trợ", "pick": "Skill chọn", "smart": "Tự động"}
SEAL, VARY, FAINT, SPEC, STRONG = 221, 222, 223, 224, 225
STATUS_ATTR = {SEAL: "seal", VARY: "vary", FAINT: "faint", SPEC: "spec", STRONG: "strong"}
STATUS_KIND = {1: "seal", 2: "vary", 3: "faint", 4: "spec", 5: "strong"}
PEOPLE = (1, 2, 9, 28)            # EHuman: Player, Players, Divide, AutomanualPlayer
PETS = (4, 29)                    # FollowNpc, AutomanualNpc
BOSS_KINDS = (21, 22, 23, 24)     # WorldBoss..WorldBoss4
HARD = {1, 2, 3, 5, 6, 7}         # băng, lốc, cây, choáng, ngủ, chấn nhiếp: không hành động được
UNTARGETABLE = {1, 2}             # đóng băng / bị thổi bay
SOFT_BAD = {173, 174, 185}        # hỗn loạn, phản bội, khiêu khích
REFLECT = {103, 110, 112, 118}
BARRIER = {101, 117}
# Skill triệu hồi -> đồ phải đeo ở ô Đặc thù; không đeo thì game báo "Không thể sử dụng kỹ năng này" và không gửi lệnh
# (client Lua FightField.SetConSkill, Item.CheckSummonEquip). Bạch Hổ của Trụ Vương 25-26/12: 18 lần không lần nào được
SUMMON = {10016: (23086, 23135), 11016: (23087, 23136), 12016: (23088, 23137), 13015: (23089, 23138),
          22011: (23361, 23367), 23011: (23362, 23368)}
BEATS = {1: 2, 2: 3, 3: 4, 4: 1, 7: 8, 8: 7}     # Địa > Thủy > Hỏa > Phong > Địa; Quang <-> Ám

CONFIG = {
    "heal_hp": 0.45, "heal_main_hp": 0.55, "group_heal_n": 2, "group_heal_hp": 0.65,
    "revive": True, "cleanse": True, "dispel": True, "buffs": True, "control": True,
    "aoe_min": 3, "finish_max_enemies": 2, "skip_untargetable": True, "cc_max_fail": 3,
    "sp_reserve": 0, "element_bonus": 1.3,
    "extra_bonus": 1.1,           # skill vũ khí chuyên dụng: hơi ưu tiên khi ngang dame (hồn: không cộng)
    "keep_heal_below": 0.6,       # chỉ chừa SP hồi máu khi phe mình có người dưới mức máu này
    "keep_heal_sp": True,         # có skill hồi máu / hồi sinh thì skill khác phải chừa đủ SP cho nó
    # Chia dame trong lượt (như combat_rules.spread của TS Realm): đơn vị sau của mình biết dame đơn vị trước đã
    # "hẹn" vào con nào, không đánh dồn vào con đã đủ chết; con hạ được hẳn bằng đòn này thì được cộng thêm.
    "spread_damage": True, "finish_bonus": 0.5,
    # Trận dễ: dame cả đội đo được (dmg_learn) hạ hết địch trong chừng ấy lượt, không boss, không con nào nguy hiểm
    # quá easy_max_threat -> bỏ bước khống chế / buff, đánh luôn. Chưa đo đủ dame thì giữ thứ tự cũ.
    "easy_skip": True, "easy_turns": 1.5, "easy_max_threat": 4.5,
}

_DB = None

# ---------------------------------------------------------------- nhớ dame đo thật giữa các lần chạy
# dmg_learn (Fighter._learn) trước chỉ nằm trong bộ nhớ: mở lại bot là đo lại từ đầu, chia dame / trận dễ phải
# chờ vài trận mới có tác dụng. Giờ lưu ra <runtime>/legend_dmg_learn.json theo từng nhân vật (roleId), nạp lại lúc
# vào trận đầu, ghi lại sau mỗi trận.
LEARN_FILE = "legend_dmg_learn.json"
LEARN_CAP = 40          # quá chừng ấy lần đo thì giảm nửa (giữ tỉ lệ): số đo theo kịp đồ / cấp mới
_LEARN_LOCK = threading.Lock()


def learn_path():
    try:
        from . import android_api
        d = android_api._SETTINGS.get("runtime_dir")
    except Exception:
        d = None
    return os.path.join(d or os.environ.get("TS_REALM_RUNTIME") or "runtime", LEARN_FILE)


def _key_str(k):
    return "|".join(str(x) for x in k)


def _key_from(s):
    out = []
    for i, x in enumerate(s.split("|")):
        out.append(int(x) if i < 2 and x.lstrip("-").isdigit() else x)
    return tuple(out)


def _read_learn(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def load_learn(player_id, path=None):
    """Số đo dame đã lưu của nhân vật ``player_id`` -> {(đơn vị, skill[, loại trận]): [số lần, dame, số mục tiêu]}."""
    rows = _read_learn(path or learn_path()).get(str(player_id)) or {}
    out = {}
    for k, v in rows.items():
        try:
            n, dmg, hits = (float(x) for x in v)
            if n > 0 and hits > 0 and dmg >= 0:
                out[_key_from(k)] = [n, dmg, hits]
        except (TypeError, ValueError):
            continue
    return out


def save_learn(player_id, learn, path=None):
    """Ghi số đo của ``player_id`` (giữ nguyên nhân vật khác trong file). Ghi file tạm rồi đổi tên: tắt ngang
    không hỏng file."""
    if player_id is None or not learn:
        return False
    path = path or learn_path()
    with _LEARN_LOCK:
        d = _read_learn(path)
        d[str(player_id)] = {_key_str(k): [round(v[0], 2), round(v[1], 1), round(v[2], 2)] for k, v in learn.items()}
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, path)
            return True
        except OSError:
            return False


def db():
    global _DB
    if _DB is None:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "legend_battle_db.json")
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        _DB = {"skills": {int(k): v for k, v in raw["skills"].items()},
               "npcs": {int(k): v for k, v in raw["npcs"].items()}}
    return _DB


def skill(sid):
    return db()["skills"].get(int(sid or 0))


def skill_name(sid):
    s = skill(sid)
    return s["name"] if s else str(sid)


def npc_info(nid):
    """[hệ, độ hiếm, cấp, [skill…]] hoặc None."""
    return db()["npcs"].get(int(nid or 0))


# ---------------------------------------------------------------- giải gói
class Unit:
    __slots__ = ("col", "row", "kind", "rid", "master", "hp", "maxhp", "sp", "maxsp", "lv", "el", "name",
                 "seal", "vary", "faint", "spec", "strong", "mine", "main", "ally", "threat", "bad", "st_at",
                 "dealer")

    def __init__(self, **kw):
        self.seal = self.vary = self.faint = self.spec = self.strong = 0
        self.mine = self.main = self.ally = self.dealer = False
        self.threat = 1.0
        self.bad = 0
        self.st_at = {}                 # thuộc tính trạng thái -> lượt dính (để tự hết nếu sót S:35-01)
        self.name = ""
        for k, v in kw.items():
            setattr(self, k, v)

    @property
    def pos(self):
        return (self.col, self.row)

    @property
    def alive(self):
        return self.hp > 0

    @property
    def pct(self):
        return self.hp / float(self.maxhp or max(self.hp, 1))

    @property
    def npc(self):
        return self.rid if self.kind not in PEOPLE else 0

    def __repr__(self):
        return "<%s %s hp %d/%d sp %d%s>" % ("NV" if self.main else self.npc or self.rid, self.pos, self.hp,
                                             self.maxhp, self.sp, " mine" if self.mine else "")


def parse_roles(b, off=0):
    """Chuỗi RoleAppear từ ``off`` -> [Unit]. Dừng ở bản ghi hỏng (trả những gì đọc được)."""
    out = []
    o = off
    while len(b) - o >= 40:
        try:
            war, kind, rid, _midx, master, col, row = struct.unpack_from("<BBqHqBB", b, o)
            maxhp, maxsp, hp, sp = struct.unpack_from("<IIII", b, o + 22)
            lv, _up, el = struct.unpack_from("<HBB", b, o + 38)
            o += 42
            name = ""
            if kind in PEOPLE:
                n = b[o]
                name = bytes(b[o + 1:o + 1 + n]).decode("utf-8", "replace")
                o += 1 + n + 1 + 1 + 1 + 1 + 4 + 2 + 3 + 8 + 2 + 1 + 1 + 1 + 1     # … career
                eq = b[o]
                o += 1 + 2 * eq
                of = b[o]
                o += 1 + 2 * of + 1 + 4                                        # outfit, teamState, orgId
            elif kind in PETS:
                n = b[o]
                name = bytes(b[o + 1:o + 1 + n]).decode("utf-8", "replace")
                o += 1 + n
            if o > len(b):
                break
        except (struct.error, IndexError):
            break
        if col == 255 or row == 255:
            continue
        out.append(Unit(col=col, row=row, kind=kind, rid=rid, master=master, hp=hp, maxhp=maxhp, sp=sp,
                        maxsp=maxsp, lv=lv, el=el, name=name))
    return out


def parse_actions(b):
    """S:32-01 -> [(cột, hàng, skill, [(cột, hàng, kq, [(thuộc tính, giá trị có dấu)])])]."""
    out = []
    o = 0
    while len(b) - o >= 8:
        ln = struct.unpack_from("<H", b, o)[0]
        end = o + 2 + ln if ln else len(b)
        try:
            sc, sr, sk, _area, n = struct.unpack_from("<BBHBB", b, o + 2)
            p = o + 8
            tg = []
            for _ in range(n):
                dc, dr, res, _act, m = struct.unpack_from("<BBBBB", b, p)
                p += 5
                attrs = []
                for _ in range(m):
                    k, v, sign = struct.unpack_from("<BIB", b, p)
                    p += 6
                    attrs.append((k, -v if sign == 1 else v))
                tg.append((dc, dr, res, attrs))
        except struct.error:
            break
        out.append((sc, sr, sk, tg))
        o = end if ln and end > o else p
    return out


def parse_player_skills(b):
    """S:08-0d -> {skill: cấp}. Capture 09/12: ``u8 hệ, u16 điểm, u16 n, n x {u16 skill, u8 cấp}`` (bản cũ đọc n là
    u8 nên lệch 1 byte -> nhân vật không có skill nào); vẫn nhận dạng ``u8 n`` nếu độ dài khớp."""
    if len(b) < 4:
        return None
    n, start = b[3], 4
    if len(b) >= 5:
        n16 = b[3] | (b[4] << 8)
        if len(b) == 5 + 3 * n16 or (len(b) >= 5 + 3 * n16 and len(b) != 4 + 3 * b[3]):
            n, start = n16, 5
    out = {}
    for i in range(n):
        if len(b) < start + 3 * i + 3:
            break
        sid, lv = struct.unpack_from("<HB", b, start + 3 * i)
        out[sid] = lv
    return out


THING = 35          # ThingData (Logic/Item.lua)
EQUIPS = 6
HAND_SLOT = 3       # EItemFitType.Equip_Hand: ô trang bị thứ 3 = vũ khí


def _equip_blocks():
    """Độ dài có thể của khối 6 ô trang bị trong S:0f-08. Client H5 cũ: 6 x ThingData 35 byte = 210. Server TS
    Legend hiện tại (capture 10/12): ô trống 14 byte, ô có đồ 56 byte (ThingData nằm từ byte 35 của ô... khớp
    Id / số lượng / cấp cường hoá) -> 84 + 42 x số ô có đồ. Đúng cho mọi capture tới 23/12: 6 x 35 + 21 cho mỗi món
    Thần Trang (kind 90) = 210 + 21k -> thử trước."""
    out = [THING * EQUIPS + 21 * k for k in range(EQUIPS + 1)]
    out += [L for L in (14 * EQUIPS + 42 * k for k in range(EQUIPS + 1)) if L not in out]
    return out


def _find_weapon(blk):
    """Vũ khí chuyên dụng trong khối trang bị: u16 mã có trong bảng vũ khí + số lượng u32 = 1 -> (mã, cấp cường hoá)."""
    try:
        from .weapon_skills import WEAPON_SKILLS
    except Exception:
        WEAPON_SKILLS = {}
    for i in range(0, max(0, len(blk) - 19)):
        iid = blk[i] | (blk[i + 1] << 8)
        if iid in WEAPON_SKILLS and struct.unpack_from("<I", blk, i + 2)[0] == 1:
            return iid, blk[i + 18]
    if len(blk) == THING * EQUIPS:                       # bố cục cũ: ô 3 = vũ khí
        h = THING * (HAND_SLOT - 1)
        return struct.unpack_from("<H", blk, h)[0], blk[h + 18]
    return 0, 0


def _pet_head(b, o):
    """Đầu bản ghi võ tướng tại ``o`` hợp lệ? (ô 1..20 + mã NPC có trong bảng)."""
    if o + 3 > len(b):
        return False
    slot, nid = struct.unpack_from("<BH", b, o)
    return 1 <= slot <= 20 and bool(npc_info(nid))


def _pet_head_full(b, o):
    """Như _pet_head + độ dài tên hợp lý (tránh trùng nhầm mã đồ trong khối trang bị). KHÔNG chặn trần cấp:
    22/12 võ tướng lên cấp 251, chỗ này đòi <= 250 nên bỏ mất 3/4 võ tướng (tủ đồ, gọi võ tướng, skill vũ khí)."""
    if not _pet_head(b, o):
        return False
    q = o + 3 + 4 + 1 + 4 + 2 + 12 + 1 + 1 + 1 + 2
    if not (q < len(b) and b[q] <= 48 and q + 1 + b[q] + 3 <= len(b)):
        return False
    lvs = b[q + 1 + b[q]:q + 1 + b[q] + 3]
    return 1 <= max(lvs) and max(lvs) <= 20              # cấp 3 skill: con thật luôn có skill cấp >= 1


def _pet_rec(b, o):
    """Phần đầu bản ghi võ tướng tại ``o`` -> (slot, nid, lv, name, lvs, q = đầu khối trang bị)."""
    slot, nid = struct.unpack_from("<BH", b, o)
    lv = b[o + 3 + 4]
    q = o + 3 + 4 + 1 + 4 + 2 + 12 + 1 + 1 + 1 + 2   # exp, lv, hp, sp, 6 chỉ số, chết, trung thành, lớn, điểm
    ln = b[q]
    name = bytes(b[q + 1:q + 1 + ln]).decode("utf-8", "replace")
    q += 1 + ln
    lvs = list(b[q:q + 3])
    if len(lvs) < 3:
        raise IndexError
    return slot, nid, lv, name, lvs, q + 3


def parse_pets(b):
    """S:0f-08 -> [{"slot", "npc", "lv", "name", "skill_lv": [3], "special", "upgrade", "weapon", "weapon_lv", "soul"}]
    (Role.FollowNpcAppear). Khối trang bị dài thay đổi (ô trống / có đồ / có ngọc: 84 + 42k, 210, cả 252, 273 ở
    capture 11/12), nên tìm cách cắt sao cho MỌI bản ghi sau đều có đầu hợp lệ và vừa hết gói: thử các độ dài quen
    trước rồi tới mọi độ dài, quay lui khi bản ghi sau không khớp (tránh nhận nhầm mã đồ trong khối thành võ tướng)."""
    if not b:
        return []
    n = b[0]
    memo = {}

    def lens(q):
        seen = set()
        for L in _equip_blocks():
            seen.add(L)
            yield L
        for L in range(14 * EQUIPS, len(b) - q - 9 + 1):
            if L not in seen:
                yield L

    def chain(o, k):
        """Cắt bản ghi thứ k.. từ ``o`` -> list hoặc None."""
        if k == n:
            return [] if o == len(b) else None
        key = (o, k)
        if key in memo:
            return memo[key]
        memo[key] = None
        if not (_pet_head_full(b, o) if k else _pet_head(b, o)):
            return None
        try:
            slot, nid, lv, name, lvs, q = _pet_rec(b, o)
        except (struct.error, IndexError):
            return None
        for L in lens(q):
            end = q + L + 9
            if end > len(b):
                continue
            if k < n - 1 and not _pet_head_full(b, end):
                continue
            if k == n - 1 and end != len(b):
                continue
            rest = chain(end, k + 1)
            if rest is None:
                continue
            blk = bytes(b[q:q + L])
            weapon, wlv = _find_weapon(blk)
            t = q + L
            rec = {"slot": slot, "npc": nid, "lv": lv, "name": name, "skill_lv": lvs, "special": bool(b[t + 1]),
                   "upgrade": b[t + 8], "weapon": weapon, "weapon_lv": wlv,
                   "soul": struct.unpack_from("<I", b, t + 2)[0], "equip_raw": blk}
            memo[key] = [rec] + rest
            return memo[key]
        return None

    full = chain(1, 0)
    if full is not None:
        return full
    # không cắt khớp hết (gói lạ): lấy dần từng con như trước, dừng ở con đầu tiên không chắc
    out, o = [], 1
    for k in range(n):
        if not _pet_head(b, o):
            break
        try:
            slot, nid, lv, name, lvs, q = _pet_rec(b, o)
        except (struct.error, IndexError):
            break
        L = next((L for L in lens(q) if q + L + 9 <= len(b) and
                  (k == n - 1 or _pet_head_full(b, q + L + 9))), None)
        if L is None:
            break
        weapon, wlv = _find_weapon(bytes(b[q:q + L]))
        t = q + L
        out.append({"slot": slot, "npc": nid, "lv": lv, "name": name, "skill_lv": lvs, "special": bool(b[t + 1]),
                    "upgrade": b[t + 8], "weapon": weapon, "weapon_lv": wlv,
                    "soul": struct.unpack_from("<I", b, t + 2)[0], "equip_raw": bytes(b[q:q + L])})
        o = t + 9
    return out


def pet_skills(nid, info=None):
    """Skill dùng được của võ tướng ``nid`` (theo bảng NPC + cấp skill đã học nếu biết)."""
    d = npc_info(nid)
    if not d:
        return []
    base = d[3]
    out = []
    if info:
        lvs = info.get("skill_lv") or [1, 1, 1]
        out = [s for s, lv in zip(base[:3], lvs) if s and lv]
        extra = base[3:]
        if extra and info.get("special"):
            out.append(extra[0])
        if len(extra) > 1 and info.get("upgrade"):
            out.append(extra[1])
    else:
        out = list(base)
    return [s for s in out if skill(s)]


def _base_name(n):
    import re
    return re.sub(r"\s*(rb\s*\d+|\(.*?\))\s*$", "", str(n or ""), flags=re.I).strip().casefold()


def weapon_skill(nid, info):
    """Skill vũ khí chuyên dụng (專武技) của võ tướng ``nid`` như UISkillPick.SetNpcSkills: vũ khí ở ô 3 là vũ khí
    chuyên dụng của đúng võ tướng này (Item.spare3 = võ tướng gốc) -> skill theo cấp cường hoá. Bảng vũ khí ->
    (cấp tối thiểu, skill) + chủ vũ khí lấy từ realm/weapon_skills.py (dữ liệu ExclusiveWeapon_C cùng dòng game;
    bản web data-vi của TS Legend để trống bảng này). Chủ vũ khí so bằng mã hoặc tên gốc (bỏ "rbN")."""
    if not info or not info.get("weapon"):
        return None
    try:
        from .weapon_skills import WEAPON_OWNER, WEAPON_SKILLS
    except Exception:
        return None
    tiers = WEAPON_SKILLS.get(info["weapon"])
    if not tiers:
        return None
    lv = info.get("weapon_lv") or 0
    sid = None
    for need, sk in tiers:
        if lv >= need:
            sid = sk
    if not sid:
        return None
    owner = WEAPON_OWNER.get(info["weapon"])
    if owner and owner != nid:
        on, mn = npc_info(owner), npc_info(nid)
        on = on[4] if on and len(on) > 4 else None
        mn = mn[4] if mn and len(mn) > 4 else None
        if on and mn and _base_name(on) != _base_name(mn):
            return None                                  # vũ khí của võ tướng khác: không có skill
    return sid


def controllable(u):
    """Game có hỏi lệnh đơn vị này không (FightField.CheckCanAct): bị khoá cứng (ô 221 mã 1-100) hay hỗn loạn / phản bội /
    khiêu khích thì game nhảy thẳng sang con kế."""
    return u.alive and not 1 <= u.seal <= 100 and u.faint not in SOFT_BAD


def has_summon(sid, info=None, worn=None):
    """Đang đeo đồ cần cho skill triệu hồi ``sid``? ``info``: võ tướng (S:0f-08); ``worn``: đồ nhân vật {vị trí: món}. Chưa
    biết đồ thì coi như có."""
    need = SUMMON.get(sid)
    if not need:
        return True
    if info is not None:
        b = info.get("equip_raw") or b""
        return not b or any(struct.unpack_from("<HI", b, i) in ((n, 1) for n in need) for i in range(len(b) - 5))
    return not worn or any(it.get("id") in need for it in worn.values())


def soul_skills(nid, souls):
    """Skill hồn (Soul.AppendSoulSkills): hồn đang gắn cho võ tướng ``nid`` (rSoul.equipId = mã võ tướng) -> tối đa
    4 skill. ``souls``: dict sn -> hồn của legend_soul (S:120-008)."""
    out = []
    if not nid:                          # equip 0 = hồn chưa gắn cho ai
        return out
    for so in list((souls or {}).values()):
        if so.get("equip") == nid:
            out += [k["id"] for k in so.get("skills", ()) if k.get("id")]
    return out


def _revives(s, sid):
    if s.get("revive"):
        return True
    try:
        from .legend_rules import is_revive
        return is_revive(sid)
    except Exception:
        return False


def _care_kinds(sid):
    """Loại lo đội của skill: "revive" (hồi sinh), "hp" (hồi máu), "sp" (hồi SP)."""
    s = skill(sid) or {}
    out = set()
    if _revives(s, sid):
        out.add("revive")
    if s.get("heal") or _hpsp(s):
        out.add("hp")
    if s.get("sprec") or _hpsp(s):
        out.add("sp")
    return out


def ticked(rule):
    """Mọi skill người dùng đã tick trong rule (ô "skills" + mọi ô của "sel")."""
    rule = rule or {}
    out = set(rule.get("skills") or [])
    for v in (rule.get("sel") or {}).values():
        if isinstance(v, (list, tuple, set)):
            out.update(v)
    return out


def care_pool(sks, rule, kind):
    """Skill dùng để lo ``kind`` (revive / hp / sp): đã tick skill nào loại đó thì CHỈ dùng skill đã tick của loại
    đó (skill loại khác giữ nguyên); chưa tick skill nào loại đó thì mọi skill như cũ."""
    t = ticked(rule)
    if not any(kind in _care_kinds(x) for x in t):
        return list(sks)
    return [x for x in sks if kind not in _care_kinds(x) or x in t]


# ---------------------------------------------------------------- vùng đánh
def cells_for(area, c, r):
    oc = c + 1 if c % 2 == 0 else c - 1
    t = []

    def add(cc, rr):
        if 0 <= rr <= 4:
            t.append((cc, rr))
    if area == 2:
        add(c, r), add(oc, r)
    elif area == 3:
        add(c, r - 1), add(c, r), add(c, r + 1)
    elif area == 4:
        add(c, r - 2), add(c, r), add(c, r + 2)
    elif area == 5:
        add(c, r - 1), add(c, r), add(c, r + 1), add(oc, r)
    elif area == 6:
        for k in (-1, 0, 1):
            add(c, r + k), add(oc, r + k)
    elif area == 7:
        for k in range(5):
            add(c, k)
    elif area >= 8:
        for k in range(5):
            add(c, k), add(oc, k)
    else:
        add(c, r)
    return t


def side_of(col):
    return 0 if col <= 1 else 1


# ---------------------------------------------------------------- AI
class SmartAI:
    """Quyết định 1 hành động cho 1 đơn vị. Không gửi gì — ``Fighter`` lo phần gửi."""

    def __init__(self, config=None):
        self.cfg = dict(CONFIG)
        self.cfg.update(config or {})
        self.team = {}                 # ngưỡng chung cả đội (rules["_team"]): auto, hp, mp
        self.raw = None                # hàm(đơn vị, skill, bump) -> (số lần, dame / mục tiêu) đo thật, hoặc None
        self.potion = None             # hàm("hp"|"sp", thiếu) -> (mã đồ, tên, lượng hồi) thuốc trong túi, hoặc None
        self.can = {"hp": True, "sp": True}   # lượt này đội có đơn vị dùng được skill hồi máu / hồi SP không
        self.reset()

    def reset(self):
        self.extra = set()             # skill vũ khí chuyên dụng của đơn vị đang tính (Fighter đặt trước decide)
        self.learned = None            # hàm(đơn vị, skill) -> dame thật / mục tiêu so với đánh thường, hoặc None
        self.debuffed = {}             # ô địch -> lượt đã gây hiệu ứng (rule Hiệu Ứng: không chồng lên)
        self.keep = 0                  # SP chừa cho hồi máu / hồi sinh của đơn vị đang tính
        self.turn = 0
        self.cc_fail, self.last_cc, self.buff_turn = {}, {}, {}
        self.buffed = {}               # (ô đích, skill) -> lượt đã buff; (None, skill) = buff cả đội
        self.claim = {}                # (ô đích, ô hiệu ứng) -> lượt: đơn vị khác của mình đã chọn buff ô đó lượt này
        self.th_mp = 0.4               # rule "mp": hồi mana khi đồng đội dưới mức SP này
        self.booked = {}               # ô địch -> dame đơn vị của mình đã hẹn đánh vào lượt này
        self.booked_turn = None
        self.team_dmg = None           # dame cả đội / lượt ước từ số đo thật (Fighter đặt mỗi lượt), None = chưa đủ

    # ---- đánh giá
    def threat(self, u):
        t = 1 + (u.lv or 0) / 50.0
        d = npc_info(u.npc) if u.npc else None
        if d:
            if d[1] >= 4:
                t += 1
            for sid in d[3]:
                s = skill(sid)
                if not s:
                    continue
                if s.get("heal") or s.get("revive"):
                    t += 2.0
                if s.get("hcc") or s.get("scc"):
                    t += 1.5
                if s.get("atk") and s.get("n", 1) >= 3:
                    t += 1.0
                if s.get("cleanse") or s.get("shield"):
                    t += 0.5
        if u.kind in BOSS_KINDS:
            t += 3
        return t

    def targetable(self, u):
        return u.alive and not (self.cfg["skip_untargetable"] and u.seal in UNTARGETABLE)

    def can_pay(self, me, sid):
        s = skill(sid)
        if not s:
            return False
        keep = 0 if (s.get("heal") or s.get("revive")) else self.keep
        return me.sp - (self.cfg["sp_reserve"] or 0) - keep >= s.get("sp", 0)

    @staticmethod
    def _pick(sks, pred):
        best, score = None, None
        for sid in sks:
            s = skill(sid)
            if not s:
                continue
            v = pred(s, sid)
            if v is not None and v is not False and (score is None or v > score):
                best, score = sid, v
        return best

    def _left(self, u):
        """Máu còn lại của ``u`` sau dame đơn vị khác của mình đã hẹn lượt này."""
        if not self.cfg.get("spread_damage", True):
            return u.hp
        return u.hp - self.booked.get(u.pos, 0)

    def _el_factor(self, s, el_att, u):
        el = s["el"] if s.get("el") and s["el"] != 5 else el_att
        f = 1.0
        if BEATS.get(el) == u.el:
            f *= self.cfg["element_bonus"]
        if BEATS.get(u.el) == el:
            f /= self.cfg["element_bonus"]
        return f

    def _hit_value(self, s, el_att, units, tgt, est=None):
        """Giá trị nhắm ``tgt`` bằng skill ``s``. ``est``: dame đo thật / mục tiêu (None = chưa đo): có thì tính theo máu
        THẬT còn lại (trừ dame đồng đội đã hẹn) — phần máu đòn này lấy được, hạ hẳn thì cộng ``finish_bonus``; con đã
        đủ chết vì đồng đội thì không tính. Chưa đo thì như cũ (con dưới 30% máu coi như hạ được)."""
        v = kills = hits = 0
        at = {u.pos: u for u in units}
        for cell in cells_for(s.get("a", 1), tgt.col, tgt.row):
            u = at.get(cell)
            if u is None or u.ally or not self.targetable(u):
                continue
            left = self._left(u)
            if left <= 0:
                continue
            f = self._el_factor(s, el_att, u)
            w = (u.threat or 1) * f
            if u.vary in REFLECT and s.get("phys"):
                w *= 0.2
            if u.vary in BARRIER and not s.get("phys"):
                w *= 0.2
            if est:
                hit = est * f
                w *= 0.5 + min(1.0, hit / float(left))
                if hit >= left:
                    kills += 1
                    w *= 1 + self.cfg.get("finish_bonus", 0.5)
            else:
                w *= 1 + 0.3 * (1 - left / float(u.maxhp or left))     # ngang nhau: con còn ít máu hơn trước
                if left < 0.3 * (u.maxhp or left):
                    kills += 1
                    w *= 1.5
            v += w
            hits += 1
        return v, hits, kills

    def _est(self, me, sid):
        """Dame đo thật / mục tiêu của ``sid`` cho ``me`` trong loại trận này, hoặc None nếu chưa đo."""
        if self.raw is None:
            return None
        try:
            n, avg = self.raw(me, sid)[:2]
        except Exception:
            return None
        return avg if n >= 1 and avg > 0 else None

    def _book(self, me, sid, tgt, units):
        """Ghi dame ``me`` sẽ gây bằng ``sid`` lên các ô trúng khi nhắm ``tgt`` (đơn vị sau của mình đọc lại)."""
        if not self.cfg.get("spread_damage", True) or tgt is None:
            return
        est = self._est(me, sid)
        if not est:
            return
        s = skill(sid) or {}
        at = {u.pos: u for u in units}
        for cell in cells_for(s.get("a", 1), tgt.col, tgt.row):
            u = at.get(cell)
            if u is not None and not u.ally and u.alive:
                self.booked[cell] = self.booked.get(cell, 0) + est * self._el_factor(s, me.el, u)

    def easy(self, units):
        """Trận dễ (xem CONFIG easy_*): bỏ khống chế / buff, đánh luôn."""
        if not self.cfg.get("easy_skip", True) or not self.team_dmg:
            return False
        es = [u for u in units if not u.ally and u.alive]
        if not es or any(u.kind in BOSS_KINDS or (u.threat or 1) >= self.cfg["easy_max_threat"] for u in es):
            return False
        return sum(max(0, self._left(u)) for u in es) <= self.team_dmg * self.cfg["easy_turns"]

    # ---- từng loại
    def revive(self, me, sks, units):
        if not self.cfg["revive"]:
            return None
        dead = None
        for u in units:
            if u.ally and not u.alive and not self._claimed(u.pos, "revive") and (dead is None or u.main):
                dead = u
        if dead:
            r = self._pick(sks, lambda s, i: _revives(s, i) and self.can_pay(me, i) and 1)
            if r:
                self.claim[(dead.pos, "revive")] = self.turn
                return r, dead

    def heal(self, me, sks, units):
        """Hồi máu người dưới ngưỡng ❤ (thấp nhất trước). Skill hồi cả đội (Cam Lâm… / n >= 3) khi >= 2 người thấp
        hoặc không có skill hồi 1 người. 1 lượt 2 đơn vị của mình không hồi cùng 1 người (claim "heal")."""
        allies = [u for u in units if u.ally and u.alive]
        low = [u for u in allies if u.pct < self.cfg["group_heal_hp"] and not self._claimed(u.pos, "heal")]
        lowest = min((u for u in low if u.pct < (self.cfg["heal_main_hp"] if u.main else self.cfg["heal_hp"])),
                     key=lambda u: u.pct, default=None)
        if lowest is None:
            return None
        team = self._pick(sks, lambda s, i: s.get("heal") and _team_heal(s) and self.can_pay(me, i)
                          and 10 - s.get("sp", 0) / 20.0)
        one = self._pick(sks, lambda s, i: s.get("heal") and not _team_heal(s) and self.can_pay(me, i)
                         and 10 - s.get("sp", 0) / 20.0)
        sid = team if team and (len(low) >= self.cfg["group_heal_n"] or not one) else one
        if not sid:
            return None
        self._claim_heal(sid, lowest, allies)
        return sid, lowest

    def _claim_heal(self, sid, tgt, allies):
        s = skill(sid) or {}
        if _team_heal(s):
            for u in allies:                       # hồi cả đội: đơn vị khác không hồi trùng lượt này
                self.claim[(u.pos, "heal")] = self.turn
                if _hpsp(s):
                    self.claim[(u.pos, "mp")] = self.turn
        else:
            self.claim[(tgt.pos, "heal")] = self.turn

    @staticmethod
    def _cures(s, st):
        return bool(s.get("clall")) or st in (s.get("cl") or ())

    def cleanse(self, me, sks, units):
        if not self.cfg["cleanse"]:
            return None
        worst, score = None, None
        for u in units:
            if not (u.ally and u.alive) or u is me:
                continue
            bad = (u.seal if u.seal in HARD and u.seal != 2 else 0) or (u.faint if u.faint in SOFT_BAD else 0)
            if bad:
                sc = (3 if u.main else 1) + (1 if bad == 173 else 0)
                if score is None or sc > score:
                    worst, score = u, sc
                    u.bad = bad
        if worst:
            c = self._pick(sks, lambda s, i: s.get("cleanse") and self._cures(s, worst.bad) and self.can_pay(me, i)
                           and (2 if s.get("cl") else 1))
            if c:
                return c, worst

    def dispel(self, me, sks, units):
        if not self.cfg["dispel"]:
            return None
        for u in units:
            if not u.ally and u.alive and (u.vary in REFLECT or u.vary in BARRIER):
                d = self._pick(sks, lambda s, i: s.get("dispel") and self.can_pay(me, i) and 1)
                if d:
                    return d, u

    def _buffable(self, s):
        return bool(s) and (s.get("shield") or s.get("buff") or s.get("guard")) and not s.get("atk") and not s.get("heal")

    def _buff_target(self, me, sid, units):
        """Đích tốt nhất cho buff / khiên ``sid``: đồng đội CHƯA có (theo trạng thái server + đã buff 3 lượt gần đây +
        đơn vị khác của mình vừa chọn lượt này), ưu tiên đơn vị đánh dame, rồi nhân vật, rồi máu thấp. Buff cả đội:
        còn người chưa có và cả đội không vừa được buff skill này. -> (đích, điểm) hoặc None."""
        s = skill(sid) or {}
        slot = _slot(s)
        free = [u for u in units if u.ally and u.alive and (u.vary == 0 if slot == "vary" else u.strong == 0)
                and not self._fresh(u.pos, sid) and not self._claimed(u.pos, slot)]
        if not free:
            return None
        if s.get("n", 1) >= 3:
            if self._fresh(None, sid):
                return None
            return me, 2.0 + len(free) * 0.5

        def w(u):
            return (1.5 if u.dealer else 1.0) + (0.3 if u.main else 0) + 0.5 * (1 - u.pct)
        tgt = max(free, key=w)
        return tgt, 2.0 + w(tgt)

    def buff(self, me, sks, units):
        if not self.cfg["buffs"]:
            return None
        if sum(u.threat or 1 for u in units if not u.ally and u.alive) < 6:
            return None
        best = None
        for sid in sks:
            s = skill(sid)
            if not (self._buffable(s) and self.can_pay(me, sid)):
                continue
            if s.get("shield") or s.get("guard") or s.get("n", 1) >= 3:
                got = self._buff_target(me, sid, units)       # khiên / kính: lần lượt từng đồng đội chưa có
            else:                                             # buff đơn thường: lên chính mình như cũ
                got = (me, 1.0) if me.strong == 0 and not self._fresh(me.pos, sid) \
                    and not self._claimed(me.pos, "strong") else None
            if got and (best is None or got[1] + (1 if s.get("n", 1) >= 3 else 0) > best[0]):
                best = (got[1] + (1 if s.get("n", 1) >= 3 else 0), sid, got[0])
        if best:
            self._mark_buff(best[1], best[2])
            return best[1], best[2]

    def control(self, me, sks, units, min_val=3):
        if not self.cfg["control"]:
            return None
        es = [u for u in units if not u.ally and u.alive]
        if min_val and len(es) <= 1 and (not es or (es[0].threat or 0) < 4):
            return None
        at = {u.pos: u for u in units}
        best = bt = bv = None
        for sid in sks:
            s = skill(sid)
            if not (s and (s.get("hcc") or s.get("scc")) and self.can_pay(me, sid)):
                continue
            for u in es:
                # đã dính khống chế cứng (ô 221) thì thôi; khống chế mềm (hỗn loạn…) thì xét ô 223. Suy yếu thường
                # (Kiếm Chém Cửu Thiên…, cũng ô 223) không chặn khống chế cứng.
                if not (self.targetable(u) and u.seal == 0 and not (s.get("scc") and u.faint in SOFT_BAD)
                        and u.pct > 0.25
                        and self.last_cc.get(u.pos) != self.turn
                        and self.cc_fail.get(u.pos, 0) < self.cfg["cc_max_fail"]):
                    continue
                val = 0.0
                for cell in cells_for(s.get("a", 1), u.col, u.row):
                    v = at.get(cell)
                    if v is not None and not v.ally and v.alive and v.seal == 0 and self.last_cc.get(cell) != self.turn:
                        val += v.threat or 1
                if s.get("chance"):
                    val *= 0.5
                if s.get("scc"):
                    val *= 0.8
                if sid in self.extra:
                    val *= self.cfg.get("extra_bonus", 1.0)
                if bv is None or val > bv:
                    best, bt, bv = sid, u, val
        if best and bv >= min_val:
            for cell in cells_for((skill(best) or {}).get("a", 1), bt.col, bt.row):
                self.last_cc[cell] = self.turn          # cả ô trong vùng: đơn vị sau của mình không khống chế trùng
            return best, bt

    def damage(self, me, sks, units, prefer=None, bonus=None, explore=False):
        """Skill dame + đích có lợi nhất. ``bonus`` {skill: hệ số} (thứ tự chọn của người chơi); ``explore``: trong
        các skill người chơi chọn, skill chưa đo dame thật thì thỉnh thoảng dùng thử (tối đa 4 lần) để so bằng số thật."""
        self.explored = False
        es = [u for u in units if not u.ally and u.alive]
        alive = sum(1 for u in es if self.targetable(u))
        if not alive:
            return None
        cand = []
        for sid in sks:
            if sid in (ATTACK, DEFEND):          # Đấu Vật không đua với skill: chỉ dùng khi không còn skill dame nào
                continue
            s = skill(sid)
            if not (s and s.get("atk") and self.can_pay(me, sid)):
                continue
            if s.get("hcc") and not s.get("chance") and s.get("n", 1) == 1:
                continue
            cand.append(sid)
        pws = {sid: self.pw(me, sid) for sid in cand}
        if self.raw is not None and len(cand) >= 2:
            st = {sid: self.raw(me, sid) or (0, 0.0, 0) for sid in cand}      # (số lần, dame / mục tiêu, lần thử)
            if all(v[0] >= 3 and v[1] > 0 for v in st.values()):
                # đủ số đo thật của mọi skill đang so: xếp theo dame thật / mục tiêu (giữ thang của số wiki)
                ma = sum(v[1] for v in st.values()) / len(st)
                mp = sum(pws.values()) / len(pws)
                pws = {sid: max(0.05, st[sid][1] / ma * mp) for sid in cand}
            elif explore and self.turn % 2 == 0 and any(v[0] >= 3 for v in st.values()):
                new = [sid for sid in cand if st[sid][0] < 3 and st[sid][2] < 4]
                if new:
                    cand = new[:1]
                    self.explored = True
                    self.raw(me, cand[0], True)
        if self.cfg.get("spread_damage", True) and es and all(self._left(u) <= 0 for u in es if self.targetable(u)):
            self.booked = {}                     # đồng đội đã hẹn đủ chết hết: bỏ hẹn, đánh như thường
        best = bt = bv = bh = None
        for sid in cand:
            s = skill(sid)
            aoe = s.get("n", 1) >= 3
            pw = pws[sid]
            est = self._est(me, sid)
            for u in es:
                if not self.targetable(u):
                    continue
                v, hits, kills = self._hit_value(s, me.el, units, u, est)
                if not hits:
                    continue
                v *= pw
                if alive <= self.cfg["finish_max_enemies"]:
                    if aoe and hits <= 1:
                        v *= 0.6
                    v += pw * 0.5 + (1 - max(0, self._left(u)) / float(u.maxhp or u.hp or 1))
                else:
                    if aoe and hits >= self.cfg["aoe_min"]:
                        v = v * 1.2 + hits
                    if not aoe:
                        v *= 0.8
                v += kills * 0.5
                if sid in self.extra:
                    v *= self.cfg.get("extra_bonus", 1.0)
                if bonus:
                    v *= bonus.get(sid, 1.0)
                if prefer == sid:
                    v += 100
                if bv is None or v > bv:
                    best, bt, bv, bh = sid, u, v, hits
        self._best_hits = bh if best is not None else None     # số con trúng (trước khi tự ghi hẹn) cho log
        if best is None:
            t = None
            for u in es:
                if self.targetable(u) and self._left(u) > 0 and \
                        (t is None or u.pct * 2 - (u.threat or 1) < t.pct * 2 - (t.threat or 1)):
                    t = u
            if t is None:
                t = next((u for u in es if self.targetable(u)), None)
            if t:
                self._book(me, ATTACK, t, units)
            return (ATTACK, t) if t else None
        self._book(me, best, bt, units)
        return best, bt

    def pw(self, me, sid):
        """Dame / mục tiêu của skill (chỉ để XẾP các skill với nhau): số đo thật trong trận (nếu đủ) hơn số wiki.
        Hệ số wiki tính theo đòn vật lý; skill phép ăn theo Int nên số wiki thấp quá -> sàn theo SP / số mục tiêu;
        skill không có hệ số (0) ước theo SP thay vì coi như vô dụng."""
        if self.learned is not None:
            r = self.learned(me, sid)
            if r is not None:
                return max(0.05, r)
        s = skill(sid) or {}
        try:
            from .legend_rules import power
            p = power(sid)
        except Exception:
            p = 1.0
        n = max(1, s.get("n", 1))
        est = min(3.0, 0.8 + s.get("sp", 0) / 60.0) / (1.0 if n == 1 else (1.6 if n < 5 else 2.2))
        if p <= 0:
            return max(0.05, est)
        if not s.get("phys"):
            p = max(p, est)
        return max(0.05, p)

    def decide(self, me, sks, units, rule=None):
        """-> (skill, đơn vị đích, lý do). Không có địch nào -> (DEFEND, me, "def").
        ``rule`` {"mode": smart|power|effect|support|pick, "skills": [...], "sel": {...}} (legend_rules).
        Ngưỡng hồi máu ❤ / hồi mana 💧 là CHUNG cả đội (``self.team`` = rules["_team"]); bật "auto" thì
        đơn vị nào có skill hồi máu / hồi HP+SP (Cam Lâm…) / hồi SP / hồi sinh cũng tự lo cho đồng đội dưới ngưỡng, ở mọi rule."""
        for u in units:
            if not u.ally:
                u.threat = self.threat(u)
        if self.booked_turn != self.turn:
            self.booked, self.booked_turn = {}, self.turn
        self._allies = [u for u in units if u.ally and u.alive]
        rule = rule or {}
        mode = rule.get("mode") or "smart"
        team = self.team or {}
        auto = team.get("auto", True) is not False
        th = _pct(team.get("hp"), 60)
        self.th_mp = _pct(team.get("mp"), 40)
        self.keep = 0
        low = any(u.ally and u.alive and u.pct < max(th, self.cfg.get("keep_heal_below", 1.0)) for u in units) or \
            any(u.ally and not u.alive for u in units)
        if (auto or mode in ("smart", "support")) and low and self.cfg.get("keep_heal_sp"):
            cost = [skill(x).get("sp", 0) for x in sks if skill(x) and (skill(x).get("heal") or skill(x).get("revive"))]
            self.keep = min(cost) if cost else 0
            if me.sp < self.keep:              # SP đã không đủ hồi máu thì chừa cũng vô ích
                self.keep = 0
        old = (self.cfg["heal_hp"], self.cfg["heal_main_hp"], self.cfg["group_heal_hp"])
        self.cfg["heal_hp"] = self.cfg["heal_main_hp"] = th
        self.cfg["group_heal_hp"] = min(0.95, th + 0.1)
        try:
            return self._decide(me, sks, units, rule, mode, auto)
        finally:
            self.cfg["heal_hp"], self.cfg["heal_main_hp"], self.cfg["group_heal_hp"] = old

    def team_care(self, me, sks, units, rule=None):
        """Lo máu / mana cả đội bằng mọi skill của đơn vị: hồi sinh -> hồi máu dưới ngưỡng ❤ -> hồi SP dưới 💧
        (Cam Lâm… hồi cả HP lẫn SP nên dùng cho cả 2). Người thấp nhất trước; 2 đơn vị của mình không cùng lo 1 người
        1 lượt."""
        got = self.revive(me, care_pool(sks, rule, "revive"), units)
        if got:
            return got[0], got[1], "revive·" + _short(got[1])
        got = self.heal(me, care_pool(sks, rule, "hp"), units)
        if got:
            return got[0], got[1], _why_hp(got[1])
        got = self.mana(me, care_pool(sks, rule, "sp"), units)
        if got:
            return got[0], got[1], _why_sp(got[1])
        return None

    def item_care(self, me, units):
        """Không đơn vị nào của mình dùng được skill hồi máu / hồi SP lượt này -> nhân vật dùng thuốc trong túi lên
        người thấp nhất dưới ngưỡng (máu trước). -> (("item", mã, tên), đích, lý do) hoặc None."""
        if self.potion is None:
            return None
        allies = [u for u in units if u.ally and u.alive]
        for kind in ("hp", "sp"):
            if self.can.get(kind):
                continue
            if kind == "hp":
                low = [u for u in allies if u.pct < self.cfg["heal_hp"] and not self._claimed(u.pos, "heal")]
                key = lambda u: u.pct
            else:
                low = [u for u in allies if u.maxsp and u.sp / float(u.maxsp) < self.th_mp
                       and not self._claimed(u.pos, "mp")]
                key = lambda u: u.sp / float(u.maxsp or 1)
            if not low:
                continue
            tgt = min(low, key=key)
            need = (tgt.maxhp - tgt.hp) if kind == "hp" else (tgt.maxsp - tgt.sp)
            got = self.potion(kind, need)
            if not got:
                continue
            iid, name, _amt = got
            self.claim[(tgt.pos, "heal" if kind == "hp" else "mp")] = self.turn
            why = ("item·%s HP %d%%" % (_short(tgt), round(tgt.pct * 100))) if kind == "hp" else \
                ("item·%s SP %d%%" % (_short(tgt), round(tgt.sp * 100.0 / (tgt.maxsp or 1))))
            return ("item", iid, name), tgt, why
        return None

    def _decide(self, me, sks, units, rule, mode, auto):
        only = mode == "pick" and bool(rule.get("skills"))      # 🎯 Skill chọn: lo đội cũng chỉ bằng skill đã tick (Dương 26/12)
        if only:
            sks = [x for x in sks if x in rule["skills"]]
        if auto or mode == "smart":
            got = self.team_care(me, sks, units, rule=rule)
            if got:
                return got
        if auto and me.main and (self.team or {}).get("item", True) is not False:
            got = self.item_care(me, units)
            if got:
                return got
        if mode == "pick":
            return self.pick(me, [x for x in (rule.get("skills") or []) if x in sks], units)
        # Sức Mạnh / Hiệu Ứng / Hỗ Trợ: skill đã chọn trong ô của rule (không chọn = mọi skill hợp nhóm), bot chọn
        # theo tình huống trong số đó
        sel = [x for x in ((rule.get("sel") or {}).get(mode) or []) if x in sks]
        cat = _category
        dmg_all = [x for x in sks if (skill(x) or {}).get("atk")]
        if mode == "power":
            dm = [x for x in sel if cat(x) == "power"]
            return self._attack(me, dm or sks, units, chosen=bool(dm))
        if mode == "effect":
            eff = [x for x in sel if cat(x) == "effect"] or [x for x in sks if self._eff(x)]
            got = self.control(me, eff, units)
            if got:
                self.debuffed[got[1].pos] = self.turn
                return got[0], got[1], "control"
            got = self.weaken(me, eff, units)
            if got:
                return got[0], got[1], "effect"
            return self._attack(me, dmg_all, units, plain=True)
        if mode == "support":
            pool = [x for x in sel if cat(x) == "support"] or sks
            got = self.revive(me, pool, units)
            if got:
                return got[0], got[1], "revive·" + _short(got[1])
            got = self.heal(me, pool, units)
            if got:
                return got[0], got[1], _why_hp(got[1])
            got = self.mana(me, pool, units)
            if got:
                return got[0], got[1], _why_sp(got[1])
            got = self.cleanse(me, pool, units)
            if got:
                return got[0], got[1], "cleanse·" + _short(got[1])
            got = self.support(me, pool, units)
            if got:
                return got
            # không ai cần hỗ trợ: đánh bằng skill dame mạnh nhất của đơn vị (không đứng Đấu Vật khi còn skill + SP)
            return self._attack(me, dmg_all, units, plain=True)
        easy = self.easy(units)
        for name in ("cleanse", "dispel", "control", "buff"):
            if easy and name in ("control", "buff"):
                continue
            got = getattr(self, name)(me, sks, units)
            if got:
                if name == "buff":
                    return got[0], got[1], "buff·" + _short(got[1])
                return got[0], got[1], name
        return self._attack(me, sks, units)

    def _attack(self, me, sks, units, plain=False, chosen=False, bonus=None):
        """Skill dame có lợi nhất lúc này (đông quái -> đánh lan, còn ít / boss -> đòn đơn mạnh). ``chosen``: các skill
        người chơi chọn (được dùng thử để đo dame thật). Không có skill nào dùng được thì đánh thường."""
        got = self.damage(me, sks, units, bonus=bonus, explore=chosen)
        if got and got[0] == ATTACK:
            dm = [x for x in sks if x not in (ATTACK, DEFEND) and (skill(x) or {}).get("atk")]
            if not dm:
                why = "không có skill dame"
            elif not any(self.can_pay(me, x) for x in dm):
                need = min((skill(x) or {}).get("sp", 0) for x in dm)
                why = "thiếu SP %d/%d" % (me.sp, need) + (" (chừa %d hồi máu)" % self.keep if self.keep else "")
            else:
                why = "skill dame không dùng được (khống chế đơn)"
            return ATTACK, got[1], why
        if got:
            return got[0], got[1], self._dmg_why(me, got[0], got[1], units)
        es = [u for u in units if not u.ally and self.targetable(u)]
        if es:
            return ATTACK, min(es, key=lambda u: u.pct), "dmg"
        return DEFEND, me, "def"

    def _dmg_why(self, me, sid, tgt, units):
        s = skill(sid) or {}
        n = sum(1 for u in units if not u.ally and self.targetable(u))
        if getattr(self, "explored", False):
            return "dmg·thử đo dame"
        if s.get("n", 1) >= 3:
            hits = getattr(self, "_best_hits", None)
            if hits is None:
                hits = self._hit_value(s, me.el, units, tgt)[1]
            return "aoe·trúng %d/%d" % (hits, n)
        if n == 1 and (tgt.kind in BOSS_KINDS or (tgt.threat or 0) >= 5):
            return "dmg·boss"
        if n <= self.cfg["finish_max_enemies"]:
            return "dmg·còn %d con" % n
        return "dmg"

    @staticmethod
    def _eff(sid):
        try:
            from .legend_rules import is_effect
            return is_effect(sid)
        except Exception:
            s = skill(sid) or {}
            return bool(s.get("hcc") or s.get("scc") or s.get("debuf"))

    def weaken(self, me, sks, units):
        """Rule Hiệu Ứng: làm yếu / đòn kèm hiệu ứng lên địch nguy hiểm nhất chưa bị mình gây hiệu ứng 3 lượt gần đây."""
        es = [u for u in units if not u.ally and u.alive and self.targetable(u)
              and self.turn - self.debuffed.get(u.pos, -99) >= 3 and u.seal == 0 and u.faint == 0]
        if not es:
            return None
        cand = [x for x in sks if self._eff(x) and self.can_pay(me, x) and not (skill(x) or {}).get("hcc")
                and not (skill(x) or {}).get("scc")]
        if not cand:
            return None
        best = bt = bv = None
        for sid in cand:
            s = skill(sid)
            for u in es:
                v, hits, _ = self._hit_value(s, me.el, units, u) if s.get("atk") else (u.threat or 1, 1, 0)
                v += hits * 0.5
                if bv is None or v > bv:
                    best, bt, bv = sid, u, v
        if best is None:
            return None
        for cell in cells_for((skill(best) or {}).get("a", 1), bt.col, bt.row):
            self.debuffed[cell] = self.turn
        return best, bt

    def support(self, me, sks, units):
        """Rule Hỗ Trợ: khiên / buff cho đồng đội chưa có (lần lượt từng người, ưu tiên đơn vị đánh dame), buff cả
        đội. (Hồi máu / SP: heal / mana.)"""
        best = None
        for sid in sks:
            s = skill(sid) or {}
            if not (self.can_pay(me, sid) and self._buffable(s)):
                continue
            got = self._buff_target(me, sid, units)
            if got and (best is None or got[1] > best[0]):
                best = (got[1], sid, got[0])
        if best is None:
            return None
        self._mark_buff(best[1], best[2])
        return best[1], best[2], "buff·" + _short(best[2])

    def _fresh(self, pos, sid):
        """Đích (hoặc cả đội khi pos None) vừa được buff skill ``sid`` trong 3 lượt gần đây (kể cả lượt này)."""
        t = self.buffed.get((pos, sid))
        return t is not None and self.turn - t < 3

    def _mark_buff(self, sid, tgt, allies=None):
        s = skill(sid) or {}
        self.buffed[(None if s.get("n", 1) >= 3 else tgt.pos, sid)] = self.turn
        slot = _slot(s)
        if s.get("n", 1) >= 3:
            for u in allies or getattr(self, "_allies", ()) or (tgt,):
                self.claim[(u.pos, slot)] = self.turn
        else:
            self.claim[(tgt.pos, slot)] = self.turn

    def _claimed(self, pos, slot):
        return self.claim.get((pos, slot)) == self.turn

    def mana(self, me, sks, units):
        """Hồi SP cho đồng đội dưới ngưỡng 💧 (ít SP nhất trước): skill hồi SP, hoặc Cam Lâm… (hồi cả HP + SP)."""
        cand = [x for x in sks if ((skill(x) or {}).get("sprec") or _hpsp(skill(x))) and self.can_pay(me, x)]
        if not cand:
            return None
        allies = [u for u in units if u.ally and u.alive]
        low = [u for u in allies if u.maxsp and u.sp / float(u.maxsp) < self.th_mp
               and not self._claimed(u.pos, "mp")]
        if not low:
            return None
        tgt = min(low, key=lambda u: (u.sp / float(u.maxsp or 1), not u.main))
        sid = max(cand, key=lambda x: (bool((skill(x) or {}).get("sprec")), (skill(x) or {}).get("n", 1)))
        if _hpsp(skill(sid)):
            self._claim_heal(sid, tgt, allies)
        else:
            self.claim[(tgt.pos, "mp")] = self.turn
        return sid, tgt

    def pick(self, me, sks, units):
        """Skill chọn sẵn: mỗi lượt chọn THEO TÌNH HUỐNG trong các skill đã chọn (thứ tự chỉ để ưu tiên khi ngang):
        hồi sinh / hồi máu / hồi SP khi có người dưới ngưỡng -> giải -> khống chế con nguy hiểm chưa
        dính -> xoá khiên địch -> buff người chưa có -> đánh: đông quái thì đánh lan (trúng nhiều nhất), 1 con / boss
        thì đòn đơn mạnh nhất (đo dame thật). Không skill nào dùng được thì đánh thường."""
        es = [u for u in units if not u.ally and u.alive and self.targetable(u)]
        usable = [x for x in sks if skill(x) and self.can_pay(me, x)]
        k = len(sks)
        bonus = {sid: 1.0 + 0.04 * (k - i - 1) for i, sid in enumerate(sks)}
        got = self.team_care(me, usable, units)
        if got:
            return got
        got = self.cleanse(me, [x for x in usable if not (skill(x) or {}).get("atk")], units)
        if got:
            return got[0], got[1], "cleanse·" + _short(got[1])
        cc = [x for x in usable if ((skill(x) or {}).get("hcc") or (skill(x) or {}).get("scc"))
              and not (skill(x) or {}).get("atk")]
        got = self.control(me, cc, units)
        if got:
            return got[0], got[1], "control"
        got = self.dispel(me, usable, units)
        if got:
            return got[0], got[1], "dispel"
        bf = [x for x in usable if self._buffable(skill(x))]
        if bf:
            got = self.support(me, bf, units)
            if got:
                return got
        atk = [x for x in usable if (skill(x) or {}).get("atk")]
        if atk:
            got = self.damage(me, atk, units, bonus=bonus, explore=len(atk) >= 2)
            if got and got[0] != ATTACK:
                return got[0], got[1], self._dmg_why(me, got[0], got[1], units)
            # chỉ còn đòn khống chế đơn: đánh con nguy hiểm nhất chưa bị khống chế
            free = [u for u in es if u.seal == 0] or es
            if free:
                sid = max(atk, key=lambda x: bonus.get(x, 1.0))
                return sid, max(free, key=lambda u: u.threat or 1), "control"
        if cc:
            got = self.control(me, cc, units, min_val=0)
            if got:
                return got[0], got[1], "control"
        t = min(es, key=lambda u: u.pct) if es else None
        if t is None:
            return DEFEND, me, "def"
        dm = [x for x in sks if (skill(x) or {}).get("atk")]
        if dm and not any(self.can_pay(me, x) for x in dm):
            return ATTACK, t, "thiếu SP %d/%d" % (me.sp, min((skill(x) or {}).get("sp", 0) for x in dm))
        return ATTACK, t, "dmg"

    def track_cc(self, units):
        for pos, t in list(self.last_cc.items()):
            if t != self.turn - 1:                       # gọi đầu lượt mới: xét khống chế của lượt trước
                continue
            u = next((x for x in units if x.pos == pos), None)
            if u is not None:
                self.cc_fail[pos] = 0 if (u.seal or u.faint) else self.cc_fail.get(pos, 0) + 1


# ---------------------------------------------------------------- theo dõi trận + gửi lệnh
def auto_on(c):
    """Kết nối game thật (VPN): công tắc 🧠 AUTO. Kết nối bot tự đăng nhập: luôn True (không có ai khác ra lệnh)."""
    if not getattr(c, "vpn", False):
        return True
    from . import vpn_tap
    return bool(vpn_tap.AUTO["on"])


def fight_label(c, smart):
    """Chữ cho nhật ký: ai đánh trận."""
    if not auto_on(c):
        return "AUTO tắt: auto của game / fen tự đánh"
    return "AUTO thông minh" if smart or getattr(c, "vpn", False) else "đánh thường"


class Fighter:
    """Gắn vào LegendClient (listener): theo dõi trận, mỗi S:34-01 gửi lệnh cho nhân vật + võ tướng của mình.

    ``smart`` False = đánh thường (Đấu Vật) vào con địch đầu tiên như legend_pb. ``result`` sau mỗi trận:
    "won" / "lost" / None.

    Game thật (VPN): 🧠 AUTO bật thì luôn đánh thông minh (GameVpn chặn lệnh lượt của game); AUTO tắt thì KHÔNG ra lệnh,
    chỉ theo dõi trận — auto của game hoặc người chơi đánh (Dương 23/12)."""

    @property
    def smart(self):
        if getattr(self.c, "vpn", False):    # game thật: 1 công tắc 🧠 AUTO chung cho mọi chức năng, đổi là ăn ngay
            return auto_on(self.c)
        v = getattr(self.c, "live_smart", None)
        return self._smart if v is None else bool(v)

    @smart.setter
    def smart(self, v):
        self._smart = bool(v)

    def __init__(self, client, smart=True, log=None, config=None, rnd=random):
        self.c = client
        self._smart = bool(smart)
        client.live_smart = None         # app đổi lúc đang chạy -> rules_api.lg_live_set đặt lại
        self.log = log
        self.ai = SmartAI(config)
        self.rnd = rnd
        self.units = {}
        self.battle = False
        self.battles = 0
        self.result = None
        self.ended_at = 0.0
        self.started_at = 0.0
        self.turns = 0
        self.call_pets = False          # trận chỉ cho 1 võ tướng vào lúc đầu (Boss quân đoàn): mỗi lượt gọi thêm 1 con
        self._called = {}               # mã võ tướng -> số lần đã gọi trong trận này
        self._recall = None             # võ tướng đã gọi lượt này (AUTO tắt, xem game_ordered)
        self.my_skills = {}             # skill nhân vật -> cấp (S:08-0d)
        self.pets = {}                  # mã NPC -> thông tin skill (S:0f-08)
        self.sent = {}                  # ô -> skill đã gửi lượt này
        self.sent_to = {}               # ô -> ô đích đã gửi lượt này (biết server đổi đòn vì đích đã chết)
        self.refused = {}               # (đơn vị, skill) -> số lần server không dùng skill mình gửi
        self.refused_now = set()        # bị từ chối trong trận này: không gửi lại tới hết trận
        self.banned = set()
        self.errors = 0
        self.lines = []                 # nhật ký quyết định gần nhất (cho app)
        self._no_summon = set()         # (võ tướng, skill triệu hồi) đã báo thiếu đồ
        self._listed = {}               # võ tướng -> dòng danh sách skill đã ghi
        for key in ((0x08, 0x0D), (0x0F, 0x08)):    # skill nhân vật + võ tướng gửi lúc đăng nhập (trước khi gắn)
            pkt = (getattr(client, "last_pkts", None) or {}).get(key)
            if pkt:
                try:
                    self.on_packet(pkt)
                except Exception:
                    pass
        client.listeners.append(self.on_packet)

    def detach(self):
        try:
            self.c.listeners.remove(self.on_packet)
        except ValueError:
            pass

    def _say(self, msg):
        self.lines.append(msg)
        del self.lines[:-30]
        if self.log:
            try:
                self.log(msg)
            except Exception:
                pass

    # ---- gói
    def on_packet(self, pkt):
        op, sub = pkt[6], pkt[7]
        b = pkt[9:]
        if op == 0x0B:
            if sub == 0xFA and len(b) >= 3:
                self._start(parse_roles(b, 3))
            elif sub == 0x05:
                self._join(parse_roles(b, 0))
            elif sub == 0x01 and len(b) >= 2:
                self.units.pop((b[0], b[1]), None)
            elif sub == 0x00:
                self._end()
        elif op == 0x34 and sub == 0x01:
            self._recall = None
            if self.battle:
                if auto_on(self.c):
                    self._turn()
                else:
                    self.turns += 1
        elif op == 0x32 and sub == 0x01:
            self._actions(parse_actions(b))
        elif op == 0x33 and sub == 0x01 and len(b) >= 1:
            o = 1
            while len(b) - o >= 7:
                c, r, k, v = struct.unpack_from("<BBBi", b, o)
                o += 7
                self._set(self.units.get((c, r)), k, v, absolute=True)
        elif op == 0x35:
            if sub == 0x01:
                for o in range(0, len(b) - 4, 5):
                    u = self.units.get((b[o], b[o + 1]))
                    if u is not None and b[o + 2] in STATUS_KIND:
                        setattr(u, STATUS_KIND[b[o + 2]], 0)
                        u.st_at.pop(220 + b[o + 2], None)
            elif sub == 0x03 and len(b) >= 2:
                u = self.units.get((b[0], b[1]))
                if u is not None:
                    u.hp = 0
            elif sub == 0x07 and len(b) >= 4:
                u = self.units.pop((b[0], b[1]), None)
                if u is not None:
                    u.col, u.row = b[2], b[3]
                    self.units[u.pos] = u
            elif sub == 0x0E and len(b) >= 4:
                u = self.units.get((b[0], b[1]))
                if u is not None and u.kind not in PEOPLE:
                    u.rid = struct.unpack_from("<H", b, 2)[0]
        elif op == 0x08 and sub == 0x0D:
            sk = parse_player_skills(b)
            if sk is not None:
                self.my_skills = sk
        elif op == 0x0F and sub == 0x08:
            got = parse_pets(b)
            if got:
                self.pets = {p["npc"]: p for p in got}

    def _mark(self, units):
        me = self.c.player_id
        side = None
        for u in units:
            if u.kind in PEOPLE and u.rid == me:
                u.main = u.mine = True
                side = side_of(u.col)
            elif u.kind in PETS and u.master == me:
                u.mine = True
                if side is None:
                    side = side_of(u.col)
        if side is None:
            side = getattr(self, "_side", 0)
        self._side = side
        for u in self.units.values():
            u.ally = side_of(u.col) == side

    def _load_learn(self):
        """Nạp số đo dame đã lưu của nhân vật này một lần (trận đầu sau khi biết roleId). Số đo trong bộ nhớ (trận
        vừa đánh) đứng trên số đã lưu."""
        pid = getattr(self.c, "player_id", None)
        if pid is None or getattr(self.c, "_dmg_loaded_for", None) == pid:
            return
        self.c._dmg_loaded_for = pid
        saved = load_learn(pid)
        if not saved:
            return
        L = self.c.__dict__.setdefault("dmg_learn", {})
        for k, v in saved.items():
            L.setdefault(k, v)
        self._say("📈 nạp %d số đo dame đã lưu" % len(saved))

    def _save_learn(self):
        pid = getattr(self.c, "player_id", None)
        if pid is not None and getattr(self.c, "_dmg_loaded_for", None) == pid:
            save_learn(pid, getattr(self.c, "dmg_learn", None))

    def _start(self, units):
        try:
            self._load_learn()
        except Exception:
            pass
        self.units = {u.pos: u for u in units}
        self._mark(units)
        self.battle = True
        self.result = None
        self.turns = 0
        self.started_at = time.time()
        self.sent = {}
        self.sent_to = {}
        self.refused_now = set()
        self._called = {}
        self.ai.reset()
        if self.smart:
            try:
                self._list_skills()
            except Exception:
                pass

    def _join(self, units):
        for u in units:
            self.units[u.pos] = u
        self._mark(list(self.units.values()))

    def _end(self):
        if not self.battle:
            return
        self.battle = False
        self.battles += 1
        self.ended_at = time.time()
        allies = [u for u in self.units.values() if u.ally]
        foes = [u for u in self.units.values() if not u.ally]
        if allies and not any(u.alive for u in allies):
            self.result = "lost"
        elif not any(u.alive for u in foes):
            self.result = "won"
        else:
            main = next((u for u in allies if u.main), None)
            self.result = "lost" if main is not None and not main.alive and not any(
                u.alive for u in allies if u.mine) else "won"
        self.sent = {}
        self.sent_to = {}
        try:
            self._save_learn()
        except Exception:
            pass

    def _set(self, u, k, v, absolute=False, sk=0):
        if u is None:
            return
        if k in STATUS_ATTR and not absolute:
            # S:32-01 dính trạng thái: giá trị luôn 0 (pcap 13–16/12: Băng Phong 221, Song Kính 222, Cuồng Nộ 225…)
            # -> có thuộc tính = đã dính; lưu mã hiệu ứng ("h" của skill) để biết loại (đóng băng, phản đòn…).
            # Hết trạng thái: S:35-01. Trước đây đặt = 0 nên bot tưởng đích chưa dính -> buff / khống chế trùng.
            sd = skill(sk) or {}
            val = v if v > 0 else (sd.get("h") or 1)
            if k == SEAL and sd.get("hcc") and val not in HARD:
                val = 1                     # khống chế cứng mã lạ (Băng Siêu h=243…): coi như đóng băng
            setattr(u, STATUS_ATTR[k], val)
            u.st_at[k] = self.turns
            return
        if k == HP:
            u.hp = max(0, min(u.maxhp or 1 << 30, v if absolute else u.hp + v))
        elif k == SP:
            u.sp = max(0, min(u.maxsp or 1 << 30, v if absolute else u.sp + v))
        elif k == MAXHP:
            u.maxhp = abs(v)
            u.hp = min(u.hp, u.maxhp)
        elif k == MAXSP:
            u.maxsp = abs(v)
            u.sp = min(u.sp, u.maxsp)
        elif k in STATUS_ATTR:
            setattr(u, STATUS_ATTR[k], max(0, v) if absolute or v >= 0 else 0)

    def _actions(self, acts):
        for sc, sr, sk, targets in acts:
            att = self.units.get((sc, sr))
            if att is not None and att.mine and sk != self.sent.get(att.pos) and targets and \
                    all((dc, dr) == (sc, sr) for dc, dr, _r, _a in targets):
                # nhịp hiệu ứng đầu lượt (Chú Hồn / độc / Bạch Đế… tự trừ máu trên chính ô đó, area 0xFA): không phải
                # hành động của đơn vị -> chỉ cập nhật chỉ số, KHÔNG coi là server đổi skill (trước bị cấm oan cả skill)
                for dc, dr, _res, attrs in targets:
                    for k, v in attrs:
                        self._set(self.units.get((dc, dr)), k, v, sk=sk)
                continue
            aim = self.sent_to.get(att.pos) if att is not None and att.mine else None
            aim_u = self.units.get(aim) if aim is not None else None
            # đích đã gửi chết (hay mất) TRƯỚC đòn này, hoặc server đánh vào ô khác: server đổi đòn vì hết đích
            retarget = aim is not None and (aim_u is None or not aim_u.alive or
                                            not any((dc, dr) == aim for dc, dr, _r, _a in targets))
            sp_seen = False
            for dc, dr, _res, attrs in targets:
                u = self.units.get((dc, dr))
                for k, v in attrs:
                    if k == SP and (dc, dr) == (sc, sr):
                        sp_seen = True
                    self._set(u, k, v, sk=sk)
            if att is None or not att.mine:
                continue
            try:
                self._learn(att, sk, targets)
            except Exception:
                pass
            want = self.sent.pop(att.pos, None)
            self.sent_to.pop(att.pos, None)
            s = skill(sk)
            if s and not sp_seen and sk not in (ATTACK, DEFEND):
                att.sp = max(0, att.sp - s.get("sp", 0))
            forced = sk in (ATTACK, DEFEND) and (att.faint in SOFT_BAD or att.seal in HARD or any(
                self.units.get((dc, dr)) is not None and self.units[(dc, dr)].ally == att.ally
                for dc, dr, _r, _a in targets if (dc, dr) != (sc, sr)))
            if forced and want and sk != want:
                # hỗn loạn / phản bội (pcap 16/12 09:19: Nhị Lang Thần dính hỗn loạn, server cho Đấu Vật vào đồng đội):
                # không phải server từ chối skill -> không cấm skill
                self._say("⚠️ %s bị hỗn loạn/khống chế: server đổi %s -> %s" % (self._who(att), skill_name(want),
                                                                                skill_name(sk)))
            elif retarget and want and want not in (ATTACK, DEFEND) and sk != want and sk in (ATTACK, DEFEND):
                # lỗi 19/12: đích bị đơn vị khác hạ trước khi tới lượt -> server cho Đấu Vật vào con khác. Không phải
                # server cấm skill (trước tính là bị từ chối: bỏ skill tới hết trận, 3 lần cấm luôn -> toàn đánh thường)
                self._say("↪️ %s: đích chết trước khi tới lượt, server đổi %s -> %s (vẫn dùng skill)"
                          % (self._who(att), skill_name(want), skill_name(sk)))
            elif want and want not in (ATTACK, DEFEND) and sk != want and sk in (ATTACK, DEFEND):
                # server thay bằng Đấu Vật / phòng thủ = không cho dùng skill (chưa học, thiếu SP thật…); bị đổi sang
                # skill khác (hỗn loạn, phản bội, combo) không tính
                key = (att.npc or "nv", want)
                self.refused[key] = self.refused.get(key, 0) + 1
                self.refused_now.add(key)
                if self.refused[key] >= 3:
                    self.banned.add(key)
                self._say("⚠️ %s gửi %s nhưng server dùng %s -> lần sau tránh skill này"
                          % (self._who(att), skill_name(want), skill_name(sk)))

    # ---- lượt
    def _who(self, u):
        if u.main:
            return "NV"
        d = npc_info(u.npc)
        return u.name or ((d[4] if len(d) > 4 and d[4] else "VT%d" % u.npc) if d else str(u.npc))

    def rule_of(self, u):
        """Rule app đặt cho đơn vị (``client.rules``): "nv" cho nhân vật, mã võ tướng cho võ tướng."""
        rules = getattr(self.c, "rules", None) or {}
        return rules.get("nv" if u.main else str(u.npc))

    def learned(self, u, sid):
        """Dame thật / mục tiêu của ``sid`` so với đánh thường của chính đơn vị này (cần ≥ 3 lần mỗi bên)."""
        L = getattr(self.c, "dmg_learn", None)
        if not L:
            return None
        key = "nv" if u.main else u.npc
        a, b = L.get((key, sid)), L.get((key, ATTACK))
        if not a or not b or a[0] < 3 or b[0] < 3 or not a[2] or not b[2] or not b[1]:
            return None
        return (a[1] / float(a[2])) / (b[1] / float(b[2]))

    def _learn(self, att, sk, targets):
        """Ghi dame thật của 1 đòn của mình (tổng HP địch mất, số mục tiêu trúng)."""
        dmg = hits = 0
        for dc, dr, _res, attrs in targets:
            u = self.units.get((dc, dr))
            if u is None or u.ally:
                continue
            d = sum(-v for k, v in attrs if k == HP and v < 0)
            if d > 0:
                dmg += d
                hits += 1
        if not hits:
            return
        L = self.c.__dict__.setdefault("dmg_learn", {})
        key = ("nv" if att.main else att.npc, sk)
        for k in (key, key + (self._ctx(),)):          # chung + theo loại trận (boss / quái) để so skill với nhau
            row = L.setdefault(k, [0, 0, 0])
            if row[0] >= LEARN_CAP:                    # giảm nửa, giữ trung bình: lần đo mới nặng ký hơn
                row[0], row[1], row[2] = row[0] / 2.0, row[1] / 2.0, row[2] / 2.0
            row[0] += 1
            row[1] += dmg
            row[2] += hits

    def _ctx(self):
        return "boss" if any(u.kind in BOSS_KINDS for u in self.units.values() if not u.ally) else "mob"

    def raw(self, u, sid, bump=False):
        """Dame thật / mục tiêu của ``sid`` cho đơn vị ``u`` trong loại trận hiện tại -> (số lần, trung bình, số lần
        dùng thử). ``bump``: ghi thêm 1 lần dùng thử (AI thử skill chưa đo)."""
        key = ("nv" if u.main else u.npc, sid, self._ctx())
        T = self.c.__dict__.setdefault("dmg_tries", {})
        if bump:
            T[key] = T.get(key, 0) + 1
        row = (getattr(self.c, "dmg_learn", None) or {}).get(key)
        if not row or not row[2]:
            return 0, 0.0, T.get(key, 0)
        return row[0], row[1] / float(row[2]), T.get(key, 0)

    def potion(self, kind, need, any_key=False):
        """Thuốc ``kind`` ("hp" / "sp") trong túi (legend_items) -> (mã, tên, lượng hồi): món nhỏ nhất đủ bù ``need``,
        không món nào đủ thì món hồi nhiều nhất. Chỉ đồ ăn / thuốc (kd 17/18, thuộc tính HP / SP), không đụng đồ khác.
        ``any_key``: kể cả thuốc chưa có trên phím tắt (game 2.7 chỉ dùng được thuốc trên phím)."""
        inv = getattr(self.c, "inv", None) or {}
        bag = inv.get("bag") or {}
        if not bag:
            return None
        try:
            from .legend_items import _json
            from .realm_login import potion_heal
            from .legend_lohk import item_name
        except Exception:
            return None
        data = _json("items_gamedata.json") or {}
        used = getattr(self, "_used_items", {})
        cand = {}
        for it in list(bag.values()):
            iid = it.get("id")
            if not any_key and getattr(self.c, "signed", False) and not (self.c.taps is not None and self.c.taps.has_item(iid)):
                continue
            if not iid or (it.get("qty") or 0) - used.get(iid, 0) <= 0:
                continue
            h = potion_heal(data.get(hex(iid)) or {})
            amt = (h or (0, 0))[0 if kind == "hp" else 1]
            if amt > 0:
                cand[iid] = amt
        if not cand:
            return None
        ok = [i for i, a in cand.items() if a >= need]
        iid = min(ok, key=lambda i: cand[i]) if ok else max(cand, key=lambda i: cand[i])
        return iid, item_name(iid), cand[iid]

    def extras_of(self, u):
        """{skill: "VK" | "Hồn"} thêm cho võ tướng ``u`` (vũ khí chuyên dụng + hồn đang gắn), chỉ skill bấm được."""
        if u.main or not u.mine:
            return {}
        out = {}
        w = weapon_skill(u.npc, self.pets.get(u.npc))
        if w and skill(w):
            out[w] = "VK"
        for k in soul_skills(u.npc, getattr(self.c, "souls", None)):
            if skill(k) and k not in out:
                out[k] = "Hồn"
        return out

    def skills_of(self, u):
        if u.main:
            sks = [s for s, lv in self.my_skills.items() if lv and skill(s)]
        else:
            sks = pet_skills(u.npc, self.pets.get(u.npc))
            sks += [k for k in self.extras_of(u) if k not in sks]
        if u.mine and getattr(self.c, "signed", False) and self.c.taps is not None:
            sks = self.c.taps.reach(u, sks)      # game 2.7: chỉ bấm được skill trên phím tắt (tap_fight)
        key = "nv" if u.main else u.npc
        return [s for s in sks if self.can_summon(u, s) and (key, s) not in self.banned and (key, s) not in self.refused_now]

    def can_summon(self, u, sid):
        if sid not in SUMMON:
            return True
        ok = has_summon(sid, None if u.main else self.pets.get(u.npc) or {},
                        ((getattr(self.c, "inv", None) or {}).get("char") if u.main else None))
        if not ok and (u.npc, sid) not in self._no_summon:
            self._no_summon.add((u.npc, sid))
            self._say("⚠️ %s không đeo đồ triệu hồi nên game không cho dùng %s: bot bỏ qua skill này" % (self._who(u), skill_name(sid)))
        return ok

    def _tag(self, u, sid):
        t = self.extras_of(u).get(sid) if u is not None else None
        return " [%s]" % t if t else ""

    def _list_skills(self):
        """Đầu trận: 1 dòng / võ tướng của mình liệt kê skill bot thấy (đánh dấu [VK] / [Hồn]); chỉ ghi khi đổi."""
        for u in sorted((x for x in self.units.values() if x.mine and not x.main), key=lambda x: x.pos):
            sks = self.skills_of(u)
            ex = self.extras_of(u)
            line = ", ".join(skill_name(k) + (" [%s]" % ex[k] if k in ex else "") for k in sks) or "chỉ đánh thường"
            if self._listed.get(u.npc) != line:
                self._listed[u.npc] = line
                self._say("📋 %s: %s" % (self._who(u), line))

    def _team_dmg(self, mine, foes):
        """Dame cả đội / lượt ước từ số đo thật: mỗi đơn vị lấy skill dame đo được mạnh nhất còn đủ SP (dame /
        mục tiêu x số mục tiêu). Đơn vị nào chưa đo skill nào -> None (chưa biết)."""
        total = 0.0
        for u in mine:
            best = 0.0
            for sid in self.skills_of(u) + [ATTACK]:
                s = skill(sid) or {}
                if not s.get("atk") or s.get("sp", 0) > u.sp:
                    continue
                n, avg = self.raw(u, sid)[:2]
                if n >= 1 and avg > 0:
                    best = max(best, avg * min(max(1, s.get("n", 1)), len(foes)))
            if best <= 0:
                return None
            total += best
        return total or None

    def _call_pet(self, skip):
        """Gọi 1 võ tướng đang mang mà chưa có trên sân (C:13-01 thay lệnh nhân vật lượt này). Con đã ra sân rồi chết thì
        không gọi lại; gọi 3 lần không ra thì thôi. -> ô nhân vật nếu đã gọi, None nếu không."""
        me = next((u for u in self.units.values() if u.main and controllable(u)), None)
        if me is None or me.pos in skip:
            return None
        here = {u.rid for u in self.units.values() if u.mine and not u.main}
        for n in here:
            self._called[n] = 9
        if len(here) >= 4:
            return None
        r = getattr(self.c, "roster", None) or {}
        have = [p["npc"] for _s, p in sorted((r.get("pets") or {}).items()) if p.get("npc")]
        line = [n for n in r.get("lineup") or [] if n in have]
        n = next((n for n in line + have if self._called.get(n, 0) < 3), None)
        if n is None:
            return None
        self._called[n] = self._called.get(n, 0) + 1
        d = npc_info(n)
        self._say("[L%d] 📣 gọi %s ra trận (đang có %d võ tướng)" % (
            self.turns, d[4] if d and len(d) > 4 and d[4] else "võ tướng %d" % n, len(here)))
        taps = getattr(self.c, "taps", None)
        if taps is not None and getattr(self.c, "signed", False):   # game 2.7: bấm nút trong game thay vì gửi lệnh
            slot = next((s for s, p in (r.get("pets") or {}).items() if p.get("npc") == n), 0)
            taps.call_pet(me.pos, n, slot)
        else:
            self.c.send(0x13, 0x01, struct.pack("<H", n))
        return me.pos

    def game_ordered(self, pos):
        """VPN, AUTO tắt, trận phải gọi thêm võ tướng (Boss quân đoàn): game / fen vừa ra lệnh cho ô ``pos``. Là nhân vật
        thì gọi võ tướng NGAY SAU lệnh đó: server lấy lệnh tới sau cùng và ~0,1 giây sau lệnh cuối mới đánh (pcap 23/12);
        gọi trước như lúc AUTO bật thì bị lệnh của game đè mất. Game gửi lại lệnh trong cùng lượt thì gọi lại đúng con đó."""
        if not (self.call_pets and self.battle):
            return
        me = next((u for u in self.units.values() if u.main), None)
        if me is None or me.pos != tuple(pos):
            return
        if self._recall is not None:
            self.c.send(0x13, 0x01, struct.pack("<H", self._recall))
            return
        before = dict(self._called)
        if self._call_pet(()) is not None:
            self._recall = next((n for n, k in self._called.items() if k < 9 and k != before.get(n, 0)), None)

    def _turn(self, skip=()):
        """``skip``: ô đã có lệnh lượt này (người chơi bấm trước) -> không ra lệnh nữa."""
        self.turns += 1
        if self.call_pets:
            called = self._call_pet(skip)
            if called is not None:
                skip = tuple(skip) + (called,)
        units = list(self.units.values())
        for u in units:                     # sót gói hết trạng thái (S:35-01): coi như hết sau 7 lượt
            for k, t in list(u.st_at.items()):
                if self.turns - t > 7:
                    setattr(u, STATUS_ATTR[k], 0)
                    del u.st_at[k]
        for u in units:
            if u.mine and u.alive and u.faint in SOFT_BAD and u.pos not in skip:
                self._say("[L%d] 😵 %s đang bị hỗn loạn: lượt này game không cho ra lệnh, bỏ qua" % (self.turns, self._who(u)))
        mine = sorted((u for u in units if u.mine and controllable(u) and u.pos not in skip),
                      key=lambda u: not u.main)
        foes = [u for u in units if not u.ally and u.alive]
        if not mine or not foes:
            return
        self.ai.turn = self.turns
        self.ai.team = (getattr(self.c, "rules", None) or {}).get("_team") or {}
        self.ai.raw = self.raw
        self.ai.potion = self.potion
        self.ai.can = {"hp": False, "sp": False}
        for u in mine:                      # đội có ai dùng được skill hồi máu / hồi SP lượt này (không thì dùng thuốc)
            ks, ru = self.skills_of(u), self.rule_of(u)
            if (ru or {}).get("mode") == "pick" and ru.get("skills"):
                ks = [k for k in ks if k in ru["skills"]]
            for kind in ("hp", "sp"):
                for k in care_pool(ks, ru, kind):
                    sd = skill(k) or {}
                    if sd.get("sp", 0) > u.sp:
                        continue
                    if kind == "hp" and sd.get("heal"):
                        self.ai.can["hp"] = True
                    if kind == "sp" and (sd.get("sprec") or _hpsp(sd)):
                        self.ai.can["sp"] = True
        self.ai.team_dmg = self._team_dmg(mine, foes)
        self._used_items = {}
        for u in units:                     # đơn vị đánh dame: buff / khiên ưu tiên trước
            if u.ally:
                r = self.rule_of(u) if u.mine else None
                u.dealer = ((r or {}).get("mode") or "smart") != "support" if u.mine else u.kind in PEOPLE
        if self.smart:
            try:
                self.ai.track_cc(units)
            except Exception:
                pass
        for me in mine:
            sid, tgt, why = ATTACK, foes[0], "thường"
            if self.smart:
                try:
                    self.ai.extra = {k for k, t in self.extras_of(me).items() if t == "VK"}
                    self.ai.learned = self.learned
                    rule = self.rule_of(me)
                    if getattr(self.c, "signed", False) and self.c.taps is not None:
                        rule = self.c.taps.rule(me, rule)
                    sid, tgt, why = self.ai.decide(me, self.skills_of(me), units, rule=rule)
                    if tgt is None:
                        sid, tgt, why = ATTACK, foes[0], "dự phòng"
                except Exception as e:                   # bất kỳ lỗi nào: đánh thường
                    self.errors += 1
                    sid, tgt, why = ATTACK, foes[0], "lỗi AI: %s" % e
            if isinstance(sid, tuple):              # ("item", mã đồ, tên): nhân vật dùng thuốc trong túi
                _k, iid, name = sid
                self._used_items[iid] = self._used_items.get(iid, 0) + 1
                # C:32-02 dùng đồ trong trận: cùng bố cục C:32-01, mã đồ thay mã skill. Suy từ TS Realm (capture 27/11
                # "02 00 nguồn đích mã đồ đuôi"), CHƯA có capture TS Legend.
                self.c.send(0x32, 0x02, bytes(me.pos) + bytes(tgt.pos) + struct.pack("<H", iid)
                            + bytes([self.rnd.randint(1, 220), self.rnd.randint(0, 255)]))
                self._say("[L%d] %s -> dùng vật phẩm %s cho %s (%s) @%s" % (self.turns, self._who(me), name,
                                                                         _short(tgt), why, tgt.pos))
                continue
            self.sent[me.pos] = sid
            self.sent_to[me.pos] = tgt.pos
            self.c.send(0x32, 0x01, bytes(me.pos) + bytes(tgt.pos) + struct.pack("<H", sid)
                        + bytes([self.rnd.randint(1, 220), self.rnd.randint(0, 255)]))
            if self.smart and (sid != ATTACK or why != "dmg"):
                mode = (self.rule_of(me) or {}).get("mode") or "smart"
                self._say("[L%d] %s -> %s%s (%s) @%s%s" % (self.turns, self._who(me), skill_name(sid),
                                                           self._tag(me, sid), why, tgt.pos,
                                                           "" if mode == "smart" else " ‹%s›" % RULE_NAME.get(mode, mode)))
