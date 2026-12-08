package com.fen.tsrealm;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Typeface;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.Drawable;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Thẻ "⚔ Đánh trận" của mục Game H5: chọn AUTO thông minh / skill chọn sẵn (nhân vật + 4 pet) / tự đánh của game.
 * Cấu hình gửi vào agent ({@code ai} trong cfg) → TSR_AI.config trong game.
 */
final class H5FightUi {
    private static final String[] MODES = {"auto", "manual", "game"};
    private static final String[] MODE_NAMES = {"🧠 AUTO thông minh", "🎯 Skill chọn sẵn (nhân vật + pet)", "Tự đánh của game"};
    /** Ô chọn skill cho mỗi đơn vị: khoá JSON, nhãn, thẻ skill phù hợp. */
    private static final String[][] SLOTS = {
            {"single", "Đánh đơn (dứt điểm)", "single"},
            {"aoe", "Diện rộng (dọn quái)", "aoe"},
            {"cc", "Khống chế", "cc"},
            {"heal", "Hồi máu", "heal"},
            {"buff", "Buff / khiên", "buff"},
    };

    private final Context c;
    private final SharedPreferences prefs;
    private Spinner mode;
    private CheckBox cRevive, cCleanse, cDispel, cBuffs, cControl, cLog;
    private EditText healHp, healMain, aoeMin;
    private LinearLayout manualBox, unitsBox;
    private TextView unitsMsg;
    private JSONObject manual;            // {key:{single:id,...,aoe_min:n}}
    private final Map<Integer, Drawable> icons = new HashMap<>();

    H5FightUi(Context c, SharedPreferences prefs) {
        this.c = c;
        this.prefs = prefs;
        try { manual = new JSONObject(prefs.getString("manual", "{}")); } catch (Exception e) { manual = new JSONObject(); }
    }

    private TextView label(String s) {
        TextView t = Ui.text(c, s, 13, Ui.DIM);
        t.setPadding(0, Ui.dp(c, 6), 0, Ui.dp(c, 4));
        return t;
    }

