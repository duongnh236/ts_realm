"""Sinh realm/skill_tags.json (hiệu ứng ngoài dame của skill, cho rule AUTO TS Legend) từ wiki TS Realm.

    python3 scripts/gen_skill_tags.py data/wiki/skill.json > realm/skill_tags.json

Mỗi skill: {"fx": "1-2 câu hiệu ứng ngắn", "k": ["onhit" (đòn kèm hiệu ứng) | "team" (cho cả đội)], "boss": 1 nếu Boss
miễn nhiễm}. Loại skill (khống chế / buff / hồi…) lấy từ Skill_C (realm/legend_battle_db.json), wiki chỉ bổ sung.
Câu về công thức dame (hệ số, theo Trí/Công, chia mục tiêu…) bỏ đi: đã có ở realm/skill_power_table.py.
"""
import json
import re
import sys

SKIP = ("Sát thương", "Hệ số", "Mỗi cấp skill", "Đánh nhiều", "Hiện chưa", "Được cộng", "Skill đi kèm", "Lên quái",
        "Ví dụ", "Lệnh chiến đấu", "Skill chuyển sinh", "Mỗi cấp Khí", "Là bậc")
# hiệu ứng kèm đòn đánh (thiêu, hỗn loạn, choáng, mất lượt…): skill dame thấp nhưng có hiệu ứng
ONHIT = ("mục tiêu trúng đòn", "có tỉ lệ", "tỉ lệ dính", "thiêu", "hỗn loạn", "choáng", "mất lượt", "mất hành động",
         "khiêu khích", "khống chế", "đóng băng", "trói", "tê liệt", "mất hp mỗi lượt", "độc")


def tags(row):
    lines = (row.get("fx") or {}).get("l") or []
    keep = [t for t in lines if not t.startswith(SKIP)]
    low = " ".join(keep).lower()
    k = []
    if any(w in low for w in ONHIT):
        k.append("onhit")
    if re.search(r"(toàn đội|cả đội|đồng đội|phe mình|toàn bộ đồng)", low):
        k.append("team")
    out = {}
    fx = " ".join(keep[:2]).strip()
    if fx:
        out["fx"] = fx[:160]
    if k:
        out["k"] = k
    if "miễn nhiễm" in low and "boss" in low:
        out["boss"] = 1
    return out


def main(path):
    rows = json.load(open(path, encoding="utf-8"))
    res = {}
    for r in rows:
        t = tags(r)
        if t:
            res[str(r["id"])] = t
    json.dump(res, sys.stdout, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1])
