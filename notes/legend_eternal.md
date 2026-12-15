# 🕳 Vực Sâu Địa Tầng (永恆地層 / UIEternalDungeon, Thái `ห้วงลึก`)

Capture: `captures/legend_1512/legend_vpn_20261215_232802.pcap` (VPN của app, cổng 6613, 15/12 23:28 → 16/12 00:15),
Dương đi 1 mình tầng 2 → 38, không thua trận nào.

## Luồng gói
- Mở: `C:4d-03 0c 01` (hoạt động 12, không đổi map) → S:55-02 bộ đếm `0x02c3` (giống Tháp Luân Hồi) +
  S:02-0a `\x01oM268`, `\x01oP` (thưởng từng tầng `tầng=mã*số,…`), `\x01oT b<tầng đã qua tuần này>,s0,a0,e0,c0,p1;…`
  (5 quái mỗi tầng, `*` = boss tầng chẵn chục) + `S:30-03`.
- `C:30-02 u32 tầng` → `S:30-04` bảng 3 người qua nhanh nhất (client tự hỏi, không bắt buộc).
- Đánh: `C:30-01 u32 tầng` → hộp thoại `\x01oS\x1f<tầng>\x1f/ห้วงลึก เริ่ม <tầng>\x1f…` (thưởng + luật tầng) →
  người bấm vào → `C:02-02 "/ห้วงลึก เริ่ม N"` → `S:0b-fa` + `S:30-01 u8` (0 = ok; Lua: 3 = đang tổ đội, 4 = không đủ điều kiện).
- Hết trận: `S:0b-00` → `S:53-01` thư thưởng → `\x01oT b<N>` → `S:30-02 u32 tầng, u8 kq` (1 = qua).
- 100 tầng, thưởng lần đầu thắng mỗi tầng **mỗi tuần** (qua thư); tầng chẵn chục thêm thưởng "một lần".
  Tầng 5/15/25/35… luật riêng đổi mỗi ngày (hệ mạnh hơn, thiêu đốt 3 lượt, trúng độc 5 lượt…).
- Gói op 0x30 trùng hệt Tháp Luân Hồi (realm/legend_luanhoi.py) — khác cách mở và lệnh chat.
  Lưu ý: C:30-02 trên server này là xem bảng xếp hạng, không phải "cường hoá" như ghi chú Lua.

## Bot
- `realm/legend_eternal.py` `run()`; chế độ `vucsau` trong `boss_api` (tab 🎪 Hoạt động, radio 🕳), dùng ô
  "Leo tới tầng" và "Số lần thua tối đa" (mặc định 3), AUTO thông minh.
- VPN: chặn `C:30-01` + chat của game trong lúc bot chạy.
- Không làm reset tốn KNB / cường hoá: chưa có capture.

## Chưa chắc
- Chưa thấy gói khi **thua**: đoán như Luân Hồi (`S:30-02` kq 0); bot mở lại bảng rồi đánh lại tầng đó. Nếu hết trận
  20s không có S:30-02 thì mở lại bảng, so `b` để biết thắng/thua.
- Có giới hạn lượt / ngày không: capture không thấy.
- Máu có hồi giữa các tầng không: chưa kiểm.
- Ý nghĩa `oM268`, `s/a/e/c/p` trong `oT` chưa rõ (có thể là điểm / cường hoá).
