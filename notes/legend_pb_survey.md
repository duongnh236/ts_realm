# TS Legend: lỗi đăng nhập, bỏ Game H5, khảo sát phó bản đơn/đội (09/12/2026)

Nhánh local `legend-pb`, commit `80b87ee` (chưa push, chưa release).

## 1. Vì sao đăng nhập TS Legend báo "không nhận được bảng Lò Hoàng Kim"

**Câu báo lỗi đến từ đâu.** `realm/legend_lohk.py` `LegendClient.connect()`. Hàm gửi C:001-000 rồi chỉ chờ 15 s
cho tới khi có bảng S:092-002 (0x5c-02). Không có bảng thì nó báo
`"không nhận được bảng Lò Hoàng Kim sau đăng nhập (sai tài khoản/mật khẩu?)"`. Hàm bỏ qua mọi câu trả lời khác
của server, nên mọi lỗi đăng nhập đều hiện ra cùng một câu này. `legend_session.connect` ->
`SoulClient.connect` -> `LegendClient.connect`, và cả Lật ô lẫn Hồn đều đi qua đường này.

**Mạng vẫn bình thường.** `game.tsmth.org` vẫn trỏ về 45.77.41.161, cổng 6613 nhận TCP từ Mac, và server có trả lời.

**Nguyên nhân: bản vá game ngày 07/12.** Trang H5 hiện dùng build `v/20261207-1710-…`.
Tôi thử đăng nhập bằng tài khoản giả `zzprobe_test123` / `x`:

| CV gửi đi trong đuôi đăng nhập | Server trả lời |
|---|---|
| `2.4.807` (bot đang dùng) | S:141-001 `01`, S:000-000 mã **0x11** (= 17, sai phiên bản), rồi ngắt |
| không có đuôi | S:002-010 (tiếng Thái): "bản vá chưa mới nhất, hãy cập nhật", rồi mã 0x11 |
| `2.4.810` | bị ngắt, mã 0x11 |
| `2.4.811` trở lên | qua bước kiểm tra phiên bản. S:001-002 `07` (= không có tài khoản này) |

Bản vá đã nâng phiên bản tối thiểu lên **2.4.811**.

**Chưa đủ:** một phiên Claude khác (ts-realm-5a) đã thử bằng tài khoản thật lưu trong `tab_L2`. Với 2.4.811
và các bản cao hơn (lên tới 9.9.999), server gửi S:002-010 "client cũ, hãy cập nhật (**E-AC1**)" kèm S:001-002
mã **15**. Vậy client mới còn gửi thêm trường chống hack (AC) hoặc đã đổi các thẻ GL/LP. Chỉ nâng số phiên bản
thì tài khoản thật vẫn chưa vào được.
➡ **Cần một capture PCAPdroid mới**, chụp lúc game TS Legend bản đã cập nhật đăng nhập. Trên máy chưa có
capture nào sau 06/12: `/sdcard/Download/PCAPdroid/` mới nhất là 06/12 00:27, đã có trong `captures/`.

**Đã sửa (commit `80b87ee`):**
- `CLIENT_VERSION = "2.4.811"` (biến môi trường `TSL_VERSION` để đổi). `login_tail(version)` dựng đuôi `CV` + `GL 01 LP 01`.
- Bị ngắt mã 0x11 thì `connect()` tự dò phiên bản nhỏ nhất server nhận, bằng tài khoản giả và chia đôi
  (khoảng 12 lần nối), rồi đăng nhập lại.
- Lỗi giờ báo đúng lý do. Code đọc mã S:001-002 (bảng đầy đủ trong `Common/protocal.lua`: 1 sai mật khẩu,
  7 không có tài khoản, 9 bảo trì, 10 bị khoá, 12 đăng nhập trùng, 15 …), mã ngắt S:000-000 (17 sai phiên bản,
  19 trùng, 45 khoá, 60 bảo trì, 90 đăng nhập quá nhanh …) và chữ S:002-010 server gửi (ví dụ E-AC1).
  Ví dụ: `đăng nhập TS Legend bị từ chối: đang xử lý đăng nhập / bị từ chối (mã 15) — server nói: "… (E-AC1)"`.
- Thêm 6 test với server giả: tự dò phiên bản, mã 0x11, sai mật khẩu, E-AC1.
- `scripts/dump_pcap.py --port 6613` để đọc capture TS Legend.

**Có capture mới rồi thì làm tiếp:** so gói C:001-000 của client mới với đuôi hiện tại
(`CV L(ver) GL 01 LP 01`), thêm trường AC mới vào `login_tail`, rồi chạy lại test.

## 2. Bỏ mục Game H5

