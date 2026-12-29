"""📋 Daily bằng Trợ năng (game 2.7 khoá gói tin): quét phó bản đội / đơn còn lượt, mua thêm lượt bằng vàng rồi quét tới khi
hết, nhận + phái lại Vận tiêu, rồi đi thật các phó bản đội không quét được.

Đi phó bản (đo 1 lượt PB 16 thật ngày 25/12): tạo phòng 1 mình -> Bắt đầu -> vào map game tự vào trận đầu; sau mỗi trận bấm
nút "Đến" ở dòng nhiệm vụ 1 lần, game tự đi, tự qua cổng, tự qua hội thoại, 3-6 giây sau vào trận. AUTO 🧠 (tap_fight) đánh.
Hết phó bản: S:2f-0c, bảng "Thành công" tự đóng, tự về thành. Hạn 20 phút.

Mỗi cú bấm có hậu quả (Quét, Có, Mua thêm, Nhận, Xuất phát) đều nhìn màn hình
trước (``SEE``: màu vài vùng nhỏ, TapService.colors) và không bấm mù lần 2, vì chỗ đó lúc khác là nút tốn vàng: "Có" nằm gần
trùng "Mua thêm", "Nhận" lúc chuyến chưa xong là "Tăng Tốc". Không chắc thì dừng. Kết quả đọc từ gói tin qua VPN:
  C:2f-05 [mã u16] -> S:2f-05 (quét) · C:56-05 [chỗ] -> S:56-05 01 (nhận) · C:56-02 [ô tướng] -> S:56-02 01 (phái).
Làm xong mục nào game tự nhận quà nhiệm vụ ngày của mục đó (C:5b-02), bot khỏi bấm.

Vị trí đo trên màn 2400x1080 ngày 25/12.
"""
from __future__ import annotations

import math
import struct
import threading
import time

from . import legend_boss as B
from . import legend_guild as Q
from . import legend_pb as P
from . import legend_worldboss as WB
from . import tap_2k as T2
from . import tap_count as TC
from . import tap_event as TE
from . import tap_eye as EYE
from . import tap_fit as TM
from . import tap_icon as TI
from . import tap_npc as NP
from . import tap_old as TO
from . import tap_party as TA
from . import tap_place as PL
from . import tap_play as TB
from . import tap_week as TW
from .legend_team import Scene, blk, scene_of
from .tap_place import H
from .tap_setup import FROZEN, Setup, away

RUN = (16, 17)                              # quét nhanh khoá theo cấp VIP (3, 5): nút Quét sáng thì quét, không thì vào đánh ngay
IN_PANEL = ("pb_solo", "pb_team", "pb_khan", "legend", "boss", "week", "week_normal")      # mục làm trong bảng Phó bản, khỏi đóng rồi mở lại
EVENT, EVENT_TAB, FIGHT = 60, (1420, 172), (974, 936)       # Bình Định Khăn Vàng (thẻ 1 tab Sự Kiện), nút Quyết Chiến ở hộp Trương Giác
ROOM, OK_BTN, START = (1876, 940), (1200, 664), (1612, 892)     # Tạo phòng, Đồng Ý (không mật mã), Bắt đầu
LEAVE = (1852, 892)                         # Rời khỏi, cạnh Bắt đầu; bấm xong game về bảng Phó bản
GO, CLOSE = (2350, 290), (1440, 764)        # nút Đến ở dòng nhiệm vụ phó bản, Xác định ở bảng kết quả
FEET, UNIT = (1245, 645), 2.9               # chân nhân vật trên màn (camera đi theo), px cho 1 đơn vị toạ độ map; trục cùng chiều
# các chỗ thử đứng khi NPC chê xa: phần đường tới NPC, rồi lệch quanh chân NPC (chạm trúng người NPC thì không đi)
NUDGE = [(0.35, 0, 0), (0.65, 0, 0), (1, -30, 12), (1, 30, 12), (1, 0, 30), (1, -25, -20), (1, 25, -20)]
YES, NO = (1924, 944), (724, 944)            # hộp hỏi quét và hộp mua lượt: cùng chỗ, phân biệt bằng "hoiquet" / "hoimua"
TOP_PRICE = 300                             # giá mua 1 lượt cao nhất từng thấy (phó bản đội lần 3); cao hơn thì không mua
# bảng nhiệm vụ ngày của game 2.7 (xem trên máy 25/12, khác bảng cũ ở daily_api.MISSIONS)
MISSION = {47: "phó bản đơn", 48: "Boss thế giới", 49: "tặng quà bạn", 50: "Ải", 51: "phó bản đội",
           52: "rút võ tướng hoặc thẻ", 53: "Boss đặc biệt", 54: "vận tiêu", 55: "chiến đấu"}
LIMIT = 21 * 60                             # hạn của phó bản là 20 phút
# Khăn Vàng 25/12 22:34: server mở 2 trận chồng nhau, trận đầu báo hết mà lượt đánh vẫn tới, cách nhau tối đa 57 giây
GHOST = 75
MENU, PB_BTN, ESC_BTN = (2330, 1010), (1552, 1000), (1682, 872)
MENU_SHUT, BLANK = (228, 174, 45), (1200, 40)         # màu nút Menu lúc menu đóng; chỗ không có nút nào ở mép trên giữa màn hình
CARD = [(x, y) for y in (264, 444, 624) for x in (900, 1660)]
# loại -> (tab, nút Quét nhanh, thứ tự thẻ: các mã phó bản của thẻ)
PB = {"team": ((720, 172), (1368, 940), [(1,), (14,), (15,), (16,), (17,)]),
      "solo": ((952, 172), (1620, 940), [(2, 3, 4, 5), (6, 7, 8, 9), (10, 11, 12, 13)])}
# Boss, Ải truyền thuyết: cùng bảng Phó bản, "Vào đơn" là vào trận luôn. Lượt đọc ở S:02-0a lúc mở bảng (nút không đổi khi
# hết lượt). Thẻ -> mã: chỉ chắc thẻ 1; mã thật đọc ở C:2f-02 lúc vào rồi nhớ lại
BOSS = {"boss": ((1650, 172), 6, "Boss"), "legend": ((1882, 172), 5, "Ải")}
CARD_ID = {("boss", 0): 211, ("legend", 0): 231}
SOLO = (1876, 940)
# Boss Đặc Biệt: S.Kiện -> Vào ở dòng của nó (tap_event.find_row) -> màn chọn cấp -> Đánh. Boss quân đoàn (mã
# 220): Đoàn -> Hoạt Động -> Boss Tổ Đội -> Tạo phòng. Mục "Boss" kế bên là boss chung cả đoàn: không đụng
X10, HIT, SPECIAL_X = (1740, 316), (1698, 978), (1874, 136)
GUILD, GUILD_ACT, GUILD_BOSS, GUILD_ROOM, GUILD_X = (2062, 500), (530, 816), (530, 752), (1364, 892), (1954, 146)
# Boss Thế Giới: S.Kiện -> Vào ở dòng của nó = bay tới cạnh NPC -> chạm NPC -> Nói -> Thách đấu. Đứng đông thì NPC bị che, phải đặt
# "Số người chơi hiển thị" = "Ẩn người khác" (fen tự đặt: màn Cài đặt có nút Xóa tài khoản, bot không bấm ở đó)
SAY, DARE = (2196, 822), (974, 846)
SLOT_X = (620, 1006, 1392)                  # 3 chỗ vận tiêu miễn phí; chỗ 4 phải mua, không đụng

TOL = 14                                    # lệch cho phép mỗi kênh màu; nền bảng gần như không đổi giữa các ảnh
# ô nằm đè lên chữ của nút: màn khác cỡ thì chữ rơi lệch, màu trung bình đổi (máy 1280x720 27/12: nút Mua thêm lượt không
# nhận ra). Chỉ nới ở máy khác cỡ máy đo; nút Vào / Tạo phòng cùng chỗ khác tới 100 nên không lẫn
# hoiquet: nền bảng tối dần theo chiều cao nên đậm nhạt theo cỡ máy; hộp mua ở đó trắng (247) nên vẫn không lẫn
WIDE = {"muathem": 34, "muathem2": 34, "phong": 30, "hoi": 8, "hoiquet": 30, "choncap": 26}
# máy khác cỡ: thanh chat dưới hộp hỏi nằm chỗ khác (28/12 cloud phone: hộp mở rồi mà bot không nhận ra), nên chỉ nhìn nền trắng
# giữa nút Không và nút Có; hộp chọn "chon" có nút phủ các chỗ này (232,239,245)
SEE_ODD = {"hoi": [(x, 944, 60, 24, (247, 252, 248)) for x in (940, 1100, 1500)]}
# tên -> [(x, y, rộng, cao, (R, G, B) lúc ĐÚNG)], mọi vùng phải đúng. Đo trên ~100 ảnh màn hình thật ngày 25/12.
SEE = {
    "menu": [(1712, 1016, 24, 24, (254, 252, 226)), (1808, 338, 24, 24, (232, 224, 187))],
    "pb": [(448, 42, 60, 24, (156, 204, 246))],                     # khung "Bảng nhiệm vụ", không có hộp thoại
    "hoi": [(740, 1015, 60, 24, (75, 77, 86)), (1100, 930, 60, 24, (247, 252, 248))],     # hộp xác nhận (quét hoặc mua)
    "hoiquet": [(1200, 664, 60, 14, (193, 197, 194)), (1100, 660, 60, 16, (196, 200, 197))],
    "hoimua": [(1200, 664, 60, 14, (247, 252, 248)), (1100, 660, 60, 16, (247, 252, 248))],     # phải kèm "hoi"
    "muathem": [(1784, 940, 16, 24, (163, 168, 210)), (1850, 944, 14, 30, (87, 157, 229)), (1276, 940, 24, 24, (232, 227, 252))],
    "muathem2": [(1784, 940, 16, 24, (163, 168, 210)), (1850, 944, 14, 30, (87, 157, 229))],   # nút Quét kế bên khoá VIP
    "quet_team": [(1276, 940, 24, 24, (139, 174, 224))],            # đo lại 4 ảnh 25/12 (trước ghi nhầm 115,162,224)
    "quet_solo": [(1530, 940, 24, 24, (135, 167, 220))],
    "khoa_team": [(1276, 940, 24, 24, (161, 164, 169))],
    "khoa_solo": [(1530, 940, 24, 24, (161, 164, 169))],            # chưa đo ở tab Đơn, lấy theo tab Đội
    "vantieu": [(1955, 146, 60, 24, (110, 133, 125))],
    "nhan": [(1754, 898, 60, 24, (74, 157, 228))],                  # Tăng Tốc (tốn vàng) = 124,157,184
    "trong": [(1754, 898, 60, 24, (223, 232, 234)), (1662, 620, 60, 24, (229, 241, 241))],
    "taophong": [(1112, 664, 20, 24, (62, 155, 238)), (1200, 600, 60, 16, (247, 252, 248))],
    "phong": [(1530, 892, 16, 24, (63, 155, 238)), (1300, 780, 60, 20, (243, 248, 244))],
    "den": [(2350, 306, 60, 8, (60, 128, 189))],                    # trong trận 81,39,20
    "ketqua": [(1440, 736, 60, 6, (156, 202, 245)), (800, 700, 60, 20, (247, 252, 248))],
    "chon": [(1614, 870, 60, 6, (247, 252, 248)), (740, 936, 40, 20, (232, 239, 245)), (1500, 936, 60, 20, (232, 239, 245))],
    "chon1": [(1614, 870, 60, 6, (247, 252, 248)), (740, 936, 40, 20, (232, 239, 245))],         # bảng đó mà chỉ có 1 lựa chọn
    "hoatdong": [(448, 42, 60, 24, (157, 204, 246)), (440, 850, 40, 10, (200, 217, 245))],
    "choncap": [(1700, 134, 60, 6, (114, 167, 229)), (1300, 978, 60, 20, (236, 241, 248)), (1698, 950, 100, 6, (165, 210, 247))],
    "x10": [(1762, 316, 60, 10, (160, 186, 228))],
    "doan": [(1954, 120, 24, 8, (180, 206, 227)), (700, 128, 40, 16, (134, 196, 247))],
    "mucdoan": [(530, 776, 60, 6, (162, 159, 218))],                # mục Boss Tổ Đội đã xổ ra, chưa chọn
    "todoi": [(530, 776, 60, 6, (97, 211, 152)), (1364, 866, 60, 6, (152, 199, 245))],
    "noi_npc": [(2196, 790, 30, 8, (253, 253, 254)), (1940, 790, 30, 8, (198, 199, 209))],     # hàng nút của NPC: 3 nút
    "noi_nguoi": [(2196, 790, 30, 8, (253, 253, 254)), (1560, 790, 30, 8, (198, 199, 209))],   # của người chơi: 6 nút
    "hopboss": [(1100, 690, 60, 20, (247, 252, 248)), (1940, 790, 30, 8, (247, 252, 248)), (1240, 846, 60, 20, (154, 173, 184))],
    "vaodon": [(1784, 940, 16, 24, (61, 155, 238))],
    "xuatphat": [(1412, 808, 60, 24, (85, 173, 238))],
}
# tab đang chọn của bảng Phó bản: dải thông báo chạy ngang của game hay phủ hàng tab làm đổi màu, nên không so màu cố định mà
# lấy 20 ô nhỏ quanh tab: ô thứ TAB_NTH có B - R từ TAB_BLUE là đang chọn (39 ảnh 25/12: đang chọn >= 59, tab khác <= 42)
TAB_NTH, TAB_BLUE = 4, 50
TABS = {"tab_" + n: [(x + dx, y, 10, 8, None) for y in (148, 196) for dx in range(-90, 91, 20)]
        for n, x in (("team", 720), ("solo", 952), ("week", 1186), ("event", 1420), ("boss", 1650), ("legend", 1882))}
