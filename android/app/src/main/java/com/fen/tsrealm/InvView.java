package com.fen.tsrealm;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 🎒 Rương + 👕 Tủ đồ TS Legend (realm/items_api.py): đồ đang mặc của nhân vật / từng võ tướng, bộ đồ đã lưu (đặt tên,
 * thay nhanh), túi đồ có hình + chỉ số, bấm món để xem / so với món đang mặc / mặc ngay. Dùng chung kết nối của tab
 * (cả chế độ 📡 VPN).
 */
class InvView extends LinearLayout {
    private static final String[] FIT = {"", "Mũ", "Áo", "Vũ khí", "Tay", "Giày", "Trang sức"};
    private static final String[] FIT_ICON = {"", "🎩", "👘", "⚔", "🧤", "👢", "💍"};
    private static final int[] Q_COLOR = {0xFFB0B6C0, 0xFF6FD3FF, 0xFF4C8DFF, 0xFFB98CFF, 0xFFFFC857, 0xFFFF6B6B};

    private final String tab;
    private final SharedPreferences prefs;
    private final ViewGroup units, worn, bagBox, filters;
    private final LinearLayout sets, sheet;
    private final TextView state, log;
    private JSONObject data;
    private String unit = "0";                       // "0" nhân vật, "1".."4" võ tướng
    private int fitFilter = 0;
    private boolean polling;
    private final Map<Integer, Bitmap> icons = new HashMap<>();
    private final Map<Integer, String> iconPath = new HashMap<>();
    private String shown = "";

    InvView(Context c, String tab, SharedPreferences prefs) {
        super(c);
        this.tab = tab;
        this.prefs = prefs;
        setOrientation(VERTICAL);
        int gap = Ui.dp(c, 6);
        LinearLayout card = Ui.card(c, "🎒 Rương · 👕 Tủ đồ");
        card.addView(Ui.text(c, "Chọn nhân vật / võ tướng, lưu bộ đồ đang mặc (đặt tên) rồi bấm Thay để mặc lại cả bộ. "
                + "Bấm món để xem chỉ số (hiện ngay dưới hàng Đang mặc), so với món đang mặc và mặc ngay. Thay đồ ngoài trận.", 12, Ui.DIM));
        state = Ui.text(c, "Đang tải…", 12, Ui.DIM);
        state.setPadding(0, gap, 0, 0);
        card.addView(state);
        units = new Flow(c, gap);
        units.setPadding(0, gap * 2, 0, gap);
        card.addView(units);
        card.addView(label(c, "👕 Đang mặc"));
        worn = new Flow(c, gap);
        card.addView(worn);
        sheet = new LinearLayout(c);
        sheet.setOrientation(VERTICAL);
        sheet.setVisibility(GONE);
        LayoutParams slp = new LayoutParams(-1, -2);
        slp.topMargin = gap * 2;
        card.addView(sheet, slp);
        LinearLayout sh = Ui.row(c);
        sh.setGravity(Gravity.CENTER_VERTICAL);
        sh.setPadding(0, gap * 2, 0, 0);
        sh.addView(label(c, "🗂 Bộ đồ đã lưu"), new LayoutParams(0, -2, 1f));
        TextView save = chip(c, "＋ Lưu bộ đang mặc", Ui.OK);
        save.setOnClickListener(v -> saveSet());
        sh.addView(save);
        card.addView(sh);
        sets = new LinearLayout(c);
        sets.setOrientation(VERTICAL);
        card.addView(sets);
        card.addView(label(c, "🎒 Túi đồ (đồ mặc được)"));
        filters = new Flow(c, gap);
        card.addView(filters);
        bagBox = new Flow(c, gap);
        bagBox.setPadding(0, gap, 0, 0);
        card.addView(bagBox);
        log = Ui.text(c, "", 11, Ui.DIM);
        log.setPadding(0, gap * 2, 0, 0);
        card.addView(log);
        addView(card);
    }