Đã xoá `H5Server`, `H5Game`, `H5GameActivity`, `H5Bot`, `H5Panel`, `H5FightUi`, `assets/h5/`, `assets/h5bot/`,
`res/xml/network_security_config.xml` (và thuộc tính trong manifest), activity H5 trong manifest,
`onActivityResult` (chọn file pak) trong `MainActivity`, `scripts/make_skilldb.py`. Trong `AccountPanel` đã bỏ
chip "🎮 Game H5" và thẻ "Vào mục Game H5" ở màn đăng nhập TS Legend.

Giữ lại Lật ô, Hồn và `assets/skill_icons` (Hồn dùng). Ba file dùng chung (Manifest, AccountPanel, MainActivity)
giờ giống hệt trước commit H5 đầu tiên (`b43b77b^`). Riêng `showSection` có thêm một dòng chặn chỉ số mục cũ (9)
còn lưu trong prefs.

- Test Python: 278/279 đạt. Lỗi duy nhất là `test_bot.py` không import được `cv2` trên Mac (môi trường, không do thay đổi này).
- `./gradlew assembleDebug` OK, ra `TSRealm-debug.apk`. Chưa cài lên máy.

## 3. Khảo sát pb_don / pb_doi (chỉ đọc code, không sửa)

**Luồng hiện tại.** `realm/features.py` `pb_don()` -> `GameClient.do_daily_dungeon()`, `pb_doi()` ->
`do_team_dungeon(level)` của ts_bot (`~/Documents/ts_bot/app/src/main/python/train_bot/client.py`).
`self.send(op, payload)`: payload bắt đầu bằng `sub 00`, nên wire = `op sub 00 + thân`, cùng khung với
TS Legend (`c0 91 len 00 00 | op sub 00 | thân`, XOR 0xAD).

Các gói đối chiếu với `Logic/Dungeon.lua` của client H5 TS Legend (bản pak cũ, đã giải mã):

| Việc | Gói | Thân | ts_bot dùng |
|---|---|---|---|
| Xin danh sách phòng | C:047-001 | rỗng | `0x2f 01 00` (cả PB đơn lẫn đội) |
| Tạo phòng / vào PB đơn | C:047-002 | `u16 dungeonId, u8 dùng mật khẩu` | đơn: `02 00 [tier] 00 00` (tier = id 2/3/4/5 theo cấp); đội: `02 00 [id u16] 01`. **ts_bot gửi u8 = 1 (có mật khẩu) cho PB đội**; client gửi 0 |
| Vào phòng | C:047-003 | `u32 roomId, L(mật khẩu)` | member nhận lời mời: `03 00 [roomId 4B] 00` |
| Mua lượt | C:084-001/002 sellId 13 | `u16 13, u8 dungeonId …` | `buy_dungeon_ticket()` (như Xu đỏ sellId 44) |
| Quét (sweep) | C:047-005 | `u16 dungeonId` | **chưa dùng** |
| Mời | C:047-008 | `i64 roleId` | `08 00 [entity 8B]` |
| Rời phòng đội | C:047-010 | rỗng | `leave_team_dungeon` |
| Chuẩn bị | C:047-011 | rỗng | member `0b 00` (2.5 s sau khi nhận) |
| Bắt đầu | C:047-012 | rỗng | leader `0c 00` |
| Vào ngay | C:047-013 | `u16 dungeonId` | chưa dùng |
| Kick | C:047-017 | `i64 roleId` | chưa dùng |
| Rời PB đơn | C:013-004 | `i64 playerId` | `leave_single_dungeon()` |
| PB kết thúc | S:047-012 | `u8 kq, u16 dungeonId, u8 n, n×{u16 item, u32 sl}` | đặt `dungeon_complete`, rồi C:013-004 |
| Lời mời | S:047-015 | `u32 roomId, u16 dungeonId, i64 roleId, L(tên), …` | ts_bot đọc tên **UTF-16LE**; Legend gửi u8 + chuỗi UTF-8/Big5 |
| Ready / ra / vào phòng | S:047-011 / 010 / 013 | `i64 roleId, u8 ready` … | `_mark_dungeon_ready` (local) |

**Trong phó bản.**
- PB đơn: `C:020-008 [tier-1] 00` để khởi động trận boss, `C:012-001` xin info, `C:020-006` confirm.
  Bot đánh tới S:047-012, rồi `C:082-001 01 1d 00` nhận thưởng, rồi C:013-004.
