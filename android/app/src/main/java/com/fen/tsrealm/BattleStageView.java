package com.fen.tsrealm;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.os.SystemClock;
import android.text.TextPaint;
import android.text.TextUtils;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Sân đấu: diễn lại trận trực tiếp từ realm.battle_stage (chỉ xem, không gửi gì lên server).
 * Mọi hình đều tự vẽ bằng Canvas, không dùng hình của game.
 */
class BattleStageView extends View {
    private static final int[] EL = {0xFFB9BEC8, 0xFFC79A4B, 0xFF4AA3F0, 0xFFEF6A4A, 0xFF55C38A, 0xFFB388F0};
    private static final int HP_C = 0xFF3CC47C, HP_LOW = 0xFFEF5B5B, SP_C = 0xFF4C8DFF, TRACK = 0xFF0C0E12;
    private static final long ACT_MS = 1100, FAST_MS = 320;

    private static final class Unit {
        int row, col, el, lv;
        String kind = "npc", name = "";
        boolean mine, dead, fly;
        long hpm, spm, hp, sp;          // giá trị thật mới nhất
        float showHp, showSp;           // giá trị đang vẽ (trượt dần)
        final List<String[]> badges = new ArrayList<>();
        long hitAt, healAt, deadAt, reviveAt, missAt;
        int hitColor;
        float x, y;
    }

    private static final class FloatText {
        int key; String text; int color; long at; float dx; boolean big;
    }

    private final Map<Integer, Unit> units = new HashMap<>();
    private final ArrayDeque<JSONObject> queue = new ArrayDeque<>();
    private final List<FloatText> floats = new ArrayList<>();
    private final TextPaint tp = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pt = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rf = new RectF();
    private final Path path = new Path();
    private final float d;
    private JSONObject act;             // hành động đang diễn
    private long actAt, actMs, lastDraw;
    private boolean actHit, active, allyTop;
    private int turn, gen = -1, terrain;
    private long seq;
    private String mapName = "", banner = "";
    private long bannerAt;
    private JSONArray pending;          // danh sách ô mới nhất, áp vào khi diễn xong
    private static final Locale VI = new Locale("vi", "VN");

    BattleStageView(Context c) {
        super(c);
        d = getResources().getDisplayMetrics().density;
        setContentDescription("Sân đấu");
    }

    long since() { return seq; }

    boolean hasBattle() { return !units.isEmpty(); }

    void clear() {
        units.clear(); queue.clear(); floats.clear();
        act = null; pending = null; seq = 0; gen = -1; turn = 0; active = false; banner = "";
        invalidate();
    }

    // ---------- dữ liệu ----------
    void feed(JSONObject o) {
        if (o == null || !o.optBoolean("ok")) return;
        long s = o.optLong("seq");
        if (s < seq) { clear(); }                      // đăng nhập lại: đánh số lại từ đầu
        boolean first = seq == 0 && units.isEmpty();
        int g = o.optInt("gen");
        active = o.optBoolean("active");
        mapName = o.optString("mapname", "");
        terrain = o.optInt("terrain");
        JSONArray ar = o.optJSONArray("ally");
        allyTop = ar != null && ar.length() > 0 && ar.optInt(0) == 0;
        JSONArray us = o.optJSONArray("units"), ev = o.optJSONArray("events");
        if (first || g != gen) {                       // trận mới / vừa mở tab: dựng sân, bỏ phần đã qua
            boolean newFight = g != gen;
            gen = g;
            queue.clear(); floats.clear(); act = null;
            if (us != null && us.length() > 0) { units.clear(); sync(us, true); }
            turn = o.optInt("turn");
            if (newFight && active) say("⚔ Vào trận");
        }
        if (ev != null) for (int i = 0; i < ev.length(); i++) {
            JSONObject e = ev.optJSONObject(i);
            if (e != null && !(first && i < ev.length() - 6) && !"start".equals(e.optString("k"))) queue.add(e);
        }
        seq = s;
        pending = us;
        if (queue.isEmpty() && act == null) applyPending(false);
        postInvalidateOnAnimation();
    }

    private static int key(int row, int col) { return row * 10 + col; }

    private static int key(JSONArray p) { return p == null ? -1 : key(p.optInt(0), p.optInt(1)); }

