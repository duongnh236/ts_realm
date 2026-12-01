"""Hồi đầy máu/mana giữa các trận 40 NPC / Nhị Kiều cho CẢ võ tướng phụ và thành viên party.

ts_bot ``heal_npc40_between_battles`` chỉ hồi nhân vật + võ tướng đi theo. Log 27/11 (acc 100653,
tầng 38): đi solo có 8 võ tướng phụ, thua 1 trận là chúng về 1 HP và không ai hồi -> trận sau vào
lượt 1 đã "máu party < 50%", lượt 2 chết gần hết. Thành viên party (``_follow``) bật quest_mode nên
ts_bot cũng không tự hồi sau trận.

Máu võ tướng phụ lấy từ roster trận vừa xong (``battle_tracker.units``: ô có ``master_id`` là mình,
role_kind 4). Hồi bằng thuốc trong túi lên ô võ tướng (``target`` = số ô trong danh sách võ tướng,
giống pet đi theo dùng ``active_pet_slot``).
"""
from __future__ import annotations

import json
import logging
import os
import threading

log = logging.getLogger("bot")

PET_KINDS = (4,)
PARTY_MARKERS = 3         # đi party chỉ các võ tướng đứng đầu danh sách ra trận (realm/pet_order.py)


class _Stat:
    def __init__(self, hp, hp_max, sp, sp_max):
        self.hp, self.hp_max, self.sp, self.sp_max = hp, hp_max, sp, sp_max


def _pid(unit) -> int:
    rid = bytes(getattr(unit, "role_id", b"") or b"")
    return int.from_bytes(rid[:2], "little") if len(rid) >= 2 else 0