    private TextView label(Context c, String s) {
        TextView t = Ui.text(c, s, 13, Ui.TEXT);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(0, Ui.dp(c, 10), 0, Ui.dp(c, 4));
        return t;
    }

    private TextView chip(Context c, String text, int color) {
        TextView t = Ui.text(c, text, 12, color);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        int p = Ui.dp(c, 6);
        t.setPadding(p + p / 2, p / 2 + 2, p + p / 2, p / 2 + 2);
        t.setBackground(Ui.round(c, (color & 0x00FFFFFF) | 0x33000000, 99));
        return t;
    }

    private void toast(String s) {
        Toast.makeText(getContext(), s, Toast.LENGTH_SHORT).show();
    }

    // ---------- dữ liệu
    void poll() {
        if (polling) return;
        polling = true;
        Py.call(x -> {
            polling = false;
            if (!x.optBoolean("ok")) {
                state.setText("⚠ " + x.optString("error"));
                return;
            }
            data = x;
            JSONArray lg = x.optJSONArray("log");
            StringBuilder sb = new StringBuilder();
            if (lg != null) for (int i = lg.length() - 1; i >= 0; i--) sb.append(lg.optString(i)).append(i > 0 ? "\n" : "");
            log.setText(sb.toString());
            state.setText(x.has("hint") ? "⚠ " + x.optString("hint")
                    : (x.optBoolean("busy") ? "⏳ Đang thay đồ…  " : "") + (x.optBoolean("battle") ? "⚔ Đang trong trận — thay đồ sau trận.  " : "")
                    + "Túi: " + bagCount() + " món");
            String key = x.optJSONArray("bag").toString().hashCode() + "|" + x.optJSONObject("char").toString().hashCode()
                    + "|" + x.optJSONArray("pets").toString().hashCode() + "|" + unit + "|" + fitFilter + "|" + icons.size();
            if (!key.equals(shown)) {
                shown = key;
                render();
            }
            loadIcons();
        }, "inv_state", tab);
    }

    private int bagCount() {
        JSONArray b = data == null ? null : data.optJSONArray("bag");
        return b == null ? 0 : b.length();
    }

    private static final java.util.concurrent.ExecutorService ICON_EXEC = java.util.concurrent.Executors.newSingleThreadExecutor();
    private boolean iconAsking, renderQueued;

    /** Hỏi Python số hình của các món chưa có, rồi giải .tsg trong offline_core.pak bằng Java (TsgIcon) ở luồng nền. */
    private void loadIcons() {
        if (data == null || iconAsking) return;
        JSONArray ids = new JSONArray();
        JSONArray bag = data.optJSONArray("bag");
        if (bag != null) for (int i = 0; i < bag.length(); i++) {
            int id = bag.optJSONObject(i).optInt("id");
            if (!iconPath.containsKey(id)) ids.put(id);
        }
        for (JSONObject eq : allWorn()) if (!iconPath.containsKey(eq.optInt("id"))) ids.put(eq.optInt("id"));
        if (ids.length() == 0) return;
        iconAsking = true;
        Py.call(x -> {
            iconAsking = false;
            String pak = x.optString("pak");
            JSONObject ic = x.optJSONObject("icons");
            for (int i = 0; i < ids.length(); i++) iconPath.put(ids.optInt(i), "");   // không có hình: khỏi hỏi lại
            if (pak.isEmpty() || ic == null) return;
            for (java.util.Iterator<String> k = ic.keys(); k.hasNext(); ) {
                String id = k.next();
                final int iid = Integer.parseInt(id), no = ic.optInt(id);
                iconPath.put(iid, String.valueOf(no));
                ICON_EXEC.execute(() -> {
                    Bitmap bm = TsgIcon.load(pak, no);
                    if (bm == null) return;
                    post(() -> {
                        icons.put(iid, bm);
                        if (!renderQueued) {                     // gom nhiều hình xong mới vẽ lại 1 lần
                            renderQueued = true;
                            postDelayed(() -> { renderQueued = false; shown = ""; render(); }, 250);
                        }
                    });
                });
            }
        }, "inv_icons", tab, ids.toString());
    }