    private void applyPending(boolean snap) {
        JSONArray us = pending;
        pending = null;
        if (us == null) return;
        if (us.length() == 0) return;                  // hết trận server xoá ô: giữ hình cuối để xem kết quả
        if (!active && us.length() < units.size()) return;
        sync(us, snap);
    }

    private void sync(JSONArray us, boolean snap) {
        long now = SystemClock.uptimeMillis();
        java.util.HashSet<Integer> seen = new java.util.HashSet<>();
        for (int i = 0; i < us.length(); i++) {
            JSONObject o = us.optJSONObject(i);
            if (o == null) continue;
            int k = key(o.optInt("row"), o.optInt("col"));
            seen.add(k);
            Unit u = units.get(k);
            boolean fresh = u == null || !u.name.equals(o.optString("name")) || u.hpm != o.optLong("hpm");
            if (fresh) { u = new Unit(); units.put(k, u); }
            u.row = o.optInt("row"); u.col = o.optInt("col"); u.el = o.optInt("el"); u.lv = o.optInt("lv");
            u.kind = o.optString("kind", "npc"); u.name = o.optString("name", ""); u.mine = o.optBoolean("mine");
            u.hpm = o.optLong("hpm"); u.spm = o.optLong("spm");
            long sp = o.optLong("sp");
            if (!fresh && sp < u.sp) addFloat(k, "-" + n(u.sp - sp) + " SP", SP_C, false);
            u.hp = o.optLong("hp"); u.sp = sp;
            boolean dead = o.optBoolean("dead");
            if (dead && !u.dead) u.deadAt = now;
            if (!dead && u.dead) u.reviveAt = now;
            u.dead = dead; u.fly = o.optBoolean("fly");
            if (fresh || snap) { u.showHp = u.hp; u.showSp = u.sp; }
            u.badges.clear();
            JSONArray st = o.optJSONArray("st");
            if (st != null) for (int j = 0; j < st.length(); j++) {
                JSONObject b = st.optJSONObject(j);
                if (b != null) u.badges.add(new String[]{b.optString("b"), b.optString("n")});
            }
        }
        for (Iterator<Integer> it = units.keySet().iterator(); it.hasNext(); ) if (!seen.contains(it.next())) it.remove();
    }

    private void say(String s) { banner = s; bannerAt = SystemClock.uptimeMillis(); }

    private static String n(long v) { return String.format(VI, "%,d", v); }

    private void addFloat(int k, String text, int color, boolean big) {
        FloatText f = new FloatText();
        f.key = k; f.text = text; f.color = color; f.big = big; f.at = SystemClock.uptimeMillis();
        int same = 0;
        for (FloatText o : floats) if (o.key == k && f.at - o.at < 350) same++;
        f.dx = same;
        floats.add(f);
        if (floats.size() > 60) floats.remove(0);
    }

    private void nextAction(long now) {
        while (act == null && !queue.isEmpty()) {
            JSONObject e = queue.poll();
            switch (e.optString("k")) {
                case "turn":
                    turn = e.optInt("turn");
                    say("Lượt " + turn);
                    break;
                case "end":
                    say(e.optBoolean("win") ? "🏆 Thắng" : "Hết trận");
                    break;
                case "spawn":
                    say("Quân tiếp viện: " + e.optString("name"));
                    break;
                case "flyout": {
                    Unit u = units.get(key(e.optJSONArray("pos")));
                    if (u != null) { u.fly = true; u.dead = true; u.deadAt = now; }
                    addFloat(key(e.optJSONArray("pos")), "Bị đánh bay", 0xFFF2B33D, false);
                    break;
                }
                case "act":
                    act = e;
                    actAt = now;
                    actHit = false;
                    boolean tick = e.optInt("sid") == 20003;
                    actMs = tick ? FAST_MS : (queue.size() > 4 ? ACT_MS / 2 : ACT_MS);   // dồn thì diễn nhanh
                    if (queue.size() > 24) actMs = 120;
                    break;
                default:
            }
        }
        if (act == null && pending != null) applyPending(false);
    }