- PB đội lv50/80/110 là kịch bản cứng lấy từ capture TS Realm (MuMu): đi bộ C:006-001 tới toạ độ cố định,
  `C:032-002 08`, `C:020-001 [u16 bước]`, `C:020-008 [u16]` chuyển cảnh, spam thoại `C:020-006` tới khi vào trận,
  rồi đánh qua engine trận của ts_bot.

**Chạy được trên server TS Legend (6613) không?** Chưa, nếu không làm thêm:
1. Đăng nhập: `GameClient` của ts_bot đăng nhập kiểu TS Realm (6614, gói khác). Phải đổi sang đăng nhập Legend
   (`legend_lohk.login_packet`), mà bản này hiện cũng đang hỏng (mục 1).
2. Phần sau đăng nhập: GameClient cần entity/map/vị trí, túi, trạng thái trận (0x35/0x34, 0x14 sub07) và
   quest cells để biết PB đơn còn lượt. Chưa kiểm định dạng các gói này trên Legend. LegendClient hiện chỉ
   hiểu Lò, Hồn, túi, vàng.
3. Dungeon id, cách tính tier, toạ độ, số bước thoại và id bước sự kiện đều là dữ liệu TS Realm. Legend
   có bảng dungeon riêng (Dungeon_C.dat, `kind`, `maxPlayer`, `dayilyCount`), nên phải lấy lại từ capture Legend.
4. Lời mời PB đội: tên trong S:047-015 không phải UTF-16LE như ts_bot giả định, nên whitelist leader sẽ hỏng.
5. Có sẵn C:047-005 sweep (u16 dungeonId) cho PB đã qua: đây là đường rẻ nhất cho PB đơn trên Legend,
   không phải đi/đánh. Cần capture để xem S:047-005 và điều kiện quét.

**Capture đã có chứa gói op 0x2f (47):**
- `captures/PCAPdroid_06_thg 12_00_27_04.pcap` (cổng 6613, TS Legend): 19 gói, nhưng chỉ là C/S:047-040 (0x28,
  bộ đếm, thân `00 00` → `03 00`) và S:047-016 (0x10, tin chiêu mộ công khai). Không có tạo phòng, vào hay đánh PB.
- 9 capture TS Realm (cổng 6614, 27/11 – 03/12): 0 gói op 47.
➡ Cần anh/chị chụp pcap TS Legend: (a) đăng nhập bằng game đã cập nhật; (b) PB đơn: mở danh sách, vào,
   đánh xong, nhận thưởng, ra; (c) quét PB; (d) PB đội: tạo phòng, mời, chuẩn bị, bắt đầu, đi/đánh tới kết thúc.

## 4. Phó bản đơn TS Legend: đã làm (09/12/2026)

Capture dùng: `captures/PCAPdroid_09_thg 12_11_21_42.pcap` (kéo từ máy, không đưa lên git). Capture có 3 pha,
đều ở PB 3 "Khiêu Chiến Đậu Đậu" (lv 81-150):

| Pha | Gói (op viết hex) |
|---|---|
| Vào + đánh (lượt miễn phí) | C 2f-02 `03 00 00` → S 2f-02 `00` → S 2f-14 `03 00` → C 14-08 `02 00`, C 0c-01, C 07-01 → S 14-01 → C 14-06 → S 0b-fa (đội hình) → mỗi lượt S 34-01 → mỗi đơn vị một C 32-01 `[nguồn 2B][đích 2B] u16 skill, u8 1..220, u8` → S 0b-00 → S 2f-0c `kq, u16 id, n, n×{u16 đồ, u32 số}` → C 0d-04 `i64 roleId` → S 2f-0a |
| Mua lượt → quét (×3) | C 54-01 `0d 00 03 00` → S 54-01 `0d 00 01 [u32 giá]` (50, 100, 150 vàng) → C 54-02 `02 0d 00 03 00` → S 2f-04 `00` + S 54-02 `0d 00 01` → C 2f-05 `03 00` → S 2f-05 `00 03 00 n {…}` |
| Hết lượt mua | S 54-01 `0d 00 00 0b …` (kind 0, lý do 11 = đã mua tối đa) |

Mã kết quả quét (Dungeon.lua): 4 hết lượt, 9 chưa có dấu quét (phải đánh 1 lần), 10 thiếu VIP, 1/2 không có PB / sai cấp.

Bảng PB đơn (Dungeon_C.dat của client H5, kind 2):
- 2-5 "Khiêu Chiến Đậu Đậu" (theo cấp; dùng chung cờ ngày 0x3030);
- 6-9 "Săn Kho Báu";
- 10-13 "Tìm Đậu Đậu".

Bản data-vi chỉ có 2-5. Bot thử hết, server báo không có PB hoặc sai cấp thì bỏ qua.