    private List<JSONObject> allWorn() {
        List<JSONObject> out = new ArrayList<>();
        if (data == null) return out;
        JSONObject ch = data.optJSONObject("char");
        addEquip(out, ch == null ? null : ch.optJSONObject("equip"));
        JSONArray ps = data.optJSONArray("pets");
        if (ps != null) for (int i = 0; i < ps.length(); i++) addEquip(out, ps.optJSONObject(i).optJSONObject("equip"));
        return out;
    }

    private static void addEquip(List<JSONObject> out, JSONObject eq) {
        if (eq == null) return;
        for (java.util.Iterator<String> k = eq.keys(); k.hasNext(); ) out.add(eq.optJSONObject(k.next()));
    }

    private JSONObject wornOf(String u) {
        if (data == null) return new JSONObject();
        if ("0".equals(u)) {
            JSONObject ch = data.optJSONObject("char");
            JSONObject eq = ch == null ? null : ch.optJSONObject("equip");
            return eq == null ? new JSONObject() : eq;
        }
        JSONArray ps = data.optJSONArray("pets");
        if (ps != null) for (int i = 0; i < ps.length(); i++) {
            JSONObject p = ps.optJSONObject(i);
            if (String.valueOf(p.optInt("slot")).equals(u)) {
                JSONObject eq = p.optJSONObject("equip");
                return eq == null ? new JSONObject() : eq;
            }
        }
        return new JSONObject();
    }

    private String unitName(String u) {
        if ("0".equals(u)) {
            JSONObject ch = data == null ? null : data.optJSONObject("char");
            return ch == null ? "Nhân vật" : ch.optString("name", "Nhân vật");
        }
        JSONArray ps = data == null ? null : data.optJSONArray("pets");
        if (ps != null) for (int i = 0; i < ps.length(); i++) {
            JSONObject p = ps.optJSONObject(i);
            if (String.valueOf(p.optInt("slot")).equals(u)) return p.optString("name");
        }
        return "Võ tướng " + u;
    }

    /** Khoá lưu bộ đồ: nhân vật "nv", võ tướng theo mã NPC (đổi ô vẫn giữ bộ). */
    private String setKey(String u) {
        if ("0".equals(u)) return "nv";
        JSONArray ps = data == null ? null : data.optJSONArray("pets");
        if (ps != null) for (int i = 0; i < ps.length(); i++) {
            JSONObject p = ps.optJSONObject(i);
            if (String.valueOf(p.optInt("slot")).equals(u)) return "npc" + p.optInt("npc");
        }
        return "slot" + u;
    }

    private JSONObject allSets() {
        try { return new JSONObject(prefs.getString("inv_sets", "{}")); } catch (Exception e) { return new JSONObject(); }
    }

