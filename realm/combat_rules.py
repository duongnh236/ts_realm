"""Luật đánh thêm cho ``train_bot.combat`` (gắn lúc chạy, không sửa file của ts_bot).

Theo Battle AI của TS Manager (APK + bản PC):
  * Sau Hồi Sinh: đồng đội dính Hỗn Loạn / đóng băng / trói / choáng / ngủ / độc -> giải.
    Thứ tự người được giải: NV hệ Thủy/Địa > NV hệ Phong/Hỏa > NV khác > Tướng.
  * Dịch có buff đáng giải (Nhân Giả Vô Địch, Kết Giới, Linh Kính, Băng Tường) -> giải buff.
    ``dispel_mode: "all"`` để giải cả 46 loại buff.
  * Địch có Đẩu Chuyển (13021) -> giải TRƯỚC MỌI VIỆC, kể cả hồi sinh (``dau_chuyen_first``).
  * Dịch đang có Kết Giới -> không đánh vào, đánh con khác trong lúc chờ giải.
  * Kiểu đánh boss: ``full_attack`` bỏ khiên/buff, ``survive`` khiên trước, ``auto`` chỉ khiên
    khi máu ô mình <= ``auto_guard_hp`` (mặc định 50%).
"""
from __future__ import annotations

import json
import logging
import os
import threading

from . import npc_danger
from . import skill_power
from . import status_logic as sl

log = logging.getLogger("bot")

CLEANSE_NAMES = {
    14022: "Giải Hỗn Loạn", 20015: "Tứ Nhân Giải Loạn", 14007: "Giải Mê", 11015: "Tan Băng",
    14014: "Giải Độc", 20019: "Giải Thoát", 11025: "Trạng Giải", 11040: "C.Giải Trừ",
    11031: "Giải Thuật", 20050: "Giải Trừ Cường",
}

_lock = threading.Lock()
_claims = {}
_item_used = {}
_installed = False
RULES = {"cleanse": True, "dispel": True, "dispel_mode": "worthy", "avoid_barrier": True,
         "boss_style": "auto", "auto_guard_hp": 0.5,
         # AI đánh 40 NPC theo thứ tự vai trò của TS Manager (party_battle_roles_policy)
         "dau_chuyen_first": True,
         # Giải Đẩu Chuyển xong mà ô đó vẫn có (boss buff lại / giải trượt) -> không giải lại ô đó trong
         # chừng ấy lượt, đánh con khác (log 27/11 tầng 38: giải 4 lượt liền rồi cả đội chết).
         "dau_chuyen_retry_gap": 2,
         # Máu party < party_hp_emergency thì hồi máu TRƯỚC cả giải Đẩu Chuyển.
         "heal_before_dau_chuyen": True,
         # Chế độ KHÔNG dùng skill hồi máu (Trí nhân vật thấp, hồi được rất ít - user 27/11): ai chết
         # thì hồi sinh, và hồi sinh đứng trước cả giải Đẩu Chuyển.
         "skip_heal_modes": ["npc40", "nhi_kieu"], "revive_before_dau_chuyen": True,
         # Unit có skill hồi sinh: đánh skill dame nhưng chừa đủ SP cho 1 lần hồi sinh.
         "reserve_revive_sp": True,
         "npc40_ai": "ts_manager", "tsm_modes": ["npc40", "nhi_kieu", "boss"], "party_hp_emergency": 0.5, "guard_hp": 0.5,
         "guard_outnumbered_by": 2,
         # Buff theo chế độ: {"boss"|"npc40"|"nhi_kieu": {"char": {"skill": id, "target": "pet"|"char"},
         # "pet": {...}}} (app chọn, realm.loadout.apply ghi vào). Rỗng = không buff.
         # "boss_buffs" = tên cũ của mode_buffs["boss"].
         "mode_buffs": {}, "boss_buffs": {}, "buff_min_gap": 3,
         # Boss TG: mọi con địch còn lại đều có Kim Chung Tráo (phản dame) mà không giải được ->
         # "hold" = phòng thủ chờ hết / chờ đồng đội giải, "attack" = vẫn đánh.
         "reflect_policy": "hold",
         # Boss TG: bước bỏ qua trong trận ("heal" = skill hồi máu, "sp_restore" = skill hồi SP).
         # Hồi SP trong boss chỉ khi có người SP < boss_sp_below.
         "boss_skip": ["heal"], "boss_sp_below": 0.3,
         # Boss TG hệ Địa (1) / Thủy (2): ưu tiên Bộc Cầm (10033) khống chế boss (Dương 04/12).
         "boss_lock_skill": 10033, "boss_lock_elements": [1, 2], "boss_lock_tries": 3,
         # 40 NPC / Nhị Kiều / Boss TG: con có skill nguy hiểm (realm/npc_danger.py) bị đánh trước,
         # cùng mức thì con ít máu. danger_min_tier: 1 = cả skill đánh toàn phe, 2 = khống chế mềm /
         # Kết Giới trở lên, 3 = chỉ phản dame + khống chế cứng diện rộng.
         "danger_first": True, "danger_min_tier": 1,
         # Con địch còn rất ít máu (<= finish_hp, hoặc <= finish_ratio máu tối đa) -> kết liễu trước cả con
         # nguy hiểm (log 30/11 tầng 38: Ngô Cương còn 183/10359 HP sống suốt 7 lượt, trói liên tục).
         "finish_first": True, "finish_hp": 1500, "finish_ratio": 0.12,
         # Chia dame: mục tiêu đã có đủ người đánh để chết trong lượt này thì người sau đánh con khác.
         "spread_damage": True,
         # Địch còn >= anti_cc_min con biết khống chế: nhân vật có Linh Kính + skill giải/hồi sinh tự soi
         # Linh Kính lên mình trước (khống chế bị dội về người tung), để còn người đi giải.
         "anti_cc_mirror": True, "anti_cc_min": 2,
         # Chế độ (ngoài boss) mà bước đánh tự động chọn skill theo dame wiki (auto_attack) thay cho ts_bot.
         # Skill đánh chọn trong app vẫn được ưu tiên. Thêm chế độ phó bản tuần vào đây khi có.
         "damage_modes": ["npc40", "nhi_kieu"],
         # 40 NPC / Nhị Kiều: nhân vật đánh dame trước (còn skill dame đủ SP), hết mới hỗ trợ.
         "char_damage_first": True}

_realm_rules = threading.local()   # .only = True: chỉ đọc luật skill do app chọn


def _is_realm_rule(rule):
    return isinstance(rule, dict) and str(rule.get("tag") or "").startswith("realm_")


_buff_cast = {}      # (nhóm, chế độ, hàng, cột, loại buff) -> (thế hệ trận, lượt) lần buff gần nhất
_SKILL_KIND = {}     # skill buff -> ô trạng thái (kind) server dùng, học từ S:053-001 trong trận


def _learn_kinds(status_by_kind):
    for by_kind in (status_by_kind or {}).values():
        for kind, sid in (by_kind or {}).items():
            try:
                _SKILL_KIND[int(sid)] = kind
            except (TypeError, ValueError):
                pass


def buff_group(skill):
    """Loại buff: cùng ô trạng thái (đã thấy trong trận) thì coi là cùng loại, buff sau đè buff trước."""
    kind = _SKILL_KIND.get(int(skill))
    return ("k", kind) if kind is not None else ("s", int(skill))


def _owner(combat, state, unit, tag):
    return state.label + (":char:" if unit == combat.config.UNIT_CHAR else ":pet:") + tag


def _group(state):
    g = getattr(state, "party_idx", None)
    return state.label if g is None else g


def _unit_pos(combat, state, unit):
    row = combat._hang_cua(state, unit) if hasattr(combat, "_hang_cua") else (
        getattr(state, "char_row", 3) if unit == combat.config.UNIT_CHAR else 2)
    return row, state.my_atype


def self_locked(combat, state, unit):
    """Ô của mình đang bị khống chế cứng -> server bỏ lệnh lượt này (không có ACK)."""
    return sl.is_hard_locked(getattr(state, "status_by_kind", None) or {}, _unit_pos(combat, state, unit))


_support_ids = set()     # role_id (hex) của unit phe ta có skill giải / hồi sinh -> được giải khống chế trước


def _role_of(state, pos):
    return str(getattr((getattr(state, "allies", None) or {}).get(pos), "name", "") or "")


