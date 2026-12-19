package com.fen.tsrealm;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 📆 Bảng Hoạt động kiểu "Bảng nhiệm vụ › Hoạt động" trong game: tab T2 … CN, cột "Theo giờ" của ngày đang chọn và cột
 * "Cả ngày · trạng thái hôm nay". Chỉ logic (không dùng Android) để test bằng javac — AccountPanel vẽ giao diện.
 *
 * Trạng thái một dòng:
 *   ngày khác hôm nay              -> "Còn N ngày"
 *   hôm nay, đang mở, bot chạy được -> nút "Đi ngay" (bấm là chạy event đó luôn)
 *   hôm nay, đang mở, bot chưa làm  -> "Đang mở"
 *   hôm nay, chưa tới giờ           -> "Còn X giờ" / "Còn X phút" (giống game; tới giờ thì thành Đi ngay)
 *   hôm nay, hết giờ                -> "Đã hết"
 */
final class EventBoard {
    static final String[] DAY_SHORT = {"T2", "T3", "T4", "T5", "T6", "T7", "CN"};

    /** Chế độ bot đã làm được (realm/event_schedule.py _MODES) -> có nút Đi ngay. */
    static final Set<String> GO_MODES = new HashSet<>(Arrays.asList(
            "loidai", "tower", "vucsau", "tamgioi", "thiengioi", "dianguc", "thienduong", "bcdb", "world", "bossdb", "2k"));

    static final int GO = 0, OPEN = 1, WAIT = 2, DONE = 3, LATER = 4;

    /** ⏩ Đi lần lượt: chế độ chạy được trong một chuỗi ở 🎪 Hoạt động (realm/boss_api.CHAIN_MODES) — Boss TG / Boss
     *  đặc biệt (📋 Daily) và 2K (🗼 2K) chạy bộ khác nên không nằm trong chuỗi. */
    static final Set<String> CHAIN_MODES = new HashSet<>(Arrays.asList(
            "loidai", "tower", "vucsau", "tamgioi", "thiengioi", "dianguc", "thienduong", "bcdb"));

    /** Một event trong danh sách ⏩ Đi lần lượt hôm nay: mỗi chế độ 1 dòng, khung giờ gộp (Thiên Giới Thiên + Địa). */
    static final class Pick {
        final String mode;
        String name, start = "", end = "";
        boolean allDay, open;

        Pick(String mode, String name) { this.mode = mode; this.name = name; }

        /** "đang mở" / "mở 19:00" / "cả ngày" — chữ nhỏ cạnh ô tick. */
        String when() { return allDay ? "cả ngày" : open ? "đang mở · tới " + end : "mở " + start + "–" + end; }
    }

    /** Một sự kiện trong lịch wiki: start/end "HH:MM", start "" = cả ngày; mask bit0 = T2 … bit6 = CN. */
    static final class Ev {
        final String name, note, mode, start, end;
        final int mask;

        Ev(String name, int mask, String start, String end, String note, String mode) {
            this.name = name == null ? "" : name;
            this.mask = mask;
            this.start = start == null ? "" : start;
            this.end = end == null ? "" : end;
            this.note = note == null ? "" : note;
            this.mode = mode == null || mode.isEmpty() || "null".equals(mode) ? null : mode;
        }

        boolean on(int day) { return (mask >> day & 1) != 0; }

        boolean allDay() { return hm(start) < 0 || hm(end) < 0; }
    }

    /** Một dòng trên bảng: các khung giờ cùng tên gộp lại (Đại Chiến Nuốt Chửng 12–13 + 19–20). */
    static final class Row {
        final String name, note, mode;
        final List<String> hours = new ArrayList<>();
        final List<Ev> evs = new ArrayList<>();
        int kind;
        String status = "";

        Row(Ev e) { name = e.name; note = e.note; mode = e.mode; }

        boolean canGo() { return kind == GO; }
    }

    private EventBoard() {}

    static int hm(String t) {
        try {
            String[] p = t.split(":");
            return Integer.parseInt(p[0].trim()) * 60 + Integer.parseInt(p[1].trim());
        } catch (Exception e) {
            return -1;
        }
    }

    /** Đang trong giờ mở? cả ngày = luôn mở; end < start = qua đêm. */
    static boolean open(Ev e, int min) {
        int a = hm(e.start), b = hm(e.end);
        if (a < 0 || b < 0) return true;
        return a <= b ? min >= a && min < b : min >= a || min < b;
    }

    static boolean canGo(String mode) { return mode != null && GO_MODES.contains(mode); }

    static String dayLabel(int day, int today) {
        return day == today ? DAY_SHORT[day] + " · Hôm nay" : DAY_SHORT[day];
    }

