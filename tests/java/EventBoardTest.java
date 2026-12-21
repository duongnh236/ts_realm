package com.fen.tsrealm;

import java.util.Arrays;
import java.util.List;

/** Chạy bằng tests/test_event_board.py (javac + java, không cần Android SDK). */
public class EventBoardTest {
    static int fails;

    static void eq(Object want, Object got, String what) {
        if (!String.valueOf(want).equals(String.valueOf(got))) {
            fails++;
            System.out.println("FAIL " + what + ": want <" + want + "> got <" + got + ">");
        }
    }

    static EventBoard.Row find(List<EventBoard.Row> rows, String name) {
        for (EventBoard.Row r : rows) if (r.name.equals(name)) return r;
        throw new AssertionError("không thấy " + name);
    }

    public static void main(String[] a) {
        // Lịch như ảnh "Bảng nhiệm vụ › Hoạt động" (hôm nay T6 = 4, 15:43)
        int T2 = 1, T6 = 1 << 4, ALL = 0x7F;
        List<EventBoard.Ev> evs = Arrays.asList(
                new EventBoard.Ev("40 NPC", T2 | T6, "08:00", "23:00", "Lv 15+", "loidai"),
                new EventBoard.Ev("Đại Chiến Nuốt Chửng", ALL, "19:00", "20:00", "khung tối", null),
                new EventBoard.Ev("Đại Chiến Nuốt Chửng", ALL, "12:00", "13:00", "khung trưa", null),
                new EventBoard.Ev("Loạn Đấu", T6, "20:00", "21:00", "", null),
                new EventBoard.Ev("Đấu Trường Tử Thần", T2, "22:00", "23:00", "Lv 100+", null),
                new EventBoard.Ev("Boss TG", ALL, "", "", "Lv 15+", "world"),
                new EventBoard.Ev("Đấu Trường Đỉnh Cao", ALL, "", "", "", "null"),
                new EventBoard.Ev("Tháp Luân Hồi", ALL, "", "", "", "tower"),
                new EventBoard.Ev("Vực Sâu Địa Tầng", ALL, "", "", "", "vucsau"),
                new EventBoard.Ev("Đường Thiên Giới 40 ải (Thiên)", 0x22, "08:00", "23:00", "", "thiengioi"));
        int today = 4, min = 15 * 60 + 43;

        List<EventBoard.Row> t = EventBoard.timed(evs, today, today, min);
        eq("[40 NPC, Đại Chiến Nuốt Chửng, Loạn Đấu]", names(t), "Theo giờ T6: đúng ngày, xếp theo giờ, gộp tên");
        EventBoard.Row npc = find(t, "40 NPC");
        eq("Đi ngay", npc.status, "40 NPC đang mở + bot làm được");
        eq(true, npc.canGo(), "40 NPC có nút");
        EventBoard.Row dc = find(t, "Đại Chiến Nuốt Chửng");
        eq("[12:00-13:00, 19:00-20:00]", dc.hours, "2 khung giờ 1 dòng");
        eq("Còn 3 giờ", dc.status, "Đại Chiến: tới 19:00");
        eq(false, dc.canGo(), "Đại Chiến chưa làm -> không có nút");
        eq("Còn 4 giờ", find(t, "Loạn Đấu").status, "Loạn Đấu 20:00");

        List<EventBoard.Row> mon = EventBoard.timed(evs, 0, today, min);
        eq("Còn 3 ngày", find(mon, "40 NPC").status, "T2 khi hôm nay T6");
        eq(EventBoard.LATER, find(mon, "40 NPC").kind, "ngày khác không có Đi ngay");
        eq("Còn 4 ngày", find(EventBoard.timed(evs, 1, today, min), "Đường Thiên Giới 40 ải (Thiên)").status, "T3");

        eq("Còn 17 phút", find(EventBoard.timed(evs, today, today, 18 * 60 + 43), "Đại Chiến Nuốt Chửng").status, "< 1 giờ");
        eq("Đang mở", find(EventBoard.timed(evs, today, today, 19 * 60 + 5), "Đại Chiến Nuốt Chửng").status,
                "đang mở mà bot chưa làm");
        List<EventBoard.Row> late = EventBoard.timed(evs, today, today, 23 * 60 + 5);
        eq("Đã hết", find(late, "40 NPC").status, "hết giờ thì không còn Đi ngay");
        eq("Còn 7 giờ", find(EventBoard.timed(evs, today, today, 60), "40 NPC").status, "01:00 sáng chờ 08:00");

        List<EventBoard.Row> all = EventBoard.allDay(evs, today, min);
        eq("[Boss TG, Đấu Trường Đỉnh Cao, Tháp Luân Hồi, Vực Sâu Địa Tầng]", names(all), "Cả ngày hôm nay");
        eq("Đi ngay", find(all, "Boss TG").status, "Boss TG");
        eq("Đang mở", find(all, "Đấu Trường Đỉnh Cao").status, "mode \"null\" = chưa làm");
        eq("Đi ngay", find(all, "Vực Sâu Địa Tầng").status, "Vực Sâu");

        EventBoard.Ev night = new EventBoard.Ev("Đêm", ALL, "22:00", "02:00", "", "tower");
        eq(true, EventBoard.open(night, 60), "qua đêm 01:00 mở");
        eq(false, EventBoard.open(night, 12 * 60), "qua đêm 12:00 đóng");
        eq("T6 · Hôm nay", EventBoard.dayLabel(4, 4), "tab hôm nay");
        eq("CN", EventBoard.dayLabel(6, 4), "tab CN");
        eq(false, EventBoard.canGo("tuyetvoi"), "chế độ lạ");


        // ⏩ Đi lần lượt hôm nay: T7 có Địa Ngục + Thiên Đường + Thiên Giới (Thiên + Địa gộp 1 dòng), 40 NPC đã đóng
        int T7 = 1 << 5;
        List<EventBoard.Ev> sat = Arrays.asList(
                new EventBoard.Ev("Tháp Thiên Đường", 0x22, "08:00", "23:00", "", "thienduong"),
                new EventBoard.Ev("Tháp Địa Ngục", 0x28, "08:00", "23:00", "", "dianguc"),
                new EventBoard.Ev("40 NPC", T7, "08:00", "12:00", "", "loidai"),
                new EventBoard.Ev("Đường Thiên Giới 40 ải", 0x22, "08:00", "23:00", "", "thiengioi"),
                new EventBoard.Ev("Đường Địa Ngục 40 ải", 0x28, "08:00", "23:00", "", "thiengioi"),
                new EventBoard.Ev("Tam Giới tối", T7, "19:00", "21:00", "", "tamgioi"),
                new EventBoard.Ev("Đại Chiến Nuốt Chửng", ALL, "19:00", "20:00", "", null),
                new EventBoard.Ev("Boss TG", ALL, "", "", "", "world"),
                new EventBoard.Ev("Nhị Kiều", T7, "08:00", "23:00", "", "2k"),
                new EventBoard.Ev("Tháp Luân Hồi", ALL, "", "", "", "tower"),
                new EventBoard.Ev("Đấu Trường Đỉnh Cao", T6, "08:00", "23:00", "", "dianguc"));
        List<EventBoard.Pick> ch = EventBoard.chainToday(sat, 5, 14 * 60);
        eq("[thienduong, dianguc, thiengioi, tamgioi, tower]", modes(ch),
                "T7 14:00: theo giờ trước (cùng giờ giữ thứ tự lịch), cả ngày sau; 40 NPC hết giờ bỏ; Boss TG / 2K / chưa làm không vào chuỗi");
        eq("Đường Địa Ngục / Thiên Giới 40 ải", ch.get(2).name, "T7 Địa Ngục + Thiên Giới gộp 1 dòng (đi 1 đường là đủ)");
        eq("Đường Địa Ngục 40 ải", EventBoard.chainToday(sat, 3, 14 * 60).get(1).name, "T5 chỉ Đường Địa Ngục");
        eq("A", EventBoard.common("A (Thiên)", "A (Địa)"), "bỏ ngoặc khi giống nhau");
        eq("đang mở · tới 23:00", ch.get(0).when(), "đang mở");
        eq("mở 19:00–21:00", ch.get(3).when(), "chưa tới giờ vẫn vào chuỗi (bot chờ)");
        eq("cả ngày", ch.get(4).when(), "cả ngày");
        eq("[tower]", modes(EventBoard.chainToday(sat, 5, 23 * 60 + 5)), "23:05 chỉ còn event cả ngày");
        eq("[]", modes(EventBoard.chainToday(sat, 2, 9 * 60)).replace("tower", "").replace(", ", ""),
                "T4 không có event theo giờ trong chuỗi");
        eq("[loidai, thienduong, dianguc, thiengioi, tamgioi, tower]", modes(EventBoard.chainToday(sat, 5, 7 * 60)),
                "07:00 chưa mở gì: 40 NPC đóng sớm nhất đi trước");

        if (fails > 0) { System.out.println(fails + " FAIL"); System.exit(1); }
        System.out.println("OK");
    }

    static String modes(List<EventBoard.Pick> ps) {
        StringBuilder sb = new StringBuilder("[");
        for (EventBoard.Pick p : ps) sb.append(sb.length() > 1 ? ", " : "").append(p.mode);
        return sb.append("]").toString();
    }

    static String names(List<EventBoard.Row> rows) {
        StringBuilder sb = new StringBuilder("[");
        for (EventBoard.Row r : rows) sb.append(sb.length() > 1 ? ", " : "").append(r.name);
        return sb.append("]").toString();
    }
}