    private void landHits(long now) {
        JSONArray hits = act.optJSONArray("hits");
        int el = act.optInt("el");
        if (hits == null) return;
        for (int i = 0; i < hits.length(); i++) {
            JSONObject h = hits.optJSONObject(i);
            if (h == null) continue;
            int k = key(h.optJSONArray("pos"));
            Unit u = units.get(k);
            if (u == null) continue;
            long dhp = h.optLong("dhp"), dsp = h.optLong("dsp");
            if (h.optBoolean("miss")) { u.missAt = now; addFloat(k, "Trượt", 0xFFB9BEC8, false); continue; }
            if (dhp < 0) { u.hitAt = now; u.hitColor = EL[Math.max(0, Math.min(5, el))]; addFloat(k, "-" + n(-dhp), 0xFFFF6B5E, -dhp >= 5000); }
            else if (dhp > 0) { u.healAt = now; addFloat(k, "+" + n(dhp), HP_C, false); }
            else if (dsp == 0) { u.hitAt = now; u.hitColor = EL[Math.max(0, Math.min(5, el))]; }
            if (dsp < 0) addFloat(k, "-" + n(-dsp) + " SP", SP_C, false);
            else if (dsp > 0) addFloat(k, "+" + n(dsp) + " SP", SP_C, false);
            if (dhp != 0) {
                u.hp = h.optLong("hp");
                boolean dead = u.hp <= 0;
                if (dead && !u.dead) u.deadAt = now;
                if (!dead && u.dead) u.reviveAt = now;
                u.dead = dead;
            }
            if (dsp != 0) u.sp = h.optLong("sp");
        }
    }

    // ---------- vẽ ----------
    @Override
    protected void onMeasure(int w, int h) {
        int width = MeasureSpec.getSize(w);
        setMeasuredDimension(width, (int) Math.max(430 * d, Math.min(width * 1.45f, 620 * d)));
    }