    /** Cột "Theo giờ · T#": sự kiện có giờ của ngày {@code day}, xếp theo giờ mở, cùng tên gộp 1 dòng. */
    static List<Row> timed(List<Ev> all, int day, int today, int min) {
        List<Ev> evs = new ArrayList<>();
        for (Ev e : all) if (e.on(day) && !e.allDay()) evs.add(e);
        evs.sort((x, y) -> Integer.compare(hm(x.start), hm(y.start)));
        Map<String, Row> rows = new LinkedHashMap<>();
        for (Ev e : evs) {
            Row r = rows.get(e.name);
            if (r == null) rows.put(e.name, r = new Row(e));
            String h = e.start + "-" + e.end;
            if (!r.hours.contains(h)) r.hours.add(h);
            r.evs.add(e);
        }
        List<Row> out = new ArrayList<>(rows.values());
        for (Row r : out) status(r, day, today, min);
        return out;
    }

    /** Cột "Cả ngày · trạng thái hôm nay": sự kiện cả ngày của hôm nay (không theo tab đang chọn, giống game). */
    static List<Row> allDay(List<Ev> all, int today, int min) {
        Map<String, Row> rows = new LinkedHashMap<>();
        for (Ev e : all) {
            if (!e.on(today) || !e.allDay() || rows.containsKey(e.name)) continue;
            Row r = new Row(e);
            r.evs.add(e);
            rows.put(e.name, r);
        }
        List<Row> out = new ArrayList<>(rows.values());
        for (Row r : out) status(r, today, today, min);
        return out;
    }

    static void status(Row r, int day, int today, int min) {
        if (day != today) {
            int n = (day - today + 7) % 7;
            r.kind = LATER;
            r.status = "Còn " + n + " ngày";
            return;
        }
        boolean on = false;
        int wait = Integer.MAX_VALUE;
        for (Ev e : r.evs) {
            if (open(e, min)) on = true;
            int a = hm(e.start);
            if (a > min) wait = Math.min(wait, a - min);
        }
        if (on) {
            r.kind = canGo(r.mode) ? GO : OPEN;
            r.status = r.kind == GO ? "Đi ngay" : "Đang mở";
        } else if (wait != Integer.MAX_VALUE) {
            r.kind = WAIT;
            r.status = wait >= 60 ? "Còn " + wait / 60 + " giờ" : "Còn " + wait + " phút";
        } else {
            r.kind = DONE;
            r.status = "Đã hết";
        }
    }

    /**
     * ⏩ Đi lần lượt hôm nay: event hôm nay bot chạy được trong chuỗi, chưa hết giờ, mỗi chế độ một dòng. Thứ tự: event theo
     * giờ (giờ mở sớm trước, cùng giờ thì đóng sớm trước), rồi event cả ngày — bot đi đúng thứ tự này.
     */
    static List<Pick> chainToday(List<Ev> all, int today, int min) {
        Map<String, Pick> by = new LinkedHashMap<>();
        for (Ev e : all) {
            if (e.mode == null || !CHAIN_MODES.contains(e.mode) || !e.on(today)) continue;
            boolean ad = e.allDay();
            int a = hm(e.start), b = hm(e.end);
            if (!ad && !open(e, min) && !(a > min)) continue;          // hết giờ hôm nay
            Pick p = by.get(e.mode);
            if (p == null) {
                by.put(e.mode, p = new Pick(e.mode, e.name));
                p.allDay = ad;
                p.start = e.start;
                p.end = e.end;
            } else {
                // 40 ải đặc biệt: T7 mở cả Đường Địa Ngục + Đường Thiên Giới, đi 1 đường là đủ thưởng -> 1 dòng
                p.name = "thiengioi".equals(e.mode) && !strip(p.name).equals(strip(e.name))
                        ? "Đường Địa Ngục / Thiên Giới 40 ải" : common(p.name, e.name);
                if (ad) p.allDay = true;
                else if (!p.allDay) {
                    if (a < hm(p.start)) p.start = e.start;
                    if (b > hm(p.end)) p.end = e.end;
                }
            }
            if (ad || open(e, min)) p.open = true;
        }
        List<Pick> out = new ArrayList<>(by.values());
        for (Pick p : out) if (p.allDay) { p.start = ""; p.end = ""; }
        out.sort((x, y) -> x.allDay != y.allDay ? (x.allDay ? 1 : -1)
                : x.allDay ? 0 : hm(x.start) != hm(y.start) ? Integer.compare(hm(x.start), hm(y.start))
                : Integer.compare(hm(x.end), hm(y.end)));
        return out;
    }

    /** "Đường Thiên Giới 40 ải (Thiên)" + "… (Địa)" -> "Đường Thiên Giới 40 ải". */
    static String common(String a, String b) {
        if (a.equals(b)) return a;
        String x = strip(a), y = strip(b);
        return x.equals(y) ? x : a;
    }

    static String strip(String a) { return a.replaceAll("\\s*\\([^)]*\\)\\s*$", ""); }
}