def _markers(client):
    """{mã võ tướng: số ô} từ danh sách võ tướng S:015-008 (``_pet_skill_rows`` của ts_bot)."""
    out = {}
    for row in list(getattr(client, "_pet_skill_rows", None) or ()):
        try:
            marker, pid = int(row[0]), int(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        if pid and marker > 0:
            out[pid] = marker
    return out


def own_generals(client):
    """[(số ô, mã, BattleUnit)] võ tướng phụ của mình trong trận vừa đánh (cả con đã chết)."""
    tracker = getattr(client, "battle_tracker", None)
    me = bytes(getattr(client, "self_entity", b"") or b"")
    st = getattr(client, "state", None)
    if tracker is None or not me or st is None:
        return []
    active = int(getattr(st, "active_pet_id", 0) or 0)
    markers = _markers(client)
    out = []
    units = list((getattr(tracker, "units", None) or {}).values())
    here = {bytes(getattr(u, "role_id", b"") or b"") for u in units}
    # ô đã rời sân lúc kết trận (S:011-001) - realm_login.patch_battle_tracker giữ lại
    units += [u for rid, u in list((getattr(tracker, "_realm_gone", None) or {}).items()) if rid not in here]
    for u in units:
        if getattr(u, "row", 2) not in getattr(st, "ally_rows", (2, 3)):
            continue
        if getattr(u, "role_kind", None) not in PET_KINDS:
            continue
        if bytes(getattr(u, "master_id", b"") or b"") != me:
            continue
        pid = _pid(u)
        if not pid or pid == active:
            continue          # võ tướng đi theo: heal_full của ts_bot đã lo
        marker = markers.get(pid)
        if marker is None:
            continue
        out.append((marker, pid, u))
    return sorted(out)


_MAX = {}          # "entity:pid" -> [hp_max, sp_max] thấy trong trận (nhớ ra file để trận đầu lần sau hồi đủ)


def _max_path():
    try:
        from train_bot import _appdir
        return os.path.join(_appdir.app_dir(), "general_max.json")
    except Exception:
        return None


def _load_max():
    path = _max_path()
    if path and not _MAX and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                _MAX.update(json.load(f))
        except (OSError, ValueError):
            pass
    return _MAX


def _key(client, pid):
    return "%s:%d" % (bytes(getattr(client, "self_entity", b"") or b"").hex(), pid)


def remember_max(client):
    """Ghi HP/SP tối đa thật (tính cả đồ) của võ tướng phụ theo roster trận vừa xong."""
    db, changed = _load_max(), False
    seen = [(pid, u) for _m, pid, u in own_generals(client)]
    st = getattr(client, "state", None)
    if getattr(st, "active_pet_id", 0) and getattr(st, "pet", None) is not None:
        seen.append((int(st.active_pet_id), st.pet))          # võ tướng đi theo: HP tối đa thật lấy từ trận
    for pid, u in seen:
        val = [int(getattr(u, "hp_max", 0) or 0), int(getattr(u, "sp_max", 0) or 0)]
        old = db.get(_key(client, pid))
        if val[0] and (old is None or val != old):
            db[_key(client, pid)] = val
            changed = True
    path = _max_path()
    if changed and path:
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(db, f)
        except OSError:
            pass


def heal_generals(client):
    """Hồi đầy HP/SP các võ tướng phụ của mình. Mỗi trận chỉ hồi 1 lần (tránh phí thuốc khi
    được gọi 2 lần giữa cùng 2 trận)."""
    st = getattr(client, "state", None)
    if st is None or getattr(st, "in_battle", False) or not getattr(client, "bag_slots", None):
        return 0
    tracker = getattr(client, "battle_tracker", None)
    gen = int(getattr(tracker, "generation", 0) or 0)
    if gen and getattr(client, "_realm_generals_healed_gen", None) == gen:
        return 0
    heal = getattr(client, "_heal_unit", None)
    if heal is None:
        return 0
    n = 0
    try:
        remember_max(client)
    except Exception as exc:
        log.debug("nhớ HP tối đa võ tướng lỗi: %s", exc)
    for marker, pid, u in own_generals(client):
        hp_max, sp_max = int(getattr(u, "hp_max", 0) or 0), int(getattr(u, "sp_max", 0) or 0)
        # Chết trong trận thì hết trận server hồi về 1 HP
        stat = _Stat(max(1, int(getattr(u, "hp", 0) or 0)), hp_max,
                     max(0, int(getattr(u, "sp", 0) or 0)), sp_max)
        if (not hp_max or stat.hp >= hp_max) and (not sp_max or stat.sp >= sp_max):
            continue
        log.info("[%s] Hồi võ tướng phụ 0x%04x (ô %d): HP %d/%d SP %d/%d", client._label, pid, marker,
                 stat.hp, hp_max, stat.sp, sp_max)
        label = "vo tuong 0x%04x" % pid
        try:
            if hp_max:
                heal(marker, stat, label, "hp_pet", "hp", thr_override=1.0, force=True)
            if sp_max:
                heal(marker, stat, label, "sp_pet", "sp", thr_override=1.0, force=True)
            n += 1
        except Exception as exc:
            log.warning("[%s] Hồi võ tướng phụ 0x%04x lỗi: %s", client._label, pid, exc)
    if gen:
        client._realm_generals_healed_gen = gen
    return n


def heal_generals_from_list(client):
    """Trước trận ĐẦU TIÊN (chưa có roster trận nào): HP võ tướng phụ lấy từ danh sách võ tướng S:015-008.
    HP tối đa tính từ chỉ số gốc (chưa đủ đồ / thời trang) nên chỉ là mức tối thiểu cần hồi."""
    recs = getattr(client, "pet_login_records", None) or {}
    heal = getattr(client, "_heal_unit", None)
    st = getattr(client, "state", None)
    if not recs or heal is None or st is None or getattr(st, "in_battle", False):
        return 0
    try:
        from train_bot import client as tb_client, pet_login_stats
        data = tb_client._load_pet_stat_data()
    except Exception:
        return 0
    active = int(getattr(st, "active_pet_id", 0) or 0)
    n = 0
    for marker, rec in sorted(recs.items()):
        pid = int(rec.get("pid") or rec.get("id") or 0)
        if not pid or pid == active or not 1 <= int(marker) <= PARTY_MARKERS:
            continue
        try:
            hp_max, sp_max = pet_login_stats.calculate(rec, data)
        except Exception:
            continue
        known = _load_max().get(_key(client, pid))
        if known:
            hp_max, sp_max = known
        hp, sp = int(rec.get("hp") or 0), int(rec.get("sp") or 0)
        if hp >= hp_max and sp >= sp_max:
            continue
        stat = _Stat(max(1, hp), hp_max, sp, sp_max)
        log.info("[%s] Hồi võ tướng phụ 0x%04x (ô %d) trước trận đầu: HP %d/%d SP %d/%d", client._label, pid,
                 marker, hp, hp_max, sp, sp_max)
        try:
            heal(marker, stat, "vo tuong 0x%04x" % pid, "hp_pet", "hp", thr_override=1.0, force=True)
            heal(marker, stat, "vo tuong 0x%04x" % pid, "sp_pet", "sp", thr_override=1.0, force=True)
            n += 1
        except Exception as exc:
            log.warning("[%s] Hồi võ tướng phụ 0x%04x lỗi: %s", client._label, pid, exc)
    return n


def fix_active_pet_max(client):
    """Trước trận đầu ts_bot chỉ biết HP tối đa gốc của võ tướng đi theo (Triệu Vân 2342, thật 5240) nên hồi
    thiếu một nửa (log 30/11 20:31). Đã thấy HP tối đa thật trong trận trước thì dùng số đó."""
    st = getattr(client, "state", None)
    pet, pid = getattr(st, "pet", None), int(getattr(st, "active_pet_id", 0) or 0)
    known = _load_max().get(_key(client, pid)) if pid and pet is not None else None
    if known:
        pet.hp_max = max(int(getattr(pet, "hp_max", 0) or 0), int(known[0]))
        pet.sp_max = max(int(getattr(pet, "sp_max", 0) or 0), int(known[1]))


def heal_one(client):
    """Nhân vật + võ tướng đi theo (ts_bot) rồi tới võ tướng phụ."""
    first = not int(getattr(getattr(client, "battle_tracker", None), "generation", 0) or 0)
    try:
        if first:
            fix_active_pet_max(client)
    except Exception as exc:
        log.debug("HP tối đa võ tướng đi theo: %s", exc)
    try:
        client.heal_npc40_between_battles()
    except Exception as exc:
        log.warning("[%s] hồi máu lỗi: %s", getattr(client, "_label", "?"), exc)
    try:
        if first:
            heal_generals_from_list(client)
        else:
            heal_generals(client)
    except Exception as exc:
        log.warning("[%s] hồi võ tướng phụ lỗi: %s", getattr(client, "_label", "?"), exc)


def _save_learned():
    try:
        from . import combat_rules
        combat_rules.save_learned()
    except Exception as exc:
        log.debug("nhớ dame lỗi: %s", exc)


def heal_party(leader, members=(), timeout=20.0):
    """Đội trưởng hồi cho mình và cho mọi thành viên (mỗi tab một luồng, chạy song song) trước khi
    mở trận kế tiếp."""
    _save_learned()
    others = [m for m in (members or ()) if m is not leader and getattr(m, "running", False)]
    threads = [threading.Thread(target=heal_one, args=(m,), daemon=True, name="realm-heal") for m in others]
    for t in threads:
        t.start()
    heal_one(leader)
    for t in threads:
        t.join(timeout)