    void build(LinearLayout sec) {
        LinearLayout d = Ui.card(c, "⚔ Đánh trận trong phó bản");
        d.addView(Ui.text(c, "AUTO thông minh: hồi sinh > hồi máu > giải khống chế > phá khiên/phản đòn > khống chế > "
                + "buff/khiên > diện rộng khi nhiều quái, đánh đơn dứt điểm khi còn ít quái; ưu tiên quái hồi máu / khống chế, "
                + "đánh khắc hệ. Skill chọn sẵn: mỗi nhân vật / pet dùng skill fen chọn, ô bỏ trống thì tự chọn.", 12, Ui.DIM));
        d.addView(label("Cách đánh"));
        mode = new Spinner(c);
        mode.setBackground(Ui.round(c, Ui.FIELD, 8));
        mode.setAdapter(new ArrayAdapter<>(c, android.R.layout.simple_spinner_dropdown_item, MODE_NAMES));
        mode.setSelection(Math.max(0, java.util.Arrays.asList(MODES).indexOf(prefs.getString("ai_mode", "auto"))));
        d.addView(mode, new LinearLayout.LayoutParams(-1, Ui.dp(c, 44)));

        LinearLayout opts = new LinearLayout(c);
        opts.setOrientation(LinearLayout.VERTICAL);
        cRevive = Ui.check(c, "Hồi sinh đồng đội", prefs.getBoolean("ai_revive", true));
        cCleanse = Ui.check(c, "Giải khống chế cho đồng đội", prefs.getBoolean("ai_cleanse", true));
        cDispel = Ui.check(c, "Phá khiên / phản đòn của quái trước khi đánh", prefs.getBoolean("ai_dispel", true));
        cControl = Ui.check(c, "Khống chế quái mạnh / nhiều quái", prefs.getBoolean("ai_control", true));
        cBuffs = Ui.check(c, "Buff / khiên khi gặp trận khó (boss, đông quái)", prefs.getBoolean("ai_buffs", true));
        for (View v : new View[]{cRevive, cCleanse, cDispel, cControl, cBuffs}) opts.addView(v);
        opts.addView(label("Hồi máu đồng đội khi máu dưới (%)"));
        healHp = Ui.number(c, "45", prefs.getString("ai_heal", "45"));
        opts.addView(healHp);
        opts.addView(label("Hồi máu nhân vật chính khi máu dưới (%)"));
        healMain = Ui.number(c, "55", prefs.getString("ai_heal_main", "55"));
        opts.addView(healMain);
        opts.addView(label("Dùng skill diện rộng khi trúng từ (con quái)"));
        aoeMin = Ui.number(c, "3", prefs.getString("ai_aoe", "3"));
        opts.addView(aoeMin);
        d.addView(opts);

        manualBox = new LinearLayout(c);
        manualBox.setOrientation(LinearLayout.VERTICAL);
        manualBox.addView(label("Chọn skill cho nhân vật và từng pet (cần đăng nhập trong game trước)"));
        LinearLayout r = Ui.row(c);
        Button load = Ui.button(c, "⟳ Tải skill từ game", Ui.ACCENT);
        load.setOnClickListener(v -> loadUnits());
        r.addView(load);
        manualBox.addView(r);
        unitsMsg = Ui.text(c, "", 12, Ui.DIM);
        manualBox.addView(unitsMsg);
        unitsBox = new LinearLayout(c);
        unitsBox.setOrientation(LinearLayout.VERTICAL);
        manualBox.addView(unitsBox);
        d.addView(manualBox);

        cLog = Ui.check(c, "Ghi nhật ký từng lượt đánh", prefs.getBoolean("ai_log", true));
        d.addView(cLog);
        sec.addView(d);

        mode.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(AdapterView<?> p, View v, int pos, long id) {
                opts.setVisibility(pos == 2 ? View.GONE : View.VISIBLE);
                manualBox.setVisibility(pos == 1 ? View.VISIBLE : View.GONE);
            }
            @Override public void onNothingSelected(AdapterView<?> p) {}
        });
        String cached = prefs.getString("units", "");
        if (!cached.isEmpty()) {
            try { showUnits(new JSONObject(cached)); } catch (Exception ignored) {}
        }
    }

    void save(SharedPreferences.Editor e) {
        e.putString("ai_mode", MODES[mode.getSelectedItemPosition()])
                .putBoolean("ai_revive", cRevive.isChecked()).putBoolean("ai_cleanse", cCleanse.isChecked())
                .putBoolean("ai_dispel", cDispel.isChecked()).putBoolean("ai_control", cControl.isChecked())
                .putBoolean("ai_buffs", cBuffs.isChecked()).putBoolean("ai_log", cLog.isChecked())
                .putString("ai_heal", healHp.getText().toString().trim())
                .putString("ai_heal_main", healMain.getText().toString().trim())
                .putString("ai_aoe", aoeMin.getText().toString().trim())
                .putString("manual", manual.toString());
    }

    private static int num(EditText e, int def, int lo, int hi) {
        try { return Math.max(lo, Math.min(hi, Integer.parseInt(e.getText().toString().trim()))); }
        catch (Exception x) { return def; }
    }

    JSONObject config() throws Exception {
        JSONObject a = new JSONObject();
        a.put("mode", MODES[mode.getSelectedItemPosition()]);
        a.put("revive", cRevive.isChecked()).put("cleanse", cCleanse.isChecked()).put("dispel", cDispel.isChecked())
                .put("control", cControl.isChecked()).put("buffs", cBuffs.isChecked()).put("fightLog", cLog.isChecked());
        a.put("heal_hp", num(healHp, 45, 5, 95) / 100.0);
        a.put("heal_main_hp", num(healMain, 55, 5, 95) / 100.0);
        a.put("aoe_min", num(aoeMin, 3, 1, 10));
        JSONObject m = new JSONObject();
        java.util.Iterator<String> it = manual.keys();
        while (it.hasNext()) {
            String k = it.next();
            JSONObject u = manual.optJSONObject(k);
            if (u == null) continue;
            JSONObject o = new JSONObject();
            for (String[] s : SLOTS) if (u.optInt(s[0]) > 0) o.put(s[0], u.optInt(s[0]));
            if (o.length() > 0) {
                if (o.has("aoe")) o.put("aoe_min", u.optInt("aoe_min", num(aoeMin, 3, 1, 10)));
                m.put(k, o);
            }
        }
        a.put("manual", m);
        return a;
    }

    // ------------------------------------------------------------ chọn skill
    private void loadUnits() {
        H5Game g = H5Game.peek();
        if (g == null || !g.running()) { Toast.makeText(c, "Mở game và đăng nhập trước", Toast.LENGTH_LONG).show(); return; }
        unitsMsg.setText("Đang đọc skill trong game…");
        H5Bot.units(c, g, r -> unitsBox.post(() -> {
            try {
                if (!r.startsWith("{")) { unitsMsg.setText("❌ " + r); return; }
                JSONObject o = new JSONObject(r);
                if (o.has("err")) { unitsMsg.setText("❌ " + o.optString("err")); return; }
                prefs.edit().putString("units", r).apply();
                showUnits(o);
            } catch (Exception e) {
                unitsMsg.setText("❌ " + e.getMessage());
            }
        }));
    }

    private static final class Sk {
        final int id; final String name;
        Sk(int id, String name) { this.id = id; this.name = name; }
        @Override public String toString() { return name; }
    }

    private void showUnits(JSONObject o) {
        unitsBox.removeAllViews();
        JSONArray us = o.optJSONArray("units");
        if (us == null || us.length() == 0) { unitsMsg.setText("Không đọc được nhân vật / pet"); return; }
        unitsMsg.setText("Ô để \"Tự chọn\" thì AUTO thông minh tự quyết cho ô đó.");
        for (int i = 0; i < us.length(); i++) {
            JSONObject u = us.optJSONObject(i);
            if (u == null) continue;
            final String key = u.optString("key");
            TextView name = Ui.text(c, (i == 0 ? "👤 " : "🐾 ") + u.optString("name"), 14, Ui.TEXT);
            name.setTypeface(Typeface.DEFAULT_BOLD);
            name.setPadding(0, Ui.dp(c, 10), 0, Ui.dp(c, 2));
            unitsBox.addView(name);
            JSONArray sk = u.optJSONArray("skills");
            JSONObject pick = manual.optJSONObject(key);
            for (String[] slot : SLOTS) {
                List<Sk> items = new ArrayList<>();
                items.add(new Sk(0, "— Tự chọn —"));
                int sel = 0;
                if (sk != null) for (int j = 0; j < sk.length(); j++) {
                    JSONObject s = sk.optJSONObject(j);
                    if (s == null || !("," + s.optString("tags") + ",").contains("," + slot[2] + ",")) continue;
                    items.add(new Sk(s.optInt("id"), s.optString("name") + "  Lv" + s.optInt("lv") + " · " + s.optInt("sp") + " SP"));
                    if (pick != null && pick.optInt(slot[0]) == s.optInt("id")) sel = items.size() - 1;
                }
                if (items.size() == 1) continue;           // đơn vị không có skill loại này
                LinearLayout row = Ui.row(c);
                TextView l = Ui.text(c, slot[1], 12, Ui.DIM);
                row.addView(l, new LinearLayout.LayoutParams(Ui.dp(c, 110), -2));
                Spinner sp = new Spinner(c);
                sp.setBackground(Ui.round(c, Ui.FIELD, 8));
                sp.setAdapter(adapter(items));
                sp.setSelection(sel);
                final String slotKey = slot[0];
                sp.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
                    @Override public void onItemSelected(AdapterView<?> p, View v, int pos, long id) {
                        setPick(key, slotKey, items.get(pos).id);
                    }
                    @Override public void onNothingSelected(AdapterView<?> p) {}
                });
                row.addView(sp, new LinearLayout.LayoutParams(0, Ui.dp(c, 44), 1f));
                unitsBox.addView(row);
            }
        }
    }

    private void setPick(String key, String slot, int id) {
        try {
            JSONObject u = manual.optJSONObject(key);
            if (u == null) { u = new JSONObject(); manual.put(key, u); }
            if (id > 0) u.put(slot, id); else u.remove(slot);
            prefs.edit().putString("manual", manual.toString()).apply();
        } catch (Exception ignored) {}
    }

    private ArrayAdapter<Sk> adapter(List<Sk> items) {
        return new ArrayAdapter<Sk>(c, android.R.layout.simple_spinner_dropdown_item, items) {
            @Override public View getView(int pos, View v, ViewGroup parent) { return deco(super.getView(pos, v, parent), pos); }
            @Override public View getDropDownView(int pos, View v, ViewGroup parent) { return deco(super.getDropDownView(pos, v, parent), pos); }
            private View deco(View v, int pos) {
                if (v instanceof TextView) {
                    TextView t = (TextView) v;
                    t.setTextSize(13);
                    Drawable d = icon(getItem(pos).id);
                    t.setCompoundDrawablesRelative(d, null, null, null);
                    t.setCompoundDrawablePadding(Ui.dp(c, 8));
                }
                return v;
            }
        };
    }

    private Drawable icon(int id) {
        if (id <= 0) return null;
        if (icons.containsKey(id)) return icons.get(id);
        Drawable d = null;
        try (InputStream in = c.getAssets().open("skill_icons/" + id + ".png")) {
            Bitmap b = BitmapFactory.decodeStream(in);
            if (b != null) {
                d = new BitmapDrawable(c.getResources(), b);
                int s = Ui.dp(c, 28);
                d.setBounds(0, 0, s, s);
            }
        } catch (Exception ignored) {}
        icons.put(id, d);
        return d;
    }
}