def note_support(combat, state, unit, skills):
    role = _role_of(state, _unit_pos(combat, state, unit))
    if role and (any(s in sl.CLEANSE_SKILLS for s in skills or ()) or _revive_skill(combat, skills) is not None):
        _support_ids.add(role)


# ---- chia dame theo mục tiêu ----
_dmg_seen = {}        # role_id hex -> dame 1 mục tiêu gần đây (trung bình trượt)
_reserved = {}        # (nhóm, thế hệ, lượt) -> {ô địch: dame đã hẹn}
DMG_UNKNOWN = 3000    # chưa thấy unit này đánh bao giờ


_skill_dmg = {}       # role_id hex -> {mã skill: [dame lên 1 mục tiêu (trung bình trượt, quy cùng hệ), số lần]}
SKILL_DMG_MIN = 3     # đo đủ chừng này lần mới tin số đo
_team_dmg = {}        # role_id hex -> tổng dame 1 lượt gần đây (mọi mục tiêu), để chọn ai đáng hồi sinh

# Hệ: 1 Địa, 2 Thủy, 3 Hỏa, 4 Phong. Địa khắc Thủy, Thủy khắc Hỏa, Hỏa khắc Phong, Phong khắc Địa.
BEATS = {1: 2, 2: 3, 3: 4, 4: 1}


def element_factor(src, dst):
    """Hệ số dame theo hệ, ước từ trận tầng 38 (Phần Dã hệ Hỏa: Phong 3484, Hỏa 2502, Thủy 1254)."""
    if BEATS.get(src) == dst:
        return 1.25
    if BEATS.get(dst) == src:
        return 0.65
    return 1.0


def skill_element(sid):
    try:
        e = int(sid) // 1000
    except (TypeError, ValueError):
        return 0
    return e - 9 if 10 <= e <= 13 else 0       # 10xxx Địa, 11xxx Thủy, 12xxx Hỏa, 13xxx Phong


def _learn_path():
    try:
        from train_bot import _appdir
        return os.path.join(_appdir.app_dir(), "battle_learn.json")
    except Exception:
        return None


def load_learned():
    path = _learn_path()
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                db = json.load(f)
            _dmg_seen.update(db.get("dmg") or {})
            _team_dmg.update(db.get("team") or {})
            for role, by in (db.get("skills") or {}).items():
                _skill_dmg[role] = {int(k): list(v) for k, v in by.items()}
        except (OSError, ValueError):
            pass


def save_learned():
    """Nhớ dame từng unit ra file (cuối mỗi trận) để trận đầu lần chạy sau đã biết chia mục tiêu."""
    path = _learn_path()
    if not path:
        return
    with _lock:
        db = {"dmg": {k: round(v) for k, v in _dmg_seen.items()},
              "team": {k: round(v) for k, v in _team_dmg.items()},
              "skills": {k: {str(s): [round(v[0]), v[1]] for s, v in by.items()} for k, by in _skill_dmg.items()}}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(db, f)
    except OSError:
        pass


def note_damage(role, dmg):
    if role and dmg > 0:
        with _lock:
            old = _dmg_seen.get(role)
            _dmg_seen[role] = dmg if old is None else 0.5 * old + 0.5 * dmg


def note_skill_damage(role, sid, dmg):
    if role and dmg > 0:
        with _lock:
            rec = _skill_dmg.setdefault(role, {}).setdefault(int(sid), [dmg, 0])
            rec[0] = 0.7 * rec[0] + 0.3 * dmg
            rec[1] += 1


def skill_score(sid, role=None):
    """Điểm dame lên 1 mục tiêu theo wiki. Skill wiki không ghi hệ số (skill Thần Khí / đặc kỹ) thì ưu tiên số
    đo: dame thật của nó chia dame 1 điểm của chính unit này (tính từ các skill có hệ số đã đánh)."""
    prior = skill_power.single_target_score(sid)
    if not role or not skill_power.estimated(sid):
        return prior
    with _lock:
        seen = {k: tuple(v) for k, v in (_skill_dmg.get(role) or {}).items() if v[1] >= SKILL_DMG_MIN}
    if int(sid) not in seen:
        return prior
    unit = [v[0] / skill_power.single_target_score(k) for k, v in seen.items()
            if not skill_power.estimated(k) and k >= 10001 and skill_power.single_target_score(k) > 0]
    if not unit:
        return prior
    return seen[int(sid)][0] / (sum(unit) / len(unit))


def note_actions(tracker, events):
    """Học dame của từng unit phe ta từ S:050-001 (gọi sau mỗi ``tracker.apply``); dame 1 mục tiêu quy về
    cùng hệ."""
    units = getattr(tracker, "units", None) or {}
    total = {}
    for e in events or ():
        if getattr(e, "kind", None) != "action" or not e.source or not e.position:
            continue
        if e.source[0] not in (2, 3) or e.position[0] not in (0, 1):
            continue
        u, v = units.get(tuple(e.source)), units.get(tuple(e.position))
        payload = e.payload
        loss = sum(-c[1] for c in (payload[3] if len(payload) > 3 else ()) if c[0] == 25 and c[1] < 0)
        if u is not None and loss:
            role = bytes(u.role_id).hex()
            dmg = loss / element_factor(skill_element(e.skill_id), getattr(v, "element", 0))
            note_damage(role, dmg)
            note_skill_damage(role, e.skill_id, dmg)
            total[role] = total.get(role, 0) + loss
    for role, dmg in total.items():
        with _lock:
            _team_dmg[role] = max(dmg, 0.7 * _team_dmg.get(role, 0))


THREAT = {0: 1.0, 1: 2.0, 2: 3.5, 3: 5.0}     # mức nguy hiểm -> giá trị khi hạ được con đó


def _area(sid, p):
    """Các ô trúng khi nhắm ô ``p`` (hàng*10+cột): 3 mục tiêu = cột trái/phải cùng hàng (khớp gói 30/11 của
    Cường Chấn Điện, Địa Nha Tùng Sinh), 5 cùng hàng = cả hàng, 10 = toàn đội."""
    n = skill_power.targets(sid)
    row = p // 10
    if n >= 10:
        return [r * 10 + c for r in (0, 1) for c in range(5)]
    if n == 5:
        return [row * 10 + c for c in range(5)]
    if n == 3:
        return [row * 10 + c for c in (p % 10 - 1, p % 10, p % 10 + 1) if 0 <= c <= 4]
    return [p]