SEE.update(TABS)
SEE.update(TE.SEE)
SEE.update(TA.SEE)
for _k in range(6):                         # thẻ thứ k đang chọn (nền vàng)
    SEE["the%d" % _k] = [((952, 1660)[_k % 2] + 208, 300 + 180 * (_k // 2), 60, 24, (255, 244, 214))]

# 👁 máy khác cỡ máy đo: nút -> chữ trên nút. tap_eye tìm chữ đó quanh chỗ tính sẵn rồi bấm đúng chỗ thấy; không thấy thì KHÔNG bấm
SWEEP, MORE, MAKE, ENTER = ("Quét nhanh",), ("Mua thêm",), ("Tạo phòng",), ("Vào đơn",)
LABEL = {YES: ("~Có",), NO: ("~Không",), OK_BTN: ("Đồng Ý",), START: ("Bắt đầu",), LEAVE: ("Rời khỏi",), FIGHT: ("~Quyết Chiến",),
         PB["team"][1]: SWEEP, PB["solo"][1]: SWEEP, CLOSE: ("Xác định",), GO: ("Đến",),
         (1680, 892): ("Nhận",), (1472, 776): ("Xuất phát",)}      # vận tiêu: cùng chỗ với Nhận có lúc là Tăng Tốc (tốn vàng)
LABEL.update({xy: ("Nói",) for xy in (SAY, TE.LD_SAY)})
LABEL.update({TE.START: ("Bắt đầu",), TB.FLIP_NEW: ("Thay đổi",), TB.FLIP_COIN: ("Mua",), TB.SPIN_NEW: ("Đổi 1",),
              TB.SPIN_COIN: ("Mua",), TB.SPIN["x1"]: ("Quay",), TB.SPIN["x2"]: ("Nhân Đôi",), TB.SPIN["x3"]: ("Quay 3 Lần",)})
SHUTS = ((2002, 66), SPECIAL_X, GUILD_X, (1955, 146), TE.TOWER_X, TA.SHUT, TB.CLOSE)      # nút X của các bảng
LABEL.update({xy: (EYE.X,) for xy in SHUTS})
# tab của bảng Phó bản (tên dài bị cắt "Phó Bản Đ⋯": đứng gần chỗ dự tính nhất thì lấy)
LABEL.update({PB["team"][0]: ("Phó Bản Đội",), PB["solo"][0]: ("Phó Bản Đ",), EVENT_TAB: ("Sự Kiện",), BOSS["boss"][0]: ("Boss",),
              BOSS["legend"][0]: ("Ải Truyền",)})
# chữ không nằm giữa nút: lệch so với chỗ bấm bao nhiêu px. Nói: chữ dưới icon; "Đổi 1 lần" xuống 2 dòng
ASIDE = {SAY: (0, 39), TE.LD_SAY: (0, 37), TB.SPIN_NEW: (0, -27)}
# bấm lệch cũng không mất gì: không thấy hình thì vẫn bấm chỗ tính sẵn như trước
HARMLESS = {NO, CLOSE, GO, LEAVE, OK_BTN, FIGHT, SAY, TE.LD_SAY, TE.START, *SHUTS}
# tên trên thẻ phó bản (loại, thẻ thứ k)
CARD_WORD = {(kind, k): ("~" + P.DUNGEONS[ids[0]]["name"],) for kind, (_t, _b, cards) in PB.items() for k, ids in enumerate(cards)}
CARD_WORD["event", 0] = ("~Khăn Vàng",)
# bảng -> nút X của nó: màu không khớp thì dò nút X xem cả bảng có nằm lệch không
PANEL_X = {"pb": (2002, 66), "hoatdong": (2002, 66), "vantieu": (1955, 146), "doan": GUILD_X, "choncap": SPECIAL_X, "bangthap": TE.TOWER_X,
           "doingu": TA.SHUT}
# bảng nào đang mở: màu không khớp thì xem có đủ các chữ này không
ASK_SWEEP, ASK_BUY = (713, 765), (919, 715)  # chữ "Càn quét", "mua thêm" ở dòng đầu của hộp hỏi
# mấy bảng này phải đọc đúng chữ: màu dễ trùng bảng khác, mà nhận nhầm thì tốn lượt / vàng
BY_WORD = {"doan", "hoi", "hoiquet", "hoimua", "muathem", "muathem2", "vaodon", "phong", "nhan", "xuatphat"}
SEE_WORD = {"hoi": ((YES, ("~Có",)), (NO, ("~Không",))), "hoiquet": ((ASK_SWEEP, ("~Càn quét",)),), "hoimua": ((ASK_BUY, ("~mua thêm",)),), "muathem": ((ROOM, MORE),), "muathem2": ((ROOM, MORE),),
            "taophong": ((OK_BTN, ("Đồng Ý",)),), "phong": ((START, ("Bắt đầu",)), (LEAVE, ("Rời khỏi",))),
            "vaodon": ((SOLO, ENTER),), "ketqua": ((CLOSE, ("Xác định",)),),
            "nhan": (((1680, 892), ("Nhận",)),), "xuatphat": (((1472, 776), ("Xuất phát",)),),
            "quet_team": ((PB["team"][1], SWEEP),), "quet_solo": ((PB["solo"][1], SWEEP),),
            "hoptang": ((TE.FIGHT_NO, ("Hủy",)), (TE.FIGHT, ("Chiến đấu",))), "hopboss": ((DARE, ("~Thách đấu",)),),
            "noi_nguoi": (((1943, 862), ("K.Bạn",)),), "doan": (((530, 291), ("Quản Lý",)),),
            "den": ((GO, ("Đến",)),), "todoi": ((GUILD_ROOM, ("Tạo",)), ((1849, 892), ("Tham gia",)))}


def _colors(boxes):
    try:
        from java import jarray, jclass, jint
        svc = jclass("com.fen.tsrealm.TapService")
        for again in (True, False):
            v = svc.colors(jarray(jint)(boxes))
            if v is not None:
                return [int(x) for x in v]
            if again:
                time.sleep(0.8)             # chụp dày quá thì Android từ chối (có máy bắt cách nhau 1 giây)
    except Exception:
        pass
    return None


class Daily(TE.Events, Setup):
    def __init__(self, tap, look=None, opts=None, **kw):
        super().__init__(tap, **kw)
        self.opts = opts or {}
        self.look = look or _colors
        self.high = int(H)
        self.odd = False                                        # máy này màu ô "menu" không khớp: nhận menu mở bằng hình icon
        self.eye, self.gray, self.eyed, self.slipped = False, None, None, 0.0      # tìm nút bằng hình (máy khác cỡ máy đo); hàm chụp ảnh xám khi thử
        self.shift = (0,)                                       # px xê dịch khi nhìn màu (máy khác cỡ máy đo thì xem thêm vài px)

    def say(self, m):
        self.state = m
        self.t._line("📋 " + m)
        try:                                                    # hiện ở tab 📋 Daily của app và lưu vào nhật ký máy
            from . import daily_api
            daily_api._run("VPN").add(m)
            if self.opts.get("log"):                            # chạy từ nút 🏰 Phó bản / 🎪 Hoạt động: hiện ở đó nữa
                self.opts["log"](m)
        except Exception:
            pass

    def _ok(self):
        if not self.inside:
            return super()._ok()
        why = "đã dừng" if self.stop else "game mất kết nối" if not self.t.c.alive else FROZEN if self.frozen() else \
            away("game không ở phía trước màn hình") if not self.front() else ""
        self.why = why or self.why
        return not why

    # ---- tìm nút theo hình
    def spot(self, names, x, y, where=None, far=None, sure=0.0):
        """Chỗ thật (tỉ lệ màn hình) của nút mang 1 trong các chữ ``names`` quanh điểm (x, y), None = không thấy."""
        got, top = EYE.seek(names, *self._at(x, y, where), self.ratio, self.high, self.gray, far, sure)
        self.eyed = top
        return got and got[1:3]

    def fresh(self):
        """Lần nhìn kế phải chụp màn hình mới, đừng dùng lại ảnh vừa chụp (TapService giữ mỗi ảnh nửa giây)."""
        try:
            from java import jclass
            jclass("com.fen.tsrealm.TapService").forget()
        except Exception:
            pass

    def _tap(self, x, y, wait, where=None, word=None, must=True):
        """``word``: các chữ có thể có trên nút (không có thì theo LABEL). ``must``: không thấy chữ thì không bấm."""
        names = tuple(n for n in word or LABEL.get((x, y)) or () if n == EYE.X or not self.eye or EYE.known(n.lstrip(EYE.DARK)))
        must = must and (x, y) not in HARMLESS
        ox, oy = ASIDE.get((x, y), (0, 0)) if not word else (0, 0)
        if not names or not self.eye:
            return super()._tap(x, y, wait, where)
        for again in (True, True, False):                       # bảng có thể đang mở ra: đợi nút hiện hẳn
            if not self._ok():
                return False
            at = self.spot(names, x + ox, y + oy, where or PL.point(x, y))
            if at or not again or not must:
                break
            self.sleep(0.3)
            self.fresh()
        if not at:
            if (x, y) in SHUTS and names == (EYE.X,):           # không thấy nút X = không có bảng: chạm chỗ tính sẵn dễ trúng nút khác của game
                self.sleep(wait)
                return True
            if not must:
                return super()._tap(x, y, wait, where)
            self.why = "không thấy nút %s nên không bấm (%s)" % (
                " / ".join(names), "giống nhất: %s %.2f" % self.eyed if self.eyed else "không chụp được màn hình")
            return False
        if ox or oy:
            a, b = self._at(x, y, where), self._at(x + ox, y + oy, where or PL.point(x, y))
            at = at[0] + a[0] - b[0], at[1] + a[1] - b[1]
        if not self._ok() or not self.press(*at):
            return False
        self.sleep(wait)
        return True

    # ---- nhìn
    def see(self, *names):
        """{tên: đúng?} theo màu trên màn hình; không chụp được thì None."""
        got = self._see(*names)
        lost = next((n for n in names if n in PANEL_X and not got[n]), None) if got and self.eye else None
        if lost is None or time.time() - self.slipped < 0.6:
            return got
        self.slipped, old, rgb = time.time(), PL.slip(self.ratio), self.rgb
        if EYE.settle(PANEL_X[lost], self.ratio, self.high, self.gray) and PL.slip(self.ratio) != old:     # cả bảng nằm lệch: nhìn lại
            new = self._see(*names)
            if new is None or new[lost]:
                return new
        PL.slip(self.ratio, old)
        self.rgb = rgb
        return got

    def _see(self, *names):
        boxes, k = [], self.high / H * PL.grow(self.ratio)
        areas = [(n, a) for n in names for a in (len(self.shift) > 1 and SEE_ODD.get(n) or SEE[n])]
        for n, (x, y, w, h, _c) in areas:
            for dy in self.shift:
                fx, fy = PL.place(x, y + dy, self.ratio, PL.seen(n))
                boxes += [int(fx * self.ratio * self.high), int(fy * self.high), max(2, int(w * k)), max(2, int(h * k))]
        v = self.look(boxes)
        if not v or len(v) != 3 * len(areas) * len(self.shift):
            self.why = "không chụp được màn hình: tắt rồi bật lại Trợ năng cho TS Realm" if _can_shot() else \
                "quyền nhìn màn hình đã tắt: bấm lại 📋 Daily để cấp"
            return None
        out, self.rgb = {n: True for n in names}, {}
        for i, (n, a) in enumerate(areas):
            c = tuple(v[3 * i:3 * i + 3])
            if a[4] and len(self.shift) > 1:                    # lấy ô giống màu nhất trong các ô xê dịch
                at = 3 * i * len(self.shift)
                c = min((tuple(v[j:j + 3]) for j in range(at, at + 3 * len(self.shift), 3)),
                        key=lambda q: max(abs(p - t) for p, t in zip(q, a[4])))
            elif len(self.shift) > 1:
                c = tuple(v[3 * i * len(self.shift):3 * i * len(self.shift) + 3])
            self.rgb.setdefault(n, []).append(c)
            tol = WIDE.get(n, TOL) if len(self.shift) > 1 else TOL
            if a[4] and any(abs(p - q) > tol for p, q in zip(c, a[4])):
                out[n] = False
        for n in set(names) & set(TABS):
            blue = sorted((c[2] - c[0] for c in self.rgb[n]), reverse=True)[TAB_NTH - 1]
            out[n], self.rgb[n] = blue >= TAB_BLUE, blue
        if self.eye:
            for n in names:
                if n in SEE_WORD and (n in BY_WORD or not out[n]):
                    if n == "den" and self.rgb[n][0][2] < 150:      # tối = đang bị bảng khác phủ, chưa bấm được
                        continue
                    out[n] = all(self.spot(w, *xy, PL.seen(n), sure=0.65 if n == "den" else 0.0) for xy, w in SEE_WORD[n])
        if self.odd and out.get("menu") is False:
            out["menu"] = self.menu_icons()
        return out

    def wait_see(self, name, secs=5.0, want=True):
        """Đợi vùng ``name`` thành ``want``."""
        end = time.time() + secs
        while True:
            if not self._ok():
                return False
            got = self.see(name)
            if got is None:
                return False
            if got[name] == want:
                return True
            if time.time() > end:
                self.why = "màn hình không như dự tính (%s %s)" % (name, self.rgb[name])
                return False
            self.sleep(0.1)

    def tap_see(self, xy, name, wait=0.25, where=None, word=None):
        """Bấm nút vô hại (mở menu, đổi tab, chọn thẻ…) rồi đợi thấy ``name``; không thấy thì bấm lại 1 lần."""
        for secs in (3.0, 5.0):
            if not self._tap(*xy, wait=wait, where=where, word=word, must=False):
                return False
            if self.wait_see(name, secs):
                return True
        return False

    def shut(self, xy, name):
        """Bấm X đóng bảng ``name``; còn thấy bảng thì bấm lại 1 lần."""
        for tap in (self._tap, super()._tap if self.eye else self._tap):    # lần 2: bảng còn mở thật nên chạm được chỗ tính sẵn
            if not tap(*xy, wait=0.2):
                return False
            if self.wait_see(name, 1.5, want=False):
                return True
        return False

    def clear(self):
        """Có bảng lạ nào đang mở (vd "Thiết lập phân khu", cloud 28/12) thì bấm X của nó, tối đa 3 bảng. True = vừa đóng được."""
        n = 0
        while self.eye and n < 3:
            at = EYE.cross(self.ratio, self.high, self.gray)
            if at is None or not self._ok() or not self.press(*at):
                break
            n += 1
            self.sleep(0.6)
        if n:
            self.say("đóng bảng đang che màn hình")
        return n > 0

    # ---- gói
    def sent(self, op, sub, since, secs):
        """Thân gói game gửi sau ``since``, hoặc None."""
        end = time.time() + secs
        while True:
            for at, o, s, b in list(self.taps.out):
                if at >= since and (o, s) == (op, sub):
                    return b
            if time.time() > end:
                return None
            self.sleep(0.1)

    def reply(self, op, sub, n0, secs):
        end = time.time() + secs
        while True:
            for o, s, b in self.got[n0:]:
                if (o, s) == (op, sub):
                    return b
            if time.time() > end:
                return None
            self.sleep(0.1)

    def _listen(self, pkt):
        if (pkt[6], pkt[7]) == (0x02, 0x0A):
            self.hear(pkt)
            self.panel.update(B.parse_panel(pkt) or {})
            n = Q.server_runs(pkt[9:])                              # Boss quân đoàn: lượt đã vào
            if n is not None:
                Q._remember(self.t.c, n)
        if (pkt[6], pkt[7]) == (0x0B, 0xFA):
            self.twin = self.twin or time.time() - self.opened < 0.5     # 2 gói vào trận liền nhau
            self.opened, self.ghost = time.time(), 0.0
        elif (pkt[6], pkt[7]) == (0x0B, 0x00):
            self.opened = self.ghost = 0.0
        elif not self.t.fighter.battle and ((pkt[6], pkt[7]) == (0x34, 0x01) or self.twin and (pkt[6], pkt[7]) == (0x32, 0x01)):
            self.ghost = time.time()                                # còn lượt đánh mà đã báo hết trận: xem walk
        if pkt[6] in (0x2F, 0x30, 0x56, 0x1F, 0x14, 0x07, 0x54):
            self.got.append((pkt[6], pkt[7], bytes(pkt[9:])))

    # ---- mở bảng
    def menu(self):
        got = self.see("menu")
        if got is None:
            return False
        fit = None
        for secs in (3.0, 5.0):
            if got["menu"]:
                return True
            if not self._tap(*MENU, wait=0.2):
                return False
            if self.wait_see("menu", secs):
                return True
            if not self._ok():
                return False
            if self.clear() or self.unveil():                                    # bảng lạ che nút Menu: đóng rồi, bấm lại
                got = self.see("menu")
                if got is None:
                    return False
                continue
            if not self.odd and self.menu_icons():              # menu mở thật, chỉ là màu / thứ tự nút khác máy đo
                self.odd = True
                self.say("🔎 nhận menu bằng icon")
                return True
            if fit is None:
                fit = self.measure()                            # có thể chạm lệch: đo lại, rồi nhìn lại trước khi bấm lần 2
                got = self.see("menu")
                if got is None:
                    return False
        rgb = self.rgb.get("menu")
        self.why = ("nút Menu đúng chỗ mà bấm không mở, máy này không nhận cú bấm (%s)" % _taps() if fit else
                    "không thấy icon Túi / Đặc Kỹ ở góc phải dưới: đóng bảng đang mở trong game, hoặc gửi 1 ảnh màn hình") + " %s" % rgb
        return False

    def unveil(self):
        """Màn hình bị phủ tối (hộp thông báo chờ chạm, 28/12 08:43 sau Boss quân đoàn: nút Menu chỉ còn 62% độ sáng) mà không có
        nút X: bấm Xác định, không có thì chạm vào khoảng trống. True = vừa thử, nhìn lại nút Menu."""
        c = (self.rgb.get("menu") or [(0, 0, 0)])[0]
        dim = [a / b for a, b in zip(c, MENU_SHUT)]
        if not 0.35 < min(dim) or not max(dim) < 0.8 or max(dim) - min(dim) > 0.15:
            return False
        self.say("màn hình đang bị hộp thông báo phủ tối, thử đóng")
        at = EYE.ready() and self.spot(("Xác định",), 1200, 700, None, (260, 220))
        if not self._ok() or not (self.press(*at) if at else super()._tap(*BLANK, 0, PL.TOP)):
            return False
        self.sleep(0.6)
        return True

    def menu_icons(self):
        """Menu lớn đang mở? Nhìn theo hình các icon chỉ có trong menu, ít nhất 2 cái phải đúng chỗ."""
        slots, boxes = TI.boxes(self.ratio, self.high)
        v = self.look(boxes)
        if not v or len(v) != len(boxes) // 4 * 3:
            return False
        return sum(TI.find(n, slots, v)[0] is not None for n in ("phoban", "vantieu", "lo", "latoo", "doi")) >= 2

    def measure(self):
        """📐 Đo khung game thật trên màn hình này (tap_fit) và nhớ lại. -> True = tìm thấy icon."""
        fit, got = TM.measure(self.look, self.ratio, self.high)
        if fit is None:
            self.say("📐 chưa đo được màn hình (icon giống %s)" % ", ".join("%.2f" % g for g in got))
            return False
        PL.learn(self.ratio, fit)
        self.icons = {}
        self.taps.lay = None                                    # nút trong trận tính lại theo số đo mới
        self.say("📐 %s (icon giống %s)" % (TM.tell(fit), ", ".join("%.2f" % g for g in got)))
        return True

    def icon(self, name, known=None):
        """Chỗ nút có icon ``name`` trong menu đang mở (dò theo hình, nhớ cho cả lượt chạy). Dò không chắc thì trả ``known``
        (chỗ đã đo trên máy của Dương), None = không biết ở đâu."""
        if name not in self.icons:
            slots, boxes = TI.boxes(self.ratio, self.high)
            v = self.look(boxes)
            if not v or len(v) != len(boxes) // 4 * 3:
                return known
            at, top, second = TI.find(name, slots, v)
            self.say("🔎 icon %s: %s (giống %.2f, nhì %.2f)" % (name, "%d,%d" % at if at else "không chắc", top, second))
            if at is None:
                return known
            self.icons[name] = at
        return self.icons[name]

    def open(self, btn, name, op, sub):
        for secs in (3.0, 5.0):                             # hụt chạm thì bấm lại 1 lần
            t0 = time.time()
            if not self.menu():
                return False
            xy = self.icon({PB_BTN: "phoban", ESC_BTN: "vantieu"}[btn], btn)
            t0 = time.time()
            if not self._tap(*xy, wait=0.1, where=PL.CORNER):
                return False
            if self.sent(op, sub, t0, secs) is not None:
                return self.wait_see(name)
            if not self.leave_room():
                return False
            self.clear()
        self.why = "bảng %s không mở" % name
        return False

    def leave_room(self):
        """Phòng tạo rồi mà chưa vào trận thì che bảng Phó bản, bấm Ph.Bản chỉ hiện lại phòng (27/12): thấy thì Rời khỏi.
        -> False = không nhìn được / phải ngưng."""
        got = self.see("phong")
        if got is None:
            return False
        if got["phong"]:
            self.say("còn phòng cũ chưa vào trận, bấm Rời khỏi")
            if not self._tap(*LEAVE, wait=0.5) or not self.wait_see("phong", 3.0, want=False):
                return False
            if (self.see("pb") or {}).get("pb"):
                return self.shut((2002, 66), "pb")
        return True

    # ---- quét phó bản
    def sweep(self, kind):
        """Từng phó bản: quét lượt miễn phí, rồi mua thêm lượt quét tiếp. Cái nào không quét được thì để cuối đi tay."""
        cards = PB[kind][2]
        ids = [i for c in cards for i in c]
        used = P.daily_used(self.t.c, ids)
        if used is None:                                        # đăng nhập từ hôm qua / trước khi bật VPN: nút trên thẻ sẽ cho biết
            used = {i: False for i in ids if P.fits_level(self.t.c, i)}
        if all((kind, k) in self.over or any(Q.runs_today(self.t.c, "x%d:" % i) for i in c) or not any(i in used for i in c)
               for k, c in enumerate(cards)):
            self.say("%s hôm nay đã đủ lượt, bỏ qua" % ("Phó bản đơn" if kind == "solo" else "Phó bản đội"))
        for k, ids in enumerate(cards):
            mine = [i for i in ids if i in used]                # đúng khung cấp nhân vật
            if not mine or (kind, k) in self.over:
                continue
            if any(Q.runs_today(self.t.c, "x%d:" % i) for i in mine):      # server đã báo hết lượt mua hôm nay: khỏi mở thẻ ra xem lại
                self.over.add((kind, k))
                continue
            free = [i for i in mine if not used[i]]
            if not free and not self.buying(k, kind):
                continue
            if self.opts.get("fight"):
                self.walks[(kind, k)] = (free or mine)[0], bool(free)
            elif not self.step(P.DUNGEONS[ids[0]]["name"], self.sweep_card, kind, k, ids, bool(free)):
                return False
        return True

    def sweep_card(self, kind, k, ids, free):
        tab, btn, _cards = PB[kind]
        name = P.DUNGEONS[ids[0]]["name"]
        if not self.panel_open(tab, "tab_" + kind) or not self.tap_see(CARD[k], "the%d" % k, word=CARD_WORD.get((kind, k))):
            return False
        got = self.see("quet_" + kind, "muathem")
        if got is None:
            return False
        if ids[0] in RUN and not got["quet_" + kind]:           # chưa đủ VIP hoặc hết lượt: đi tay, mua xong nút sáng thì quét (dungeon)
            self.walks[(kind, k)] = ids[0], free
            return True
        if not got["quet_" + kind] and got["muathem"]:          # hết lượt miễn phí
            free = False
        if free or got["quet_" + kind]:
            ok = self.sweep_sure(kind, k, btn, name)
            if ok is None:                                      # chắc chắn không quét được: vào đánh
                self.walks[(kind, k)] = ids[0], True
            if not ok:
                return ok is None
        while (kind, k) not in self.over and self.buying(k, kind):
            got = self.buy(k, kind, ids, name)
            if got is None:
                self.over.add((kind, k))
                break
            if not got:
                return False
            n = self.swept
            ok = self.sweep_sure(kind, k, btn, name)
            if ok and self.swept == n and (kind, k) not in self.over:   # mua rồi mà game vẫn báo hết lượt: đừng mua nữa
                self.over.add((kind, k))
                self.why = "%s: đã mua lượt mà chưa quét được" % name
                return False
            if ok is None:                                      # vẫn không quét được: lượt đã mua để đi tay
                self.walks[(kind, k)] = ids[0], True
            if not ok:
                return ok is None
        return True

    def reopen(self, kind, k):
        """Đóng rồi mở lại bảng Phó bản ở đúng thẻ: nút trên thẻ có lúc vẽ chậm hoặc chưa đổi sau khi mua."""
        return self.shut_pb() and self.panel_open(PB[kind][0], "tab_" + kind) and self.tap_see(CARD[k], "the%d" % k, word=CARD_WORD.get((kind, k)))

    def sweep_sure(self, kind, k, btn, name):
        """Quét 1 lượt. Luôn ưu tiên quét: chỉ trả None (vào đánh) khi server nói không quét được, hoặc mở lại bảng rồi mà
        nút vẫn xám / bấm Quét vẫn không ra hộp hỏi. -> True = quét xong hoặc thẻ này hết lượt, None, False = lỗi."""
        for again in (False, True):
            if again and not self.reopen(kind, k):
                return False
            ok = self.sweep_one(kind, k, btn, name)
            if ok is None:
                self.nosweep.add((kind, k))
            if ok not in ("lại", "hết"):
                return ok
        if ok == "hết":
            return True
        self.say("%s không quét được, để vào đánh" % name)
        self.nosweep.add((kind, k))
        return None

    def sweep_one(self, kind, k, btn, name):
        """Quét 1 lượt của thẻ đang chọn. -> True, None = không quét được, False = lỗi, "lại" / "hết" = chưa rõ / thấy
        hết lượt, mở lại bảng rồi thử."""
        quet, khoa = "quet_" + kind, "khoa_" + kind
        if not self.wait_see(quet, 3.0):
            if not self._ok():
                return False
            got = self.see(quet, khoa, "muathem2")
            if got is None:
                return False
            self.why = ""
            if got["muathem2"]:                                 # nút kế bên là Mua thêm = hết lượt
                return "hết"
            self.say("%s: nút Quét màu lạ %s%s" % (name, self.rgb[quet][0], ", đang xám" if got[khoa] else ", bấm thử"))
            if got[khoa]:
                return "lại"
        t0 = time.time()
        if not self.tap_see(btn, "hoi"):                        # chỉ mở hộp hỏi, chưa quét
            if not self._ok():
                return False
            self.say("%s: bấm Quét mà không ra hộp hỏi %s" % (name, self.rgb.get("hoi")))
            self.why = ""
            return "lại"
        buy = self.sent(0x54, 0x01, t0, 0) is not None          # game vừa hỏi giá mua: đây là hộp mua lượt, không phải hộp quét
        if buy:
            self.why = "%s: bấm Quét mà ra hộp mua lượt" % name
        if buy or not self.wait_see("hoiquet", 1.0):
            why = self.why
            if self._ok():                                      # hộp khác (mua lượt…): bấm Không
                self._tap(*NO, wait=0.3)
            self.why = why
            return False
        t0, n0 = time.time(), len(self.got)
        if not self._tap(*YES, wait=0.1):
            return False
        b = self.sent(0x2F, 0x05, t0, 3.0)
        # game chưa gửi lệnh mà hộp hỏi còn nguyên = hụt chạm: bấm lại đúng 1 lần
        if b is None and (self.see("hoiquet") or {}).get("hoiquet"):
            if not self._tap(*YES, wait=0.1):
                return False
            b = self.sent(0x2F, 0x05, t0, 3.0)
        r = self.reply(0x2F, 0x05, n0, 4.0) if b else None
        if not r:
            self.why = "%s: game không gửi lệnh quét" % name
            return False
        did = struct.unpack_from("<H", b)[0] if len(b) >= 2 else 0
        if r[0] == 0:
            self.swept += 1
            self.say("✓ quét %s" % P.DUNGEONS.get(did, {}).get("name", name))
        else:
            self.say("%s: không quét được, %s" % (name, P.RESULT.get(r[0], "lỗi %d" % r[0])))
        if not self.wait_see("hoi", want=False):
            return False
        self.sleep(0.2)
        if r[0] in (9, 10):                                     # chưa có dấu quét, thiếu VIP: phải vào đánh
            return None
        if r[0] in P.SKIP_DUNGEON:                              # phó bản này không dành cho nhân vật
            self.over.add((kind, k))
        elif r[0] not in (0, 4):                                # 4 = hết lượt: qua phần mua thêm
            self.why = "%s: %s" % (name, P.RESULT.get(r[0], "lỗi %d" % r[0]))
            return False
        return True

    # ---- mua thêm lượt bằng vàng (theo mục 🏰 Phó bản của app: có mua không, tối đa mấy lượt, mấy vàng)
    def buying(self, k, kind):
        o = self.opts
        if kind == "event":                                     # Khăn Vàng: ô số lượt riêng ở dòng của nó trong Daily, tính cả lượt đã đi hôm nay
            return bool(o.get("buy")) and not self.poor and TC.runs(self.t.c, EVENT) < o.get("khan_runs", 1)
        n = self.bought.get((kind, k), 0)
        return bool(o.get("buy")) and not self.poor and n < (o.get("max_buys") or 99)

    def buy_box(self, secs):
        """Hộp hỏi đang mở đúng là hộp mua? Chữ dài ngắn theo tên phó bản nên hộp của Khăn Vàng có chữ ngay chỗ hộp quét
        (nhật ký 25/12 16:22, 16:53). Gọi sau khi game vừa hỏi giá đúng phó bản này (C:54-01) nên không thể là hộp quét."""
        end = time.time() + secs
        while True:
            got = self.see("hoimua", "hoiquet")
            if got is None:
                return False
            if got["hoimua"] or got["hoiquet"]:
                return True
            if time.time() > end:
                self.why = "màn hình không như dự tính (hoimua %s)" % self.rgb["hoimua"]
                return False
            self.sleep(0.2)

    def buy(self, k, kind, ids, name):
        """Mua 1 lượt cho thẻ đang chọn. Giá đọc từ gói S:54-01 (không đọc hình). Chỉ bấm Có khi server vừa báo giá đúng
        phó bản này, trả bằng vàng, trong ngân sách, và hình đúng là hộp mua. -> True, None = thôi mua phó bản này, False."""
        more = "muathem2"
        if not self.wait_see(more, 3.0):
            if not self._ok():
                return False
            self.why = ""
            return None
        for _i in range(2):                                     # hụt chạm thì bấm lại 1 lần: nút này mới chỉ hỏi giá
            t0, n0 = time.time(), len(self.got)
            if not self._tap(*ROOM, wait=0.1, word=MORE):
                return False
            ask = self.sent(0x54, 0x01, t0, 3.0)
            if ask is not None or not (self.see(more) or {}).get(more):
                break
        q = self.reply(0x54, 0x01, n0, 4.0) if ask else None
        want = [struct.pack("<HH", P.SELL_RESET, i) for i in ids]
        if not q or len(q) < 4 or bytes(ask[:4]) not in want or struct.unpack_from("<H", q)[0] != P.SELL_RESET:
            self.why = "%s: không đọc được giá mua lượt" % name
            return False
        if q[2] == 0:                                           # server từ chối: 11 = đã mua tối đa (tap_count nhớ cho cả ngày), 5 = thiếu vàng
            self.poor = q[3] == 5
            if q[3] != 11:
                self.skip.append("%s: không mua được lượt (%s)" % (name, "thiếu vàng" if self.poor else "mã %d" % q[3]))
            self.sleep(0.5)
            return None
        price = struct.unpack_from("<i", q, 3)[0] if len(q) >= 7 else -1
        cap, gold = self.opts.get("max_gold") or 0, getattr(self.t.c, "gold", None)
        no = "" if q[2] == 1 else "server đòi trả kiểu %d, không phải vàng" % q[2]
        if not no and not 0 < price <= TOP_PRICE:
            no = "giá %d vàng lạ (cao nhất từng thấy là %d)" % (price, TOP_PRICE)
        if not no and cap and self.gold + price > cap:
            no, self.poor = "hết mức vàng cho mua lượt (%d)" % cap, True
        if not no and isinstance(gold, int) and price > gold:
            no, self.poor = "thiếu vàng", True
        if not self.wait_see("hoi", 4.0) or not self.buy_box(1.0):
            return False
        if no:
            self.skip.append("%s: không mua, %s" % (name, no))
            return None if self._tap(*NO, wait=0.3) and self.wait_see("hoi", want=False) else False
        t0, n0 = time.time(), len(self.got)
        if not self._tap(*YES, wait=0.1):
            return False
        b = self.sent(0x54, 0x02, t0, 3.0)
        if b is None and (self.see("hoi") or {}).get("hoi") and self.buy_box(0):    # chưa gửi lệnh mua và hộp còn nguyên = hụt chạm
            if not self._tap(*YES, wait=0.1):
                return False
            b = self.sent(0x54, 0x02, t0, 3.0)
        r = self.reply(0x54, 0x02, n0, 5.0) if b else None
        if not r or len(r) < 3 or r[2] != 1:
            self.poor = True                                    # không chắc đã mua chưa: thôi mua hẳn
            self.why = "%s: mua lượt không thành công" % name
            return False
        self.gold += price
        self.bought[(kind, k)] = self.bought.get((kind, k), 0) + 1
        self.say("🪙 mua 1 lượt %s, %d vàng" % (name, price))
        return self.wait_see("hoi", want=False)

    # ---- Boss, Ải truyền thuyết
    def panel_open(self, tab, name):
        """Mở bảng Phó bản (nếu chưa mở) ở tab ``name``."""
        if self.pb_open:                                    # bảng khác che hoặc đã bị đóng: màu tab không còn tin được
            got = self.see("pb")
            if got is None:
                return False
            self.pb_open = got["pb"]
        if not self.pb_open:
            if not self.open(PB_BTN, "pb", 0x2F, 0x01):
                return False
            self.pb_open = True
        got = self.see(name)                                # bảng nhớ tab lần trước: đúng tab rồi thì khỏi bấm
        return got is not None and (got[name] or self.tap_see(tab, name))

    def bosses(self, kind):
        """Mỗi Boss / Ải đánh tới khi thắng 1 lần (thắng = có quà, hết lượt hôm nay). Thua không mất lượt: đi hết các con rồi
        quay lại đánh tiếp, tới khi thua đủ số lần fen cài thì thôi."""
        self.lost = 0
        ids = B.MODES[kind]["ids"]
        if all(Q.runs_today(self.t.c, "p%d:" % i) for i in ids):     # server đã báo con nào cũng hết lượt: khỏi mở bảng
            self.say("%s hôm nay đã đủ lượt, bỏ qua" % BOSS[kind][2])
            return True
        while True:
            lost = self.lost
            for k in range(BOSS[kind][1]):
                if (kind, k) not in self.over and not self.step("%s ô %d" % (BOSS[kind][2], k + 1), self.boss_card, kind, k):
                    return False
                if all(i in self.panel and self.panel[i][0] >= self.panel[i][1] for i in ids):
                    return True
                if self.lost >= (self.opts.get("max_losses") or 3):
                    self.skip.append("%s: thua %d lần nên thôi" % (BOSS[kind][2], self.lost))
                    return True
            if self.lost == lost:                               # vòng này không thua con nào: xong
                return True

    def boss_card(self, kind, k):
        tab, _cards, title = BOSS[kind]
        ids = B.MODES[kind]["ids"]
        if not self.panel_open(tab, "tab_" + kind):
            return False
        if not self._until(lambda: any(i in self.panel for i in ids), 4.0):
            self.why = self.why or "không đọc được số lượt"
            return False
        left = [i for i in ids if i in self.panel and self.panel[i][0] < self.panel[i][1]]
        if not left or CARD_ID.get((kind, k), left[0]) not in left:
            self.over.add((kind, k))
            return True
        if not self.tap_see(CARD[k], "the%d" % k, word=CARD_WORD.get((kind, k))) or not self.wait_see("vaodon"):
            return False
        b = self.press_send(SOLO, "vaodon", 0x2F, 0x02, ENTER)
        n0 = self.n0
        r = self.reply(0x2F, 0x02, n0, 4.0) if b else None
        if not r:
            self.why = "bấm Vào mà game không gửi lệnh"
            return False
        did = struct.unpack_from("<H", b)[0]
        CARD_ID[(kind, k)] = did
        if r[0] != 0:
            self.over.add((kind, k))
            if r[0] != 4:                                       # 4 = hết lượt
                self.skip.append("%s: %s" % (B.stage_name(kind, did), P.RESULT.get(r[0], "lỗi %d" % r[0])))
            return True
        if not self.duel(B.stage_name(kind, did), n0):
            return False
        if self.won:
            self.panel[did] = (1, 1)
            self.over.add((kind, k))
        else:
            self.lost += 1
        return True

    def duel(self, name, n0):
        """Đã vào phó bản chỉ có 1 trận: đợi đánh xong, đóng bảng kết quả, đợi về thành. ``self.won`` = thắng."""
        f, self.won, self.pb_open = self.t.fighter, False, False
        end = lambda: [b for o, s, b in self.got[n0:] if (o, s) == (0x2F, 0x0C)]
        self.inside = True
        try:
            if not self._until(lambda: f.battle or end(), 20):
                self.why = self.why or "%s: vào rồi mà không thấy trận" % name
                return False
            self.say("⚔ đánh %s" % name)
            if not self._until(end, 900):
                self.why = self.why or "%s: quá giờ" % name
                return False
            r = end()[0]
            self.won = not r or r[0] == 0
            (self.done if self.won else self.skip).append("%s %s" % ("thắng" if self.won else "thua", name))
            self.say("%s %s" % ("✓ thắng" if self.won else "✗ thua", name))
            if not self.leave(name, self.t.c.scene):
                return False
            if (self.see("ketqua") or {}).get("ketqua"):
                self._tap(*CLOSE, wait=0.5)
            return self._ok()
        finally:
            self.inside, self.began = False, time.time()

    # ---- đi phó bản đội
    def _until(self, cond, secs):
        """Đợi ``cond``; None = phải dừng (bấm Dừng, rớt mạng, game bị che)."""
        end = time.time() + secs
        while not cond():
            if not self._ok():
                return None
            if time.time() > end:
                return False
            self.sleep(0.1 if secs < 60 else 0.3)
        return True

    def press_send(self, xy, name, op, sub, word=None, must=True):
        """Bấm nút tới khi game gửi gói (op, sub); còn thấy ``name`` tức là hụt chạm thì bấm lại. -> thân gói hoặc None."""
        for _k in range(3):
            t0, self.n0 = time.time(), len(self.got)
            if not self._tap(*xy, wait=0.1, word=word, must=must):
                return None
            b = self.sent(op, sub, t0, 3.0)
            if b is not None:
                return b
            if not (self.see(name) or {}).get(name):
                break
        self.why = self.why or "bấm (%d, %d) mà game không gửi lệnh" % xy
        return None

    def start_room(self, btn, name, word=MAKE):
        """Bấm Tạo (phòng 1 mình, không mật mã) rồi Bắt đầu. ``self.code`` = mã server trả khi tạo phòng."""
        return self.make_room(btn, name, word) and self.go_room()

    def make_room(self, btn, name, word=MAKE):
        """Bấm Tạo rồi Đồng Ý (không mật mã). ``self.code`` = mã server trả, ``self.room_id`` = mã phó bản game đã gửi."""
        self.code, self.room_id, t0 = None, None, time.time()
        for secs in (3.0, 5.0):
            if not self._tap(*btn, wait=0.25, word=word):
                return False
            if self.wait_see("taophong", secs):
                break
            if not self._ok():
                return False
            if self.sent(0x54, 0x01, t0, 0) is not None:
                # game hỏi giá: nút thật ra là Mua thêm lượt. KHÔNG bấm lại: nút Có của hộp mua nằm đúng chỗ này
                self.code, self.why = 4, "%s: hết lượt, nút đang là Mua thêm" % name
                got = self.see("hoi")
                if got and got["hoi"]:
                    self._tap(*NO, wait=0.5)
                return False
        else:
            return False
        sent = self.press_send(OK_BTN, "taophong", 0x2F, 0x02)
        if sent is None:
            return False
        self.room_id = int.from_bytes(bytes(sent[:2]), "little")
        r = self.reply(0x2F, 0x02, self.n0, 4.0)
        self.code = r[0] if r else 0 if r is not None else None
        if self.code != 0:
            self.why = "%s: %s" % (name, "không tạo được phòng" if r is None else P.RESULT.get(r[0], "lỗi %d" % r[0]))
            return False
        return self.wait_see("phong")

    def go_room(self):
        """Đang ở trong phòng của mình, ai cũng sẵn sàng: bấm Bắt đầu."""
        t0 = time.time()
        for _i in range(2):                                     # đếm ngược 5 giây rồi vào
            if not self._tap(*START, wait=0.1):
                return False
            if self.sent(0x2F, 0x0C, t0, 3.0) is not None:
                break
            if not (self.see("phong") or {}).get("phong"):
                break
        return True

    # ---- Boss đặc biệt, Boss quân đoàn: 3 lượt / ngày, đánh ngay ở thành, hết trận đứng tại chỗ, quà gửi thư
    def fight(self, name, secs=20.0):
        """Đợi vào trận rồi đợi đánh xong. -> True, None = không vào trận, False = ngưng."""
        f, self.inside = self.t.fighter, True
        try:
            if not self._until(lambda: f.battle, secs):
                return None if self._ok() else False
            self.say("⚔ đánh %s" % name)
            if not self._until(lambda: not f.battle, 900):
                self.why = self.why or "%s: quá giờ" % name
                return False
            self.say("xong %s" % name)
            self.sleep(0.7)
            return self._ok()
        finally:
            self.inside, self.began = False, time.time()

    def special(self):
        """Boss Đặc Biệt cấp ×10 tới hết 3 lượt (số lượt server gửi, tap_count đọc); server không cho vào trận là hết."""
        n = Q.runs_today(self.t.c, "x10:")
        while n < 3:
            row = self.find_row("x10")
            if row == "tắt":                                    # dòng ghi "Hết lượt hôm nay"
                self.skip.append("Boss đặc biệt hết lượt hôm nay")
                return self.shut((2002, 66), "hoatdong")
            if row is None or not self.tap_see(row, "choncap", 0.6):
                return False
            if not (self.see("x10") or {}).get("x10") and not self.tap_see(X10, "x10"):
                return False
            if self.press_send(HIT, "choncap", 0x02, 0x02) is None:
                return False
            got = self.fight("Boss đặc biệt lượt %d" % (n + 1))
            if got is False:
                return False
            if got is None:
                self.skip.append("Boss đặc biệt: server không cho vào (chắc hết lượt)")
                return (not (self.see("choncap") or {}).get("choncap") or self.shut(SPECIAL_X, "choncap")) and \
                    (not (self.see("hoatdong") or {}).get("hoatdong") or self.shut((2002, 66), "hoatdong"))
            n = max(n + 1, Q.runs_today(self.t.c, "x10:"))         # tap_count cũng đếm theo gói
            Q._remember(self.t.c, n, "x10:")
            self.done.append("đánh Boss đặc biệt")
        return True

    def world(self):
        """Boss Thế Giới: đánh tới khi tổng dame hôm nay đạt mốc fen cài (0 = đánh hết lượt) hoặc hết 5 lượt."""
        c, o = self.t.c, self.opts
        goal, pet, rules = int(o.get("wb_goal") or 0), int(o.get("wb_pet") or 0), o.get("wb_rules") or {}
        n, total = Q.runs_today(c, "wb:"), Q.runs_today(c, "wbd:")
        if n >= 5 or goal and total >= goal:
            return True
        lead = ((getattr(c, "roster", None) or {}).get("lineup") or [0])[0]
        if pet and lead and pet != lead:                        # đổi con dẫn đầu phải gửi lệnh: game 2.7 không cho
            self.skip.append("Boss thế giới: tướng đã chọn không đứng đầu đội hình, bot đánh với con đang đứng đầu")
        old, w = getattr(c, "rules", None), WB._Watch(c)
        c.rules = dict(old or {}, nv=WB._boss_rule(rules.get("nv")))
        if lead:
            c.rules[str(lead)] = WB._boss_rule(rules.get(str(lead)))
        try:
            most, near = 5, False
            while n < most and not (goal and total >= goal):
                text = self.meet_boss(near)
                if not text:
                    return False
                w.ev.clear()
                if not self.click(text, WB.CMD):
                    return False
                got = self.fight("Boss thế giới lần %d" % (n + 1))
                if got is False:
                    return False
                if got is None:
                    msg = w.take("msg", 0.1)
                    self.skip.append("Boss thế giới: server không cho vào (chắc hết lượt)%s" % (": " + msg[1][:80] if msg else ""))
                    if (self.see("hopboss") or {}).get("hopboss"):
                        return self.shut((2030, 702), "hopboss")
                    return True
                near = True
                tries, res = w.take("tries", 0.1), w.take("result", 3.0)
                n, most = tries[1][:2] if tries else (n + 1, most)
                res = res[1] if res else {1: w.dmg}
                total = res.get(3) or total + res.get(1, 0)
                Q._remember(c, n, "wb:")
                Q._remember(c, total, "wbd:")
                self.done.append("đánh Boss thế giới")
                self.say("💥 Boss thế giới lần %d/%d: %s dame, tổng hôm nay %s%s" % (
                    n, most, "{:,}".format(res.get(1, 0)), "{:,}".format(total), " / mốc {:,}".format(goal) if goal else ""))
            return True
        finally:
            from .legend_rules import rules_for
            c.rules = rules_for("VPN") or old                   # fen có thể vừa đổi rule trong lúc đánh boss
            w.detach()

    def meet_boss(self, near):
        """Bay tới cạnh NPC Boss Thế Giới rồi nói chuyện. ``near``: vừa đánh xong 1 trận, còn đứng đúng chỗ đó (đo 25/12) thì khỏi
        bay. -> chữ hộp thoại có nút Thách đấu, None = lỗi."""
        for k in range(2):
            if not (near and not k) and not self.fly_boss():
                return None
            self.inside = True                                  # chạm hụt NPC là nhân vật bước đi: không tính là lỗi
            try:
                text = NP.talk(self, NP.WORLD, lambda s: s.startswith("\x01M") and WB.CMD in s)
            finally:
                self.inside, self.began = False, time.time()
            if text or not self._ok():
                return text
        return None

    def fly_boss(self):
        row = self.find_row("world")
        if row is None or row == "tắt":
            self.why = self.why or "Boss thế giới: nút Vào đang tắt"
            return False
        n0 = len(self.got)
        if self.press_send(row, "hoatdong", 0x4D, 0x03) is None:
            return False
        if self.reply(0x07, 0x00, n0, 15.0) is None:
            self.why = "Boss thế giới: bấm Vào mà server không đưa tới NPC"
            return False
        self.sleep(0.6)
        return True

    def guild_tab(self, shown):
        """Chọn mục Hoạt Động -> Boss Tổ Đội trong bảng Quân Đoàn. Bảng nhớ mục mở lần trước nên các mục bên dưới xê dịch
        (cloud 28/12: đang mở Quân Bị thì chỗ cũ của Hoạt Động là Khí Giới): tìm theo tên trong cả cột."""
        if not EYE.ready():
            return (shown or self.tap_see(GUILD_ACT, "mucdoan")) and self.tap_see(GUILD_BOSS, "todoi")
        for _i in range(6):
            if not self._ok():
                return False
            at = self.spot(("Boss Tổ Đội",), 530, 640, None, (45, 230))
            name = at and "Boss Tổ Đội" or "Hoạt Động"
            at = at or self.spot((name,), 530, 640, None, (45, 230))
            if at is None:
                self.sleep(0.3)
                self.fresh()
                continue
            if not self.press(*at):
                return False
            if name == "Boss Tổ Đội" and self.wait_see("todoi", 3.0):
                return True
            self.sleep(0.6)
        self.why = "bảng Quân Đoàn: không thấy mục Hoạt Động / Boss Tổ Đội"
        return False

    def guild(self):
        """Boss quân đoàn (Boss Tổ Đội) tạo phòng 1 mình tới hết 3 lượt."""
        n = Q.runs_today(self.t.c)
        while n < Q.MAX_RUNS:
            if not self.menu() or not self.tap_see(self.icon("doan", GUILD), "doan", 0.6, PL.CORNER):
                return False
            got = self.see("todoi", "mucdoan")
            if got is None:
                return False
            if not got["todoi"] and not self.guild_tab(got["mucdoan"]):
                return False
            if not self.start_room(GUILD_ROOM, "Boss quân đoàn", ("Tạo",)):
                if self.code != 4:
                    return False
                self.why = ""
                Q._remember(self.t.c, Q.MAX_RUNS)
                self.skip.append("Boss quân đoàn hết lượt hôm nay")
                return self.shut(GUILD_X, "doan")
            n = Q.runs_today(self.t.c)
            if not self.fight("Boss quân đoàn lượt %d" % (n + 1)):
                self.why = self.why or "Boss quân đoàn: bấm Bắt đầu mà không vào trận"
                return False
            n = max(n + 1, Q.runs_today(self.t.c))                  # server gửi số lượt lúc vào trận; không có thì tự đếm
            Q._remember(self.t.c, n)
            self.done.append("%s Boss quân đoàn" % ("thắng" if self.t.fighter.result == "won" else "đánh"))
        return True

    def play(self, kind, k, did, free):
        """Phó bản không quét được: đi lượt miễn phí rồi mua thêm lượt, đi tới khi server hết cho mua. Thua thì thôi mua."""
        self.won, self.now = True, (kind, k)
        while free or self.won and self.buying(k, kind):
            if not self.dungeon(kind, k, did, paid=not free):
                return False
            free = False
        self.over.add((kind, k))
        return True

    def dungeon(self, kind, k, did, paid=False):
        """Vào phó bản ở thẻ ``k`` (đội: tạo phòng 1 mình; ``paid``: mua 1 lượt trước) rồi đi tới hết."""
        name, town = P.DUNGEONS[did]["name"], self.t.c.scene
        if not self.panel_open(EVENT_TAB if kind == "event" else PB[kind][0], "tab_" + kind) or \
                not self.tap_see(CARD[k], "the%d" % k, word=CARD_WORD.get((kind, k))):
            return False
        got = self.see("muathem2")
        if got is None:
            return False
        if paid or got["muathem2"]:                             # nút đang là Mua thêm = hết lượt miễn phí
            got = self.buy(k, kind, [i for i in PB[kind][2][k]] if kind in PB else [did], name) if self.buying(k, kind) else None
            if not got:
                self.won = False                                # hết cho mua: thôi phó bản này
                return got is None
        if kind in PB and (kind, k) not in self.nosweep and not self.opts.get("fight"):     # có lượt rồi: vẫn ưu tiên quét
            if self.wait_see("quet_" + kind, 1.5):
                ok = self.sweep_one(kind, k, PB[kind][1], name)
                if ok is True or ok is False:
                    return ok
                self.nosweep.add((kind, k))
            elif not self._ok():
                return False
            self.why = ""
        if kind == "solo":
            b = self.press_send(SOLO, "vaodon", 0x2F, 0x02, ENTER)
            r = self.reply(0x2F, 0x02, self.n0, 4.0) if b else None
            if not r or r[0]:
                self.won = False
                self.why = self.why or P.RESULT.get(r[0], "lỗi %d" % r[0]) if r else "bấm Vào mà game không gửi lệnh"
                return False
        elif not self.start_room(ROOM, name):
            if self.code != 4:
                return False
            self.skip.append(self.why or "%s hết lượt" % name)  # hết lượt: làm lại cũng vậy
            self.why, self.won = "", False
            return True
        self.inside, self.pb_open, self.twin = True, False, False
        try:
            if not self._until(lambda: self.t.c.scene != town, 20):
                self.why = self.why or "%s: vào không được" % name
                return False
            self.scene_in = self.t.c.scene
            ok = self.walk(name, self.scene_in)
            if ok:
                self.scene_in = None
            return ok
        finally:
            self.inside, self.began = False, time.time()        # bước đi trong phó bản không tính là đi lạc

    def ground(self, scene):
        """Bản đồ của phó bản, None khi bot chưa có (Khăn Vàng, phó bản đơn)."""
        try:
            return Scene(scene)
        except KeyError:
            return None

    def nudge(self, scene, npc, k):
        """NPC chê xa (C:14-01 -> S:14-08 00, PB 17 Tôn Sách 25/12): chạm đất cho nhân vật nhích lại gần NPC, cách thử
        thứ ``k``. Không có ngưỡng khoảng cách cố định nên thử từng chỗ. -> False = phải dừng."""
        pos, at = self.t.c.pos, scene.npcs.get(npc, {}).get("pos")
        if not pos or not at:
            return True
        part, ox, oy = NUDGE[k % len(NUDGE)]
        dx, dy = (at[0] - pos[0]) * part + ox, (at[1] - pos[1]) * part + oy
        if not scene.free(blk((pos[0] + dx, pos[1] + dy))):
            return True
        x, y = FEET[0] + dx * UNIT, FEET[1] + dy * UNIT
        if not PL.bare(*PL.place(x, y, self.ratio, PL.SMALL), self.ratio, chat=False):
            return True
        return self._tap(x, y, 1.2, PL.SMALL)

    def step_out(self, ground, k):
        """Đứng sẵn ở đích mà vùng sự kiện không chạy (PB 16 lúc 16:22 25/12: server gửi hội thoại rồi đóng luôn, bấm Đến
        không đi đâu cả): chạm đất bước ra chừng 6-8 ô, ưu tiên đi xuyên qua vùng sự kiện, vòng sau bấm Đến là bước vào lại."""
        pos, cell = self.t.c.pos, 20
        if not pos or ground is None:
            return True
        half = 300 * PL.shape(self.ratio)                             # nửa bề ngang camera; camera đi theo nhân vật, chặn ở mép map
        cx = max(half, min(ground.w * cell - half - 10, pos[0]))
        cy = max(300, min(ground.h * cell - 307, pos[1] - 35))
        spots = []
        for i in range(16):
            for far in (120, 160):
                dx, dy = math.cos(i * math.pi / 8) * far, math.sin(i * math.pi / 8) * far
                line = [blk((pos[0] + dx * j / 8, pos[1] + dy * j / 8)) for j in range(1, 9)]
                x, y = 1200 + (pos[0] + dx - cx) * TO.UNIT, 540 + (pos[1] + dy - cy) * TO.UNIT
                on = {ground.door_at(b) for b in line} - {None}
                if TO.free(x, y, self.ratio) and all(ground.free(b) for b in line) and not any(ground.doors[d].get("to") for d in on):
                    spots.append((not on, far, i, x, y))
        if not spots:
            return True
        _no, _far, _i, x, y = sorted(spots)[k % len(spots)]
        self.say("đứng yên, bước ra rồi vào lại lần %d" % (k + 1))
        return self._tap(x, y, 1.5, PL.GROUND)

    def walk(self, name, scene):
        """Đang trong phó bản: hết trận thì bấm Đến, tới khi có kết quả."""
        f, self.ended = self.t.fighter, False
        self.say("vào %s" % name)
        n0, t0, fights, miss, calm = len(self.got), time.time(), 0, 0, time.time()
        near, asked, out, ground, waiting = 0, 0, 0, self.ground(scene), False
        done = lambda: any((o, s) == (0x2F, 0x0C) for o, s, _b in self.got[n0:])
        while not done():
            if not self._ok():
                return False
            if time.time() - t0 > LIMIT:
                self.why = "%s: quá giờ" % name
                return False
            if f.battle:
                fights += 1
                self.say("⚔ %s trận %d" % (name, fights))
                if self._until(lambda: not f.battle or done(), LIMIT) is None:
                    return False
                miss, near, out, asked, calm = 0, 0, 0, 0, time.time()
                continue
            if self.t.c.scene != scene:
                if self._until(done, 3):
                    break
                if self.stop or not self.t.c.alive:
                    return False
                if not self.now and not fights:                 # phó bản dở từ trước khi bật Daily, đã xong sẵn: không phải thua
                    self.say("đã ra khỏi %s" % name)
                    return True
                self.won = False
                self.skip.append("%s: thua ở trận %d" % (name, fights))
                return True
            if time.time() - self.ghost < GHOST:                # game đã rời màn trận nên không ra lệnh được: đợi server đánh nốt
                if not waiting:
                    self.say("%s: server mở 2 trận chồng nhau, đợi trận kia tự xong" % name)
                waiting, calm = True, time.time()
                self.sleep(0.5)
                continue
            waiting = False
            walked = self.t.c.walk_log[-1][0] if self.t.c.walk_log else 0
            talked = max([a for a, o, _s, _b in list(self.taps.out)[-20:] if o == 0x14] or [0])
            # đợi yên 1,5 giây (kết quả tới sau trận cuối 1,1-1,3 giây) (vào map game tự vào trận đầu nên đợi 4 giây) rồi mới bấm
            if time.time() - max(calm, walked, talked) < (1.5 if fights else 4.0):
                self.sleep(0.2)
                continue
            got = self.see("den", "chon")
            if got is None:
                return False
            if got["chon"] and asked < 3:                           # Trương Giác hỏi: Quyết Chiến / Hướng Dẫn (có khi hỏi lại giữa chừng)
                asked += 1
                if not self._tap(*FIGHT, wait=0.3) or self._until(lambda: f.battle or done(), 6.0) is None:
                    return False
                continue
            if f.battle or not got["den"]:
                if not f.battle and (self.see("ketqua") or {}).get("ketqua"):   # có kết quả từ lúc bot đang tạm dừng (cloud 28/12): gói đã tới trước n0
                    n0 = max([i for i, (o, s, _b) in enumerate(self.got[:n0]) if (o, s) == (0x2F, 0x0C)] or [n0])
                    if not done():                                              # không nhận được gói: thắng thua theo lần ghi trước
                        self.ended = True
                        return self.leave(name, scene)
                    break
                if time.time() - max(calm, walked, talked) > 25:
                    self.why = "%s: không thấy nút Đến %s" % (name, self.rgb.get("den"))
                    return False
                self.sleep(0.3)
                continue
            if miss >= 4 or out >= 6:
                self.why = "%s: bấm Đến %d lần mà không vào trận" % (name, max(miss, out))
                return False
            miss += 1
            t1, n1, p1 = time.time(), len(self.got), self.t.c.pos
            if not self._tap(*GO, wait=0.3):
                return False
            talk = lambda: self.sent(0x14, 0x01, t1, 0)
            said = lambda: [b for o, s, b in self.got[n1:] if (o, s) == (0x14, 0x01)]
            no = lambda: talk() and any((o, s) == (0x14, 0x08) for o, s, _b in self.got[n1:])
            if self._until(lambda: f.battle or done() or no() or said(), 6.0) is None:
                return False
            if said() or f.battle:
                miss = near = out = 0
            elif no() and ground is not None:
                if near >= 2 * len(NUDGE):
                    self.why = "%s: đứng cạnh NPC mà không nói chuyện được" % name
                    return False
                miss, near = 0, near + 1
                self.say("NPC chê xa, nhích lại gần lần %d" % near)
                if not self.nudge(ground, struct.unpack_from("<H", talk())[0], near - 1):
                    return False
            elif self.t.c.pos != p1:                            # đang đi, qua cổng: chưa phải hụt
                miss = 0
            elif not self.sent(0x14, 0x08, t1, 0):
                out += 1                                        # chỉ về 0 khi có hội thoại hay trận: bước ra được mà vẫn yên thì đổi chỗ, hết 6 lần thì thôi
                if not self.step_out(ground, out - 1):
                    return False
        end = [b for o, s, b in self.got[n0:] if (o, s) == (0x2F, 0x0C)][0]
        self.ended = True
        won = self.won = not end or end[0] == 0
        (self.done if won else self.skip).append("%s %s" % ("đi xong" if won else "không qua được", name))
        self.say("%s %s, %d phút" % ("✓ xong" if won else "✗ thua", name, (time.time() - t0) / 60 + 1))
        return self.leave(name, scene)

    def leave(self, name, scene):
        """Phó bản đã có kết quả: đóng bảng kết quả, đợi về thành. Bảng chỉ tự đóng (4 giây) khi thua hoặc phó bản có thoại
        cuối (PB 16); thắng PB 17, Khăn Vàng, Boss, Ải thì nằm im tới 60 giây, nhân vật đứng yên (25/12, 9 lần). Hình nhân vật có thể che
        một vùng màu của bảng nên chỉ cần thấy viền nút Xác định; quá 5 giây không thấy gì thì vẫn bấm chỗ đó, xen
        kẽ nút Đến (23:54:45 bấm Đến thì game cho ra)."""
        out, t0, k = lambda: self.t.c.scene != scene, time.time(), 0
        while not out():
            if not self._ok():
                return False
            if time.time() - t0 > 75:
                self.why = "xong %s mà chưa ra khỏi phó bản" % name
                return False
            got = self.see("ketqua", "den")
            if got is None:
                return False
            edge = self.rgb["ketqua"][0]
            board = all(abs(p - q) <= TOL for p, q in zip(edge, SEE["ketqua"][0][4]))
            if not board and time.time() - t0 < 5:
                self.sleep(0.3)
                continue
            if k == 1 or not k and not board:                   # ghi màu để biết vì sao bấm chưa ăn
                self.say("bảng kết quả chưa đóng, bấm tiếp %s" % self.rgb["ketqua"])
            if not self._tap(*(GO if k % 2 and got["den"] else CLOSE), wait=0.3) or self._until(out, 2.0) is None:
                return False
            k += 1
        self.sleep(0.6)                                         # đợi về thành
        return self._ok()

    # ---- vận tiêu
    def trips(self, b):
        """S:56-03 -> {chỗ: giờ xong (OLE)} chỉ chỗ đang có chuyến."""
        out = {}
        for k in range(b[0] if b else 0):
            r = b[1 + 21 * k:22 + 21 * k]
            if len(r) < 21:
                break
            end = struct.unpack_from("<d", r, 9)[0]
            if end > 0:
                out[r[0]] = end
        return out

    def escort(self):
        from .daily_api import _ole_now
        n0 = len(self.got)
        if not self.open(ESC_BTN, "vantieu", 0x56, 0x01):
            return False
        if self.reply(0x56, 0x06, n0, 3.0) is None:             # số chỗ: server luôn gửi khi mở bảng
            self.why = "không đọc được các chuyến vận tiêu"
            return False
        trips = self.trips(self.reply(0x56, 0x03, n0, 0.5) or b"")      # không có chuyến nào thì server không gửi gói này (25/12 23:45)
        took = sent = 0
        for slot in (1, 2, 3):
            end = trips.get(slot)
            if end is not None and end > _ole_now():
                self.skip.append("vận tiêu chỗ %d còn %d phút" % (slot, (end - _ole_now()) * 1440 + 1))
                continue
            if not self._tap(SLOT_X[slot - 1], 276, 0.4):
                return False
            if end is not None:
                if not self.wait_see("nhan"):                       # cùng chỗ này lúc chưa xong là Tăng Tốc (tốn vàng)
                    return False
                n0 = len(self.got)
                if not self._tap(1680, 892, 0.1):
                    return False
                r = self.reply(0x56, 0x05, n0, 4.0)
                if not r or r[0] != 1:
                    self.why = "nhận vận tiêu chỗ %d không được%s" % (slot, ": túi đầy" if r and r[0] == 5 else "")
                    return False
                took += 1
                self.say("✓ nhận vận tiêu chỗ %d" % slot)
                self.sleep(0.6)
                if not self._tap(SLOT_X[slot - 1], 276, 0.4):       # nhận xong bảng tự nhảy sang chuyến khác
                    return False
            # phái lại: dùng tướng game gợi ý sẵn (đứng đầu danh sách). Hết lượt miễn phí thì game mời mua: không bấm
            used, most = (getattr(self.t.c, "counters", None) or {}).get(8, (99, 0))
            if used >= most:
                if not self.full:
                    self.full = True
                    self.skip.append("vận tiêu hết lượt phái miễn phí hôm nay")
                continue
            if not self.wait_see("trong") or not self.tap_see((1682, 586), "xuatphat"):
                return False
            n0 = len(self.got)
            if not self._tap(1472, 776, 0.1):
                return False
            r = self.reply(0x56, 0x02, n0, 4.0)
            if not r or r[0] != 1:
                self.why = "phái vận tiêu chỗ %d không được" % slot
                return False
            sent += 1
            self.say("✓ phái vận tiêu chỗ %d" % slot)
            self.sleep(0.4)
        if took or sent:
            self.done.append("vận tiêu nhận %d, phái %d" % (took, sent))
        return self.shut((1955, 146), "vantieu")

    # ---- chạy
    def calm(self):
        """Đợi lại được màn ngoài trận: game bị che thì chờ mở lại, đang trong trận thì chờ đánh xong. False = phải ngưng hẳn."""
        end, told = time.time() + 600, False
        while time.time() < end:
            if self.stop or not self.t.c.alive:
                self._ok()
                return False
            front, f = self.front(), self.t.fighter
            if self.frozen():
                if not told:
                    told = True
                    self.say(FROZEN)
            elif front and not (f is not None and f.battle):
                self.sleep(0.4)
                self.began = time.time()
                if self._ok():
                    self.why = ""
                    return True
            elif not front and not told:
                told = True
                self.say(away("game không ở trước màn hình: mở lại game thì bot làm tiếp"))
            self.sleep(1.0)
        self.why = "đợi 10 phút mà chưa làm tiếp được"
        return False

    def resume(self, name, scene):
        """Đang kẹt trong phó bản: thử đi tiếp nhiều lần tới khi xong hoặc game hết giờ tự đưa ra (20 phút), để còn làm
        mục kế (Khăn Vàng 25/12 22:39: thử 1 lần không được là ngưng cả Daily). False = phải ngưng hẳn."""
        end, k = time.time() + LIMIT, 0
        while True:
            self.inside = True
            ok = self.leave(name, scene) if self.ended else self.walk(name, scene)
            self.inside, self.began = False, time.time()
            if ok or self.t.c.scene != scene:
                self.won = self.won and (ok or self.ended)      # có kết quả rồi thì theo kết quả đó
                return self.calm()
            if self.stop or not self.t.c.alive or time.time() > end:
                return False
            k += 1
            self.say("%s, thử đi tiếp lần %d" % (self.why or "chưa đi tiếp được", k))
            self.why = ""
            self.sleep(min(5.0 * k, 30.0))
            if not self.calm():
                return False

    def step(self, name, fn, *args):
        """Làm 1 việc; lỗi thì ghi lý do, về lại màn chính (``item`` làm lại sau).
        -> False = phải ngưng hẳn."""
        if fn(*args):
            return True
        why, self.why = self.why or "không rõ", ""
        self.failed.append("%s: %s" % (name, why))
        self.say("✗ %s: %s" % (name, why))
        if not self.calm():
            return False
        if self.scene_in and self.t.c.scene == self.scene_in:   # kẹt trong phó bản: đi tiếp chứ đừng bấm menu ở đó
            if not self.resume(name, self.scene_in):
                self.why = self.why or why
                return False
            if not self.won and self.now:                       # rốt cuộc thua: đừng mua thêm lượt cho nó nữa
                self.over.add(self.now)
        self.scene_in, self.pb_open = None, False
        for _i in range(2):
            self.leave_room()
            got = self.see("ketqua", "hoi", "taophong", "choncap", "pb", "doan", "vantieu", "hopboss")
            if got is None:
                return False
            if got["ketqua"]:
                self._tap(*CLOSE, wait=0.5)
            if got["hoi"]:
                self._tap(*NO, wait=0.5)
            dy = self.box_shift()                               # hộp "Tầng n" của tháp còn mở
            if dy is not None:
                self._tap(TE.FIGHT_NO[0], TE.FIGHT_NO[1] + dy, wait=0.5)
            for xy, panel in ((SPECIAL_X, "choncap"), ((2030, 702), "hopboss"), (TE.TOWER_X, "bangthap"), ((2002, 66), "pb"), (GUILD_X, "doan"),
                              ((1955, 146), "vantieu")):
                got = self.see(panel)
                if got and got[panel]:
                    self.shut(xy, panel)
            self.clear()
            if self.menu():                                     # về được màn chính có menu thì mới đi tiếp
                self.why = ""
                return True
            if not self.calm():
                return False
        self.why = why
        return False

    def missions(self):
        """"xong x/9, còn: …" theo bảng nhiệm vụ ngày của server (S:5b-01 lúc đăng nhập, S:5b-02 khi xong thêm)."""
        j = getattr(self.t.c, "jgg", None)
        if not j:
            return "chưa đọc được bảng nhiệm vụ ngày: đăng nhập lại game khi VPN đang bật"
        left = [MISSION.get(m, "nhiệm vụ %d" % m) for m in sorted(j) if not j[m]]
        return "nhiệm vụ ngày xong %d/%d%s" % (len(j) - len(left), len(j), ", còn: " + ", ".join(left) if left else "")

    def want(self, *keys):
        """Mục nào trong ``keys`` (daily_api.STEPS) đang được tick ở tab Daily."""
        on = self.opts.get("steps")
        return on is None or any(k in on for k in keys)

    def plan(self):
        """[(khoá, tên, hàm, tham số…)] theo đúng thứ tự các dòng ở tab 📋 Daily từ trên xuống, chỉ mục được tick; event đứng sau,
        theo thứ tự fen xếp và chỉ khi được chọn."""
        from .daily_api import STEPS
        table = {"pb_solo": ("Phó bản đơn", self.sweep, "solo"), "pb_team": ("Phó bản đội", self.sweep, "team"),
                 "pb_khan": ("Khăn Vàng", self.khan), "guild": ("Boss quân đoàn", self.guild),
                 "legend": ("Ải", self.bosses, "legend"), "boss": ("Boss", self.bosses, "boss"),
                 "world": ("Boss thế giới", self.world), "bossdb": ("Boss đặc biệt", self.special),
                 "escort": ("Vận tiêu", self.escort), "loidai": ("40 NPC", self.loidai),
                 "vucsau": ("Vực Sâu", self.tower, "vucsau"), "tower": ("Luân Hồi", self.tower, "tower"),
                 "tamgioi": ("Tam Giới", self.old, "tamgioi"), "dianguc": ("18 tầng Địa Ngục", self.old, "dianguc"),
                 "thienduong": ("18 tầng Thiên Đường", self.old, "thienduong"), "thiengioi": ("40 ải", self.old, "thiengioi"),
                 "2k": ("2K", T2.climb, self), "party": ("Tổ đội", TA.party, self), "play": (self.opts.get("title") or "Bảng", TB.play, self),
                 "week": ("PB tuần đặc biệt", TW.special, self), "week_normal": ("PB tuần thường", TW.normal, self)}
        keys = [k for k, _t in STEPS if self.want(k)]
        keys += [k for k in dict.fromkeys(self.opts.get("steps") or ()) if k in TE.KEYS + ("2k", "party", "play", "week", "week_normal")]
        return [(k,) + table[k] for k in keys]

    def item(self, key, name, fn, *args):
        """Làm cho xong hẳn 1 mục: quét / đánh, rồi đi các phó bản của mục đó không quét được. Lỗi thì làm lại ngay tại đây
        (tối đa 3 lần) chứ không để dành tới cuối, để bot không nhảy qua nhảy lại giữa các mục. -> False = phải ngưng hẳn."""
        kind = {"pb_solo": "solo", "pb_team": "team", "pb_khan": "event"}.get(key)
        for turn in range(3):
            self.failed = []
            if name not in self.over:
                if not self.step(name, fn, *args):
                    return False
                if not self.failed:
                    self.over.add(name)
            for at, (did, free) in [w for w in self.walks.items() if w[0][0] == kind]:
                if at not in self.over and not self.step(P.DUNGEONS[did]["name"], self.play, *at, did, free):
                    return False
                # hỏng giữa chừng thì lần sau đi lại; còn lượt hay phải mua thì nhìn nút trên thẻ (True = chưa biết)
                self.walks[at] = did, True
            if not self.failed:
                return True
            if turn < 2:
                self.say("làm lại: " + ", ".join(dict.fromkeys(m.split(":")[0] for m in self.failed)))
        self.missed += self.failed
        return True

    def khan(self):
        n, most = TC.runs(self.t.c, EVENT), self.opts.get("khan_runs", 1)
        if n >= most:
            self.say("Khăn Vàng hôm nay đã đi %d/%d lượt, bỏ qua" % (n, most))
        elif not n or self.buying(0, "event"):
            self.walks[("event", 0)] = EVENT, not n
        return True

    def items(self):
        """Lần lượt từng mục từ trên xuống. -> False = phải ngưng hẳn."""
        jobs = self.plan()
        for i, (key, name, fn, *args) in enumerate(jobs):
            if self.pb_open and key not in IN_PANEL and not self.step("đóng bảng", self.shut_pb):
                return False
            self.say("▶ %d/%d %s" % (i + 1, len(jobs), name))
            if not self.item(key, name, fn, *args):
                return False
        return not self.pb_open or self.step("đóng bảng", self.shut_pb)

    def shut_pb(self):
        self.pb_open = False
        return self.shut((2002, 66), "pb")

    def _run(self):
        from . import tap_fight as TF
        from . import vpn_tap as V
        self.began, self.why, self.slow = time.time(), "", 0
        self.got, self.done, self.skip = [], [], []
        self.failed, self.missed = [], []                       # lỗi của mục đang làm; lỗi còn lại sau 3 lần của các mục đã qua
        self.icons = {}                                         # icon menu -> chỗ đã dò thấy
        self.cam = {}                                           # NPC -> camera thật lệch bao nhiêu so với tính (tap_npc)
        self.pb_open = self.full = self.row_missing = False
        self.swept, self.walks, self.over, self.inside, self.scene_in = 0, {}, set(), False, None
        self.ghost = self.opened = 0.0                          # lần cuối thấy trận chồng còn đánh (0 = không có); giờ vào trận
        self.twin = False                                       # phó bản này server đã mở 2 trận chồng nhau
        self.won, self.now, self.nosweep = True, None, set()    # phó bản đang đi, các thẻ chắc chắn không quét được
        self.ended = False                                      # phó bản đang đứng đã có kết quả, chỉ còn đợi về thành
        self.gold, self.bought, self.poor = 0, {}, False
        self.panel, self.msgs, self.ld_lost, self.tw_lost = {}, [], 0, {"vucsau": 0, "tower": 0}
        if self.ratio is None:
            self.ratio, self.high = float(TF._java("ratio")), int(TF._java("high"))
        if round(self.ratio * self.high) != PL.W or self.high != H or PL.window():
            self.shift = (0, -2, 2, -4, 4)
            self.eye = EYE.odd(self.ratio, self.high)
        c = self.t.c
        c.khan_runs = self.opts.get("khan_runs", 1)             # tap_count hiện "đã đi / số lượt đã nhập"
        c.listeners.append(self._listen)
        try:
            self.say("bắt đầu, đừng chạm màn hình (%dx%d)" % (round(self.ratio * self.high), self.high))
            only = set(self.opts.get("steps") or ())
            daily = not {"play", "party", "week", "week_normal"} & only        # Lật ô / Vòng Quay / Tổ đội / PB tuần: khỏi in các dòng của Daily
            if daily:
                self.say(self.missions())
                self.say("hôm nay đã đi: " + TC.summary(c))
            if (daily or {"week", "week_normal"} & only) and not V.AUTO["on"]:
                self.say("🧠 AUTO đang tắt: bot chỉ đi và vào trận, fen hoặc auto của game đánh")
            ok = self.calm()
            if ok and self.shift != (0,) and PL.measured(self.ratio) is None:
                self.measure()                                  # máy cỡ khác máy đo: đo 1 lần rồi nhớ
            here = next((d for d in RUN + (EVENT,) if scene_of(d) == c.scene), None)
            if ok and here:                                         # đang đứng trong phó bản (lần trước Dừng): đi nốt
                ok = self.resume(P.DUNGEONS[here]["name"], c.scene)
            ok = ok and self.items()
            if ok and (self.see("menu") or {}).get("menu"):
                self._tap(*MENU, wait=0.3)
        finally:
            c.listeners.remove(self._listen)
        if self.swept:
            self.done.insert(0, "quét %d lượt phó bản" % self.swept)
        if self.gold:
            self.done.append("mua %d lượt hết %d vàng" % (sum(self.bought.values()), self.gold))
        for m in dict.fromkeys(self.skip + self.missed + ([] if ok else self.failed)):
            self.say("· " + m)
        if daily:
            self.say(self.missions())
            self.say("hôm nay đã đi: " + TC.summary(c))
        self.say(("✅ " if ok else "⏹ ngưng: %s. " % (self.why or "không rõ")) + ("đã " + ", ".join(
            m if self.done.count(m) == 1 else "%s x%d" % (m, self.done.count(m)) for m in dict.fromkeys(self.done)) if self.done else "không có gì để làm"))


_RUN = None
_ASK = [0]                                  # số lần bấm nút chạy / dừng: lượt đang đợi quyền nhìn màn hình chỉ được chạy nếu là lần bấm cuối
_LOCK = threading.RLock()


def _can_shot():
    from . import tap_fight as TF
    try:
        return bool(TF._java("canShot"))
    except Exception:
        return True


def _taps():
    """Android báo mấy cú bấm đã xong / bị huỷ, để nhật ký cho biết lỗi ở đâu."""
    from . import tap_fight as TF
    try:
        return str(TF._java("taps"))
    except Exception:
        return "không rõ"


def running():
    return _RUN is not None and _RUN.running


def options(o):
    """Cài đặt app gửi (chuỗi hoặc số, trống / 0 = không giới hạn) -> ``opts`` của Daily."""
    def num(x):
        return int(x) if str(x).strip().isdigit() else 0

    return {"steps": [str(k) for k in o["steps"]] if "steps" in o else None, "buy": str(o.get("pb_buy", True)).lower() == "true",
            "max_gold": num(o.get("max_gold", 0)), "max_buys": num(o.get("max_buys", 0)), "max_losses": num(o.get("max_losses", 3)), "khan_runs": num(o.get("khan_runs", 1)) or 1,
            "wb_goal": num(o.get("wb_goal", 0)), "to_floor": num(o.get("to_floor", 0)), "path": str(o.get("path") or ""), "wb_pet": num(o.get("pet", 0)), "wb_rules": o.get("wb_rules") or {}}


def start_for(r, o, steps, fight=False, **more):
    """Nút chạy riêng ở 🏰 Phó bản / 🎪 Hoạt động (``r``: _Run của trang đó): chạy ``steps`` của Daily, dòng nhật ký ghi vào
    ``r``, xong thì tắt ``r``. -> dict trả cho app."""
    from . import vpn_tap
    if running():
        return {"ok": False, "error": "📋 Daily đang chạy, dừng trước"}

    def wait(run):
        if run is None:                                         # Android 8-10: đang hỏi quyền nhìn màn hình
            msg = _when_seen(vpn_tap._TAP, opts, nth, r.stop.is_set)
            if msg:
                r.add("❌ " + msg)
                r.running = False
                return
            run = _RUN
        while run.running:
            if r.stop.is_set():
                run.stop = True
            time.sleep(0.5)
        if r.st is not None:
            r.st["state"] = run.state
        r.running = False

    opts = dict(options(dict(o, steps=steps)), log=r.add, fight=fight, **more)
    with _LOCK:
        ok, msg = toggle(vpn_tap._TAP, opts, wait=lambda: None)
        nth, asking = _ASK[0], not running() and not _can_shot()
    if not ok:
        return {"ok": False, "error": msg}
    if asking:
        r.add(msg)
    r.running = True
    threading.Thread(target=wait, args=(None if asking else _RUN,), daemon=True, name="tap-wait").start()
    return {"ok": True, "open_game": not asking}                # đang hỏi quyền thì đừng mở game đè lên hộp hỏi


def _when_seen(tap, opts, nth, halted=lambda: False):
    """Android 8-10: người dùng vừa được hỏi quyền nhìn màn hình; cho phép xong (ShotActivity mở lại game) thì tự chạy, khỏi bấm
    lần 2. ``nth``: lần bấm của lượt đợi này; bấm lần nữa thì lượt cũ thôi đợi, nếu không lượt sau lại DỪNG việc lượt trước vừa
    chạy (Android 10, 27/12 08:33:31). -> "" = đã chạy, không thì lý do."""
    from . import tap_fight as TF
    end = time.time() + 60
    while time.time() < end:
        if halted():
            return "đã dừng"
        if nth != _ASK[0]:
            return "đã bấm chạy lần khác"
        if _can_shot() and TF.game_front():
            time.sleep(1.0)
            with _LOCK:
                if nth != _ASK[0] or running():
                    return "đã bấm chạy lần khác"
                ok, msg = toggle(tap, opts)
            tap._line("📋 " + msg)
            return "" if ok else msg
        time.sleep(0.5)
    return "chưa cho phép nhìn màn hình, hoặc chưa về lại game"


def toggle(tap, opts=None, wait=False):
    """``_toggle``, mỗi lúc 1 lần bấm."""
    with _LOCK:
        _ASK[0] += 1
        return _toggle(tap, opts, wait)


def _toggle(tap, opts=None, wait=False):
    """Bấm 📋 Daily: chạy; đang chạy thì dừng. ``wait``: phải xin quyền nhìn màn hình thì được cho là tự chạy.
    -> (ok, câu báo)."""
    global _RUN
    from . import tap_fight as TF
    from . import tap_setup as TS
    if running():
        _RUN.stop = True
        return True, "đang dừng"
    if tap is None or not tap.c.alive:
        return False, "chưa thấy game nối server (bật VPN trước khi đăng nhập game)"
    if not TF.ready():
        return False, "bật Trợ năng cho TS Realm trước"
    if not _can_shot():
        try:
            asked = bool(TF._java("askShot"))
        except Exception:
            asked = False
        if asked and callable(wait):                            # start_for tự đợi
            return True, "Android dưới 11: bấm Bắt đầu ngay ở hộp vừa hiện, bot tự chạy tiếp"
        if asked and wait:
            threading.Thread(target=_when_seen, args=(tap, opts, _ASK[0]), daemon=True, name="tap-ask").start()
            return True, "Android dưới 11: bấm Bắt đầu ngay ở hộp vừa hiện, bot tự chạy tiếp"
        return False, ("Android dưới 11 phải cho bot nhìn màn hình: bấm Bắt đầu ngay ở hộp vừa hiện, về game rồi bấm lại"
                       if asked else "chưa xin được quyền nhìn màn hình: tắt rồi bật lại Trợ năng cho TS Realm")
    if tap.fighter is not None and tap.fighter.battle:
        return False, "đang trong trận, đánh xong hãy bấm"
    if TS.running():
        return False, "đang cài phím, đợi xong đã"
    _RUN = Daily(tap, opts=opts)
    _RUN.running = True
    threading.Thread(target=_RUN.run, daemon=True, name="tap-daily").start()
    return True, "bắt đầu"