    private void text(Canvas c, String s, float x, float y, float sp, int color, Paint.Align al, boolean bold) {
        tp.setTextSize(sp * getResources().getDisplayMetrics().scaledDensity);
        tp.setColor(color);
        tp.setTextAlign(al);
        tp.setTypeface(bold ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
        c.drawText(s, x, y, tp);
    }

    private static int alpha(int color, float a) {
        return (color & 0x00FFFFFF) | (Math.round(255 * Math.max(0, Math.min(1, a))) << 24);
    }

    @Override
    protected void onDraw(Canvas c) {
        long now = SystemClock.uptimeMillis();
        float dt = lastDraw == 0 ? 16 : Math.min(60, now - lastDraw);
        lastDraw = now;
        float W = getWidth(), H = getHeight();
        drawField(c, W, H);
        if (units.isEmpty()) {
            text(c, "Chưa có trận nào", W / 2, H / 2, 15, Ui.DIM, Paint.Align.CENTER, true);
            text(c, "Vào trận là sân đấu tự hiện", W / 2, H / 2 + 22 * d, 12, Ui.DIM, Paint.Align.CENTER, false);
            return;
        }
        nextAction(now);
        layoutUnits(W, H);
        float p = act == null ? 0 : Math.min(1f, (now - actAt) / (float) actMs);
        if (act != null && !actHit && p >= .5f) { landHits(now); actHit = true; }
        boolean moving = act != null || !queue.isEmpty() || pending != null;
        if (act != null) drawUnderEffect(c, p, W);
        for (int r = 0; r < 4; r++) for (Unit u : units.values()) if (u.row == r) {
            float k = Math.min(1f, dt / 220f);
            float ph = u.showHp, ps = u.showSp;
            u.showHp += (u.hp - u.showHp) * k;
            u.showSp += (u.sp - u.showSp) * k;
            if (Math.abs(u.hp - u.showHp) < 1) u.showHp = u.hp;
            if (Math.abs(u.sp - u.showSp) < 1) u.showSp = u.sp;
            moving |= ph != u.showHp || ps != u.showSp || now - u.hitAt < 400 || now - u.healAt < 700
                    || now - u.deadAt < 500 || now - u.reviveAt < 700 || now - u.missAt < 400;
            drawUnit(c, u, now, p);
        }
        if (act != null) drawEffect(c, p, W, H);
        for (Iterator<FloatText> it = floats.iterator(); it.hasNext(); ) {
            FloatText f = it.next();
            float t = (now - f.at) / 1300f;
            Unit u = units.get(f.key);
            if (t >= 1 || u == null) { it.remove(); continue; }
            moving = true;
            float a = t < .7f ? 1 : (1 - t) / .3f, sz = (f.big ? 17 : 13) * (t < .12f ? .7f + t * 2.5f : 1f);
            float x = u.x, y = u.y - 26 * d - t * 26 * d - f.dx * 14 * d;
            text(c, f.text, x + d, y + d, sz, alpha(0xFF000000, a * .8f), Paint.Align.CENTER, true);
            text(c, f.text, x, y, sz, alpha(f.color, a), Paint.Align.CENTER, true);
        }
        drawHud(c, W, H, now);
        if (now - bannerAt < 1500) moving = true;
        if (act != null && p >= 1f) { act = null; moving = true; }
        if (moving && isShown()) postInvalidateOnAnimation();
        else if (isShown()) postInvalidateDelayed(90);       // nhịp thở + icon trạng thái
    }

    private void drawField(Canvas c, float W, float H) {
        int[][] sky = {{0xFF1B2A3A, 0xFF22302A}, {0xFF2A2433, 0xFF2D2A22}, {0xFF1A2B33, 0xFF203033}, {0xFF31251F, 0xFF2B2522}};
        int[] s = sky[Math.abs(terrain) % sky.length];
        pt.setShader(new LinearGradient(0, 0, 0, H, s[0], s[1], Shader.TileMode.CLAMP));
        pt.setStyle(Paint.Style.FILL);
        rf.set(0, 0, W, H);
        c.drawRoundRect(rf, 12 * d, 12 * d, pt);
        pt.setShader(null);
        pt.setColor(0x14FFFFFF);
        pt.setStyle(Paint.Style.STROKE);
        pt.setStrokeWidth(d);
        for (int i = 1; i < 5; i++) c.drawLine(W * i / 5f, 34 * d, W * i / 5f, H - 34 * d, pt);
        pt.setColor(0x33FFFFFF);
        c.drawLine(12 * d, H / 2, W - 12 * d, H / 2, pt);
        pt.setStyle(Paint.Style.FILL);
    }

    /** Địch trên, ta dưới; hàng trước của mỗi phe sát vạch giữa. */
    private void layoutUnits(float W, float H) {
        float top = 34 * d, usable = H - 40 * d, step = usable / 4f;
        for (Unit u : units.values()) {
            int vis = allyTop ? 3 - u.row : u.row;
            u.x = W * (u.col + .5f) / 5f;
            u.y = top + step * (vis + .42f);
        }
    }

    private static float ease(float t) { return t * t * (3 - 2 * t); }

    private void drawUnit(Canvas c, Unit u, long now, float p) {
        float x = u.x, y = u.y;
        boolean isSrc = act != null && key(act.optJSONArray("src")) == key(u.row, u.col);
        boolean foeSide = (u.row < 2) != allyTop;
        float dir = foeSide ? 1 : -1;
        if (isSrc) {                                             // người ra đòn nhích về phía địch rồi lui
            float k = p < .5f ? ease(p * 2) : ease((1 - p) * 2);
            y += dir * 14 * d * k;
        } else if (!u.dead) y += (float) Math.sin(now / 480.0 + u.col * 1.3 + u.row) * 1.2f * d;
        if (now - u.hitAt < 400) x += (float) Math.sin((now - u.hitAt) / 22.0) * 4 * d * (1 - (now - u.hitAt) / 400f);
        if (now - u.missAt < 400) x += 9 * d * (float) Math.sin(Math.PI * (now - u.missAt) / 400f);
        float fade = 1;
        if (u.dead) fade = u.fly ? Math.max(.12f, 1 - (now - u.deadAt) / 500f) : .38f;
        boolean hidden = has(u, "stealth");
        if (hidden && !u.dead) fade *= .5f;
        int col = EL[Math.max(0, Math.min(5, u.el))];
        // bóng
        pt.setColor(alpha(0xFF000000, .35f * fade));
        rf.set(x - 15 * d, y + 15 * d, x + 15 * d, y + 21 * d);
        c.drawOval(rf, pt);
        if (u.mine && !u.dead) {
            pt.setStyle(Paint.Style.STROKE); pt.setStrokeWidth(1.6f * d); pt.setColor(alpha(0xFFFFE08A, .9f));
            rf.set(x - 18 * d, y + 13 * d, x + 18 * d, y + 23 * d);
            c.drawOval(rf, pt);
            pt.setStyle(Paint.Style.FILL);
        }
        c.save();
        if (u.dead && !u.fly) c.rotate(Math.min(82, (now - u.deadAt) / 6f), x, y + 14 * d);
        drawBody(c, u, x, y, col, fade, dir);
        c.restore();
        if (now - u.hitAt < 260) {
            pt.setColor(alpha(u.hitColor, .55f * (1 - (now - u.hitAt) / 260f)));
            c.drawCircle(x, y, 20 * d, pt);
        }
        if (now - u.healAt < 700 || now - u.reviveAt < 700) {
            long since = Math.min(now - u.healAt, now - u.reviveAt);
            float t = since / 700f;
            pt.setStyle(Paint.Style.STROKE); pt.setStrokeWidth(2 * d); pt.setColor(alpha(HP_C, 1 - t));
            c.drawCircle(x, y, (10 + 18 * t) * d, pt);
            pt.setStyle(Paint.Style.FILL);
        }
        drawStatus(c, u, x, y, now);
        drawBars(c, u);
    }

    private void drawBody(Canvas c, Unit u, float x, float y, int col, float a, float dir) {
        int dark = 0xFF000000 | ((col >> 16 & 255) * 6 / 10 << 16) | ((col >> 8 & 255) * 6 / 10 << 8) | ((col & 255) * 6 / 10);
        boolean player = "player".equals(u.kind), npc = "npc".equals(u.kind);
        if (player) {                                            // áo choàng
            path.reset();
            path.moveTo(x - 6 * d, y - 6 * d); path.lineTo(x + 6 * d, y - 6 * d);
            path.lineTo(x + 13 * d, y + 17 * d); path.lineTo(x - 13 * d, y + 17 * d); path.close();
            pt.setColor(alpha(dark, a)); c.drawPath(path, pt);
        }
        pt.setColor(alpha(col, a));                              // thân
        rf.set(x - 8 * d, y - 5 * d, x + 8 * d, y + 16 * d);
        c.drawRoundRect(rf, 5 * d, 5 * d, pt);
        pt.setColor(alpha(dark, a));                             // đai
        c.drawRect(x - 8 * d, y + 5 * d, x + 8 * d, y + 8 * d, pt);
        pt.setColor(alpha(npc ? 0xFFD8C2A8 : 0xFFF0D3B5, a));    // đầu
        c.drawCircle(x, y - 11 * d, 7.5f * d, pt);
        pt.setColor(alpha(npc ? 0xFF3A2F38 : 0xFF2B2320, a));
        if (npc) {                                               // sừng
            for (int s = -1; s <= 1; s += 2) {
                path.reset();
                path.moveTo(x + s * 3 * d, y - 17 * d); path.lineTo(x + s * 9 * d, y - 23 * d); path.lineTo(x + s * 7 * d, y - 14 * d);
                path.close(); c.drawPath(path, pt);
            }
        } else {
            rf.set(x - 7.5f * d, y - 19 * d, x + 7.5f * d, y - 9 * d);
            c.drawArc(rf, 180, 180, true, pt);                   // tóc / mũ
            if (player) { pt.setColor(alpha(0xFFFFE08A, a)); c.drawRect(x - 7 * d, y - 15 * d, x + 7 * d, y - 13 * d, pt); }
            else { pt.setColor(alpha(col, a)); c.drawCircle(x, y - 20 * d, 2.6f * d, pt); }
        }
        pt.setStrokeWidth(2.2f * d); pt.setColor(alpha(0xFFDDE2EA, a));  // vũ khí
        pt.setStrokeCap(Paint.Cap.ROUND);
        c.drawLine(x + 10 * d, y + 8 * d, x + 14 * d, y + (dir > 0 ? 24 : -16) * d, pt);
    }

    private static boolean has(Unit u, String b) {
        for (String[] s : u.badges) if (s[0].equals(b)) return true;
        return false;
    }

    private void drawStatus(Canvas c, Unit u, float x, float y, long now) {
        if (u.dead) return;
        pt.setStyle(Paint.Style.STROKE);
        if (has(u, "freeze")) {                                  // khối băng
            pt.setStyle(Paint.Style.FILL); pt.setColor(0x667FD3FF);
            rf.set(x - 15 * d, y - 21 * d, x + 15 * d, y + 19 * d);
            c.drawRoundRect(rf, 5 * d, 5 * d, pt);
            pt.setStyle(Paint.Style.STROKE); pt.setStrokeWidth(1.5f * d); pt.setColor(0xCCBFE9FF);
            c.drawRoundRect(rf, 5 * d, 5 * d, pt);
            c.drawLine(x - 9 * d, y - 12 * d, x - 2 * d, y + 2 * d, pt);
        }
        if (has(u, "lock")) {                                    // dây trói
            pt.setStrokeWidth(2.4f * d); pt.setColor(0xFF7CBF5A);
            for (int i = 0; i < 3; i++) { rf.set(x - 12 * d, y - 4 * d + i * 6 * d, x + 12 * d, y + 3 * d + i * 6 * d); c.drawOval(rf, pt); }
        }
        if (has(u, "barrier")) { pt.setStrokeWidth(2 * d); pt.setColor(0xAAFFE08A); c.drawCircle(x, y - 1 * d, 24 * d, pt); }
        if (has(u, "mirror") || has(u, "reflect")) {
            pt.setStrokeWidth(2 * d); pt.setColor(has(u, "reflect") ? 0xAAFF8A5E : 0xAABFA8FF);
            rf.set(x - 22 * d, y - 25 * d, x + 22 * d, y + 22 * d);
            float a0 = (now / 12f) % 360;
            for (int i = 0; i < 3; i++) c.drawArc(rf, a0 + i * 120, 70, false, pt);
        }
        if (has(u, "chaos") || has(u, "sleep")) {
            pt.setStyle(Paint.Style.FILL);
            for (int i = 0; i < 3; i++) {
                double an = now / 300.0 + i * 2.1;
                pt.setColor(has(u, "sleep") ? 0xFFBFD4FF : 0xFFFFD34D);
                c.drawCircle(x + (float) Math.cos(an) * 11 * d, y - 22 * d + (float) Math.sin(an) * 3 * d, 2.2f * d, pt);
            }
        }
        pt.setStyle(Paint.Style.FILL);
        int i = 0;
        for (String[] b : u.badges) {                            // chấm icon + chữ cái
            if (i >= 4) break;
            float bx = x - 20 * d + i * 13 * d, by = y - 33 * d;
            pt.setColor(badgeColor(b[0]));
            c.drawCircle(bx, by, 5.5f * d, pt);
            text(c, badgeLetter(b[0]), bx, by + 3 * d, 8, 0xFF101216, Paint.Align.CENTER, true);
            i++;
        }
    }

    private static int badgeColor(String b) {
        switch (b) {
            case "freeze": return 0xFF7FD3FF;
            case "lock": return 0xFF7CBF5A;
            case "chaos": return 0xFFFFD34D;
            case "sleep": return 0xFFBFD4FF;
            case "poison": return 0xFFB07BE0;
            case "miss": case "debuff": case "soft": return 0xFFD08A7A;
            case "barrier": return 0xFFFFE08A;
            case "mirror": return 0xFFBFA8FF;
            case "reflect": return 0xFFFF8A5E;
            case "stealth": return 0xFF9AA0AA;
            default: return 0xFF8FD3A8;
        }
    }

    static String badgeLetter(String b) {
        switch (b) {
            case "freeze": return "Đ";
            case "lock": return "T";
            case "chaos": return "H";
            case "sleep": return "N";
            case "poison": return "X";
            case "miss": case "debuff": case "soft": return "↓";
            case "barrier": return "K";
            case "mirror": return "L";
            case "reflect": return "P";
            case "stealth": return "A";
            default: return "↑";
        }
    }

    private void drawBars(Canvas c, Unit u) {
        float w = Math.min(58 * d, getWidth() / 5f - 8 * d), x0 = u.x - w / 2, y = u.y + 25 * d;
        float f = u.hpm <= 0 ? 0 : Math.max(0, Math.min(1, u.showHp / u.hpm));
        pt.setColor(TRACK);
        rf.set(x0, y, x0 + w, y + 6 * d); c.drawRoundRect(rf, 3 * d, 3 * d, pt);
        pt.setColor(f < .3f ? HP_LOW : HP_C);
        rf.set(x0, y, x0 + w * f, y + 6 * d); if (f > 0) c.drawRoundRect(rf, 3 * d, 3 * d, pt);
        float g = u.spm <= 0 ? 0 : Math.max(0, Math.min(1, u.showSp / u.spm));
        pt.setColor(TRACK);
        rf.set(x0, y + 7 * d, x0 + w, y + 10 * d); c.drawRoundRect(rf, 1.5f * d, 1.5f * d, pt);
        pt.setColor(SP_C);
        rf.set(x0, y + 7 * d, x0 + w * g, y + 10 * d); if (g > 0) c.drawRoundRect(rf, 1.5f * d, 1.5f * d, pt);
        text(c, n(Math.round(u.showHp)), u.x, y + 19 * d, 9, u.dead ? Ui.DIM : Ui.TEXT, Paint.Align.CENTER, false);
        tp.setTextSize(10 * getResources().getDisplayMetrics().scaledDensity);
        tp.setTypeface(u.mine ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
        String nm = TextUtils.ellipsize(u.name, tp, getWidth() / 5f - 4 * d, TextUtils.TruncateAt.END).toString();
        text(c, nm, u.x, y + 31 * d, 10, u.mine ? 0xFFFFE08A : (u.dead ? Ui.DIM : 0xFFC9CED6), Paint.Align.CENTER, u.mine);
    }

    private Unit src() { return act == null ? null : units.get(key(act.optJSONArray("src"))); }

    private void drawUnderEffect(Canvas c, float p, float W) {
        JSONArray hits = act.optJSONArray("hits");
        if (hits == null || hits.length() < 4) return;           // skill nhiều mục tiêu: quét sáng từng ô
        int col = EL[Math.max(0, Math.min(5, act.optInt("el")))];
        for (int i = 0; i < hits.length(); i++) {
            Unit u = units.get(key(hits.optJSONObject(i).optJSONArray("pos")));
            if (u == null) continue;
            float t = Math.max(0, Math.min(1, (p - .25f - u.col * .04f) / .4f));
            if (t <= 0 || t >= 1) continue;
            pt.setColor(alpha(col, .28f * (1 - t)));
            c.drawCircle(u.x, u.y, (14 + 26 * t) * d, pt);
        }
    }

    private void drawEffect(Canvas c, float p, float W, float H) {
        Unit s = src();
        int el = Math.max(0, Math.min(5, act.optInt("el"))), col = EL[el];
        JSONArray hits = act.optJSONArray("hits");
        if (s == null || hits == null || act.optInt("sid") == 20003) return;
        for (int i = 0; i < hits.length(); i++) {
            JSONObject h = hits.optJSONObject(i);
            Unit u = h == null ? null : units.get(key(h.optJSONArray("pos")));
            if (u == null) continue;
            if (u != s && p < .55f) {                            // tia bay từ người đánh tới mục tiêu
                float t = ease(Math.min(1, p / .5f));
                float hx = s.x + (u.x - s.x) * t, hy = s.y + (u.y - s.y) * t;
                float bx = s.x + (u.x - s.x) * Math.max(0, t - .25f), by = s.y + (u.y - s.y) * Math.max(0, t - .25f);
                pt.setStyle(Paint.Style.STROKE); pt.setStrokeCap(Paint.Cap.ROUND);
                pt.setStrokeWidth(6 * d); pt.setColor(alpha(col, .3f)); c.drawLine(bx, by, hx, hy, pt);
                pt.setStrokeWidth(2.4f * d); pt.setColor(alpha(0xFFFFFFFF, .9f)); c.drawLine(bx, by, hx, hy, pt);
                pt.setStyle(Paint.Style.FILL); pt.setColor(col); c.drawCircle(hx, hy, 4.5f * d, pt);
            }
            float t = (p - .48f) / .5f;
            if (t > 0 && t < 1 && !h.optBoolean("miss")) burst(c, u.x, u.y, el, col, t, h.optLong("dhp") > 0);
        }
        // tên skill trên đầu người đánh
        float a = p < .12f ? p / .12f : (p > .85f ? (1 - p) / .15f : 1);
        String nm = act.optString("name");
        tp.setTextSize(12 * getResources().getDisplayMetrics().scaledDensity);
        tp.setTypeface(Typeface.DEFAULT_BOLD);
        float tw = tp.measureText(nm) + 16 * d, cx = Math.max(tw / 2 + 4 * d, Math.min(W - tw / 2 - 4 * d, s.x));
        float ty = Math.max(50 * d, s.y - 44 * d);
        pt.setStyle(Paint.Style.FILL); pt.setColor(alpha(0xFF101216, .85f * a));
        rf.set(cx - tw / 2, ty - 14 * d, cx + tw / 2, ty + 6 * d);
        c.drawRoundRect(rf, 8 * d, 8 * d, pt);
        text(c, nm, cx, ty, 12, alpha(col, a), Paint.Align.CENTER, true);
    }

    /** Hiệu ứng trúng đòn theo hệ: đá, băng, lửa, gió; hồi máu thì dấu cộng. */
    private void burst(Canvas c, float x, float y, int el, int col, float t, boolean heal) {
        float a = 1 - t;
        pt.setStyle(Paint.Style.FILL); pt.setColor(alpha(heal ? HP_C : col, a));
        pt.setStrokeCap(Paint.Cap.ROUND);
        for (int i = 0; i < 8; i++) {
            double an = i * Math.PI / 4 + el;
            float r = (6 + 22 * t) * d, px = x + (float) Math.cos(an) * r, py = y + (float) Math.sin(an) * r;
            if (heal) {
                float q = y - (6 + 26 * t) * d;
                if (i < 3) { float hx = x + (i - 1) * 12 * d; c.drawRect(hx - 4 * d, q - 1.2f * d, hx + 4 * d, q + 1.2f * d, pt); c.drawRect(hx - 1.2f * d, q - 4 * d, hx + 1.2f * d, q + 4 * d, pt); }
            } else if (el == 1) {
                c.drawRect(px - 3 * d, py - 3 * d, px + 3 * d, py + 3 * d, pt);
            } else if (el == 2) {
                path.reset(); path.moveTo(px, py - 6 * d); path.lineTo(px + 3 * d, py); path.lineTo(px, py + 6 * d); path.lineTo(px - 3 * d, py); path.close();
                c.drawPath(path, pt);
            } else if (el == 3) {
                path.reset(); path.moveTo(px, py - 8 * d * a); path.quadTo(px + 6 * d, py, px, py + 4 * d); path.quadTo(px - 6 * d, py, px, py - 8 * d * a); path.close();
                c.drawPath(path, pt);
            } else if (el == 4) {
                pt.setStyle(Paint.Style.STROKE); pt.setStrokeWidth(2 * d);
                rf.set(x - r, y - r * .6f, x + r, y + r * .6f);
                if (i < 3) c.drawArc(rf, i * 120 + t * 360, 70, false, pt);
                pt.setStyle(Paint.Style.FILL);
            } else {
                pt.setStrokeWidth(2 * d);
                c.drawLine(x + (px - x) * .5f, y + (py - y) * .5f, px, py, pt);
            }
        }
    }

    private void drawHud(Canvas c, float W, float H, long now) {
        pt.setStyle(Paint.Style.FILL); pt.setColor(0x99101216);
        rf.set(8 * d, 6 * d, W - 8 * d, 28 * d); c.drawRoundRect(rf, 8 * d, 8 * d, pt);
        text(c, (active ? "⚔ Lượt " + Math.max(1, turn) : "Hết trận"), 16 * d, 22 * d, 13, active ? Ui.OK : Ui.DIM, Paint.Align.LEFT, true);
        text(c, mapName.isEmpty() ? "" : "Map " + mapName, W / 2, 22 * d, 12, Ui.DIM, Paint.Align.CENTER, false);
        int foe = 0, us = 0;
        for (Unit u : units.values()) if (!u.dead) { if ((u.row < 2) != allyTop) foe++; else us++; }
        text(c, "Ta " + us + " · Địch " + foe, W - 16 * d, 22 * d, 12, Ui.TEXT, Paint.Align.RIGHT, true);
        float t = (now - bannerAt) / 1500f;
        if (t < 1 && !banner.isEmpty()) {
            float a = t < .15f ? t / .15f : (t > .75f ? (1 - t) / .25f : 1);
            pt.setColor(alpha(0xFF101216, .7f * a));
            tp.setTextSize(17 * getResources().getDisplayMetrics().scaledDensity);
            tp.setTypeface(Typeface.DEFAULT_BOLD);
            banner = TextUtils.ellipsize(banner, tp, W - 40 * d, TextUtils.TruncateAt.END).toString();
            float bw = tp.measureText(banner) / 2 + 14 * d;
            rf.set(W / 2 - bw, H / 2 - 18 * d, W / 2 + bw, H / 2 + 14 * d); c.drawRoundRect(rf, 10 * d, 10 * d, pt);
            text(c, banner, W / 2, H / 2 + 5 * d, 17, alpha(0xFFFFE08A, a), Paint.Align.CENTER, true);
        }
    }
}