def _target_value(state, sid, p, hp, dmg, booked):
    """Giá trị nhắm ô ``p``: tổng (mức nguy hiểm x phần máu còn lại mà đòn này lấy được); đòn hạ được hẳn
    con đó thì thêm nửa giá trị."""
    units = getattr(getattr(state, "tracker", None), "units", None) or {}
    src = skill_element(sid)
    out = 0.0
    for q in _area(sid, p):
        left = hp.get(q, 0) - booked.get(q, 0)
        if hp.get(q, 0) <= 0 or left <= 0:
            continue
        u = units.get((q // 10, q % 10))
        est = dmg * element_factor(src, getattr(u, "element", 0))
        worth = THREAT.get(npc_danger.danger_of(state, q), 1.0)
        out += worth * (min(1.0, est / left) + (0.5 if est >= left else 0.0))
    return out


def spread(combat, state, d, offered, role):
    """Chọn lại mục tiêu cho đòn đánh: con nào hạ / gần hạ được mà nguy hiểm nhất (tính cả hệ khắc và dame đồng
    đội đã hẹn lượt này). Giữ nguyên skill. Ghi dame đã hẹn để tab khác biết."""
    if d is None or not RULES.get("spread_damage", True) or not hasattr(combat, "_col_reachable"):
        return d
    if getattr(state, "realm_mode", None) not in tuple(RULES.get("damage_modes") or ()):
        return d
    sid = getattr(d, "skill", None)
    if getattr(d, "b", None) not in getattr(state, "enemy_rows", (0, 1)) or not isinstance(sid, int):
        return d
    if tuple(getattr(state, "enemy_rows", (0, 1))) != (0, 1):
        return d                          # loạn đấu đứng phe kia: để nguyên
    normal = getattr(combat.config, "SKILL_NORMAL", 10000)
    if sid != normal and not combat._is_attack(sid):
        return d
    hp = {p: h for p, h in (getattr(state, "enemy_hp", None) or {}).items() if h > 0}
    pos = d.b * 10 + d.target
    if pos not in hp:
        return d
    dmg = float(_dmg_seen.get(role) or DMG_UNKNOWN)
    key = (_group(state),) + _fight_key(state)
    off, avoid, hidden = set(offered or ()), avoided(state), stealthed(state)
    if hidden and all((p // 10, p % 10) in hidden for p in hp):
        log.info("[%s] địch còn lại đều tàng hình -> phòng thủ chờ hiện", getattr(state, "label", ""))
        return combat.Decision(d.unit, d.atype, d.atype, getattr(combat.config, "SKILL_DEFEND", 17001), b=d.unit)
    with _lock:
        for k in [k for k in _reserved if k[0] == key[0] and k != key]:
            _reserved.pop(k, None)
        booked = _reserved.setdefault(key, {})
        hard = avoid - soft_reflect(state)
        cand = [p for p in hp if (p // 10, p % 10) not in hidden and (p // 10, p % 10) not in avoid
                and not any((q // 10, q % 10) in hard for q in _area(sid, p) if q in hp)
                and (not off or combat._col_reachable(p % 10, off))]
        if not cand:            # chỉ còn con phản dame / Kết Giới là thấy được: giữ mục tiêu, miễn không tàng hình
            cand = [p for p in hp if (p // 10, p % 10) not in hidden and p == pos]
        best = max(cand, key=lambda p: (round(_target_value(state, sid, p, hp, dmg, booked), 4), p == pos, -p),
                   default=None)
        if best is not None and best != pos and _target_value(state, sid, best, hp, dmg, booked) > 0:
            log.info("[%s] đổi mục tiêu ô %d -> %d (skill %s)", getattr(state, "label", ""), pos, best, sid)
            pos = best
            d = combat.Decision(d.unit, d.atype, pos % 10, sid, b=pos // 10)
        units = getattr(getattr(state, "tracker", None), "units", None) or {}
        for q in _area(sid, pos):
            if q in hp:
                u = units.get((q // 10, q % 10))
                booked[q] = booked.get(q, 0) + dmg * element_factor(skill_element(sid), getattr(u, "element", 0))
    return d


def _finishable(state, pos, hp):
    if not RULES.get("finish_first", True) or hp <= 0:
        return False
    if hp <= float(RULES.get("finish_hp", 1500)):
        return True
    u = (getattr(getattr(state, "tracker", None), "units", None) or {}).get((pos // 10, pos % 10))
    mx = int(getattr(u, "hp_max", 0) or 0)
    return bool(mx) and hp <= mx * float(RULES.get("finish_ratio", 0.12))


MIRROR_SKILLS = (10040, 10026)      # Thuẫn Thổ Linh Kính, Linh Kính


def try_mirror(combat, state, unit, skills, stat):
    """Địch nhiều con khống chế: nhân vật hỗ trợ (có skill giải / hồi sinh) soi Linh Kính lên chính mình."""
    if not RULES.get("anti_cc_mirror", True) or unit != combat.config.UNIT_CHAR or _dead(stat):
        return None
    if getattr(state, "realm_mode", None) not in tuple(RULES.get("damage_modes") or ()):
        return None
    sk = next((s for s in MIRROR_SKILLS if s in (skills or ()) and stat.sp >= combat._skill_cost(s)), None)
    if sk is None or not (any(s in sl.CLEANSE_SKILLS for s in skills) or _revive_skill(combat, skills) is not None):
        return None
    casters = [p for p, hp in (getattr(state, "enemy_hp", None) or {}).items()
               if hp > 0 and npc_danger.is_cc_caster(state, p)
               and not sl.is_hard_locked(getattr(state, "status_by_kind", None) or {}, (p // 10, p % 10))]
    if len(casters) < int(RULES.get("anti_cc_min", 2)):
        return None
    pos = _unit_pos(combat, state, unit)
    on = (getattr(state, "status_by_kind", None) or {}).get(pos) or {}
    if any(int(s) in npc_danger.REFLECT_CC for s in on.values()):
        return None
    gen, turn = _fight_key(state)
    ck = (_group(state), "mirror", pos[0], pos[1], gen)
    with _lock:
        last = _buff_cast.get(ck)
        if last is not None and 0 <= turn - last[1] < 2:      # vừa soi lượt trước, server chưa báo trạng thái
            return None
        _buff_cast[ck] = (gen, turn)
    log.info("[%s] địch còn %d con biết khống chế -> soi Linh Kính lên mình", state.label, len(casters))
    return combat.Decision(unit, state.my_atype, pos[1], sk, b=pos[0])


def boss_pos(state):
    """Ô (hàng, cột) của boss trong trận Boss TG = con địch còn sống có máu tối đa lớn nhất; và unit của nó."""
    units = getattr(getattr(state, "tracker", None), "units", None) or {}
    hp = getattr(state, "enemy_hp", None) or {}
    rows = tuple(getattr(state, "enemy_rows", (0, 1)))
    best = None
    for key, u in units.items():
        if key[0] not in rows or getattr(u, "hp_max", 0) <= 0:
            continue
        if hp.get(key[0] * 10 + key[1], getattr(u, "hp", 0)) <= 0:
            continue
        if best is None or u.hp_max > best[1].hp_max:
            best = (key, u)
    return best


def try_boss_lock(combat, state, unit, skills, stat, options):
    """Boss TG: boss hệ Thủy / Địa (``boss_lock_elements``) chưa bị khoá -> đánh Bộc Cầm 10033
    (``boss_lock_skill``) lên boss. Mỗi lượt chỉ 1 unit trong đội làm; mỗi trận thử tối đa
    ``boss_lock_tries`` lần liền không thấy dính (boss kháng) thì thôi."""
    if getattr(state, "realm_mode", None) != "boss" or _dead(stat):
        return None
    sk = int(RULES.get("boss_lock_skill", 10033))
    if sk not in (skills or ()) or getattr(stat, "sp", 0) < combat._skill_cost(sk):
        return None
    b = boss_pos(state)
    if b is None:
        return None
    pos, u = b
    if int(getattr(u, "element", 0) or 0) not in tuple(RULES.get("boss_lock_elements", (1, 2))):
        return None
    gen, turn = _fight_key(state)
    ck = (_group(state), "boss_lock", gen)
    if sl.is_hard_locked(getattr(state, "status_by_kind", None) or {}, pos):
        with _lock:
            last = _buff_cast.get(ck)
            if last is not None:
                _buff_cast[ck] = (last[0], last[1], 0)    # đã dính: hết khoá thì được thử lại từ đầu
        return None
    if pos in avoided(state):
        return None        # đang Linh Kính / phản dame: khống chế dội ngược
    with _lock:
        last = _buff_cast.get(ck)
        tries = last[2] if last is not None and last[0] == gen else 0
        if last is not None and last[0] == gen and turn - last[1] < 1:
            return None    # lượt này đã có unit khác đánh Bộc Cầm
        if tries >= int(RULES.get("boss_lock_tries", 3)):
            return None
        _buff_cast[ck] = (gen, turn, tries + 1)
    at = state.my_atype
    offered = combat._offered_targets(options, at)
    log.info("[%s] boss hệ %s -> %s đánh Bộc Cầm khống chế boss", state.label,
             {1: "Địa", 2: "Thủy"}.get(int(u.element), u.element), "nhân vật" if unit == combat.config.UNIT_CHAR else "pet")
    p = pos[0] * 10 + pos[1]
    if hasattr(combat, "_attack"):
        return combat._attack(unit, at, p, sk, offered[0] if offered else 1, offered)
    return combat.Decision(unit, at, pos[1], sk, b=pos[0])


def _dead(stat):
    return getattr(stat, "hp_max", 0) > 0 and getattr(stat, "hp", 0) <= 0


def _alive_allies(state):
    allies = getattr(state, "allies", None) or {}
    alive = {pos for pos, u in allies.items() if getattr(u, "hp", 0) > 0 or not getattr(u, "hp_max", 0)}
    return alive or None


_top_dispel_at = {}   # (nhóm, thế hệ trận, (hàng, cột)) -> lượt vừa giải Đẩu Chuyển ô đó


def _recent_top_dispels(state):
    """Các ô địch vừa bị giải Đẩu Chuyển trong ``dau_chuyen_retry_gap`` lượt gần đây (cùng trận)."""
    gap = int(RULES.get("dau_chuyen_retry_gap", 2) or 0)
    if gap <= 0:
        return set()
    gen, turn = _fight_key(state)
    grp = _group(state)
    with _lock:
        for k in [k for k in _top_dispel_at if k[0] == grp and k[1] != gen]:
            _top_dispel_at.pop(k, None)
        return {k[2] for k, t in _top_dispel_at.items()
                if k[0] == grp and k[1] == gen and 0 < turn - t <= gap}


def try_top_dispel(combat, state, unit, skills, stat, options):
    """Đẩu Chuyển trên người địch -> giải trước mọi việc (kể cả hồi sinh).
    Ô vừa giải lượt trước mà vẫn còn Đẩu Chuyển (boss buff lại) thì thôi, không giải lặp mãi."""
    if not RULES.get("dau_chuyen_first", True):
        return None
    skip = _recent_top_dispels(state)
    d = try_dispel(combat, state, unit, skills, stat, options, only=sl.TOP_PRIORITY_DISPEL, exclude=skip)
    if d is not None:
        gen, turn = _fight_key(state)
        pos = getattr(d, "_realm_pos", None)
        if pos is not None:
            with _lock:
                _top_dispel_at[(_group(state), gen, pos)] = turn
    return d


def try_cleanse(combat, state, unit, skills, stat, options):
    if not RULES.get("cleanse") or _dead(stat):
        return None
    sbk = getattr(state, "status_by_kind", None) or {}
    victims = sl.ally_cc(sbk, getattr(state, "ally_rows", (2, 3)), _alive_allies(state))
    if not victims:
        return None
    char_row = getattr(state, "char_row", 3)
    allies = getattr(state, "allies", None) or {}
    victims = {p: v for p, v in victims.items()
               if v[0] != "miss" or _team_dmg.get(_role_of(state, p), 0) >= float(RULES.get("cleanse_miss_dmg", 8000))}
    if not victims:
        return None

    def rank_of(pos):
        # người có skill giải / hồi sinh trước, rồi nhân vật khác, rồi tướng nhiều máu
        u = allies.get(pos)
        if str(getattr(u, "name", "") or "") in _support_ids:
            return -1
        r = sl.ally_ladder_rank(pos[0] == char_row, getattr(u, "element", None))
        return r if pos[0] == char_row else r + 1 - min(int(getattr(u, "hp_max", 0) or 0), 999999) / 1e6

    victims = dict(victims)
    while True:
        pick = sl.pick_cleanse(skills, stat.sp, combat._skill_cost, victims, rank_of=rank_of)
        if pick is None:
            return None
        skill, (row, col) = pick
        if combat._claim_target(state, "cleanse", (row, col), _owner(combat, state, unit, "cleanse"),
                                _claims, _lock, _group(state)):
            break
        victims.pop((row, col))          # đồng đội khác đã nhận giải ô này -> giải ô kế tiếp
    kind, sid = victims[(row, col)]
    log.info("[%s] giải khống chế: ô %d/%d dính %s (%s) -> %s", state.label, row, col,
             sl.skill_label(sid), kind, CLEANSE_NAMES.get(skill, skill))
    return combat.Decision(unit, state.my_atype, col, skill, b=row)


def _fight_key(state):
    tr = getattr(state, "tracker", None)
    return int(getattr(tr, "generation", 0) or 0), int(getattr(tr, "turn", 0) or 0)


MODE_NAMES = {"boss": "buff boss", "npc40": "buff 40 NPC", "nhi_kieu": "buff Nhị Kiều", "farm": "buff farm"}


def buff_mode(state):
    """Chế độ đang đánh để chọn bộ buff: 40 NPC / Nhị Kiều / farm (realm_mode) hoặc boss (boss_mode)."""
    rm = getattr(state, "realm_mode", None)
    if rm in ("npc40", "nhi_kieu", "boss", "farm"):
        return rm
    if getattr(state, "boss_mode", False):
        return "boss"
    return None


def _buff_cfg(mode, key):
    mb = (RULES.get("mode_buffs") or {}).get(mode)
    if mb is None and mode == "boss":
        mb = RULES.get("boss_buffs")
    return (mb or {}).get(key)


def try_buff(combat, state, unit, skills, stat, options):
    """Buff dame (hoặc buff người dùng chọn) trong trận boss / 40 NPC / Nhị Kiều.

    Dùng khi: đang ở chế độ có cấu hình buff, đã học skill, đủ SP, mục tiêu còn sống và CHƯA mang buff đó (đọc từ
    danh sách trạng thái S:053-001 / ``status_by_kind``). Server không báo trạng thái thì vẫn không
    buff lại trước ``buff_min_gap`` lượt kể từ lần buff trước trong cùng trận."""
    mode = buff_mode(state)
    if mode is None or _dead(stat):
        return None
    key = "char" if unit == combat.config.UNIT_CHAR else "pet"
    cfg = _buff_cfg(mode, key)
    if not cfg:
        return None
    try:
        skill = int(cfg.get("skill") or 0)
    except (TypeError, ValueError):
        return None
    if not skill or skill not in set(skills or ()) or stat.sp < combat._skill_cost(skill):
        return None
    col = state.my_atype
    row = getattr(state, "char_row", 3) if cfg.get("target") == "char" else 2
    tgt = getattr(state, "pet", None) if row == 2 else getattr(state, "char", None)
    if tgt is not None and getattr(tgt, "hp_max", 0) > 0 and getattr(tgt, "hp", 1) <= 0:
        return None
    sbk = getattr(state, "status_by_kind", None) or {}
    _learn_kinds(sbk)
    on = sbk.get((row, col)) or {}
    grp = buff_group(skill)
    # Mục tiêu đang mang đúng buff này, hoặc buff cùng loại (cùng ô trạng thái server) -> không buff trùng
    if skill in set(on.values()) or (grp[0] == "k" and grp[1] in on):
        return None
    gen, turn = _fight_key(state)
    # Ghi theo MỤC TIÊU + loại buff (không theo người buff): nhân vật vừa buff pet thì pet không buff
    # trùng lên chính nó cùng lượt / trong ``buff_min_gap`` lượt, kể cả khi server chưa báo trạng thái.
    ck = (_group(state), mode, row, col, grp)
    gap = max(1, int(RULES.get("buff_min_gap", 3) or 0))
    with _lock:
        last = _buff_cast.get(ck)
        if last is not None and last[0] == gen and 0 <= turn - last[1] < gap:
            return None
        _buff_cast[ck] = (gen, turn)
    log.info("[%s] %s: %s dùng %s lên %s", state.label, MODE_NAMES[mode], "nhân vật" if key == "char" else "pet",
             ((getattr(combat.config, "SKILL_INFO", {}) or {}).get(skill) or {}).get("name", skill),
             "nhân vật" if row != 2 else "pet")
    return combat.Decision(unit, state.my_atype, col, skill, b=row)


def try_dispel(combat, state, unit, skills, stat, options, only=None, exclude=()):
    """``only`` = tập buff giới hạn (vd. chỉ Đẩu Chuyển); None = theo ``dispel_mode``.
    ``exclude`` = các ô (hàng, cột) không giải lượt này."""
    if not RULES.get("dispel") or _dead(stat) or not getattr(state, "enemy_slots", None):
        return None
    offered = combat._offered_targets(options, state.my_atype)
    if not offered:
        return None
    alive = {(combat._row(p), combat._col(p)) for p in state.enemy_slots or []}
    buffed = sl.enemy_buffs(getattr(state, "status_by_kind", None) or {},
                            getattr(state, "enemy_rows", (0, 1)), alive,
                            worthy_only=RULES.get("dispel_mode", "worthy") != "all")
    if only is not None:
        buffed = {pos: b & only for pos, b in buffed.items() if b & only}
    if exclude:
        buffed = {pos: b for pos, b in buffed.items() if pos not in exclude}
    if only is None:
        # Ô vừa giải Đẩu Chuyển mà boss buff lại: bước giải buff thường cũng không đuổi theo nó
        recent = _recent_top_dispels(state)
        if recent:
            buffed = {pos: (b - sl.TOP_PRIORITY_DISPEL if pos in recent else b) for pos, b in buffed.items()}
            buffed = {pos: b for pos, b in buffed.items() if b}
    pick = sl.pick_dispel(skills, stat.sp, combat._skill_cost, buffed)
    if pick is None:
        return None
    skill, (b1, b2) = pick
    col = combat._resolve_target(b1 * 10 + b2, offered)
    if col is None:
        return None
    if not combat._claim_target(state, "break_protect", (b1, b2), _owner(combat, state, unit, "dispel"),
                                combat._break_claims, combat._break_lock, _group(state)):
        return None
    log.info("[%s] giải buff boss ô %d/%d (%s) -> skill %s", state.label, b1, b2,
             ", ".join(sl.skill_label(s) for s in sorted(buffed[(b1, b2)])), skill)
    d = combat.Decision(unit, state.my_atype, col, skill, b=b1)
    try:
        d._realm_pos = (b1, b2)
    except Exception:
        pass
    return d


def guard_allowed(state, stat) -> bool:
    """Kiểu đánh boss quyết định có được đặt khiên/buff phòng thủ không."""
    if not getattr(state, "boss_mode", False):
        return True
    style = RULES.get("boss_style", "auto")
    if style == "full_attack":
        return False
    if style == "survive":
        return True
    hp, mx = getattr(stat, "hp", 0), getattr(stat, "hp_max", 0)
    return not mx or hp <= mx * float(RULES.get("auto_guard_hp", 0.5))


def avoid_barrier(combat, state, offered, pos):
    """Dich dang co Ket Gioi -> doi sang con khac (it mau nhat) de khong phi dame, cho giai Ket Gioi."""
    if pos is None or not RULES.get("avoid_barrier", True) or not getattr(state, "support_combat", False):
        return pos
    avoid = sl.avoid_damage_targets(getattr(state, "status_by_kind", None) or {},
                                    getattr(state, "enemy_rows", (0, 1)))
    if (combat._row(pos), combat._col(pos)) not in avoid:
        return pos
    off = set(offered or ())
    alt = [(p, hp) for p, hp in (getattr(state, "enemy_hp", None) or {}).items()
           if hp > 0 and (combat._row(p), combat._col(p)) not in avoid
           and combat._col_reachable(combat._col(p), off)]
    if not alt:
        return pos  # con nao cung co Ket Gioi -> danh nhu cu
    new = min(alt, key=lambda x: x[1])[0]
    log.info("[%s] ô %d có Kết Giới / phản dame -> đánh ô %d trước, chờ giải", state.label, pos, new)
    return new


def danger_target(combat, state, offered, pos):
    """Chế độ TSM: địch có skill nguy hiểm (phản dame, khống chế diện rộng...) -> đánh nó trước.
    Bỏ qua con đang có Kết Giới / phản dame (chờ giải). Không có con nguy hiểm -> giữ ``pos``."""
    if pos is None or not RULES.get("danger_first", True) or not _use_tsm(state):
        return pos
    avoid = sl.avoid_damage_targets(getattr(state, "status_by_kind", None) or {},
                                    getattr(state, "enemy_rows", (0, 1)))
    off = set(offered or ())
    cand = [(p, hp) for p, hp in (getattr(state, "enemy_hp", None) or {}).items()
            if hp > 0 and (combat._row(p), combat._col(p)) not in avoid
            and combat._col_reachable(combat._col(p), off)]
    hidden = stealthed(state)
    seen = [c for c in cand if (c[0] // 10, c[0] % 10) not in hidden]
    if seen:
        cand = seen
        if (pos // 10, pos % 10) in hidden:
            pos = min(seen, key=lambda x: x[1])[0]
    dying = [(p, hp) for p, hp in cand if _finishable(state, p, hp)]
    if dying and getattr(state, "realm_mode", None) in tuple(RULES.get("damage_modes") or ()):
        return min(dying, key=lambda x: (-npc_danger.danger_of(state, x[0]), x[1]))[0]
    new = npc_danger.pick(state, cand, int(RULES.get("danger_min_tier", 1)))
    if new is None or new == pos:
        return pos
    blocked = (combat._row(pos), combat._col(pos)) in avoid
    if blocked or npc_danger.danger_of(state, new) > npc_danger.danger_of(state, pos):
        log.info("[%s] ô %d có skill nguy hiểm (mức %d, NPC %s) -> đánh trước ô %d", state.label, new,
                 npc_danger.danger_of(state, new), sorted(npc_danger.enemy_tids(state, new)), pos)
        return new
    return pos


def _revive_skill(combat, skills):
    is_rev = getattr(combat, "_is_revive", None)
    if is_rev is None:
        return None
    return next((s for s in (skills or ()) if is_rev(s)), None)


def attack_sp(combat, state, skills, sp):
    """SP được phép tiêu cho skill dame: chừa lại SP 1 lần hồi sinh (40 NPC / Nhị Kiều)."""
    if (not RULES.get("reserve_revive_sp", True)
            or getattr(state, "realm_mode", None) not in tuple(RULES.get("damage_modes") or ())):
        return sp
    rev = _revive_skill(combat, skills)
    if rev is None:
        return sp
    return max(0, sp - int(combat._skill_cost(rev) or 0))


def _party_hp_ratio(state):
    """Tỉ lệ máu các ô phe ta CÒN SỐNG (con đã chết thì hồi máu toàn party cũng không cứu được, để
    hồi sinh lo)."""
    units = [u for u in (getattr(state, "allies", None) or {}).values()
             if getattr(u, "hp_max", 0) > 0 and getattr(u, "hp", 0) > 0]
    if not units:
        return 1.0
    return sum(max(0, u.hp) for u in units) / float(sum(u.hp_max for u in units))


def _alive_count(hp_by_pos):
    return sum(1 for hp in (hp_by_pos or {}).values() if hp > 0)


def _party_heal(combat, state, unit, skills, stat, tag):
    cfg = combat.config
    if (_party_hp_ratio(state) >= float(RULES.get("party_hp_emergency", 0.5))
            or cfg.SKILL_HEAL_ALL not in (skills or ()) or stat.sp < cfg.HEAL_SP_COST):
        return None
    at = state.my_atype
    low = state.lowest_hp_ally()
    ht = low.slot if (low is not None and getattr(low, "slot", None) is not None) else at
    hc = combat._hang_char_ta(state)
    if combat._claim_support_action(state, "heal_hp", (hc, ht), state.label + ":" + tag, stat.sp,
                                    combat._heal_decide):
        log.info("[%s] TSM: máu party < %d%% -> hồi máu toàn party", state.label,
                 int(float(RULES.get("party_hp_emergency", 0.5)) * 100))
        return combat.Decision(unit, at, ht, cfg.SKILL_HEAL_ALL, b=hc)
    return None


def _guard_first(state, stat):
    """guard_before_freeze của TS Manager: máu mình thấp HOẶC phe địch đông hơn -> khiên trước."""
    hp, mx = getattr(stat, "hp", 0), getattr(stat, "hp_max", 0)
    low = bool(mx) and hp <= mx * float(RULES.get("guard_hp", 0.5))
    allies = sum(1 for u in (getattr(state, "allies", None) or {}).values() if getattr(u, "hp", 0) > 0)
    enemies = _alive_count(getattr(state, "enemy_hp", None))
    outnumbered = bool(allies) and enemies - allies >= int(RULES.get("guard_outnumbered_by", 2))
    return low or outnumbered


def tsm_decide(combat, state, unit, skills, stat, options, tag, spam, fire_min, attack=None, skip=()):
    """Đẩu Chuyển trên địch (ưu tiên nhất, theo yêu cầu) -> thứ tự của TS Manager: hồi sinh -> hồi máu party khi nguy -> giải khống chế đồng đội ->
    (khiên trước nếu đang yếu / bị áp đảo) -> khống chế địch -> giải buff địch -> phá khiên -> buff người dùng chọn -> khiên ->
    hồi SP party -> đánh (tránh con có Kết Giới, ưu tiên con ít máu)."""
    if attack is None:
        def attack():
            d = combat._combat_attack(state, unit, skills, stat, options, spam, fire_min)
            return spread(combat, state, d, combat._offered_targets(options, state.my_atype),
                          _role_of(state, _unit_pos(combat, state, unit)))
    if getattr(stat, "hp_max", 0) > 0 and getattr(stat, "hp", 0) <= 0:
        return combat._combat_attack(state, unit, skills, stat, options, spam, fire_min)
    note_support(combat, state, unit, skills)
    if self_locked(combat, state, unit):
        # Đang bị khoá lệnh: không giữ chỗ hồi sinh / giải của đồng đội khác, lệnh này server cũng bỏ.
        return combat._combat_attack(state, unit, skills, stat, options, spam, fire_min)
    no_heal = "heal" in skip or getattr(state, "realm_mode", None) in tuple(RULES.get("skip_heal_modes") or ())
    heal = (lambda: None) if no_heal else (lambda: _party_heal(combat, state, unit, skills, stat, tag))
    revive = (lambda: combat._try_revive(state, unit, skills, stat, options))
    if (getattr(state, "realm_mode", None) in tuple(RULES.get("skip_heal_modes") or ())
            and RULES.get("revive_before_dau_chuyen", True)):
        first = revive
    elif RULES.get("heal_before_dau_chuyen", True):
        first = heal
    else:
        first = (lambda: None)
    if "sp_restore" in skip:
        sp_restore = (lambda: None)
    elif getattr(state, "realm_mode", None) == "boss":
        sp_restore = (lambda: boss_sp_restore(combat, state, unit, skills, stat))
    else:
        sp_restore = (lambda: combat._try_sp_restore(state, unit, skills, stat))
    def damage_first():
        # 40 NPC / Nhị Kiều: nhân vật còn skill dame đủ SP thì đánh trước, hết mới đi hỗ trợ
        # (khống chế, giải buff địch, buff, hồi SP) - yêu cầu user 27/11. Giải Đẩu Chuyển, hồi sinh,
        # hồi máu khi nguy, giải khống chế đồng đội vẫn đứng trước.
        if (unit != combat.config.UNIT_CHAR or not RULES.get("char_damage_first", True)
                or getattr(state, "realm_mode", None) not in tuple(RULES.get("damage_modes") or ())):
            return None
        normal = getattr(combat.config, "SKILL_NORMAL", 10000)
        if best_attack_skill(combat, skills, attack_sp(combat, state, skills, getattr(stat, "sp", 0))) == normal:
            return None
        if not attackable(combat, state, combat._offered_targets(options, state.my_atype)):
            return None      # con nào cũng phản dame / Kết Giới -> đi giải trước, không đứng thủ
        return attack()

    steps = (
        first,
        lambda: try_top_dispel(combat, state, unit, skills, stat, options),
        revive,
        heal,
        lambda: try_cleanse(combat, state, unit, skills, stat, options),
        lambda: try_mirror(combat, state, unit, skills, stat),
        lambda: try_boss_lock(combat, state, unit, skills, stat, options),
        damage_first,
        lambda: combat._try_protect(state, unit, skills, stat) if _guard_first(state, stat) else None,
        lambda: combat._try_cc(state, unit, skills, stat, options, "high"),
        lambda: combat._try_cc(state, unit, skills, stat, options, "low"),
        lambda: try_dispel(combat, state, unit, skills, stat, options),
        lambda: combat._try_break_enemy_protect(state, unit, skills, stat, options),
        lambda: try_buff(combat, state, unit, skills, stat, options),
        lambda: combat._try_protect(state, unit, skills, stat),
        sp_restore,
    )
    for step in steps:
        d = step()
        if d is not None:
            return d
    return attack()


def _low_sp_target(combat, state, unit, stat, thr):
    """Ô (hàng, cột) phe ta còn sống có SP thấp nhất dưới ``thr``; None nếu không ai."""
    cands = {}
    spmax = getattr(state, "ally_spmax", None) or {}
    for key, u in (getattr(state, "allies", None) or {}).items():
        if getattr(u, "hp", 0) <= 0:
            continue
        mx = spmax.get(key, getattr(u, "sp_max", 0)) or 0
        if mx > 0:
            cands[key] = getattr(u, "sp", 0) / mx
    at = state.my_atype
    own = ((getattr(state, "char_row", 3), at, getattr(state, "char", None)),
           (2, at, getattr(state, "pet", None)))
    for row, col, u in own:
        if u is None or (row, col) in cands or getattr(u, "hp_max", 0) > 0 and getattr(u, "hp", 0) <= 0:
            continue
        mx = getattr(u, "sp_max", 0) or 0
        if mx > 0:
            cands[(row, col)] = getattr(u, "sp", 0) / mx
    low = [(r, k) for k, r in cands.items() if r < thr]
    return min(low)[1] if low else None


def boss_sp_restore(combat, state, unit, skills, stat):
    """Boss TG: có người trong đội (kể cả chính mình / pet) SP < ``boss_sp_below`` (30%):
      1) có skill hồi SP toàn đội (Toàn Hồi Ma, cat 6) và đủ SP -> dùng skill;
      2) không thì NHÂN VẬT dùng thuốc SP trong túi lên người đó (C:050-002, capture 27/11 11:31).
    ts_bot tắt hồi SP trong boss nên phải tự làm ở đây."""
    if _dead(stat):
        return None
    thr = float(RULES.get("boss_sp_below", 0.3))
    low = _low_sp_target(combat, state, unit, stat, thr)
    if low is None:
        return None
    hc = combat._hang_char_ta(state) if hasattr(combat, "_hang_char_ta") else getattr(state, "char_row", 3)
    tag = "char" if unit == combat.config.UNIT_CHAR else "pet"
    pick = getattr(combat, "pick_sp_restore_skill", None)
    spr = pick(skills or ()) if pick else None
    if spr is not None and stat.sp >= combat._skill_cost(spr):
        claim = getattr(combat, "_claim_support_action", None)
        if claim is None or claim(state, "heal_sp", (hc, low[1]), state.label + ":" + tag + ":spr", stat.sp,
                                  getattr(combat, "_sprestore_decide", None)):
            log.info("[%s] Boss TG: SP ô %s dưới %d%% -> skill hồi SP toàn đội", state.label, low, int(thr * 100))
            return combat.Decision(unit, state.my_atype, low[1], spr, b=hc)
    if unit != combat.config.UNIT_CHAR or not RULES.get("boss_sp_item", True):
        return None
    finder = getattr(state, "realm_sp_item", None)
    pending = getattr(state, "realm_item_pending", None)
    if finder is None or pending is None:
        return None
    gen, turn = _fight_key(state)
    with _lock:
        if _item_used.get(_group(state)) == (gen, turn, low):
            return None              # đã cho thuốc ô này lượt này
    try:
        found = finder()
    except Exception:
        found = None
    if not found:
        return None
    slot, tid, heal = found
    src = (combat._hang_cua(state, unit) if hasattr(combat, "_hang_cua") else hc, state.my_atype)
    pending[src] = int(tid)
    with _lock:
        _item_used[_group(state)] = (gen, turn, low)
    log.info("[%s] Boss TG: SP ô %s dưới %d%% -> nhân vật dùng thuốc 0x%04x (+%d SP) lên ô đó",
             state.label, low, int(thr * 100), int(tid), int(heal or 0))
    return combat.Decision(unit, state.my_atype, low[1], int(tid), b=low[0])


def avoided(state):
    """Các ô địch đang mang buff phản dame / Kết Giới (không đánh vào cho tới khi giải xong)."""
    if not RULES.get("avoid_barrier", True):
        return set()
    return sl.avoid_damage_targets(getattr(state, "status_by_kind", None) or {},
                                   getattr(state, "enemy_rows", (0, 1)))


def soft_reflect(state):
    """Ô địch chỉ mang buff phản nhẹ (Hỏa Hộ Thân 30%): không nhắm thẳng nhưng đòn lan trúng không sao."""
    sbk = getattr(state, "status_by_kind", None) or {}
    out = set()
    for pos in avoided(state):
        bad = {s for s in sl._statuses(sbk, pos) if s in sl.DAMAGE_AVOID_BUFFS}
        if bad and bad <= sl.SOFT_REFLECT:
            out.add(pos)
    return out


def stealthed(state):
    """Các ô địch đang tàng hình (không chọn làm mục tiêu chính được)."""
    return sl.stealth_targets(getattr(state, "status_by_kind", None) or {}, getattr(state, "enemy_rows", (0, 1)))


def attackable(combat, state, offered):
    """Còn con địch sống, đánh tới được mà KHÔNG mang buff phản dame / Kết Giới."""
    avoid = avoided(state)
    off = set(offered or ())
    reach = getattr(combat, "_col_reachable", None)
    for p, hp in (getattr(state, "enemy_hp", None) or {}).items():
        if hp > 0 and (p // 10, p % 10) not in avoid and (
                not off or reach is None or reach(p % 10, off)):
            return True
    return not (getattr(state, "enemy_hp", None) or {})


def reflect_alive(combat, state):
    """Có con địch còn sống đang phản dame / Kết Giới -> chỉ đánh skill 1 mục tiêu (skill lan sẽ trúng nó)."""
    avoid = avoided(state) - soft_reflect(state)
    return any(hp > 0 and (p // 10, p % 10) in avoid
               for p, hp in (getattr(state, "enemy_hp", None) or {}).items())


FOCUS_SPREAD = 0.5     # còn con nguy hiểm: dame lan sang con khác chỉ tính nửa giá trị
LAST_SP_BAND = 0.9     # còn 1 con: các skill mạnh gần bằng nhau (>= 90%) thì lấy skill tốn SP cao nhất


def _damage_skill(combat, s):
    """Skill gây dame. Skill vừa đánh vừa khống chế (Thiên Băng Vũ, Sương Quyền, Huyền Kích) cũng tính, chỉ bỏ
    skill khống chế không có công thức dame."""
    return combat._is_attack(s) and (s not in getattr(combat, "CC_SKILLS", frozenset()) or skill_power.deals_damage(s))


def best_attack_skill(combat, skills, sp, enemies=1, single=False, role=None, focus=False, last=False,
                      stats=None):
    """Skill gây dame còn đủ SP, dame cao nhất (``skill_score``: wiki + số đo của unit ``role``).
    ``enemies`` = 1: dame lên 1 mục tiêu; > 1: cộng dame lên các con còn sống, ``focus`` (còn con nguy hiểm)
    thì phần lan chỉ tính nửa. ``single``: chỉ skill 1 mục tiêu. Bằng nhau thì skill tốn SP hơn; ``last`` (địch
    còn 1 con): gần bằng nhau cũng lấy skill tốn SP hơn (Dương 04/12). ``stats`` = (hệ số skill Trí, hệ số skill
    Công) của nhân vật (``skill_power.stat_factors``), không rõ thì None. Không có -> đánh thường."""
    normal = getattr(combat.config, "SKILL_NORMAL", 10000)
    cand = [s for s in (skills or ()) if s != normal and _damage_skill(combat, s)
            and combat._skill_cost(s) <= sp and (not single or skill_power.targets(s) <= 1)]
    if not cand:
        return normal
    order = list(skills)
    score = {}
    for s in cand:
        extra = max(1, min(skill_power.targets(s), int(enemies or 1))) - 1
        kind = 1.0 if not stats else stats[0] if skill_power.is_magic(s) else stats[1]
        score[s] = round(skill_score(s, role) * kind * (1 + extra * (FOCUS_SPREAD if focus else 1.0)), 4)
    if last and RULES.get("last_target_max_sp", True):
        top = max(score.values())
        cand = [s for s in cand if score[s] >= top * LAST_SP_BAND]
        return max(cand, key=lambda s: (combat._skill_cost(s), score[s], -order.index(s)))
    return max(cand, key=lambda s: (score[s], combat._skill_cost(s), -order.index(s)))


def _char_stats(combat, state, unit):
    """Hệ số Trí / Công của nhân vật (char_skills gắn ``state.realm_stats``); pet hoặc chưa rõ -> None."""
    fn = getattr(state, "realm_stats", None)
    if unit != combat.config.UNIT_CHAR or not callable(fn):
        return None
    try:
        return fn()
    except Exception:
        return None


def _boss_skill(combat, state, unit, skills, sp):
    """Skill đánh mặc định của nhân vật người dùng chọn cho Boss TG (luật tag realm_boss, ``loadout``).
    Pet, chưa chọn, chưa học hoặc thiếu SP -> None (bot tự chọn)."""
    if unit != combat.config.UNIT_CHAR:
        return None
    rules = (getattr(state, "battle_config", None) or {}).get("char")
    for r in rules if isinstance(rules, list) else ():
        if isinstance(r, dict) and r.get("tag") == "realm_boss":
            sid = int(r.get("skill") or 0)
            if sid in (skills or ()) and _damage_skill(combat, sid) and sp >= combat._skill_cost(sid):
                return sid
    return None


def _danger_alive(state):
    lv = int(RULES.get("danger_min_tier", 1))
    return any(hp > 0 and npc_danger.danger_of(state, p) >= lv
               for p, hp in (getattr(state, "enemy_hp", None) or {}).items())


def auto_attack(combat, state, unit, skills, stat, options, boss=False):
    """Bước đánh tự động theo dame (Boss TG, 40 NPC, Nhị Kiều; ``damage_modes``).
    Boss: skill dame lên 1 mục tiêu cao nhất (kể cả skill đánh nhiều con). Còn con nguy hiểm: nhắm con nguy
    hiểm nhất / ít máu nhất, chọn skill ưu tiên dame lên nó, dame lan tính nửa. Không có con nguy hiểm:
    skill tổng dame cao nhất lên các con còn sống, skill đánh nhiều con thì nhắm giữa cụm.
    Né con có Kết Giới / Kim Chung Tráo; Boss mà mọi con đều phản dame -> phòng thủ (reflect_policy)."""
    cfg = combat.config
    at = state.my_atype
    # như ts_bot: chỉ đánh khi có dữ liệu quái MỚI kể từ lần đánh trước của unit này
    gen_attr = "last_atk_gen_char" if unit == cfg.UNIT_CHAR else "last_atk_gen_pet"
    gen = getattr(state, "enemy_gen", None)
    if gen is not None:
        if getattr(state, gen_attr, -1) == gen:
            return None
        setattr(state, gen_attr, gen)
    es = getattr(state, "enemy_slots", None)
    if not es:
        return None
    offered = combat._offered_targets(options, at)
    fb = offered[0] if offered else 1
    pos = combat._lowest_hp_enemy(state, offered)
    if pos is None and hasattr(combat, "_train_target"):
        pos = combat._train_target(es, offered)
    if pos is not None and RULES.get("reflect_policy", "hold") == "hold":
        if (combat._row(pos), combat._col(pos)) in avoided(state):
            log.info("[%s] địch còn lại đều phản dame / Kết Giới -> %s phòng thủ chờ giải",
                     state.label, "nhân vật" if unit == cfg.UNIT_CHAR else "pet")
            row = combat._hang_cua(state, unit) if hasattr(combat, "_hang_cua") else (
                getattr(state, "char_row", 3) if unit == cfg.UNIT_CHAR else 2)
            return combat.Decision(unit, at, at, getattr(cfg, "SKILL_DEFEND", 17001), b=row)
    single = reflect_alive(combat, state)
    alive = _alive_count(getattr(state, "enemy_hp", None)) or len(es)
    enemies = 1 if boss or single else alive
    sp = getattr(stat, "sp", 0)
    # như ts_bot (quest): unit có skill hồi sinh / hồi máu giữ SP cho vai trò hồi, SP thấp thì đánh thường
    if (not boss and hasattr(combat, "_has_support_skill") and combat._has_support_skill(skills or ())
            and sp <= getattr(cfg, "SUPPORT_RESERVE_SP", 100)):
        sp = 0
    if not boss:
        sp = attack_sp(combat, state, skills, sp)
    danger = _danger_alive(state)
    sk = best_attack_skill(combat, skills, sp, enemies, single=single, role=_role_of(state, _unit_pos(combat, state, unit)),
                           focus=danger, last=alive < 2, stats=_char_stats(combat, state, unit))
    if boss:
        sk = _boss_skill(combat, state, unit, skills, sp) or sk
    if enemies > 1 and not danger and skill_power.targets(sk) > 1 and hasattr(combat, "_train_target"):
        center = combat._train_target(es, offered)
        if center is not None:
            pos = avoid_barrier(combat, state, offered, center)
    if hasattr(combat, "_attack"):
        return combat._attack(unit, at, pos, sk, fb, offered)
    return combat.Decision(unit, at, combat._col(pos) if pos is not None else fb, sk,
                           b=combat._row(pos) if pos is not None else 0)


def boss_attack(combat, state, unit, skills, stat, options):
    """Bước đánh của Boss TG: skill nhân vật người dùng chọn, không thì skill dame lên 1 mục tiêu cao nhất đủ SP, vào con
    ít máu nhất, né con có Kết Giới / Kim Chung Tráo. Mọi con đều phản dame -> phòng thủ (reflect_policy)."""
    return auto_attack(combat, state, unit, skills, stat, options, boss=True)


def _use_tsm(state):
    """AI đánh kiểu TS Manager (``tsm_decide``) cho các chế độ trong ``tsm_modes`` (40 NPC, Nhị Kiều)."""
    return (getattr(state, "support_combat", False)
            and getattr(state, "realm_mode", None) in tuple(RULES.get("tsm_modes") or ())
            and RULES.get("npc40_ai", "ts_manager") == "ts_manager")


def install(combat, rules: dict = None):
    """Bọc decide_char / decide_pet / _try_protect của ``train_bot.combat``."""
    global _installed
    if rules:
        RULES.update(rules)
    if _installed:
        return
    _installed = True
    load_learned()
    orig_char, orig_pet, orig_protect = combat.decide_char, combat.decide_pet, combat._try_protect
    orig_low, orig_pos = combat._lowest_hp_enemy, combat._enemy_target_pos
    orig_rules, orig_attack = getattr(combat, "_battle_rules", None), getattr(combat, "_combat_attack", None)

    # Luật skill đánh do app chọn (tag "realm_...") KHÔNG được chen trước hồi sinh / giải / hồi máu /
    # khiên: lúc ts_bot đọc luật thì ẩn chúng đi, tới bước TẤN CÔNG mới dùng (thay cho đánh tự động).
    def _battle_rules(state, unit_key):
        rules = orig_rules(state, unit_key) or []
        only = getattr(_realm_rules, "only", False)
        return [r for r in rules if _is_realm_rule(r) == only]

    def _combat_attack(state, unit, skills, stat, options, spam_attr, fire_min):
        if not _dead(stat):
            key = "char" if unit == combat.config.UNIT_CHAR else "pet"
            _realm_rules.only = True
            try:
                d = combat._custom_decision(state, unit, key, skills, stat, options)
            finally:
                _realm_rules.only = False
            if d is not None and d is not getattr(combat, "_CUSTOM_AUTO", object()):
                return d
            if _use_tsm(state) and getattr(state, "realm_mode", None) in tuple(RULES.get("damage_modes") or ()):
                return auto_attack(combat, state, unit, skills, stat, options)
        return orig_attack(state, unit, skills, stat, options, spam_attr, fire_min)

    def _support(state, unit, skills, stat, options):
        if not getattr(state, "support_combat", False):
            return None
        top = try_top_dispel(combat, state, unit, skills, stat, options)
        if top is not None:
            return top
        rv = combat._try_revive(state, unit, skills, stat, options)
        if rv is not None:
            return rv  # Hồi Sinh vẫn đứng đầu như ts_bot
        return (try_cleanse(combat, state, unit, skills, stat, options)
                or try_dispel(combat, state, unit, skills, stat, options)
                or try_buff(combat, state, unit, skills, stat, options))

    def _custom(state, unit, key, skills, stat, options):
        c = combat._custom_decision(state, unit, key, skills, stat, options)
        return None if c is getattr(combat, "_CUSTOM_AUTO", object()) else c

    def _boss(state, unit, skills, stat, options, tag, spam, fire_min):
        # Boss TG: AI TS Manager (hồi sinh, giải, khống chế trước), bước đánh dùng skill nhân vật chọn trong app
        # hoặc skill dame 1 mục tiêu cao nhất (wiki); không dùng luật riêng
        # Không dùng skill hồi máu trong trận boss (đã có hồi sinh); hồi SP chỉ khi SP < 30%.
        return tsm_decide(combat, state, unit, skills, stat, options, tag, spam, fire_min,
                          attack=lambda: boss_attack(combat, state, unit, skills, stat, options),
                          skip=tuple(RULES.get("boss_skip", ("heal",))))

    def decide_char(state, options, first_turn=False):
        cfg = combat.config
        combat._register_current_unit(state, cfg.UNIT_CHAR, state.skills_char)
        if _use_tsm(state) and getattr(state, "realm_mode", None) == "boss":
            return _boss(state, cfg.UNIT_CHAR, state.skills_char, state.char, options,
                         "char", "char_spam", getattr(cfg, "CHAR_FIRE_MIN_SP", 0))
        if _use_tsm(state):
            c = _custom(state, cfg.UNIT_CHAR, "char", state.skills_char, state.char, options)
            return c if c is not None else tsm_decide(
                combat, state, cfg.UNIT_CHAR, state.skills_char, state.char, options,
                "char", "char_spam", cfg.CHAR_FIRE_MIN_SP)
        d = _support(state, cfg.UNIT_CHAR, state.skills_char, state.char, options)
        return d if d is not None else orig_char(state, options, first_turn)

    def decide_pet(state, options, first_turn=False):
        cfg = combat.config
        if _use_tsm(state) and getattr(state, "realm_mode", None) == "boss":
            combat._register_current_unit(state, cfg.UNIT_PET, state.pet_skills)
            return _boss(state, cfg.UNIT_PET, state.pet_skills, state.pet, options,
                         "pet", "pet_spam", getattr(cfg, "PET_FIRE_MIN_SP", 0))
        if _use_tsm(state):
            combat._register_current_unit(state, cfg.UNIT_PET, state.pet_skills)
            c = _custom(state, cfg.UNIT_PET, "pet", state.pet_skills, state.pet, options)
            return c if c is not None else tsm_decide(
                combat, state, cfg.UNIT_PET, state.pet_skills, state.pet, options,
                "pet", "pet_spam", cfg.PET_FIRE_MIN_SP)
        d = _support(state, cfg.UNIT_PET, state.pet_skills, state.pet, options)
        return d if d is not None else orig_pet(state, options, first_turn)

    def _try_protect(state, unit, skills, stat):
        if not guard_allowed(state, stat):
            return None
        return orig_protect(state, unit, skills, stat)

    def _lowest_hp_enemy(state, offered):
        pos = danger_target(combat, state, offered, orig_low(state, offered))
        return avoid_barrier(combat, state, offered, pos)

    def _enemy_target_pos(state, offered, target_key):
        pos = orig_pos(state, offered, target_key)
        if (target_key or "auto") in ("enemy_low_hp", "dangerous_npc"):
            pos = danger_target(combat, state, offered, pos)
        return avoid_barrier(combat, state, offered, pos)

    combat.decide_char, combat.decide_pet, combat._try_protect = decide_char, decide_pet, _try_protect
    combat._lowest_hp_enemy, combat._enemy_target_pos = _lowest_hp_enemy, _enemy_target_pos
    orig_dead_key = getattr(combat, "_dead_target_sort_key", None)
    if orig_dead_key is not None:
        def _dead_target_sort_key(state, party_idx, target):
            """40 NPC / Nhị Kiều: hồi sinh con gây nhiều dame trước (log 30/11: cứu con chỉ đánh thường vì nó
            nhiều máu nhất, bỏ Bàng Thống 17k dame / lượt)."""
            key = tuple(orig_dead_key(state, party_idx, target))
            if not _use_tsm(state) or getattr(state, "realm_mode", None) not in tuple(RULES.get("damage_modes") or ()):
                return key
            dmg = _team_dmg.get(_role_of(state, (target[0], target[1])), 0)
            return key[:1] + (-round(dmg, -3),) + key[1:]
        combat._dead_target_sort_key = _dead_target_sort_key
    orig_rev = getattr(combat, "_revive_decision_for_skill", None)
    if orig_rev is not None:
        def _revive_decision_for_skill(state, unit, stat, rev):
            """Con bị đánh bay (S:053-003) không hồi sinh được: bỏ khỏi danh sách (log 30/11 tầng 40 phí 2 lượt)."""
            gone = {pos for pos, u in (getattr(getattr(state, "tracker", None), "units", None) or {}).items()
                    if getattr(u, "state", "") == "flyout"}
            if not gone:
                return orig_rev(state, unit, stat, rev)
            real = state.dead_allies
            state.dead_allies = lambda: [x for x in real() if (x[0], x[1]) not in gone]
            try:
                return orig_rev(state, unit, stat, rev)
            finally:
                state.__dict__.pop("dead_allies", None)
        combat._revive_decision_for_skill = _revive_decision_for_skill
    if orig_rules is not None and orig_attack is not None:
        combat._battle_rules, combat._combat_attack = _battle_rules, _combat_attack
