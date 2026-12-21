"""Dame tương đối của skill (Boss TG, 40 NPC, Nhị Kiều), theo công thức trên wiki TS Realm.

Wiki ghi cho từng skill: hệ số sức mạnh (vd Long Trời Lỡ Đất x0,78, Liên kích x1,5975), skill đánh
nhiều mục tiêu thì mỗi con chỉ chịu 1/2 hoặc 1/3 dame đòn đơn, và % dame cộng thêm (vd Cường Chấn Điện
+70% ở cấp max). Điểm = hệ số x phần dame mỗi mục tiêu x (1 + % cộng thêm). Không tính chỉ số
Trí / Công của người đánh (coi gốc dame phép và vật lý như nhau). Bảng sinh bởi
scripts/gen_skill_power.py từ data/wiki/skill.json.
"""
from __future__ import annotations

try:
    from .skill_power_table import POWER
except ImportError:  # pragma: no cover
    POWER = {}
try:
    from .skill_kind_table import MAGIC
except ImportError:  # pragma: no cover
    MAGIC = frozenset()


# Skill gây dame mà wiki KHÔNG ghi "Hệ số sức mạnh" (hầu hết là skill Thần Khí / đặc kỹ): mã -> (SP, % cộng thêm).
# Bảng POWER để hệ số 1.0 cho chúng nên bot tưởng yếu hơn cả skill thường; ở đây hệ số được ƯỚC theo SP
# (đường cong lấy từ các skill wiki có ghi hệ số), rồi combat_rules sửa lại theo dame đo được trong trận.
# Tách khỏi POWER vì TS Legend (legend_rules) đọc thẳng POWER.
NO_COEF = {
    12046: (54, 0.35), 12047: (66, 0.35), 12048: (48, 0.35), 13041: (31, 0.12), 14064: (24, 0.0),
    12049: (23, 0.9), 12050: (105, 0.0), 23024: (72, 0.85), 11041: (60, 0.7), 23027: (118, 0.0),
    11044: (72, 1.4), 11045: (28, 0.3), 11046: (28, 0.3), 22027: (109, 0.3), 22028: (83, 0.0),
    22029: (94, 0.3), 22030: (258, 0.0), 22041: (342, 0.0), 22042: (266, 0.0), 10045: (262, 0.0),
    22043: (254, 0.0), 22032: (163, 0.0), 21044: (278, 0.0), 12058: (210, 1.05), 12059: (250, 0.3),
    22051: (500, 0.0), 22052: (120, 0.0), 23036: (165, 1.5), 23037: (210, 0.0), 41001: (320, 0.3),
    41002: (320, 0.3), 41003: (162, 8.5), 41004: (128, 0.0), 42004: (330, 1.0), 45001: (84, 0.8),
    46001: (352, 0.5), 51001: (72, 0.0), 46002: (450, 0.5), 45003: (163, 0.0), 46004: (258, 0.0),
}
_CURVE = ((20, 1.3), (30, 1.55), (50, 2.1), (84, 2.5), (150, 2.8), (250, 3.0))


def _coef_by_sp(sp):
    """Hệ số sức mạnh ước theo SP của skill đơn mục tiêu (nội suy ``_CURVE``)."""
    if sp <= _CURVE[0][0]:
        return _CURVE[0][1]
    for (x0, y0), (x1, y1) in zip(_CURVE, _CURVE[1:]):
        if sp <= x1:
            return y0 + (y1 - y0) * (sp - x0) / (x1 - x0)
    return _CURVE[-1][1]


def estimated(skill) -> bool:
    """Điểm của skill là số ước (wiki không ghi hệ số)."""
    return int(skill) in NO_COEF


def deals_damage(skill) -> bool:
    """Wiki có ghi công thức dame cho skill (kể cả skill vừa đánh vừa khống chế)."""
    p = POWER.get(int(skill))
    return bool(p) and p[0] > 0


def single_target_score(skill) -> float:
    """Điểm dame lên 1 mục tiêu; skill không có trong wiki = 1.0 (như skill đơn thường), skill wiki không
    ghi công thức dame = 0 (chỉ dùng khi không còn skill nào khác, bằng nhau thì xét SP)."""
    p = POWER.get(int(skill))
    if p is None:
        return 1.0
    power, share, bonus = p[:3]
    if int(skill) in NO_COEF and power > 0:
        sp, bonus = NO_COEF[int(skill)]
        # skill lan bị chia dame có hệ số chỉ khoảng nửa skill đơn cùng SP (vd 84 SP: 1,2 so với 2,5)
        power = _coef_by_sp(sp) * (1.0 if share >= 1.0 else 0.48)
    return power * share * (1.0 + bonus)


def is_magic(skill) -> bool:
    """Dame tính theo Trí (True) hay theo Công là chính (False)."""
    return int(skill) in MAGIC


def stat_factors(level, base_int, equip_int, base_atk, equip_atk):
    """(hệ số cho skill Trí, hệ số cho skill Công) theo chỉ số nhân vật, loại mạnh hơn = 1. Công thức wiki:
    phép = Trí x2,9 + cấp; vật lý = Công x0,85 + Công trang bị x1,8 + Trí x0,7."""
    tri = max(0, base_int + equip_int)
    magic = 2.9 * tri + max(0, level)
    phys = 0.85 * max(0, base_atk) + 1.8 * max(0, equip_atk) + 0.7 * tri
    top = max(magic, phys)
    return (magic / top, phys / top) if top > 0 else (1.0, 1.0)


def targets(skill) -> int:
    p = POWER.get(int(skill))
    return int(p[3]) if p and len(p) > 3 else 1
