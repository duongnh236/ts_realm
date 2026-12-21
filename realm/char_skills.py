"""Nhận đủ skill nhân vật hệ Quang / Ám (mã 22xxx, 23xxx) và các skill mã lớn khác.

ts_bot đọc danh sách skill nhân vật từ gói 0x05 (char-info) và skill bar 0x28, nhưng chỉ nhận mã
skill trong khoảng 0x2710..0x3fff (10000..16383: Địa / Thủy / Hỏa / Phong / Tâm). Skill Quang
(22001 Quang Mâu Thuật, 22016 Đồng Quang Chi Bán...) và Ám (23002 Ám Nhẫn Trảm, 23016 Ám Hắc Liên
Trảm...) nằm ngoài khoảng đó nên:
  * gói 0x05: cả danh sách bị coi là rác (gặp 1 skill Quang/Ám là dừng), chỉ còn skill bar;
  * skill bar 0x28: skill Quang/Ám bị bỏ.
=> ``state.skills_char`` không có skill Quang/Ám, Boss TG / 40 NPC / Nhị Kiều / 2K không bao giờ chọn
được, app cũng không cho chọn.

Bản vá thay 2 hàm parse đó bằng bản giống hệt nhưng nhận thêm mã skill có trong dữ liệu game
(``config.SKILL_INFO`` từ skills_data.json) hoặc nằm trong khoảng Quang/Ám 20000..23999. Không sửa
code ts_bot.
"""
from __future__ import annotations

import logging

log = logging.getLogger("bot")

TS_BOT_RANGE = (0x2710, 0x3FFF)        # khoảng ts_bot nhận (10000..16383)
EXTRA_GAP = 21                         # số byte giữa danh sách skill thường và danh sách Quang / Ám (0x05)
LIGHT_DARK_RANGE = (20000, 23999)      # 20xxx/21xxx (skill tướng), 22xxx Quang, 23xxx Ám


def valid_skill(sid: int, skill_info=None) -> bool:
    if TS_BOT_RANGE[0] <= sid <= TS_BOT_RANGE[1] or LIGHT_DARK_RANGE[0] <= sid <= LIGHT_DARK_RANGE[1]:
        return True
    return bool(skill_info) and sid in skill_info


def parse_skill_list(payload: bytes, skill_info=None):
    """Danh sách skill đã học trong 0x05: [count 2B LE] + count*[skill 2B LE][level 1B], tìm theo chữ
    ký như ts_bot (run đầu tiên khớp). Trả (ids, {id: cấp}) hoặc (None, None)."""
    n = len(payload)
    for off in range(0, n - 3):
        c = int.from_bytes(payload[off:off + 2], "little")
        if not (1 <= c <= 60) or off + 2 + c * 3 > n:
            continue
        ids, lv_map = [], {}
        for k in range(c):
            p = off + 2 + k * 3
            sid = int.from_bytes(payload[p:p + 2], "little")
            lv = payload[p + 2]
            if not (valid_skill(sid, skill_info) and 1 <= lv <= 99):
                break
            ids.append(sid)
            lv_map[sid] = lv
        else:
            if ids:
                _add_extra_list(payload, off + 2 + c * 3 + EXTRA_GAP, ids, lv_map, skill_info)
                return ids, lv_map
    return None, None


def _add_extra_list(payload, off, ids, lv_map, skill_info):
    """TS Realm để skill Quang / Ám ở DANH SÁCH THỨ HAI: 21 byte sau danh sách đầu, cùng khuôn [số u16]
    + [skill u16][cấp u8] (capture 03/12: 08 00 | f1 55 0a = 22001 cấp 10 ...). Không có thì số = 0."""
    if off + 2 > len(payload):
        return
    c = int.from_bytes(payload[off:off + 2], "little")
    if not (1 <= c <= 60) or off + 2 + c * 3 > len(payload):
        return
    extra = []
    for k in range(c):
        p = off + 2 + k * 3
        sid, lv = int.from_bytes(payload[p:p + 2], "little"), payload[p + 2]
        if not (valid_skill(sid, skill_info) and 1 <= lv <= 99):
            return
        extra.append((sid, lv))
    for sid, lv in extra:
        if sid not in lv_map:
            ids.append(sid)
            lv_map[sid] = lv


def parse_skill_bar(payload: bytes, skill_info=None):
    """Skill bar 0x28 (payload = pkt[7:]): [01 00] rồi các khối [unit 1B][?? 1B][skill 2B LE ...][0000].
    Trả [(unit, [skill...]), ...] cho unit 3 (nhân vật) / 2 (pet), giống ts_bot."""
    out = []
    i = 2
    while i + 2 <= len(payload):
        unit = payload[i]
        if unit not in (2, 3):
            i += 1
            continue
        i += 2
        skills, ok = [], True
        while i + 2 <= len(payload):
            sid = int.from_bytes(payload[i:i + 2], "little")
            i += 2
            if sid == 0:
                break
            if not valid_skill(sid, skill_info) or len(skills) > 40:
                ok = False
                break
            if sid not in skills:
                skills.append(sid)
        if ok and skills:
            out.append((unit, skills))
    return out


def patch_client(cls, cfg=None) -> None:
    if getattr(cls, "_realm_char_skills_patched", False):
        return

    def _info():
        return getattr(cfg, "SKILL_INFO", None) or {}

    def _stats(self):
        """Hệ số skill Trí / Công theo chỉ số nhân vật (0x05), để bot nhân vật thuần Trí không đánh skill Công."""
        base, equip = getattr(self, "char_base", None) or {}, getattr(self, "char_equip", None) or {}
        if not base:
            return None
        from . import skill_power
        tri = getattr(self, "char_int", None)
        tri = base.get(27, 0) + equip.get(27, 0) if tri is None else tri
        return skill_power.stat_factors(0, tri, 0, base.get(28, 0), equip.get(28, 0))

    def _parse_skill_list_0x05(self, pkt: bytes):
        try:
            self.state.realm_stats = lambda: _stats(self)
        except AttributeError:
            pass
        ids, lv_map = parse_skill_list(pkt[7:], _info())
        if not ids:
            return
        for s in ids:
            if s not in self.state.skills_char:
                self.state.skills_char.append(s)
        if not self.char_skill_lv:
            self.char_skill_lv = dict(lv_map)
        log.info("[%s] Char skills (day du tu 0x05, %d): %s", self._label, len(ids), [hex(s) for s in ids])

    def _on_skill_bar(self, pkt: bytes):
        if len(pkt) < 12:
            return
        seen_char = False
        for unit, skills in parse_skill_bar(pkt[7:], _info()):
            if unit == 3 and not seen_char:
                for s in skills:
                    if s not in self.state.skills_char:
                        self.state.skills_char.append(s)
                seen_char = True
                log.info("[%s] Char skills (bar 0x28): %s", self._label, [hex(s) for s in sorted(skills)])
            elif unit == 2:
                self.state.skills_pet = set(skills)
                if not getattr(self.state, "pet_skills", None):
                    self.state.pet_skills = list(skills)
                log.info("[%s] Pet skills (bar 0x28): %s", self._label, [hex(s) for s in sorted(skills)])

    if hasattr(cls, "_parse_skill_list_0x05"):
        cls._parse_skill_list_0x05 = _parse_skill_list_0x05
    if hasattr(cls, "_on_skill_bar"):
        cls._on_skill_bar = _on_skill_bar
    cls._realm_char_skills_patched = True


def install(client_module) -> None:
    cls = getattr(client_module, "GameClient", None)
    if cls is not None:
        patch_client(cls, getattr(client_module, "config", None))