Code:
- `realm/legend_pb.py`: giải gói; `Dungeon.sweep/fight/buy`; `run()` cho mọi PB.
- `realm/pb_api.py`: pb_start / pb_stop / pb_status / pb_list.
- App: mục **🏰 PB đơn**.

Test: `tests/test_legend_pb.py`. Dùng gói thật từ capture (đã đổi tên nhân vật) và server giả chạy trọn một lượt: đánh
lượt miễn phí, mua 3 lượt giá 50/100/150, quét 3 lần, rồi gặp hết lượt mua.

**Chưa thử với tài khoản thật** (tốn vàng). Cần thử live:
1. Đánh: bot đánh thường (skill 10000) bằng cả nhân vật lẫn đồ đệ, nhắm quái đầu tiên.
2. PB 6-13 có trên server không.
3. Quét lượt miễn phí khi đã có dấu quét.
4. Đánh chỉ biết cách cho PB 2-5 (C 14-08 = id-1); PB khác chỉ quét được.

## 5. Phó bản đội TS Legend (capture `PCAPdroid_09_thg 12_11_27_23.pcap`, 09/12/2026)

Chơi 1 mình (không mời ai, không có gói join/invite của người khác).
- **Quét PB 1** "Thảo Phạt Thiên Sư": C 2f-05 `01 00` → S 2f-05 `00 01 00 08 {u16 đồ, u32 số}×8`. Không cần phòng.
- **Mua lượt** giống PB đơn: C 54-01 `0d 00 01 00` → S 54-01 `0d 00 01 [u32 giá]` → C 54-02 `02 0d 00 01 00` → S 2f-04 `00` + S 54-02 `0d 00 01`.
  Giá 100 / 200 / 300 vàng, lần 4 S 54-01 `0d 00 00 0b` (lý do 11 = hết lượt mua). Sau mỗi lần mua thì quét.
- **Đánh tay PB 14** "Ngày Tàn Hoạn Quan" (lượt miễn phí, chưa có dấu quét):
  - Tạo phòng 1 mình: C 2f-02 `0e 00 00` → S 2f-02 `00`.
  - Bắt đầu: C 2f-0c (rỗng) → S 2f-0b `i64 roleId, 01` → S 2f-14 `0e 00` + vào map.
  - Kịch bản trong PB có 5 trận, mỗi trận đánh như PB đơn (S 0b-fa, S 34-01 / C 32-01, S 0b-00). Ở giữa các trận:
    - nói chuyện NPC: C 20-02 `08` + C 14-01 `u16 npc`;
    - lướt thoại: C 14-06;
    - chuyển cảnh: C 14-08 `u16`;
    - đi bộ: C 06-01 `u8 hướng, u16 x, u16 y` tới NPC đang di chuyển (S 16-02).
  - Hết kịch bản: S 2f-0c thưởng `00 0e 00 08 {…}` → C 0d-04 `i64 roleId` → S 2f-0a.
  - Sau đó PB 14 có dấu quét: mua 1 lượt 100 vàng → C 2f-05 `0e 00` quét được ngay.
- Mỗi PB đội có lượt / ngày riêng (không dùng chung như 2-5).

Đã làm: bot quét + mua lượt PB đội 1, 61, 14, 15, 16, 17, 38 (bảng TSCC + data-vi). PB nào chưa có dấu quét (mã 9) thì
báo "đánh tay 1 lần trong game".

Chưa làm: bot tự đánh PB đội. Kịch bản NPC / đi bộ khác nhau theo từng PB, mà capture chỉ có PB 14. Chế độ chủ phòng
cho nhiều tài khoản vào cùng phòng cũng chưa làm, vì capture không có gói mời / vào phòng của người khác.

## 6. Tự đánh phó bản đội (09/12/2026 chiều)

TSCC (TS Control Center) không có sẵn kịch bản cho từng PB. AutoDungeon của nó dựa vào hai thứ: kịch bản ghi tay
(`auto / sleep / warp_id / move / click / end_event`) và dẫn đường nhiệm vụ của chính game (MarkManager.Navigation).
Bot làm theo cách thứ hai, ở mức gói tin. Code ở `realm/legend_team.py`.

**Dữ liệu:** `realm/legend_team.json`, sinh bằng `scripts/gen_legend_team.py`. Nguồn là các file của client H5
(web-assets/dev):
- Dungeon_C.dat: missionFlag của PB = id nhiệm vụ.
- Mark_C.dat / MarkStep_C.dat (bố cục trong Data/MarkData.lua). Bước nhiệm vụ cho biết đích: scene, toạ độ, loại
  (1 = nói NPC, 2 = cửa/vùng) và id NPC/cửa trong scene.
