"""Đổi vị trí nút đo trên máy của Dương (2400x1080) sang màn hình cỡ khác, khỏi setup từng máy.

Giao diện game dùng Unity CanvasScaler: chuẩn 1024x768, matchWidthOrHeight 0.5 (layout.json trong pak TSCC, lấy từ
data.unity3d của game). Nên nút to nhỏ theo căn bậc hai của rộng x cao, không theo riêng chiều cao, và mỗi nút giữ nguyên
khoảng cách tới MỐC NEO của nó (giữa màn hình, góc phải dưới, ...). Tính thử công thức ở 2400x1080 thì khớp các nút đã đo tay
trong vòng 5 px (Có / Hủy, Bắt đầu, Phái, Menu, Hủy chọn đích). Neo của từng nhóm lấy từ cùng bộ layout đó; nhóm nào layout cũ không có
thì suy ra, ghi "(đoán)".

Cảnh game (map, quân trên sân) thì khác: camera cao 600 đơn vị trên mọi máy, nên phóng theo chiều cao, tâm giữa màn hình."""
from __future__ import annotations

import math

W, H = 2400.0, 1080.0
RATIO = W / H
MID, LOW, TOP, CORNER, RIGHT_TOP, LEFT = (0.5, 0.5), (0.5, 1), (0.5, 0), (1, 1), (1, 0), (0, 0.5)
GROUND, SMALL = "đất", "map nhỏ"        # map rộng 832 đơn vị (phó bản): camera thu lại cho vừa bề ngang

# điểm chạm không neo giữa màn hình (bảng của game đều neo giữa)
AT = {
    LOW: [(1924, 944), (724, 944), (974, 936), (974, 846), (2030, 702)]             # hộp hỏi / hộp thoại NPC nằm sát đáy
         + [(x, 936 - 91 * k) for x in (974, 1670) for k in range(3)],              # các nút của tap_event.button_at
    CORNER: [(2330, 1010), (1552, 1000), (1682, 872), (2062, 500), (2190, 630), (2330, 750), (2192, 1005),     # menu, nút trận
             (2196, 822), (2158, 822)],                                             # hàng nút của NPC
    RIGHT_TOP: [(2350, 290)],                                                       # nút Đến ở khung nhiệm vụ
    LEFT: [(354, 330)],                                                             # hộp 350 TSL (đoán)
    GROUND: [(1500, 396), (1770, 335), (1450, 510)],                                # NPC đứng trên map
}
SEE_AT = {LOW: ("hoi", "hoiquet", "hoimua", "hopboss", "chon"), CORNER: ("menu", "noi_npc", "noi_nguoi", "noi_ld"),
          RIGHT_TOP: ("den",), LEFT: ("hop350",)}
_POINT = {p: a for a, ps in AT.items() for p in ps}
_SEE = {n: a for a, ns in SEE_AT.items() for n in ns}


def grow(ratio):
    """Giao diện to gấp mấy lần so với máy đo, khi 2 màn hình cao bằng nhau."""
    return math.sqrt(ratio / RATIO)


def point(x, y):
    return _POINT.get((x, y), MID)


def seen(name):
    return _SEE.get(name, MID)


def place(x, y, ratio, at=MID):
    """Điểm (x, y) trên màn 2400x1080 -> tỉ lệ (0..1) theo rộng / cao của màn hình có rộng / cao = ``ratio``."""
    k = 1.0 if at == GROUND else ratio / RATIO if at == SMALL else grow(ratio)
    ax, ay = MID if at in (GROUND, SMALL) else at
    return ax + (x - ax * W) / H * k / ratio, ay + (y - ay * H) / H * k


def bare(fx, fy, ratio, chat=True):
    """Chỗ này là đất, không có nút hay khung chat của game đè lên (chat: nửa trái màn hình, sát đáy)."""
    k, x, y, wide = grow(ratio), fx * ratio * H, fy * H, ratio * H
    return (420 * k - 1 <= x <= wide - 470 * k + 1 and 210 * k - 1 <= y <= H - 210 * k + 1
            and not (chat and x < wide / 2 and y > H - 480 * k))