    // ---------- vẽ
    private void render() {
        Context c = getContext();
        int gap = Ui.dp(c, 6);
        units.removeAllViews();
        List<String[]> us = new ArrayList<>();
        us.add(new String[]{"0", "👤 " + unitName("0")});
        JSONArray ps = data == null ? null : data.optJSONArray("pets");
        if (ps != null) for (int i = 0; i < ps.length(); i++) {
            JSONObject p = ps.optJSONObject(i);
            us.add(new String[]{String.valueOf(p.optInt("slot")), "🐉 " + p.optString("name")});
        }
        for (String[] uo : us) {
            boolean sel = uo[0].equals(unit);
            TextView t = Ui.text(c, uo[1], 13, sel ? 0xFFFFFFFF : Ui.ACCENT);
            t.setTypeface(sel ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
            t.setPadding(gap * 2, gap, gap * 2, gap);
            t.setBackground(Ui.round(c, sel ? Ui.ACCENT : (Ui.ACCENT & 0x00FFFFFF) | 0x22000000, 99));
            t.setOnClickListener(v -> { unit = uo[0]; shown = ""; render(); });
            units.addView(t);
        }
        // đang mặc: 6 ô
        worn.removeAllViews();
        JSONObject eq = wornOf(unit);
        for (int f = 1; f <= 6; f++) {
            JSONObject it = eq.optJSONObject(String.valueOf(f));
            worn.addView(tile(c, it, FIT[f], f, true));
        }
        // bộ đồ đã lưu
        sets.removeAllViews();
        JSONArray list = allSets().optJSONArray(setKey(unit));
        if (list == null || list.length() == 0)
            sets.addView(Ui.text(c, "Chưa có bộ nào — mặc đồ như ý rồi bấm ＋ Lưu bộ đang mặc.", 12, Ui.DIM));
        else for (int i = 0; i < list.length(); i++) {
            final int idx = i;
            JSONObject s = list.optJSONObject(i);
            LinearLayout r = Ui.row(c);
            r.setGravity(Gravity.CENTER_VERTICAL);
            r.setPadding(gap * 2, gap, gap, gap);
            r.setBackground(Ui.round(c, Ui.FIELD, 10));
            LinearLayout nm = new LinearLayout(c);
            nm.setOrientation(VERTICAL);
            TextView t1 = Ui.text(c, s.optString("name"), 14, Ui.TEXT);
            t1.setTypeface(Typeface.DEFAULT_BOLD);
            nm.addView(t1);
            JSONArray its = s.optJSONArray("items");
            StringBuilder sb = new StringBuilder();
            if (its != null) for (int k = 0; k < its.length(); k++) {
                JSONObject x = its.optJSONObject(k);
                if (sb.length() > 0) sb.append(" · ");
                sb.append(FIT_ICON[Math.max(0, Math.min(6, x.optInt("fit")))]).append(shortName(x.optString("name")));
            }
            nm.addView(Ui.text(c, sb.toString(), 11, Ui.DIM));
            r.addView(nm, new LayoutParams(0, -2, 1f));
            TextView go = chip(c, "⚡ Thay", Ui.OK);
            go.setOnClickListener(v -> applySet(s));
            TextView ren = chip(c, "✎", Ui.ACCENT);
            ren.setOnClickListener(v -> renameSet(idx));
            TextView del = chip(c, "🗑", Ui.BAD);
            del.setOnClickListener(v -> deleteSet(idx));
            LayoutParams lp = new LayoutParams(-2, -2);
            lp.leftMargin = gap;
            r.addView(go, lp);
            r.addView(ren, new LayoutParams(lp));
            r.addView(del, new LayoutParams(lp));
            LayoutParams rlp = new LayoutParams(-1, -2);
            rlp.topMargin = gap;
            sets.addView(r, rlp);
        }
        // lọc túi
        filters.removeAllViews();
        for (int f = 0; f <= 6; f++) {
            final int ff = f;
            boolean sel = f == fitFilter;
            TextView t = Ui.text(c, f == 0 ? "Tất cả" : FIT_ICON[f] + " " + FIT[f], 12, sel ? 0xFFFFFFFF : 0xFF9AA0AA);
            t.setPadding(gap * 2, gap / 2 + 2, gap * 2, gap / 2 + 2);
            t.setBackground(Ui.round(c, sel ? 0xFF3A4252 : Ui.FIELD, 99));
            t.setOnClickListener(v -> { fitFilter = ff; shown = ""; render(); });
            filters.addView(t);
        }
        bagBox.removeAllViews();
        JSONArray bag = data == null ? null : data.optJSONArray("bag");
        int n = 0;
        if (bag != null) for (int i = 0; i < bag.length(); i++) {
            JSONObject it = bag.optJSONObject(i);
            if (!it.optBoolean("equip")) continue;
            if (fitFilter != 0 && it.optInt("fit") != fitFilter) continue;
            bagBox.addView(tile(c, it, null, it.optInt("fit"), false));
            n++;
        }
        if (n == 0) bagBox.addView(Ui.text(c, "Không có món nào", 12, Ui.DIM));
    }

    private static String shortName(String s) {
        int i = s.indexOf('【');
        if (i < 0) i = s.indexOf('(');
        return i > 0 ? s.substring(0, i).trim() : s;
    }

    /** Ô 1 món: hình (hoặc biểu tượng vị trí) + tên ngắn + cấp. */
    private View tile(Context c, JSONObject it, String emptyLabel, int fit, boolean wornTile) {
        int gap = Ui.dp(c, 4);
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(VERTICAL);
        box.setGravity(Gravity.CENTER_HORIZONTAL);
        box.setPadding(gap, gap, gap, gap);
        int q = it == null ? 0 : Math.max(0, Math.min(5, it.optInt("q")));
        android.graphics.drawable.GradientDrawable g = Ui.round(c, it == null ? 0xFF1A1C22 : Ui.FIELD, 10);
        g.setStroke(Ui.dp(c, it == null ? 1 : 2), it == null ? Ui.LINE : Q_COLOR[q]);
        box.setBackground(g);
        int w = Ui.dp(c, 74);
        box.setLayoutParams(new LayoutParams(w, -2));
        int sz = Ui.dp(c, 40);
        Bitmap bm = it == null ? null : icons.get(it.optInt("id"));
        if (bm != null) {
            ImageView iv = new ImageView(c);
            iv.setImageBitmap(bm);
            box.addView(iv, new LayoutParams(sz, sz));
        } else {
            TextView ic = Ui.text(c, FIT_ICON[Math.max(0, Math.min(6, fit))], 22, it == null ? 0xFF555A63 : Q_COLOR[q]);
            ic.setGravity(Gravity.CENTER);
            box.addView(ic, new LayoutParams(sz, sz));
        }
        String nm = it == null ? emptyLabel : shortName(it.optString("name"));
        TextView t = Ui.text(c, nm, 10, it == null ? Ui.DIM : Ui.TEXT);
        t.setGravity(Gravity.CENTER);
        t.setMaxLines(2);
        box.addView(t);
        if (it != null) {
            String sub = (it.optInt("lv") > 0 ? "Lv" + it.optInt("lv") : "") + (it.optInt("enh") > 0 ? " +" + it.optInt("enh") : "");
            if (!sub.isEmpty()) box.addView(Ui.text(c, sub, 9, Ui.DIM));
            box.setOnClickListener(v -> detail(it, wornTile));
        }
        return box;
    }

    private static String stats(JSONObject it) {
        StringBuilder sb = new StringBuilder();
        sb.append(it.optString("quality")).append(it.optInt("lv") > 0 ? " · Lv " + it.optInt("lv") : "")
                .append(" · ").append(it.optString("fit_name"));
        if (it.optInt("enh") > 0) sb.append(" · cường hoá +").append(it.optInt("enh"));
        if (it.optInt("refine") > 0) sb.append(" · tinh luyện ").append(it.optInt("refine"));
        JSONArray a = it.optJSONArray("aff");
        if (a != null && a.length() > 0) {
            sb.append("\n");
            for (int i = 0; i < a.length(); i++) {
                JSONArray p = a.optJSONArray(i);
                sb.append("\n• ").append(p.optString(0)).append("  +").append(p.optInt(1));
            }
        }
        return sb.toString();
    }

    // ---------- bảng nhỏ ngay trong mục (không dùng hộp thoại: trong bảng nổi 📋 hộp thoại bật ở app phía sau game)
    private void sheet(String title, View body, String[] labels, int[] colors, Runnable[] acts) {
        Context c = getContext();
        int gap = Ui.dp(c, 6);
        sheet.removeAllViews();
        android.graphics.drawable.GradientDrawable g = Ui.round(c, 0xFF262B36, 12);
        g.setStroke(Ui.dp(c, 1), Ui.ACCENT);
        sheet.setBackground(g);
        sheet.setPadding(gap * 2, gap * 2, gap * 2, gap * 2);
        LinearLayout hr = Ui.row(c);
        hr.setGravity(Gravity.CENTER_VERTICAL);
        TextView t = Ui.text(c, title, 14, Ui.TEXT);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        hr.addView(t, new LayoutParams(0, -2, 1f));
        TextView x = chip(c, "✕", Ui.DIM);
        x.setOnClickListener(v -> closeSheet());
        hr.addView(x);
        sheet.addView(hr);
        if (body != null) {
            LayoutParams lp = new LayoutParams(-1, -2);
            lp.topMargin = gap;
            sheet.addView(body, lp);
        }
        if (labels != null && labels.length > 0) {
            Flow br = new Flow(c, gap);
            br.setPadding(0, gap * 2, 0, 0);
            for (int i = 0; i < labels.length; i++) {
                final Runnable a = acts[i];
                TextView b = chip(c, labels[i], colors[i]);
                b.setTextSize(13);
                b.setOnClickListener(v -> { closeSheet(); if (a != null) a.run(); });
                br.addView(b);
            }
            sheet.addView(br);
        }
        sheet.setVisibility(VISIBLE);
        sheet.post(() -> sheet.requestRectangleOnScreen(new android.graphics.Rect(0, 0, sheet.getWidth(), sheet.getHeight()), false));
    }

    private void closeSheet() {
        sheet.removeAllViews();
        sheet.setVisibility(GONE);
    }

    private View statView(JSONObject it, String head) {
        Context c = getContext();
        LinearLayout v = new LinearLayout(c);
        v.setOrientation(VERTICAL);
        if (head != null) {
            TextView h = Ui.text(c, head, 12, Ui.ACCENT);
            h.setTypeface(Typeface.DEFAULT_BOLD);
            h.setPadding(0, Ui.dp(c, 8), 0, Ui.dp(c, 2));
            v.addView(h);
        }
        int q = Math.max(0, Math.min(5, it.optInt("q")));
        LinearLayout r = Ui.row(c);
        r.setGravity(Gravity.CENTER_VERTICAL);
        Bitmap bm = icons.get(it.optInt("id"));
        if (bm != null) {
            ImageView iv = new ImageView(c);
            iv.setImageBitmap(bm);
            LayoutParams lp = new LayoutParams(Ui.dp(c, 44), Ui.dp(c, 44));
            lp.rightMargin = Ui.dp(c, 8);
            r.addView(iv, lp);
        }
        LinearLayout col = new LinearLayout(c);
        col.setOrientation(VERTICAL);
        TextView n = Ui.text(c, it.optString("name"), 13, Q_COLOR[q]);
        n.setTypeface(Typeface.DEFAULT_BOLD);
        col.addView(n);
        JSONArray main = it.optJSONArray("main");
        StringBuilder sb = new StringBuilder(it.optString("quality"));
        if (main != null) sb.append(" · Thần Trang +").append(it.optInt("myth"));
        sb.append(" · ").append(it.optString("fit_name"));
        if (it.optInt("enh") > 0) sb.append(" · +").append(it.optInt("enh"));
        if (it.optInt("refine") > 0) sb.append(" · tinh luyện ").append(it.optInt("refine"));
        col.addView(Ui.text(c, sb.toString(), 11, Ui.DIM));
        r.addView(col, new LayoutParams(0, -2, 1f));
        v.addView(r);
        if (it.optInt("lv") > 0) {                                   // như game: "Yêu cầu : 180"
            TextView lv = Ui.text(c, "Yêu cầu cấp: " + it.optInt("lv"), 12, Ui.DIM);
            lv.setPadding(0, Ui.dp(c, 4), 0, 0);
            v.addView(lv);
        }
        if (main != null) {                                          // chỉ số chính Thần Trang: +x (MAX: y)
            LinearLayout mr = Ui.row(c);
            TextView ml = Ui.text(c, main.optString(0), 13, 0xFFFFFFFF);
            ml.setTypeface(Typeface.DEFAULT_BOLD);
            mr.addView(ml, new LayoutParams(0, -2, 1f));
            TextView mv = Ui.text(c, "+" + main.optInt(1) + "  (MAX: " + main.optInt(2) + ")", 13, 0xFFFFFFFF);
            mv.setTypeface(Typeface.DEFAULT_BOLD);
            mr.addView(mv);
            v.addView(mr);
        }
        JSONArray a = it.optJSONArray("base");
        JSONArray f = it.optJSONArray("aff");
        if (main == null && (a == null || a.length() == 0) && (f == null || f.length() == 0))
            v.addView(Ui.text(c, "Không có chỉ số cộng thêm", 12, Ui.DIM));
        addStats(c, v, a, Ui.TEXT, "");
        addStats(c, v, f, 0xFF7FE0A0, "✦ ");
        JSONObject suit = it.optJSONObject("suit_set");
        if (suit != null) {                                          // đồ bộ: số món đang mặc của bộ, dòng đủ món sáng lên
            int have = 0;
            JSONObject eq = wornOf(unit);
            for (java.util.Iterator<String> k = eq.keys(); k.hasNext(); ) {
                JSONObject w = eq.optJSONObject(k.next());
                JSONObject ws = w == null ? null : w.optJSONObject("suit_set");
                if (ws != null && ws.optInt("id") == suit.optInt("id")) have++;
            }
            TextView sh = Ui.text(c, "[" + suit.optString("name") + "] đồ bộ (" + have + "/" + suit.optInt("max") + ")"
                    + " · " + unitName(unit), 12, 0xFFFFC857);
            sh.setTypeface(Typeface.DEFAULT_BOLD);
            sh.setPadding(0, Ui.dp(c, 8), 0, Ui.dp(c, 2));
            v.addView(sh);
            JSONArray sa = suit.optJSONArray("attrs");
            if (sa != null) for (int i = 0; i < sa.length(); i++) {
                JSONArray p = sa.optJSONArray(i);
                boolean on = have >= p.optInt(0);
                LinearLayout sr = Ui.row(c);
                sr.addView(Ui.text(c, (on ? "✓ " : "   ") + p.optInt(0) + " cái: " + p.optString(1), 12,
                        on ? 0xFF7FE0A0 : 0xFF6B717C), new LayoutParams(0, -2, 1f));
                sr.addView(Ui.text(c, "+" + p.optInt(2), 12, on ? 0xFF7FE0A0 : 0xFF6B717C));
                v.addView(sr);
            }
        }
        return v;
    }

    private static void addStats(Context c, LinearLayout v, JSONArray a, int color, String pre) {
        if (a == null) return;
        for (int i = 0; i < a.length(); i++) {
            JSONArray p = a.optJSONArray(i);
            LinearLayout r = Ui.row(c);
            r.addView(Ui.text(c, pre + p.optString(0), 13, color), new LayoutParams(0, -2, 1f));
            int x = p.optInt(2);
            r.addView(Ui.text(c, (p.optInt(1) >= 0 ? "+" : "") + p.optInt(1) + (x > 0 ? " (+" + x + ")" : ""), 13, color));
            v.addView(r);
        }
    }

    private void detail(JSONObject it, boolean wornTile) {
        Context c = getContext();
        LinearLayout body = new LinearLayout(c);
        body.setOrientation(VERTICAL);
        body.addView(statView(it, null));
        JSONObject cur = wornOf(unit).optJSONObject(String.valueOf(it.optInt("fit")));
        if (!wornTile && cur != null) body.addView(statView(cur, "Đang mặc (" + unitName(unit) + ")"));
        String desc = it.optString("desc");
        if (!desc.isEmpty()) {
            TextView d = Ui.text(c, desc, 11, Ui.DIM);
            d.setPadding(0, Ui.dp(c, 8), 0, 0);
            body.addView(d);
        }
        if (wornTile) { sheet(it.optString("fit_name") + " · " + unitName(unit), body, null, null, null); return; }
        sheet("Món trong túi (ô " + it.optInt("slot") + ")", body, new String[]{"👕 Mặc cho " + unitName(unit)},
                new int[]{Ui.OK}, new Runnable[]{() -> Py.call(x -> {
                    if (!x.optBoolean("ok")) toast(x.optString("error"));
                    else toast("Đã mặc " + it.optString("name"));
                    poll();
                }, "inv_equip", tab, Integer.parseInt(unit), it.optInt("slot"))});
    }

    private void askName(String title, String value, java.util.function.Consumer<String> done) {
        Context c = getContext();
        EditText e = Ui.field(c, "Tên bộ (vd Bộ dame, Bộ thủ)", false);
        e.setText(value);
        e.setSelectAllOnFocus(true);
        sheet(title, e, new String[]{"💾 Lưu", "Huỷ"}, new int[]{Ui.OK, Ui.DIM},
                new Runnable[]{() -> done.accept(e.getText().toString().trim()), null});
        e.requestFocus();
    }

    // ---------- bộ đồ
    private void saveSet() {
        if (data == null) return;
        JSONObject eq = wornOf(unit);
        if (eq.length() == 0) { toast("Chưa thấy đồ đang mặc"); return; }
        JSONArray cur = allSets().optJSONArray(setKey(unit));
        askName("Lưu bộ đồ của " + unitName(unit), "Bộ " + ((cur == null ? 0 : cur.length()) + 1), nm -> {
            try {
                JSONArray items = new JSONArray();
                for (int f = 1; f <= 6; f++) {
                    JSONObject it = eq.optJSONObject(String.valueOf(f));
                    if (it == null) continue;
                    items.put(new JSONObject().put("fit", f).put("id", it.optInt("id")).put("sig", it.optString("sig"))
                            .put("name", it.optString("name")));
                }
                JSONObject all = allSets();
                JSONArray list = all.optJSONArray(setKey(unit));
                if (list == null) list = new JSONArray();
                list.put(new JSONObject().put("name", nm.isEmpty() ? "Bộ " + (list.length() + 1) : nm).put("items", items));
                all.put(setKey(unit), list);
                prefs.edit().putString("inv_sets", all.toString()).apply();
                toast("Đã lưu " + (nm.isEmpty() ? "bộ" : nm));
            } catch (Exception ignored) {}
            shown = "";
            render();
        });
    }

    private void renameSet(int idx) {
        JSONObject all = allSets();
        JSONArray list = all.optJSONArray(setKey(unit));
        if (list == null || idx >= list.length()) return;
        askName("Đổi tên bộ", list.optJSONObject(idx).optString("name"), nm -> {
            try {
                list.optJSONObject(idx).put("name", nm);
                all.put(setKey(unit), list);
                prefs.edit().putString("inv_sets", all.toString()).apply();
            } catch (Exception ignored) {}
            shown = "";
            render();
        });
    }

    private void deleteSet(int idx) {
        JSONObject all = allSets();
        JSONArray list = all.optJSONArray(setKey(unit));
        if (list == null || idx >= list.length()) return;
        sheet("Xoá bộ \"" + list.optJSONObject(idx).optString("name") + "\"?", null, new String[]{"🗑 Xoá", "Huỷ"},
                new int[]{Ui.BAD, Ui.DIM}, new Runnable[]{() -> {
                    list.remove(idx);
                    try { all.put(setKey(unit), list); } catch (Exception ignored) {}
                    prefs.edit().putString("inv_sets", all.toString()).apply();
                    shown = "";
                    render();
                }, null});
    }

    private void applySet(JSONObject s) {
        JSONArray its = s.optJSONArray("items");
        if (its == null || its.length() == 0) return;
        Py.call(x -> {
            if (!x.optBoolean("ok")) toast(x.optString("error"));
            else toast("⚡ Đang thay " + s.optString("name") + " cho " + unitName(unit));
            poll();
        }, "inv_apply", tab, Integer.parseInt(unit), its.toString());
    }
}