- maps/<scene>.json: lưới đi (ô 20px, '1' = vật cản), cửa (ô + đích dịch chuyển), NPC (toạ độ).

| PB | Tên | Nhiệm vụ | Scene | Số bước |
|---|---|---|---|---|
| 1 | Thảo phạt Thiên Sư | 0x302c | 62002 | 7 |
| 14 | Ngày Tàn Hoạn Quan | 0x30a4 | 62011 | 9 |
| 15 | Đại chiến Lã Phụng Tiên | 0x30a8 | 62012 | 8 |
| 16 | Hỏa thiêu Bộc Dương | 0x30ac | 62013 | 12 |
| 17 | Bình định Giang Đông | 0x30d7 | 62014 | 10 |
| 38 | Kế trảm xa trụ | 0x32ba | 62016 | 10 |
| 61 | Kiếm Các Thủ Vệ Chiến | 0x3389 | 62019 | 7 |

**Gói tin** (op/sub viết hex; tài liệu Lua viết thập phân, ví dụ C:020-001 = C 14-01):
- Nhiệm vụ: S 18-01 `u16 nhiệm vụ, u8 +n` (bước tăng); S 18-02 giảm; S 18-04 xoá; S 18-06 danh sách lúc đăng nhập.
- Sự kiện: C 14-<kiểu> `u16 id` (kiểu 1 = nói NPC, 8 = cửa/vùng). Server trả S 14-01..06
  `kq, u16 nhóm, u8 thứ tự, u8 kiểu …` và client trả C 14-06; kiểu 3 = vào trận. S 14-07 đổi cảnh, S 14-08 hết sự
  kiện, S 14-11 hỏi lựa chọn → C 14-09 `u8`.
- Đi bộ: C 06-01 `u8 hướng (0 lên … 7 phải-lên), u16 x, u16 y`. Server đẩy toạ độ: S 07-00 `i64 roleId, u16 scene,
  u16 x, u16 y`. NPC di chuyển: S 16-02 `u16 id, u16 x, u16 y`.
- Nói với NPC xa quá ~100px: server chỉ trả S 14-08 `00`. Capture có 4 lần như vậy.

**Bot chạy thế nào:**
1. Tạo phòng 1 mình (C 2f-02), bắt đầu (C 2f-0c), vào map.
2. Lặp lại: đọc bước nhiệm vụ hiện tại.
   - Bước là NPC: tìm đường (Dijkstra 8 hướng trên lưới; cửa dịch chuyển trong PB là cạnh nhảy, cửa ra ngoài bị chặn)
     tới ô cách NPC ≤ 60px, rồi gửi C 20-02 08 + C 14-01. Server chê xa thì thử lại với bán kính 40, rồi 25.
   - Bước là cửa/vùng: đi vào ô cửa rồi gửi C 14-08.
   - Trận đánh dùng logic PB đơn (đánh thường).
3. Khi server gửi S 2f-0c: nhận thưởng rồi rời PB (C 0d-04). Từ đó PB có dấu quét, vòng quét + mua lượt chạy tiếp.

**Đã kiểm với capture PB 14** (`tests/test_legend_team.py`): server giả phát lại các gói thật của capture.
- Bot gửi đúng thứ tự như người chơi: NPC 1 → cửa 2 → NPC 5 → cửa 4 → NPC 20 → vùng 8 → cửa 6 → NPC 31.
- Bot đánh đủ 5 trận và nhận đúng 8 món thưởng.
- Mỗi bước đi ≤ 100px, không bước vào ô vật cản.

**Thử trên giấy các PB khác** (chỉ chạy tìm đường, chưa vào game):
- Đi tới được mọi bước của PB 1, 16, 38, 61, và PB 17 trừ bước cuối.
- PB 15 (bước 2, 4, 5, 7, 8) và PB 17 (bước 10): không có đường từ vị trí giả định. Có thể sự kiện dịch chuyển người
  chơi đi chỗ khác (bot tính lại đường từ vị trí thật mà server gửi), nhưng chưa kiểm được.

**Nhiều tài khoản:** mỗi tab tự tạo phòng riêng, không cần mời. `pb_api` chạy độc lập theo tab, có test 2 tab chạy
cùng lúc.

**Cần chạy thật:**
1. Một lượt PB đội (nên thử PB 14 trước) xem server có kiểm tốc độ đi bộ không. Bot đi ~85px mỗi 0.4s, giống client.
2. PB 15 / 17: các bước có dịch chuyển trong sự kiện.
3. Trận khó: bot chỉ đánh thường, chưa dùng kỹ năng.
