package com.fen.tsrealm;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.graphics.Typeface;
import android.text.TextUtils;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Một tab = một tài khoản: khung đăng nhập, chọn hoạt động, nút Chạy/Dừng và bảng trạng thái trận. */
class AccountPanel extends LinearLayout {
    interface Listener {
        void onStateChanged(AccountPanel p);
        /** Tuỳ chọn chạy (đội hình, boss...) của tab khác, để thành viên party dùng đội hình của chính nó. */
        JSONObject optsOf(String tab);
    }

    final String tab;
    private final SharedPreferences prefs;
    private final Listener listener;

    private EditText user, pass, wbGoal, npcLosses, pbLevel;
    private Spinner server;
    private LoadoutBox loWb, loNpc, loNk;
    private CheckBox remember, rememberPw, cWb, cWbTickets, cWbBuy, cNpc, cNk, cPbDon, cPbDoi;
    private Button btnLogin, btnRun, btnStop, btnParty;
    private TextView stateLine, charLine, partyLine, noteLine;
    /** Skill mặc định từng võ tướng: mã võ tướng -> ô chọn skill. */
    private LinearLayout petSkBox;
    private final java.util.LinkedHashMap<Long, Spinner> petSk = new java.util.LinkedHashMap<>();
    private String petSkSig = "";
    private TextView wbLine, npcLine, fightLine, charRow, petRow, bossRow, recentView;
    private LinearLayout loginCard, actCard, cbCard;
    private Spinner cbItem;
    private CheckBox cbBreak;
    private EditText cbQty, cbSlots, cbRounds, cbKeepVal, cbKeepLv;
    private Button cbLoad, cbGo, cbStop;
    private TextView cbLine;
    // 2K: tập trung đội rồi leo tháp
    private final EditText[] tkNames = new EditText[4];
    private CheckBox tkBots, tkAuto;
    private android.widget.RadioButton tkUsePet, tkCart;
    private android.widget.RadioButton tkNamesFirst, tkBotsFirst;
    private EditText tkFails;
    // Lò Hoàng Kim TS Legend (kết nối riêng, không dùng phiên đăng nhập của tab)
    private EditText lkUser, lkPass, lkTarget, lkGold, lkXu, lkPer;
    // Hồn TS Legend (kết nối riêng, dùng chung tài khoản với Lật ô)
    private EditText hnUser, hnPass, hnMax, hnSkills, hnIds;
    private final CheckBox[] hnQ = new CheckBox[4];
    private CheckBox hnFull, hnAutoLock, hnAlbum;
    private Button hnLoad, hnGo, hnStop, hnOut;
    private TextView hnState, hnLog, hnHead;
    private LinearLayout hnList;
    private JSONObject hnBag;
    private int hnNext, hnPolls, hnRounds = -1;
    private boolean hnRunning, hnLoading, hnAlive, hnLoaded, hnPolling, hnBagBusy;
    private final java.util.ArrayDeque<String> hnLines = new java.util.ArrayDeque<>();
    private final java.util.HashMap<Integer, android.graphics.Bitmap> hnIcons = new java.util.HashMap<>();
    private Button lkGo, lkStop, lkOut;
    private TextView lkState, lkLog, lkWins, lkTargetLabel;
    private Spinner lkPrize;
    // dropdown quà đặc biệt: mã hex ("any" = quà Hoàng Kim hạng 4 nào cũng được) + tên hiện
    private final java.util.List<String> lkPrizeIds = new java.util.ArrayList<>();
    private final java.util.List<String> lkPrizeNames = new java.util.ArrayList<>();
    private ArrayAdapter<String> lkPrizeAd;
    private int lkWinCount = -1;
    private int lkNext;
    private boolean lkRunning, lkPolling;
    private final java.util.ArrayDeque<String> lkLines = new java.util.ArrayDeque<>();
    private Button tkGather, tkGo, tkStop;
    private TextView tkPetInfo, tkLine, tkMembers, tkHist;
    private LinearLayout tkCard;
    private BattleStageView stage;
    private CheckBox stageAuto;
    private boolean stageBusy, inFight;
    private int tkBotsGuess = 0;
    private JSONObject tkLast;

    String state = "offline";
    String charName = "";
    private final List<String> serverIds = new ArrayList<>();
    private static final Locale VI = new Locale("vi", "VN");

    /** true = chế độ TS Legend: chỉ hiện mục Lật ô; false = TS Realm như cũ (ẩn Lật ô). */
    final boolean legend;

    AccountPanel(Context c, String tab, List<String> servers, Listener listener, boolean legend) {
        super(c);
        this.tab = tab;
        this.legend = legend;
        this.listener = listener;
        this.prefs = c.getSharedPreferences("tab_" + tab, Context.MODE_PRIVATE);
        serverIds.addAll(servers);
        setBackgroundColor(Ui.BG);
        build(c);
        restore();
        refreshButtons();
    }

    // ---------- giao diện ----------
    /** Các mục (tab con) của một tài khoản: chỉ hiện một mục, khỏi phải kéo dài. */
    private static final String[] SECTIONS = {"▶ Chạy", "🗼 2K", "⚔ Đội hình", "📊 Trận", "⚗ Hợp đồ", "🎬 Sân đấu", "🎰 Lật ô", "👻 Hồn", "👤 Tài khoản"};
    private static final int SEC_RUN = 0, SEC_2K = 1, SEC_LO = 2, SEC_FIGHT = 3, SEC_CB = 4, SEC_STAGE = 5, SEC_LOHK = 6,
            SEC_SOUL = 7, SEC_ACC = 8;

    /** Mục chỉ có ở TS Legend (Lật ô, Hồn). */
    private static boolean legendOnly(int idx) { return idx == SEC_LOHK || idx == SEC_SOUL; }
    private final LinearLayout[] secViews = new LinearLayout[SECTIONS.length];
    private final TextView[] secChips = new TextView[SECTIONS.length];
    private int curSec = -1;
    private ScrollView bodyScroll;
    private TextView btnLogout, fightMini;
    private final LinearLayout[] loViews = new LinearLayout[4];
    private final TextView[] loChips = new TextView[4];

    private LinearLayout section(Context c, LinearLayout body, int idx) {
        LinearLayout s = new LinearLayout(c);
        s.setOrientation(LinearLayout.VERTICAL);
        s.setVisibility(GONE);
        body.addView(s, new LinearLayout.LayoutParams(-1, -2));
        secViews[idx] = s;
        return s;
    }

    private TextView chip(Context c, String label, View.OnClickListener click) {
        TextView t = Ui.text(c, label, 14, Ui.TEXT);
        t.setGravity(android.view.Gravity.CENTER);
        t.setSingleLine(true);
        int h = Ui.dp(c, 12), v = Ui.dp(c, 7);
        t.setPadding(h, v, h, v);
        t.setOnClickListener(click);
        return t;
    }

    private static void paint(Context c, TextView chip, boolean on) {
        chip.setBackground(Ui.round(c, on ? Ui.ACCENT : Ui.FIELD, 16));
        chip.setTextColor(on ? 0xFFFFFFFF : Ui.DIM);
        chip.setTypeface(on ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
    }

    void showSection(int idx) {
        if (legend) { if (!legendOnly(idx)) idx = SEC_LOHK; }   // TS Legend: chỉ có Lật ô + Hồn
        else if (legendOnly(idx)) idx = SEC_RUN;                 // TS Realm: không có 2 mục này
        if (idx == curSec) return;
        curSec = idx;
        for (int i = 0; i < secViews.length; i++) {
            secViews[i].setVisibility(i == idx ? VISIBLE : GONE);
            paint(getContext(), secChips[i], i == idx);
        }
        if (idx != SEC_ACC) prefs.edit().putInt("section", idx).apply();
        if (bodyScroll != null) bodyScroll.scrollTo(0, 0);
        if (idx == SEC_STAGE) { removeCallbacks(stageTick); post(stageTick); }
        if (idx == SEC_SOUL) pollSoul();
    }

    /** Chỉ hỏi dữ liệu trận khi tab Sân đấu đang hiện. */
    private final Runnable stageTick = new Runnable() {
        @Override public void run() {
            removeCallbacks(this);
            if (curSec != SEC_STAGE || stage == null) return;
            if (isShown() && !stageBusy) {
                stageBusy = true;
                Py.call(r -> { stageBusy = false; stage.feed(r); }, "battle_stage", tab, stage.since());
            }
            postDelayed(this, isShown() ? 300 : 1000);
        }
    };

    /** Vừa vào trận: mở tab Sân đấu (nếu đang xem tab này và không gõ chữ). */
    private void autoStage(JSONObject b) {
        boolean on = b != null && b.optBoolean("active");
        boolean started = on && !inFight;
        inFight = on;
        if (!started || !stageAuto.isChecked() || !isShown() || curSec == SEC_STAGE || curSec == SEC_ACC) return;
        if (Build.VERSION.SDK_INT >= 30 && getRootWindowInsets() != null
                && getRootWindowInsets().isVisible(android.view.WindowInsets.Type.ime())) return;   // đang gõ chữ
        showSection(SEC_STAGE);
    }

    private void showLoadout(int idx) {
        for (int i = 0; i < loViews.length; i++) {
            loViews[i].setVisibility(i == idx ? VISIBLE : GONE);
            paint(getContext(), loChips[i], i == idx);
        }
        prefs.edit().putInt("lo_tab", idx).apply();
    }

    private void build(Context c) {
        setOrientation(VERTICAL);
        int p = Ui.dp(c, 10);

        // trạng thái (luôn ở trên, không cuộn)
        LinearLayout head = Ui.card(c, null);
        head.setPadding(Ui.dp(c, 12), Ui.dp(c, 10), Ui.dp(c, 12), Ui.dp(c, 10));
        LinearLayout.LayoutParams hl = new LinearLayout.LayoutParams(-1, -2);
        hl.setMargins(p, p, p, Ui.dp(c, 6));
        head.setLayoutParams(hl);
        LinearLayout hr = Ui.row(c);
        stateLine = Ui.text(c, "● Chưa đăng nhập", 16, Ui.OFF);
        stateLine.setTypeface(Typeface.DEFAULT_BOLD);
        hr.addView(stateLine, new LinearLayout.LayoutParams(0, -2, 1f));
        btnLogout = Ui.text(c, "Đăng xuất", 13, Ui.DIM);
        btnLogout.setPadding(Ui.dp(c, 10), Ui.dp(c, 4), Ui.dp(c, 10), Ui.dp(c, 4));
        btnLogout.setBackground(Ui.round(c, Ui.FIELD, 12));
        btnLogout.setOnClickListener(v -> Py.call(r -> poll(), "logout", tab));
        hr.addView(btnLogout);
        charLine = Ui.text(c, "", 13, Ui.DIM);
        partyLine = Ui.text(c, "", 13, Ui.ACCENT);
        fightMini = Ui.text(c, "", 13, Ui.OK);
        fightMini.setVisibility(GONE);
        noteLine = Ui.text(c, "", 12, Ui.DIM);
        noteLine.setSingleLine(true);
        noteLine.setEllipsize(TextUtils.TruncateAt.END);
        head.addView(hr);
        head.addView(charLine);
        head.addView(partyLine);
        head.addView(fightMini);
        head.addView(noteLine);
        addView(head);

        // thanh mục
        android.widget.HorizontalScrollView hs = new android.widget.HorizontalScrollView(c);
        hs.setHorizontalScrollBarEnabled(false);
        LinearLayout bar = new LinearLayout(c);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setPadding(p, 0, p, Ui.dp(c, 6));
        for (int i = 0; i < SECTIONS.length; i++) {
            final int idx = i;
            secChips[i] = chip(c, SECTIONS[i], v -> showSection(idx));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
            lp.rightMargin = Ui.dp(c, 6);
            bar.addView(secChips[i], lp);
        }
        hs.addView(bar);
        addView(hs, new LinearLayout.LayoutParams(-1, -2));
        if (legend) {                                  // không dùng phiên TS Realm: bỏ đầu trang, thanh mục chỉ còn Lật ô + Hồn
            head.setVisibility(GONE);
            for (int i = 0; i < secChips.length; i++) if (!legendOnly(i)) secChips[i].setVisibility(GONE);
        } else {
            secChips[SEC_LOHK].setVisibility(GONE);
            secChips[SEC_SOUL].setVisibility(GONE);
        }

        bodyScroll = new ScrollView(c);
        bodyScroll.setFillViewport(true);
        LinearLayout body = new LinearLayout(c);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(p, 0, p, p);
        bodyScroll.addView(body, new ScrollView.LayoutParams(-1, -2));
        addView(bodyScroll, new LinearLayout.LayoutParams(-1, 0, 1f));
        LinearLayout secRun = section(c, body, SEC_RUN), sec2k = section(c, body, SEC_2K),
                secLo = section(c, body, SEC_LO), secFight = section(c, body, SEC_FIGHT),
                secCb = section(c, body, SEC_CB), secStage = section(c, body, SEC_STAGE), secAcc = section(c, body, SEC_ACC);
        LinearLayout secLohk = section(c, body, SEC_LOHK), secSoul = section(c, body, SEC_SOUL);

        // đăng nhập
        loginCard = Ui.card(c, "Tài khoản");
        user = Ui.field(c, "Tên đăng nhập", false);
        pass = Ui.field(c, "Mật khẩu", true);
        server = new Spinner(c);
        server.setBackground(Ui.round(c, Ui.FIELD, 8));
        server.setPadding(Ui.dp(c, 6), 0, 0, 0);
        ArrayAdapter<String> ad = new ArrayAdapter<String>(c, android.R.layout.simple_spinner_item, serverIds) {
            @Override public View getView(int pos, View v, android.view.ViewGroup parent) {
                TextView t = (TextView) super.getView(pos, v, parent);
                t.setTextColor(Ui.TEXT);
                t.setTextSize(15);
                return t;
            }
        };
        ad.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        server.setAdapter(ad);
        LinearLayout.LayoutParams sp = new LinearLayout.LayoutParams(-1, Ui.dp(c, 44));
        sp.bottomMargin = Ui.dp(c, 8);
        remember = Ui.check(c, "Nhớ tài khoản + server", true);
        rememberPw = Ui.check(c, "Nhớ cả mật khẩu trên máy này", false);
        loginCard.addView(Ui.text(c, "Server", 13, Ui.DIM));
        loginCard.addView(server, sp);
        loginCard.addView(user);
        loginCard.addView(pass);
        loginCard.addView(remember);
        loginCard.addView(rememberPw);
        LinearLayout lr = Ui.row(c);
        btnLogin = Ui.button(c, "Đăng nhập", Ui.ACCENT);
        btnLogin.setOnClickListener(v -> onLoginClick());
        lr.addView(btnLogin);
        loginCard.addView(lr);
        secAcc.addView(loginCard);

        // hoạt động
        actCard = Ui.card(c, "Hoạt động");
        cWb = Ui.check(c, "Boss Thế Giới  ·  10:00–23:00", true);
        LinearLayout wbOpts = indent(c);
        cWbTickets = Ui.check(c, "Hết 5 lượt free thì dùng vé trong túi", true);
        wbGoal = Ui.number(c, "Dừng khi dame hôm nay đạt", "5000000");
        cWbBuy = Ui.check(c, "Hết vé thì tự mua vé shop", false);
        wbOpts.addView(cWbTickets);
        wbOpts.addView(cWbBuy);
        wbOpts.addView(label(c, "Dừng khi dame hôm nay ≥"));
        wbOpts.addView(wbGoal);
        cNk = Ui.check(c, "Nhị Kiều (leo tháp kiểu cũ)  ·  CN 08:00–23:00", false);
        cNpc = Ui.check(c, "40 NPC  ·  T2/T4/T6 12:00–23:00", false);
        LinearLayout npcOpts = indent(c);
        npcLosses = Ui.number(c, "0 = thua thì hồi máu/mana rồi đánh tiếp", "0");
        npcOpts.addView(label(c, "Thua liên tiếp mấy trận thì dừng (0 = không dừng)"));
        npcOpts.addView(npcLosses);
        cPbDon = Ui.check(c, "Phó bản đơn", false);
        cPbDoi = Ui.check(c, "Phó bản đội", false);
        LinearLayout pbOpts = indent(c);
        pbLevel = Ui.number(c, "Cấp phòng (20/50/80/110)", "50");
        pbOpts.addView(label(c, "Cấp phòng (20/50/80/110)"));
        pbOpts.addView(pbLevel);

        actCard.addView(cWb);
        actCard.addView(wbOpts);
        actCard.addView(cNpc);
        actCard.addView(npcOpts);
        actCard.addView(cNk);
        actCard.addView(cPbDon);
        actCard.addView(cPbDoi);
        actCard.addView(pbOpts);
        bindToggle(cWb, wbOpts);
        bindToggle(cNpc, npcOpts);
        bindToggle(cPbDoi, pbOpts);
        actCard.addView(Ui.text(c, "Chạy lần lượt từ trên xuống, ngoài giờ thì bỏ qua. 2K leo tháp có tab riêng 🗼; "
                + "pet / skill chỉnh ở tab ⚔ Đội hình.", 12, Ui.DIM));

        LinearLayout ar = Ui.row(c);
        ar.setPadding(0, Ui.dp(c, 8), 0, 0);
        btnRun = Ui.button(c, "▶  Chạy", Ui.OK);
        btnStop = Ui.button(c, "■  Dừng", Ui.BAD);
        btnRun.setOnClickListener(v -> onRunClick());
        btnStop.setOnClickListener(v -> Py.call(r -> poll(), "stop", tab));
        ar.addView(btnRun);
        ar.addView(btnStop);
        actCard.addView(ar);
        btnParty = Ui.button(c, "👥  Chạy party (40 NPC / Nhị Kiều)", Ui.ACCENT);
        btnParty.setOnClickListener(v -> onPartyClick());
        LinearLayout pr = Ui.row(c);          // Ui.button rộng 0 + weight: phải nằm trong hàng ngang
        pr.addView(btnParty);
        actCard.addView(pr);
        secRun.addView(actCard);

        sec2k.addView(build2k(c));

        // đội hình theo chế độ: mỗi lần một khung
        LinearLayout loCard = Ui.card(c, "Đội hình theo chế độ");
        LinearLayout lbar = new LinearLayout(c);
        lbar.setOrientation(LinearLayout.HORIZONTAL);
        lbar.setPadding(0, 0, 0, Ui.dp(c, 4));
        String[] lt = {"Boss TG", "40 NPC", "Nhị Kiều · 2K", "Skill võ tướng"};
        for (int i = 0; i < lt.length; i++) {
            final int idx = i;
            loChips[i] = chip(c, lt[i], v -> showLoadout(idx));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
            lp.rightMargin = Ui.dp(c, 6);
            lbar.addView(loChips[i], lp);
        }
        android.widget.HorizontalScrollView lhs = new android.widget.HorizontalScrollView(c);
        lhs.setHorizontalScrollBarEnabled(false);
        lhs.addView(lbar);
        loCard.addView(lhs);
        for (int i = 0; i < loViews.length; i++) {
            loViews[i] = new LinearLayout(c);
            loViews[i].setOrientation(LinearLayout.VERTICAL);
            loCard.addView(loViews[i], new LinearLayout.LayoutParams(-1, -2));
        }
        loWb = new LoadoutBox(c, loViews[0], "Đánh boss", "lo_", false);
        loNpc = new LoadoutBox(c, loViews[1], "40 NPC", "lo_npc40_");
        loNk = new LoadoutBox(c, loViews[2], "Nhị Kiều và 2K", "lo_nk_");
        loViews[3].addView(Ui.text(c, "Võ tướng dùng skill này khi đủ SP (cả pet ra trận lẫn võ tướng phụ khi đi party). "
                + "'Tự động': có skill giải thì đi giải, có skill khống chế thì khống chế con nguy hiểm, còn lại đánh dame cao nhất.",
                12, Ui.DIM));
        petSkBox = new LinearLayout(c);
        petSkBox.setOrientation(LinearLayout.VERTICAL);
        petSkBox.setPadding(0, Ui.dp(c, 6), 0, 0);
        petSkBox.addView(Ui.text(c, "Đăng nhập để thấy danh sách võ tướng", 12, Ui.DIM));
        loViews[3].addView(petSkBox);
        secLo.addView(loCard);

        // hợp vật phẩm
        cbCard = Ui.card(c, "Hợp vật phẩm");
        cbCard.addView(Ui.text(c, "Chọn món trong túi, số lượng mỗi ô (ví dụ 40 → hợp hàng loạt 40 40 40). Tốn Đồng mỗi lần.", 12, Ui.DIM));
        cbLoad = Ui.button(c, "Tải danh sách túi", Ui.FIELD);
        cbLoad.setOnClickListener(v -> loadBag());
        LinearLayout lr2 = Ui.row(c);
        lr2.addView(cbLoad);
        cbCard.addView(lr2);
        cbItem = spinner(c);
        setItems(cbItem, new long[]{0}, new String[]{"(bấm Tải danh sách túi)"}, 0);
        cbCard.addView(label(c, "Vật phẩm"));
        cbCard.addView(cbItem, spLp(c));
        cbQty = Ui.number(c, "Số lượng mỗi ô", "40");
        cbSlots = Ui.number(c, "Số ô (1–3)", "3");
        cbRounds = Ui.number(c, "0 = hợp tới khi hết", "0");
        cbCard.addView(pairFields(c, "Số lượng mỗi ô", cbQty, "Số ô (1–3)", cbSlots));
        cbCard.addView(label(c, "Số lần hợp (0 = tới khi hết nguyên liệu)"));
        cbCard.addView(cbRounds);
        cbBreak = Ui.check(c, "Hợp xong phân giải luôn đồ vừa hợp ra (không đụng đồ cũ)", true);
        cbCard.addView(cbBreak);
        cbKeepVal = Ui.number(c, "0 = tắt", "27");
        cbKeepLv = Ui.number(c, "0 = tắt", "0");
        cbCard.addView(pairFields(c, "Giữ đồ giá trị ≥ (Kiệt Tác 28)", cbKeepVal, "Giữ đồ cấp ≥", cbKeepLv));
        LinearLayout cr = Ui.row(c);
        cr.setPadding(0, Ui.dp(c, 8), 0, 0);
        cbGo = Ui.button(c, "⚗  Hợp", Ui.OK);
        cbStop = Ui.button(c, "■  Dừng", Ui.BAD);
        cbGo.setOnClickListener(v -> onCombineClick());
        cbStop.setOnClickListener(v -> Py.call(r -> poll(), "stop", tab));
        cr.addView(cbGo);
        cr.addView(cbStop);
        cbCard.addView(cr);
        cbLine = Ui.text(c, "", 13, Ui.TEXT);
        cbLine.setVisibility(GONE);
        cbCard.addView(cbLine);
        secCb.addView(cbCard);

        // trạng thái trận (nhật ký đầy đủ chỉ xuất ra file)
        LinearLayout fight = Ui.card(c, "Trận đấu");
        wbLine = Ui.text(c, "", 13, Ui.DIM);
        npcLine = Ui.text(c, "", 14, Ui.TEXT);
        npcLine.setVisibility(GONE);
        fightLine = Ui.text(c, "Chưa vào trận", 15, Ui.TEXT);
        fightLine.setTypeface(Typeface.DEFAULT_BOLD);
        charRow = Ui.text(c, "", 14, Ui.TEXT);
        petRow = Ui.text(c, "", 14, Ui.TEXT);
        bossRow = Ui.text(c, "", 14, Ui.TEXT);
        int gap = Ui.dp(c, 6);
        for (TextView t : new TextView[]{charRow, petRow, bossRow}) {
            t.setBackground(Ui.round(c, Ui.FIELD, 8));
            t.setPadding(gap + gap, gap, gap, gap);
        }
        recentView = Ui.text(c, "", 12, 0xFFC9CED6);
        recentView.setBackground(Ui.round(c, 0xFF101216, 8));
        recentView.setPadding(gap, gap, gap, gap);
        wbLine.setVisibility(GONE);
        for (TextView t : new TextView[]{charRow, petRow, bossRow, recentView}) t.setVisibility(GONE);
        fight.addView(wbLine);
        fight.addView(npcLine);
        fight.addView(fightLine);
        for (TextView t : new TextView[]{charRow, petRow, bossRow, recentView}) {
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
            lp.topMargin = gap;
            fight.addView(t, lp);
        }
        LinearLayout er = Ui.row(c);
        er.setPadding(0, Ui.dp(c, 8), 0, 0);
        Button exp = Ui.button(c, "Xuất nhật ký ra file", Ui.FIELD);
        exp.setOnClickListener(v -> exportLog());
        er.addView(exp);
        fight.addView(er);
        secFight.addView(fight);

        // sân đấu: xem trận trực tiếp (hình tự vẽ, chỉ đọc)
        stage = new BattleStageView(c);
        secStage.addView(stage, new LinearLayout.LayoutParams(-1, -2));
        stageAuto = Ui.check(c, "Tự mở Sân đấu khi vào trận", prefs.getBoolean("stage_auto", true));
        stageAuto.setOnCheckedChangeListener((v, on) -> prefs.edit().putBoolean("stage_auto", on).apply());
        secStage.addView(stageAuto);
        secStage.addView(Ui.text(c, "Viền vàng: nhân vật và võ tướng của mình. Màu theo hệ: Địa nâu, Thủy xanh dương, Hỏa đỏ, Phong xanh lá.\n"
                + "Chấm trạng thái: Đ đóng băng · T trói · H hỗn loạn · N ngủ · X độc · K Kết Giới · L Linh Kính · P phản dame · A ẩn · ↑ buff · ↓ giảm chỉ số",
                12, Ui.DIM));

        buildLohk(c, secLohk);
        buildSoul(c, secSoul);
        showLoadout(Math.max(0, Math.min(3, prefs.getInt("lo_tab", 2))));
        showSection(legend ? prefs.getInt("section", SEC_LOHK) : SEC_ACC);
    }

    // ---------- Lò Hoàng Kim (TS Legend) ----------
    private void buildLohk(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "Lật ô Lò Hoàng Kim · TS Legend");
        card.addView(Ui.text(c, "Đăng nhập riêng vào server TS Legend (đừng mở game cùng tài khoản). Bảng có quà đặc biệt "
                + "đã chọn thì lật vài ô ngẫu nhiên, không thì siêu cấp làm mới (5 vàng). "
                + "Dừng khi đủ số quà, hết vàng hoặc hết xu đỏ.", 12, Ui.DIM));
        lkUser = Ui.field(c, "Tài khoản TS Legend", false);
        lkPass = Ui.field(c, "Mật khẩu", true);
        lkUser.setText(prefs.getString("lk_user", ""));
        card.addView(lkUser);
        card.addView(lkPass);
        lkTarget = Ui.number(c, "0 = không giới hạn", prefs.getString("lk_target", "600"));
        lkGold = Ui.number(c, "0 = tới khi hết", prefs.getString("lk_gold", "0"));
        lkXu = Ui.number(c, "0 = tới khi hết", prefs.getString("lk_xu", "0"));
        lkPer = Ui.number(c, "3", prefs.getString("lk_per", "3"));
        lkPrize = new Spinner(c);
        lkPrize.setBackground(Ui.round(c, Ui.FIELD, 8));
        lkPrize.setPadding(Ui.dp(c, 6), 0, 0, 0);
        lkPrizeAd = new ArrayAdapter<String>(c, android.R.layout.simple_spinner_item, lkPrizeNames) {
            @Override public View getView(int pos, View v, android.view.ViewGroup parent) {
                TextView t = (TextView) super.getView(pos, v, parent);
                t.setTextColor(Ui.TEXT);
                t.setTextSize(15);
                return t;
            }
        };
        lkPrizeAd.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        lkPrize.setAdapter(lkPrizeAd);
        setLohkPrizes(null);
        lkPrize.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(android.widget.AdapterView<?> parent, View view, int pos, long id) {
                prefs.edit().putString("lk_prize", lkPrizeIds.get(pos)).apply();
                updateLohkTargetLabel();
            }
            @Override public void onNothingSelected(android.widget.AdapterView<?> parent) {}
        });
        LinearLayout.LayoutParams pl = new LinearLayout.LayoutParams(-1, Ui.dp(c, 44));
        pl.bottomMargin = Ui.dp(c, 8);
        card.addView(label(c, "Quà đặc biệt (bảng có quà này mới lật)"));
        card.addView(lkPrize, pl);
        Py.call(x -> setLohkPrizes(x.optJSONArray("list")), "lohk_prizes");
        LinearLayout tg = pairFields(c, "Đủ bao nhiêu thì dừng", lkTarget, "Vàng tối đa để làm mới", lkGold);
        lkTargetLabel = (TextView) ((LinearLayout) tg.getChildAt(0)).getChildAt(0);
        card.addView(tg);
        card.addView(pairFields(c, "Xu đỏ tối đa để lật", lkXu, "Số ô lật mỗi bảng", lkPer));
        LinearLayout r = Ui.row(c);
        r.setPadding(0, Ui.dp(c, 8), 0, 0);
        lkGo = Ui.button(c, "🎰  Bắt đầu", Ui.OK);
        lkStop = Ui.button(c, "■  Dừng", Ui.BAD);
        lkGo.setOnClickListener(v -> onLohkStart());
        lkStop.setOnClickListener(v -> Py.call(x -> pollLohk(), "lohk_stop", tab));
        lkOut = Ui.button(c, "Đăng xuất", Ui.FIELD);
        lkOut.setOnClickListener(v -> onLohkLogout());
        r.addView(lkGo);
        r.addView(lkStop);
        r.addView(lkOut);
        card.addView(r);
        lkState = Ui.text(c, "Chưa chạy", 13, Ui.DIM);
        lkState.setTypeface(Typeface.DEFAULT_BOLD);
        card.addView(lkState);
        lkWins = Ui.text(c, "", 15, 0xFF2B2100);
        lkWins.setTypeface(Typeface.DEFAULT_BOLD);
        lkWins.setBackground(Ui.round(c, 0xFFFFC83D, 10));
        int wp = Ui.dp(c, 10);
        lkWins.setPadding(wp, wp, wp, wp);
        lkWins.setTextIsSelectable(true);
        lkWins.setVisibility(GONE);
        LinearLayout.LayoutParams wl = new LinearLayout.LayoutParams(-1, -2);
        wl.topMargin = wl.bottomMargin = Ui.dp(c, 8);
        card.addView(lkWins, wl);
        lkLog = Ui.text(c, "", 12, Ui.TEXT);
        lkLog.setTypeface(Typeface.MONOSPACE);
        lkLog.setTextIsSelectable(true);
        card.addView(lkLog);
        sec.addView(card);
        updateLohkTargetLabel();
        refreshLohk();
    }

    /** Đổ danh sách quà vào dropdown (``list`` null = chỉ mục mặc định), giữ lựa chọn đã lưu (mặc định Làm Mới Hoàng Kim). */
    private void setLohkPrizes(JSONArray list) {
        String want = prefs.getString("lk_prize", "ff8b");
        lkPrizeIds.clear();
        lkPrizeNames.clear();
        lkPrizeIds.add("any");
        lkPrizeNames.add("Bất kỳ quà Hoàng Kim (hạng 4)");
        boolean hasTicket = false;
        if (list != null) for (int i = 0; i < list.length(); i++) {
            JSONObject o = list.optJSONObject(i);
            if (o == null) continue;
            String id = o.optString("id").toLowerCase();
            if (id.isEmpty() || lkPrizeIds.contains(id)) continue;
            hasTicket |= id.equals("ff8b");
            lkPrizeIds.add(id);
            lkPrizeNames.add(o.optString("name", "0x" + id) + "  (hạng " + o.optInt("tier") + ")");
        }
        if (!hasTicket) {                              // chưa tải xong danh sách: vẫn có mục mặc định
            lkPrizeIds.add(1, "ff8b");
            lkPrizeNames.add(1, "Làm Mới Hoàng Kim  (hạng 4)");
        }
        if (!lkPrizeIds.contains(want)) {              // món đã chọn trước đó không còn trong danh sách
            lkPrizeIds.add(want);
            lkPrizeNames.add("0x" + want);
        }
        lkPrizeAd.notifyDataSetChanged();
        lkPrize.setSelection(lkPrizeIds.indexOf(want));
        updateLohkTargetLabel();
    }

    /** Tên quà đang chọn (bỏ phần "(hạng N)"). */
    private String lohkPrizeName() {
        int i = lkPrize.getSelectedItemPosition();
        if (i < 0 || i >= lkPrizeIds.size()) return "Làm Mới Hoàng Kim";
        if ("any".equals(lkPrizeIds.get(i))) return "lần trúng Hoàng Kim";
        String n = lkPrizeNames.get(i);
        int k = n.indexOf("  (hạng");
        return k > 0 ? n.substring(0, k) : n;
    }

    private void updateLohkTargetLabel() {
        if (lkTargetLabel != null) lkTargetLabel.setText("Đủ bao nhiêu " + lohkPrizeName() + " thì dừng");
    }

    private void onLohkStart() {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Nhập tài khoản + mật khẩu TS Legend"); return; }
        prefs.edit().putString("lk_user", u).putString("lk_target", lkTarget.getText().toString())
                .putString("lk_gold", lkGold.getText().toString()).putString("lk_xu", lkXu.getText().toString())
                .putString("lk_per", lkPer.getText().toString()).apply();
        int pi = lkPrize.getSelectedItemPosition();
        String prize = pi >= 0 && pi < lkPrizeIds.size() ? lkPrizeIds.get(pi) : "ff8b";
        JSONObject o = new JSONObject();
        try {
            o.put("target", lkTarget.getText().toString()).put("gold", lkGold.getText().toString())
                    .put("xu", lkXu.getText().toString()).put("per_board", lkPer.getText().toString()).put("prize", prize);
        } catch (Exception ignored) {}
        lkLines.clear();
        lkNext = 0;
        lkWinCount = -1;
        lkWins.setVisibility(GONE);
        lkLog.setText("");
        lkRunning = true;
        refreshLohk();
        Py.call(x -> { if (!x.optBoolean("ok")) { lkRunning = false; toast(x.optString("error")); } pollLohk(); },
                "lohk_start", tab, u, pw, o.toString());
    }

    /** Ngắt kết nối TS Legend + xoá tài khoản/mật khẩu đã nhập trong tab Lật ô. */
    private void onLohkLogout() {
        Py.call(x -> {
            lkRunning = false;
            lkUser.setText("");
            lkPass.setText("");
            prefs.edit().remove("lk_user").apply();
            lkState.setText("Đã đăng xuất");
            refreshLohk();
            pollLohk();
        }, "lohk_logout", tab);
    }

    private void pollLohk() {
        if (lkPolling) return;
        lkPolling = true;
        Py.call(x -> {
            lkPolling = false;
            JSONArray ls = x.optJSONArray("lines");
            if (ls != null) for (int i = 0; i < ls.length(); i++) {
                lkLines.addLast(ls.optString(i));
                while (lkLines.size() > 200) lkLines.removeFirst();
            }
            lkNext = x.optInt("next", lkNext);
            lkRunning = x.optBoolean("running");
            if (ls != null && ls.length() > 0) {
                StringBuilder sb = new StringBuilder();
                java.util.Iterator<String> it = lkLines.descendingIterator();   // mới nhất ở trên
                while (it.hasNext()) sb.append(it.next()).append('\n');
                lkLog.setText(sb.toString());
            }
            String st = lkRunning ? "● Đang lật" : (lkLines.isEmpty() ? "Chưa chạy"
                    : lkLines.peekLast().contains("Đã đăng xuất") ? "Đã đăng xuất" : "● Đã dừng");
            if (!x.isNull("xu_now") && x.has("xu_now")) st += "  ·  Xu đỏ còn " + x.opt("xu_now");
            if (!x.isNull("gold_now") && x.has("gold_now")) st += "  ·  Vàng còn " + x.opt("gold_now");
            if (x.optInt("refresh") > 0 || x.optInt("boards") > 0)
                st += "\nLàm mới " + x.optInt("refresh") + " lần  ·  Bảng đã lật " + x.optInt("boards")
                        + "  ·  " + x.optInt("got") + " " + (x.optString("count_name").isEmpty()
                                ? lohkPrizeName() : x.optString("count_name"));
            showLohkWins(x.optJSONArray("wins"));
            lkState.setText(st);
            refreshLohk();
            updateLegendState();
        }, "lohk_status", tab, lkNext);
    }

    /** Khung vàng nổi bật: số lần trúng giải đặc biệt + từng lần trúng (mới nhất trên cùng). */
    private void showLohkWins(JSONArray w) {
        if (w == null) return;
        if (w.length() == lkWinCount) return;
        boolean newWin = lkWinCount >= 0 && w.length() > lkWinCount;
        lkWinCount = w.length();
        if (w.length() == 0) { lkWins.setVisibility(GONE); return; }
        StringBuilder sb = new StringBuilder("🏆 GIẢI ĐẶC BIỆT: " + w.length() + " lần");
        for (int i = w.length() - 1; i >= 0; i--) {
            JSONObject o = w.optJSONObject(i);
            if (o == null) continue;
            sb.append("\n#").append(i + 1).append("  ").append(o.optString("t")).append("  ")
                    .append(o.optString("name")).append(" x").append(o.optInt("qty"))
                    .append("  (bảng ").append(o.optInt("board")).append(", lật lần ").append(o.optInt("n")).append(")");
        }
        lkWins.setText(sb.toString());
        lkWins.setVisibility(VISIBLE);
        if (newWin) toast("🏆 Trúng giải đặc biệt! (" + w.length() + " lần)");
    }

    private void refreshLohk() {
        lkGo.setEnabled(!lkRunning);
        lkGo.setAlpha(lkRunning ? 0.4f : 1f);
        lkStop.setEnabled(lkRunning);
        lkStop.setAlpha(lkRunning ? 1f : 0.4f);
        lkState.setTextColor(lkRunning ? Ui.OK : Ui.DIM);
        for (View v : new View[]{lkUser, lkPass, lkTarget, lkGold, lkXu, lkPer, lkPrize}) v.setEnabled(!lkRunning);
    }

    // ---------- Hồn (TS Legend) ----------
    private static final String[] HN_Q_NAMES = {"Trắng", "Xanh lục", "Xanh lam", "Tím"};
    private static final int[] HN_Q_COLORS = {0xFFE6E6E6, 0xFF50C850, 0xFF4682F0, 0xFFAA50DC};

    private static int hnColor(int q) { return HN_Q_COLORS[Math.max(0, Math.min(3, q))]; }

    private void buildSoul(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "👻 Hồn · TS Legend");
        card.addView(Ui.text(c, "Đăng nhập riêng vào server TS Legend (dùng chung tài khoản với tab Lật ô; đừng lật ô và ghép "
                + "hồn cùng lúc, cũng đừng mở game cùng tài khoản).", 12, Ui.DIM));
        hnUser = Ui.field(c, "Tài khoản TS Legend", false);
        hnPass = Ui.field(c, "Mật khẩu", true);
        hnUser.setText(lkUser.getText());
        mirror(hnUser, lkUser);
        mirror(hnPass, lkPass);
        card.addView(hnUser);
        card.addView(hnPass);
        LinearLayout r0 = Ui.row(c);
        hnLoad = Ui.button(c, "📥  Tải túi hồn", Ui.ACCENT);
        hnLoad.setOnClickListener(v -> onSoulLoad());
        hnOut = Ui.button(c, "Đăng xuất", Ui.FIELD);
        hnOut.setOnClickListener(v -> onSoulLogout());
        r0.addView(hnLoad);
        r0.addView(hnOut);
        card.addView(r0);
        sec.addView(card);

        // ghép hồn
        LinearLayout cc = Ui.card(c, "⚗ Ghép hồn");
        cc.addView(Ui.text(c, "Ghép 3 hồn cùng phẩm chất → 1 hồn (miễn phí). Cơ hội lên phẩm: Trắng 25% · Xanh lục 5% · "
                + "Xanh lam 1% · Tím 0%. Phẩm thấp ghép trước; không bao giờ đụng tới hồn đang khoá, đang mang, "
                + "đã đánh dấu Hiếm hoặc đã cường hoá.", 12, Ui.DIM));
        cc.addView(label(c, "Phẩm chất được đem đi ghép"));
        LinearLayout qr = Ui.row(c);
        qr.setOrientation(LinearLayout.VERTICAL);
        for (int q = 0; q < 4; q++) {
            hnQ[q] = Ui.check(c, HN_Q_NAMES[q], prefs.getBoolean("hn_q" + q, q < 3));
            hnQ[q].setTextColor(hnColor(q));
            final int qq = q;
            hnQ[q].setOnCheckedChangeListener((b, on) -> {
                prefs.edit().putBoolean("hn_q" + qq, on).apply();
                if (qq == 3 && on) toast("Hồn Tím ghép không bao giờ lên phẩm (0%) — chỉ đổi 3 tím lấy 1 tím khác");
            });
            qr.addView(hnQ[q]);
        }
        cc.addView(qr);
        TextView warn = Ui.text(c, "⚠ Tím: ghép không lên phẩm được nữa, chỉ nên tick khi muốn đổi tím xấu lấy tím khác.", 12, Ui.WARN);
        cc.addView(warn);
        hnMax = Ui.number(c, "0 = tới khi hết bộ 3", prefs.getString("hn_max", "0"));
        cc.addView(label(c, "Số lần ghép tối đa (0 = không giới hạn)"));
        cc.addView(hnMax);
        hnFull = Ui.check(c, "Giữ hồn đủ ô skill (lục 2 · lam 3 · tím 4 skill)", prefs.getBoolean("hn_full", true));
        hnAutoLock = Ui.check(c, "Tự khoá hồn hiếm trong game khi ghép ra", prefs.getBoolean("hn_autolock", true));
        cc.addView(hnFull);
        cc.addView(hnAutoLock);
        hnSkills = Ui.field(c, "vd: 11025, Hỏa Long Quyển", false);
        hnSkills.setText(prefs.getString("hn_skills", ""));
        hnIds = Ui.field(c, "vd: Lưu Bị, Quan Vũ", false);
        hnIds.setText(prefs.getString("hn_ids", ""));
        cc.addView(label(c, "Skill hiếm cần giữ (mã hoặc tên, cách bằng dấu phẩy)"));
        cc.addView(hnSkills);
        cc.addView(label(c, "Hồn cần giữ (mã hoặc tên, cách bằng dấu phẩy)"));
        cc.addView(hnIds);
        LinearLayout r = Ui.row(c);
        r.setPadding(0, Ui.dp(c, 8), 0, 0);
        hnGo = Ui.button(c, "⚗  Bắt đầu ghép", Ui.OK);
        hnGo.setOnClickListener(v -> onSoulStart());
        hnStop = Ui.button(c, "■  Dừng", Ui.BAD);
        hnStop.setOnClickListener(v -> Py.call(x -> pollSoul(), "soul_stop", tab));
        r.addView(hnGo);
        r.addView(hnStop);
        cc.addView(r);
        hnState = Ui.text(c, "Chưa tải túi hồn", 13, Ui.DIM);
        hnState.setTypeface(Typeface.DEFAULT_BOLD);
        cc.addView(hnState);
        hnLog = Ui.text(c, "", 12, Ui.TEXT);
        hnLog.setTypeface(Typeface.MONOSPACE);
        hnLog.setTextIsSelectable(true);
        hnLog.setMaxLines(14);
        cc.addView(hnLog);
        sec.addView(cc);

        // bộ sưu tập
        LinearLayout col = Ui.card(c, "📚 Bộ sưu tập hồn");
        hnHead = Ui.text(c, "Bấm 📥 Tải túi hồn để xem.", 13, Ui.DIM);
        col.addView(hnHead);
        hnAlbum = Ui.check(c, "Xem Album (cả 94 hồn, hồn chưa có hiện mờ)", false);
        hnAlbum.setOnCheckedChangeListener((b, on) -> showSoulBag());
        col.addView(hnAlbum);
        col.addView(Ui.text(c, "Chạm một hồn để đánh dấu Hiếm (không đem ghép), khoá / mở khoá trong game, hoặc giữ "
                + "mọi hồn có cùng skill.", 12, Ui.DIM));
        hnList = new LinearLayout(c);
        hnList.setOrientation(LinearLayout.VERTICAL);
        col.addView(hnList);
        sec.addView(col);
        refreshSoul();
    }

    /** Hai ô cùng nội dung (tài khoản / mật khẩu ở Lật ô và Hồn). */
    private static void mirror(EditText a, EditText b) {
        android.text.TextWatcher w1 = new SimpleWatcher(b), w2 = new SimpleWatcher(a);
        a.addTextChangedListener(w1);
        b.addTextChangedListener(w2);
    }

    private static final class SimpleWatcher implements android.text.TextWatcher {
        private final EditText other;
        SimpleWatcher(EditText other) { this.other = other; }
        @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
        @Override public void onTextChanged(CharSequence s, int a, int b, int c) {}
        @Override public void afterTextChanged(android.text.Editable s) {
            if (!s.toString().equals(other.getText().toString())) other.setText(s.toString());
        }
    }

    private JSONObject soulOpts() {
        JSONObject o = new JSONObject();
        try {
            JSONArray qs = new JSONArray();
            for (int q = 0; q < 4; q++) if (hnQ[q].isChecked()) qs.put(q);
            o.put("qualities", qs).put("max", hnMax.getText().toString())
                    .put("keep_skills", hnSkills.getText().toString()).put("keep_ids", hnIds.getText().toString())
                    .put("full_slots", hnFull.isChecked()).put("auto_lock", hnAutoLock.isChecked());
        } catch (Exception ignored) {}
        return o;
    }

    private void saveSoulOpts() {
        prefs.edit().putString("hn_max", hnMax.getText().toString()).putString("hn_skills", hnSkills.getText().toString())
                .putString("hn_ids", hnIds.getText().toString()).putBoolean("hn_full", hnFull.isChecked())
                .putBoolean("hn_autolock", hnAutoLock.isChecked()).apply();
    }

    private void onSoulLoad() {
        String u = hnUser.getText().toString().trim();
        String pw = hnPass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Nhập tài khoản + mật khẩu TS Legend"); return; }
        if (lkRunning) { toast("Đang lật ô bằng tài khoản này — dừng Lật ô trước"); return; }
        prefs.edit().putString("lk_user", u).apply();
        hnLoading = true;
        hnLoaded = false;
        refreshSoul();
        Py.call(x -> { if (!x.optBoolean("ok")) { hnLoading = false; toast(x.optString("error")); } pollSoul(); },
                "soul_load", tab, u, pw);
    }

    private void onSoulStart() {
        boolean any = false;
        for (CheckBox q : hnQ) any |= q.isChecked();
        if (!any) { toast("Chọn ít nhất 1 phẩm chất"); return; }
        saveSoulOpts();
        hnRunning = true;
        hnRounds = -1;
        refreshSoul();
        Py.call(x -> { if (!x.optBoolean("ok")) { hnRunning = false; toast(x.optString("error")); } pollSoul(); },
                "soul_start", tab, soulOpts().toString());
    }

    private void onSoulLogout() {
        Py.call(x -> {
            hnRunning = hnLoading = hnAlive = hnLoaded = false;
            hnBag = null;
            showSoulBag();
            hnState.setText("Đã đăng xuất");
            refreshSoul();
            updateLegendState();
        }, "soul_logout", tab);
    }

    private void pollSoul() {
        if (hnPolling) return;
        hnPolling = true;
        Py.call(x -> {
            hnPolling = false;
            JSONArray ls = x.optJSONArray("lines");
            if (ls != null) for (int i = 0; i < ls.length(); i++) {
                hnLines.addLast(ls.optString(i));
                while (hnLines.size() > 200) hnLines.removeFirst();
            }
            hnNext = x.optInt("next", hnNext);
            if (ls != null && ls.length() > 0) {
                StringBuilder sb = new StringBuilder();
                java.util.Iterator<String> it = hnLines.descendingIterator();   // mới nhất ở trên
                while (it.hasNext()) sb.append(it.next()).append('\n');
                hnLog.setText(sb.toString());
            }
            boolean wasBusy = hnRunning || hnLoading;
            hnRunning = x.optBoolean("running");
            hnLoading = x.optBoolean("loading");
            hnAlive = x.optBoolean("alive");
            boolean loaded = x.optBoolean("loaded");
            int rounds = x.optInt("rounds");
            // tải lại túi khi vừa đọc xong / vừa ghép xong / đang ghép mỗi ~5 giây
            boolean reload = (loaded && !hnLoaded) || (wasBusy && !hnRunning && !hnLoading && loaded)
                    || (hnRunning && rounds != hnRounds && ++hnPolls % 5 == 0);
            hnLoaded = loaded;
            hnRounds = rounds;
            String st;
            if (hnLoading) st = "● Đang đăng nhập, đọc túi hồn…";
            else if (hnRunning) st = "● Đang ghép";
            else if (hnAlive) st = "● Đã kết nối";
            else st = loaded ? "● Mất kết nối" : "Chưa tải túi hồn";
            if (rounds > 0 || hnRunning) st += "\nĐã ghép " + rounds + " lần  ·  lên phẩm " + x.optInt("up") + " lần";
            if (!x.optString("reason").isEmpty() && !hnRunning) st += "\nDừng vì: " + x.optString("reason");
            if (!x.optString("error").isEmpty()) st += "\n❌ " + x.optString("error");
            hnState.setText(st);
            refreshSoul();
            updateLegendState();
            if (reload) loadSoulBag();
        }, "soul_status", tab, hnNext);
    }

    private void loadSoulBag() {
        if (hnBagBusy) return;
        hnBagBusy = true;
        Py.call(x -> {
            hnBagBusy = false;
            if (!x.optBoolean("ok")) return;
            hnBag = x;
            showSoulBag();
        }, "soul_bag", tab, soulOpts().toString());
    }

    private android.graphics.Bitmap soulIcon(int id) {
        if (hnIcons.containsKey(id)) return hnIcons.get(id);
        android.graphics.Bitmap b = null;
        try (InputStream in = getContext().getAssets().open("soul_icons/" + id + ".png")) {
            b = android.graphics.BitmapFactory.decodeStream(in);
        } catch (Exception ignored) {}
        hnIcons.put(id, b);
        return b;
    }

    /** Ô hình hồn có viền màu phẩm chất. */
    private View soulIconView(Context c, int id, int q, boolean dim) {
        android.widget.ImageView iv = new android.widget.ImageView(c);
        android.graphics.Bitmap b = soulIcon(id);
        if (b != null) iv.setImageBitmap(b);
        iv.setScaleType(android.widget.ImageView.ScaleType.FIT_CENTER);
        android.graphics.drawable.GradientDrawable g = Ui.round(c, 0xFF101216, 8);
        g.setStroke(Ui.dp(c, 2), hnColor(q));
        iv.setBackground(g);
        int p = Ui.dp(c, 3);
        iv.setPadding(p, p, p, p);
        if (dim) iv.setAlpha(0.3f);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(c, 52), Ui.dp(c, 52));
        lp.rightMargin = Ui.dp(c, 10);
        iv.setLayoutParams(lp);
        return iv;
    }

    private void showSoulBag() {
        Context c = getContext();
        hnList.removeAllViews();
        if (hnBag == null) { hnHead.setText("Bấm 📥 Tải túi hồn để xem."); return; }
        JSONObject byQ = hnBag.optJSONObject("by_quality");
        JSONArray album = hnBag.optJSONArray("album");
        int owned = 0, total = album == null ? 0 : album.length();
        if (album != null) for (int i = 0; i < album.length(); i++) if (album.optJSONObject(i).optInt("count") > 0) owned++;
        StringBuilder h = new StringBuilder();
        h.append(hnBag.optInt("count")).append(" hồn  ·  Đã sưu tập ").append(owned).append("/").append(total).append('\n');
        for (int q = 3; q >= 0; q--) {
            h.append(HN_Q_NAMES[q]).append(" ").append(byQ == null ? 0 : byQ.optInt(String.valueOf(q)));
            if (q > 0) h.append("  ·  ");
        }
        h.append("  (trong túi)");
        hnHead.setText(h.toString());
        hnHead.setTextColor(Ui.TEXT);
        if (hnAlbum.isChecked()) {
            if (album != null) for (int i = 0; i < album.length(); i++) {
                JSONObject a = album.optJSONObject(i);
                int n = a.optInt("count"), q = a.optInt("quality");
                LinearLayout row = Ui.row(c);
                row.setPadding(0, Ui.dp(c, 4), 0, Ui.dp(c, 4));
                row.addView(soulIconView(c, a.optInt("id"), q, n == 0));
                TextView t = Ui.text(c, a.optString("name") + (n > 0 ? "  ×" + n : "  (chưa có)"), 14,
                        n > 0 ? hnColor(q) : Ui.OFF);
                row.addView(t, new LinearLayout.LayoutParams(0, -2, 1f));
                hnList.addView(row);
            }
            return;
        }
        JSONArray souls = hnBag.optJSONArray("souls");
        if (souls == null || souls.length() == 0) { hnList.addView(Ui.text(c, "Túi hồn trống.", 13, Ui.DIM)); return; }
        int shown = Math.min(souls.length(), 400);
        for (int i = 0; i < shown; i++) {
            JSONObject s = souls.optJSONObject(i);
            hnList.addView(soulRow(c, s));
        }
        if (shown < souls.length()) hnList.addView(Ui.text(c, "… còn " + (souls.length() - shown) + " hồn", 12, Ui.DIM));
    }

    private View soulRow(Context c, JSONObject s) {
        int q = s.optInt("quality");
        LinearLayout row = Ui.row(c);
        row.setGravity(android.view.Gravity.TOP);
        row.setPadding(0, Ui.dp(c, 6), 0, Ui.dp(c, 6));
        row.addView(soulIconView(c, s.optInt("id"), q, false));
        LinearLayout txt = new LinearLayout(c);
        txt.setOrientation(LinearLayout.VERTICAL);
        StringBuilder name = new StringBuilder(s.optString("name"));
        int star = s.optInt("star");
        if (star > 0) { name.append("  "); for (int k = 0; k < star; k++) name.append('★'); }
        if (s.optInt("lv") > 1) name.append("  +").append(s.optInt("lv"));
        TextView nt = Ui.text(c, name.toString(), 15, hnColor(q));
        nt.setTypeface(Typeface.DEFAULT_BOLD);
        txt.addView(nt);
        JSONArray sk = s.optJSONArray("skills");
        StringBuilder ks = new StringBuilder();
        if (sk != null) for (int k = 0; k < sk.length(); k++) {
            JSONObject o = sk.optJSONObject(k);
            if (k > 0) ks.append(" · ");
            ks.append(o.optString("name")).append(" Lv").append(o.optInt("lv"));
        }
        txt.addView(Ui.text(c, ks.length() == 0 ? "không skill" : ks.toString(), 12, Ui.TEXT));
        StringBuilder badge = new StringBuilder();
        if (s.optBoolean("protected")) badge.append("⭐ Hiếm  ");
        if (s.optBoolean("locked")) badge.append("🔒 Khoá  ");
        if (s.optInt("equip") != 0) badge.append("🛡 Đang mang  ");
        String keep = s.optString("keep");
        if (!keep.isEmpty() && !s.optBoolean("protected") && !s.optBoolean("locked") && s.optInt("equip") == 0)
            badge.append("Giữ: ").append(keep);
        if (badge.length() > 0) txt.addView(Ui.text(c, badge.toString().trim(), 12, Ui.WARN));
        row.addView(txt, new LinearLayout.LayoutParams(0, -2, 1f));
        row.setOnClickListener(v -> soulMenu(s));
        return row;
    }

    /** Chạm một hồn: đánh dấu Hiếm, khoá trong game, giữ mọi hồn có skill của nó. */
    private void soulMenu(JSONObject s) {
        String sn = s.optString("sn");
        boolean prot = s.optBoolean("protected"), locked = s.optBoolean("locked");
        List<String> labels = new ArrayList<>();
        List<Runnable> acts = new ArrayList<>();
        labels.add(prot ? "Bỏ đánh dấu Hiếm" : "⭐ Đánh dấu Hiếm (không đem ghép)");
        acts.add(() -> Py.call(x -> { toast(prot ? "Đã bỏ Hiếm" : "Đã đánh dấu Hiếm"); loadSoulBag(); },
                "soul_protect", tab, sn, prot ? "false" : "true"));
        labels.add(locked ? "🔓 Mở khoá trong game" : "🔒 Khoá trong game");
        acts.add(() -> Py.call(x -> { toast(x.optBoolean("ok") ? (locked ? "Đã mở khoá" : "Đã khoá") : x.optString("error"));
            loadSoulBag(); }, "soul_lock", tab, sn, locked ? "false" : "true"));
        JSONArray sk = s.optJSONArray("skills");
        if (sk != null) for (int k = 0; k < sk.length(); k++) {
            JSONObject o = sk.optJSONObject(k);
            String id = String.valueOf(o.optInt("id"));
            labels.add("Giữ mọi hồn có skill " + o.optString("name"));
            acts.add(() -> addKeep(hnSkills, id, o.optString("name")));
        }
        labels.add("Giữ mọi hồn " + s.optString("name"));
        acts.add(() -> addKeep(hnIds, String.valueOf(s.optInt("id")), s.optString("name")));
        new android.app.AlertDialog.Builder(getContext())
                .setTitle(s.optString("name") + " · " + s.optString("quality_name"))
                .setItems(labels.toArray(new String[0]), (d, w) -> acts.get(w).run())
                .setNegativeButton("Đóng", null)
                .show();
    }

    private void addKeep(EditText f, String id, String name) {
        String cur = f.getText().toString().trim();
        for (String t : cur.split("[,;]")) if (t.trim().equals(id)) { toast("Đã có trong danh sách giữ"); return; }
        f.setText(cur.isEmpty() ? id : cur + ", " + id);
        saveSoulOpts();
        toast("Giữ " + name + " (mã " + id + ")");
        loadSoulBag();
    }

    private void refreshSoul() {
        boolean busy = hnRunning || hnLoading;
        hnLoad.setEnabled(!busy);
        hnLoad.setAlpha(busy ? 0.4f : 1f);
        hnGo.setEnabled(!busy && hnAlive);
        hnGo.setAlpha(!busy && hnAlive ? 1f : 0.4f);
        hnStop.setEnabled(hnRunning);
        hnStop.setAlpha(hnRunning ? 1f : 0.4f);
        hnState.setTextColor(busy ? Ui.OK : Ui.DIM);
        for (View v : new View[]{hnUser, hnPass, hnMax, hnSkills, hnIds, hnFull, hnAutoLock}) v.setEnabled(!hnRunning);
        for (CheckBox q : hnQ) q.setEnabled(!hnRunning);
    }

    /** TS Legend: chấm màu trên tab + giữ dịch vụ nền khi đang lật ô / ghép hồn / còn kết nối. */
    private void updateLegendState() {
        if (!legend) return;
        String ns = (lkRunning || hnRunning || hnLoading) ? "running" : hnAlive ? "online" : "offline";
        if (!ns.equals(state)) {
            state = ns;
            if (listener != null) listener.onStateChanged(this);
        }
    }

    /** Hai ô số cạnh nhau, mỗi ô có nhãn riêng (gọn hơn xếp dọc). */
    private LinearLayout pairFields(Context c, String la, EditText a, String lb, EditText b) {
        LinearLayout r = new LinearLayout(c);
        r.setOrientation(LinearLayout.HORIZONTAL);
        for (int i = 0; i < 2; i++) {
            LinearLayout col = new LinearLayout(c);
            col.setOrientation(LinearLayout.VERTICAL);
            col.addView(label(c, i == 0 ? la : lb));
            col.addView(i == 0 ? a : b);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1f);
            if (i == 1) lp.leftMargin = Ui.dp(c, 8);
            r.addView(col, lp);
        }
        return r;
    }

    // ---------- 2K: tập trung đội rồi leo tháp ----------
    private LinearLayout build2k(Context c) {
        tkCard = Ui.card(c, "2K — Tập trung đội rồi leo tháp");
        tkCard.addView(Ui.text(c, "Vào tháp → mời đội ở Thông Đạo → đủ người tự leo 32 tầng → về Cửa Thành. "
                + "Skill / pet lấy ở ⚔ Đội hình › Nhị Kiều · 2K.", 12, Ui.DIM));
        tkCard.addView(label(c, "Người ngoài (tên nhân vật, tối đa 4)"));
        for (int i = 0; i < tkNames.length; i += 2) {
            LinearLayout r = Ui.row(c);
            for (int j = i; j < i + 2; j++) {
                tkNames[j] = Ui.field(c, "Tên thành viên " + (j + 1), false);
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1f);
                lp.bottomMargin = Ui.dp(c, 8);
                if (j > i) lp.leftMargin = Ui.dp(c, 6);
                r.addView(tkNames[j], lp);
                tkNames[j].addTextChangedListener(new android.text.TextWatcher() {
                    @Override public void beforeTextChanged(CharSequence a, int b, int d, int e) {}
                    @Override public void onTextChanged(CharSequence a, int b, int d, int e) {}
                    @Override public void afterTextChanged(android.text.Editable a) { show2kPets(tkLast); }
                });
            }
            tkCard.addView(r);
        }
        tkBots = Ui.check(c, "Mời cả các tab bot đang online", true);
        tkAuto = Ui.check(c, "Đủ người thì tự chạy", true);
        tkCard.addView(tkBots);
        tkCard.addView(tkAuto);
        tkCard.addView(label(c, "Thứ tự mời vào đội (vào trước đứng trước, được ra nhiều võ tướng hơn)"));
        android.widget.RadioGroup og = new android.widget.RadioGroup(c);
        tkNamesFirst = new android.widget.RadioButton(c);
        tkBotsFirst = new android.widget.RadioButton(c);
        tkNamesFirst.setText("Người ngoài trước (ô 1 → 4), rồi tab bot");
        tkBotsFirst.setText("Tab bot trước, rồi người ngoài (ô 1 → 4)");
        for (android.widget.RadioButton b : new android.widget.RadioButton[]{tkNamesFirst, tkBotsFirst}) {
            b.setTextColor(Ui.TEXT);
            b.setTextSize(15);
            b.setButtonTintList(android.content.res.ColorStateList.valueOf(Ui.ACCENT));
            b.setId(View.generateViewId());
            og.addView(b);
        }
        tkNamesFirst.setChecked(true);
        tkCard.addView(og);
        tkCard.addView(Ui.text(c, "Bot mời từng người: người trước vào đội rồi mới mời người sau. "
                + "Ai chưa tới điểm tập trung thì tạm bỏ qua; chờ 40 giây không đồng ý thì mời người kế.", 12, Ui.DIM));
        tkCard.addView(label(c, "Võ tướng"));
        android.widget.RadioGroup rg = new android.widget.RadioGroup(c);
        tkUsePet = new android.widget.RadioButton(c);
        tkCart = new android.widget.RadioButton(c);
        tkUsePet.setText("Dùng pet (theo Đội hình Nhị Kiều · 2K)");
        tkCart.setText("Không dùng pet, cất hết vào xe ngựa");
        for (android.widget.RadioButton b : new android.widget.RadioButton[]{tkUsePet, tkCart}) {
            b.setTextColor(Ui.TEXT);
            b.setTextSize(15);
            b.setButtonTintList(android.content.res.ColorStateList.valueOf(Ui.ACCENT));
            b.setId(View.generateViewId());
            rg.addView(b);
        }
        tkUsePet.setChecked(true);
        rg.setOnCheckedChangeListener((g, id) -> show2kPets(tkLast));
        tkCard.addView(rg);
        tkPetInfo = Ui.text(c, "", 13, Ui.ACCENT);
        tkPetInfo.setPadding(0, Ui.dp(c, 2), 0, Ui.dp(c, 6));
        tkCard.addView(tkPetInfo);
        tkFails = Ui.number(c, "10", "10");
        LinearLayout fr = Ui.row(c);
        TextView fl = label(c, "Thua thì hồi đầy đánh lại; thua liền bao nhiêu lần thì đứng tại chỗ");
        fr.addView(fl, new LinearLayout.LayoutParams(0, -2, 1f));
        LinearLayout.LayoutParams flp = new LinearLayout.LayoutParams(Ui.dp(c, 72), -2);
        flp.leftMargin = Ui.dp(c, 8);
        flp.bottomMargin = 0;
        fr.addView(tkFails, flp);
        tkCard.addView(fr);
        LinearLayout r1 = Ui.row(c);
        tkGather = Ui.button(c, "📍  Tập trung 2K", Ui.OK);
        tkGo = Ui.button(c, "▶  Chạy luôn", Ui.ACCENT);
        tkGather.setOnClickListener(v -> on2kGather());
        tkGo.setOnClickListener(v -> Py.call(r -> { if (!r.optBoolean("ok")) toast(r.optString("error")); poll(); },
                "tower2k_go", tab));
        r1.addView(tkGather);
        r1.addView(tkGo);
        tkCard.addView(r1);
        LinearLayout r2 = Ui.row(c);
        tkStop = Ui.button(c, "■  Dừng 2K", Ui.BAD);
        tkStop.setOnClickListener(v -> Py.call(r -> poll(), "stop", tab));
        r2.addView(tkStop);
        tkCard.addView(r2);
        int gap = Ui.dp(c, 6);
        tkLine = Ui.text(c, "", 15, Ui.TEXT);
        tkLine.setTypeface(Typeface.DEFAULT_BOLD);
        tkMembers = Ui.text(c, "", 13, Ui.TEXT);
        tkHist = Ui.text(c, "", 12, 0xFFC9CED6);
        for (TextView t : new TextView[]{tkLine, tkMembers, tkHist}) {
            t.setBackground(Ui.round(c, Ui.FIELD, 8));
            t.setPadding(gap + gap, gap, gap, gap);
            t.setVisibility(GONE);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
            lp.topMargin = gap;
            tkCard.addView(t, lp);
        }
        show2kPets(null);
        return tkCard;
    }

    private List<String> tkNameList() {
        List<String> out = new ArrayList<>();
        for (EditText e : tkNames) {
            String n = e.getText().toString().trim();
            if (!n.isEmpty()) out.add(n);
        }
        return out;
    }

    private void on2kGather() {
        if (!"online".equals(state)) {
            toast("Tab này chưa đăng nhập hoặc đang chạy");
            return;
        }
        saveChoices();
        if (!tkBots.isChecked()) {
            start2k(new ArrayList<>());
            return;
        }
        Py.call(r -> {
            JSONArray all = r.optJSONArray("tabs");
            List<String> ids = new ArrayList<>();
            for (int i = 0; all != null && i < all.length(); i++) {
                JSONObject t = all.optJSONObject(i);
                if (t == null || tab.equals(t.optString("tab")) || t.optBoolean("busy")) continue;
                ids.add(t.optString("tab"));
            }
            int room = 4 - tkNameList().size();
            if (ids.size() > room) {
                toast("Party tối đa 5 người — chỉ mời " + Math.max(0, room) + " tab bot đầu");
                ids = new ArrayList<>(ids.subList(0, Math.max(0, room)));
            }
            tkBotsGuess = ids.size();
            start2k(ids);
        }, "party_status");
    }

    private void start2k(List<String> ids) {
        JSONObject opts = buildOpts();
        JSONArray mem = new JSONArray();
        JSONObject per = new JSONObject();
        try {
            for (String id : ids) {
                mem.put(id);
                JSONObject o = listener.optsOf(id);
                if (o != null) per.put(id, o.put("tower2k", opts.optJSONObject("tower2k")));
            }
            opts.put("_tabs", per);
        } catch (Exception ignored) {}
        toast(ids.isEmpty() && tkNameList().isEmpty() ? "2K: đi một mình" : "2K: đang vào tháp và mời đội…");
        Py.call(r -> { if (!r.optBoolean("ok")) toast(r.optString("error")); poll(); },
                "tower2k", tab, mem.toString(), opts.toString());
    }

    /** Dòng "mỗi người ra được mấy võ tướng" theo số người trong đội (10 ô trận trừ số người, chia đều). */
    private void show2kPets(JSONObject t) {
        if (tkPetInfo == null) return;
        if (tkCart.isChecked()) {
            String s = "Không dùng pet: trước khi leo bot thu pet đi theo rồi cất hết võ tướng vào xe ngựa "
                    + "(cả các tab bot trong đội).";
            if (t != null && t.has("carried")) s += "\nĐang mang theo: " + t.optInt("carried") + " con";
            s += "\nXong 2K pet vẫn nằm trong xe ngựa, nhớ rút ra trước khi đi train.";
            tkPetInfo.setText(s);
            return;
        }
        int size;
        boolean live = t != null && t.optInt("party_size", 0) > 1;
        if (live) size = t.optInt("party_size");
        else size = Math.min(5, 1 + tkNameList().size() + (tkBots.isChecked() ? tkBotsGuess : 0));
        int free = 10 - size, base = free / size, extra = free % size;
        StringBuilder sb = new StringBuilder();
        sb.append(live ? "Đội đang có " : "Dự kiến đội ").append(size).append(" người → mình ra được ")
                .append(base + (extra > 0 ? 1 : 0)).append(" võ tướng (tính cả pet đi theo)");
        if (size > 1) {
            sb.append("\nCả đội: ");
            for (int i = 0; i < size; i++) sb.append(i > 0 ? " / " : "").append(base + (i < extra ? 1 : 0));
            sb.append("  (người vào trước được thêm)");
        }
        if (t != null && !t.isNull("pets_seen") && t.has("pets_seen"))
            sb.append("\nTrận vừa rồi mình ra ").append(t.optInt("pets_seen")).append(" võ tướng");
        tkPetInfo.setText(sb.toString());
    }

    private void apply2k(JSONObject t, String task) {
        tkLast = t;
        boolean on = t != null;
        for (TextView v : new TextView[]{tkLine, tkMembers, tkHist}) v.setVisibility(on ? VISIBLE : GONE);
        boolean gathering = on && "gather".equals(t.optString("phase")) && "tower2k".equals(task);
        tkGo.setEnabled(gathering);
        tkGo.setAlpha(gathering ? 1f : 0.4f);
        show2kPets(t);
        if (!on) return;
        String phase = t.optString("phase");
        StringBuilder h = new StringBuilder();
        if ("run".equals(phase) || t.has("floor_no")) {
            h.append(t.optString("label", "")).append("  (map ").append(t.optInt("scene")).append(")");
            h.append("\nTrận ").append(t.optInt("won")).append("/").append(t.optInt("fights"));
            h.append("  ·  Thua liền ").append(t.optInt("fails")).append("/").append(t.optInt("max_fails", 10));
            h.append("\n").append(t.optString("state", ""));
        } else {
            h.append(t.optString("state", ""));
        }
        tkLine.setText(h.toString());
        tkLine.setTextColor("done".equals(phase) ? Ui.OK : "stopped".equals(phase) ? Ui.WARN : Ui.TEXT);
        JSONArray m = t.optJSONArray("members");
        StringBuilder ms = new StringBuilder();
        if (m != null) for (int i = 0; i < m.length(); i++) {
            JSONObject o = m.optJSONObject(i);
            if (o == null) continue;
            ms.append(i > 0 ? "\n" : "").append(o.optBoolean("ok") ? "✅ " : "⏳ ").append(o.optString("name"))
                    .append(" (").append(o.optString("kind")).append(") — ").append(o.optString("state"));
        }
        tkMembers.setText(ms.length() == 0 ? ("member".equals(phase) ? "Tab này là thành viên, đi theo đội trưởng"
                : "Không mời ai — đi một mình") : ms.toString());
        JSONArray hi = t.optJSONArray("history");
        StringBuilder hs = new StringBuilder();
        if (hi != null) for (int i = hi.length() - 1; i >= 0; i--) {
            JSONObject o = hi.optJSONObject(i);
            if (o == null) continue;
            int sec = o.optInt("secs");
            hs.append("✓ ").append(o.optString("label")).append(" — ").append(o.optInt("fights")).append(" trận, ")
                    .append(sec / 60).append("p").append(String.format(VI, "%02d", sec % 60)).append("s");
            if (i > 0) hs.append('\n');
        }
        tkHist.setText(hs.length() == 0 ? "Chưa qua tầng nào" : hs.toString());
    }

    // ---------- đội hình theo chế độ (Boss TG / 40 NPC / Nhị Kiều) ----------
    /** Một khung chọn pet ra trận, skill đánh, skill buff. Mỗi chế độ một khung, lưu riêng theo ``prefix``. */
    private class LoadoutBox {
        final String prefix;
        final Spinner pet, charSkill, petSkill, charBuff, charBuffTgt, petBuff, petBuffTgt;
        /** Đi party: võ tướng đưa lên đầu danh sách để ra trận (40 NPC / Nhị Kiều). */
        final Spinner[] partyPets = new Spinner[3];
        final TextView hint;
        String sig = "";
        JSONObject data;

        final boolean withSkills;

        LoadoutBox(Context c, LinearLayout box, String title, String prefix) {
            this(c, box, title, prefix, true);
        }

        /** ``withSkills`` false (Boss TG): không có ô chọn skill đánh, bot tự đánh skill tốn SP cao nhất. */
        LoadoutBox(Context c, LinearLayout box, String title, String prefix, boolean withSkills) {
            this.prefix = prefix;
            this.withSkills = withSkills;
            TextView h = Ui.text(c, title, 14, Ui.TEXT);
            h.setTypeface(Typeface.DEFAULT_BOLD);
            h.setPadding(0, Ui.dp(c, 10), 0, Ui.dp(c, 2));
            box.addView(h);
            hint = Ui.text(c, "Đăng nhập để chọn pet và skill", 12, Ui.DIM);
            box.addView(hint);
            pet = spinner(c);
            charSkill = spinner(c);
            petSkill = spinner(c);
            charBuff = spinner(c);
            charBuffTgt = spinner(c);
            petBuff = spinner(c);
            petBuffTgt = spinner(c);
            box.addView(label(c, "Pet ra trận"));
            box.addView(pet, spLp(c));
            if (withSkills) {
                box.addView(label(c, "Skill đánh của nhân vật"));
                box.addView(charSkill, spLp(c));
                box.addView(label(c, "Skill đánh của pet"));
                box.addView(petSkill, spLp(c));
            }
            box.addView(label(c, "Buff của nhân vật"));
            box.addView(pair(c, charBuff, charBuffTgt));
            box.addView(label(c, "Buff của pet"));
            box.addView(pair(c, petBuff, petBuffTgt));
            for (int i = 0; i < partyPets.length; i++) partyPets[i] = spinner(c);
            if (withSkills) {
                box.addView(label(c, "Võ tướng xuất chiến khi đi party (theo thứ tự)"));
                for (Spinner sp : partyPets) box.addView(sp, spLp(c));
                box.addView(Ui.text(c, "Đi party mỗi người chỉ ra vài con (10 ô trừ số người): pet ra trận + các con chọn ở đây.",
                        12, Ui.DIM));
            }
            box.addView(Ui.text(c, withSkills
                    ? "Thiếu SP / chưa học thì bot tự đánh. Hồi sinh, giải khống chế, giải buff địch luôn ưu tiên trước."
                    : "Tự đánh skill dame tốn SP cao nhất. Ưu tiên giải Đẩu Chuyển, hồi sinh, giải khống chế, giải buff boss; SP dưới 30% thì hồi SP. Hồi đầy trước mỗi trận, hết thuốc thì dừng.", 12, Ui.DIM));
            String[] tg = {"lên Pet", "lên Nhân vật"};
            setItems(charBuffTgt, new long[]{1, 2}, tg, prefs.getLong(prefix + "char_buff_tgt", 1));
            setItems(petBuffTgt, new long[]{1, 2}, tg, prefs.getLong(prefix + "pet_buff_tgt", 1));
            pet.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
                @Override public void onItemSelected(android.widget.AdapterView<?> p, View v, int pos, long id) { fillPetSkills(); }
                @Override public void onNothingSelected(android.widget.AdapterView<?> p) {}
            });
            enable(false);
        }

        void enable(boolean on) {
            for (Spinner sp : new Spinner[]{pet, charSkill, petSkill, charBuff, charBuffTgt, petBuff, petBuffTgt,
                    partyPets[0], partyPets[1], partyPets[2]}) {
                sp.setEnabled(on);
                sp.setAlpha(on ? 1f : 0.5f);
            }
            hint.setVisibility(on ? GONE : VISIBLE);
        }

        private long keep(Spinner sp, String key) {
            return sp.getTag() == null ? prefs.getLong(prefix + key, 0) : selectedId(sp);
        }

        private JSONArray petSkills(long pid) {
            if (data == null) return null;
            if (pid == 0) pid = data.optLong("active_pet", 0);
            JSONArray pets = data.optJSONArray("pets");
            if (pets != null) for (int i = 0; i < pets.length(); i++) {
                JSONObject p = pets.optJSONObject(i);
                if (p != null && p.optLong("id") == pid) return p.optJSONArray("skills");
            }
            return null;
        }

        void fillPetSkills() {
            if (data == null) return;
            long keepSkill = keep(petSkill, "pet_skill");
            long keepBuff = keep(petBuff, "pet_buff");
            JSONArray sk = petSkills(selectedId(pet));
            fillSkills(petSkill, sk, true, "Tự động", keepSkill);
            fillSkills(petBuff, sk, false, "Không buff", keepBuff);
        }

        void apply(JSONObject lo) {
            if (lo == null) return;
            String s = lo.toString();
            if (s.equals(sig)) return;
            sig = s;
            data = lo;
            JSONArray pets = lo.optJSONArray("pets");
            List<Long> ids = new ArrayList<>();
            List<String> labels = new ArrayList<>();
            ids.add(0L);
            labels.add("Giữ pet đang dùng");
            if (pets != null) for (int i = 0; i < pets.length(); i++) {
                JSONObject p = pets.optJSONObject(i);
                if (p == null) continue;
                ids.add(p.optLong("id"));
                String nm = p.optString("name");
                if (p.optLong("id") == lo.optLong("active_pet", -1)) nm += "  (đang dùng)";
                labels.add(nm);
            }
            long[] a = new long[ids.size()];
            for (int i = 0; i < a.length; i++) a[i] = ids.get(i);
            long keepPet = keep(pet, "pet");
            setItems(pet, a, labels.toArray(new String[0]), keepPet);
            labels.set(0, "Không chọn");
            for (int i = 0; i < partyPets.length; i++)
                setItems(partyPets[i], a, labels.toArray(new String[0]), keep(partyPets[i], "party_pet" + i));
            JSONArray cs = lo.optJSONArray("char_skills");
            long keepCS = keep(charSkill, "char_skill");
            long keepCB = keep(charBuff, "char_buff");
            fillSkills(charSkill, cs, true, "Tự động", keepCS);
            fillSkills(charBuff, cs, false, "Không buff", keepCB);
            fillPetSkills();
            enable(cs != null && cs.length() > 0);
        }

        void save(SharedPreferences.Editor e) {
            if (pet.getTag() != null) {
                e.putLong(prefix + "pet", selectedId(pet)).putLong(prefix + "char_skill", selectedId(charSkill))
                        .putLong(prefix + "pet_skill", selectedId(petSkill)).putLong(prefix + "char_buff", selectedId(charBuff))
                        .putLong(prefix + "pet_buff", selectedId(petBuff));
                for (int i = 0; i < partyPets.length; i++)
                    e.putLong(prefix + "party_pet" + i, selectedId(partyPets[i]));
            }
            e.putLong(prefix + "char_buff_tgt", selectedId(charBuffTgt)).putLong(prefix + "pet_buff_tgt", selectedId(petBuffTgt));
        }

        /** Ghi lựa chọn vào ``o`` (chưa đăng nhập thì lấy lựa chọn đã lưu lần trước). */
        JSONObject put(JSONObject o) throws org.json.JSONException {
            JSONArray pp = new JSONArray();
            if (withSkills) for (int i = 0; i < partyPets.length; i++) {
                long id = keep(partyPets[i], "party_pet" + i);
                if (id != 0) pp.put(id);
            }
            o.put("party_pets", pp);
            return o.put("pet_id", keep(pet, "pet"))
                    .put("char_skill", withSkills ? keep(charSkill, "char_skill") : 0)
                    .put("pet_skill", withSkills ? keep(petSkill, "pet_skill") : 0)
                    .put("char_buff", keep(charBuff, "char_buff"))
                    .put("char_buff_target", selectedId(charBuffTgt) == 2 ? "char" : "pet")
                    .put("pet_buff", keep(petBuff, "pet_buff"))
                    .put("pet_buff_target", selectedId(petBuffTgt) == 2 ? "char" : "pet");
        }
    }

    private LinearLayout pair(Context c, Spinner a, Spinner b) {
        LinearLayout r = new LinearLayout(c);
        r.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams la = new LinearLayout.LayoutParams(0, Ui.dp(c, 44), 2f);
        LinearLayout.LayoutParams lb = new LinearLayout.LayoutParams(0, Ui.dp(c, 44), 1.2f);
        lb.leftMargin = Ui.dp(c, 6);
        r.addView(a, la);
        r.addView(b, lb);
        LinearLayout.LayoutParams lr = new LinearLayout.LayoutParams(-1, -2);
        lr.bottomMargin = Ui.dp(c, 8);
        r.setLayoutParams(lr);
        return r;
    }

    private static LinearLayout.LayoutParams spLp(Context c) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, Ui.dp(c, 44));
        lp.bottomMargin = Ui.dp(c, 8);
        return lp;
    }

    private Spinner spinner(Context c) {
        Spinner sp = new Spinner(c);
        sp.setBackground(Ui.round(c, Ui.FIELD, 8));
        sp.setPadding(Ui.dp(c, 6), 0, 0, 0);
        return sp;
    }

    /** Mỗi spinner giữ danh sách id song song với nhãn (tag). */
    private void setItems(Spinner sp, long[] ids, String[] labels, long selected) {
        ArrayAdapter<String> ad = new ArrayAdapter<String>(getContext(), android.R.layout.simple_spinner_item, labels) {
            @Override public View getView(int pos, View v, android.view.ViewGroup parent) {
                TextView t = (TextView) super.getView(pos, v, parent);
                t.setTextColor(Ui.TEXT);
                t.setTextSize(14);
                t.setSingleLine(true);
                return t;
            }
        };
        ad.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        sp.setTag(ids);
        sp.setAdapter(ad);
        int idx = 0;
        for (int i = 0; i < ids.length; i++) if (ids[i] == selected) idx = i;
        sp.setSelection(idx);
    }

    private static long selectedId(Spinner sp) {
        Object t = sp.getTag();
        if (!(t instanceof long[])) return 0;
        long[] ids = (long[]) t;
        int i = sp.getSelectedItemPosition();
        return i >= 0 && i < ids.length ? ids[i] : 0;
    }

    private static boolean isAttack(int cat) { return cat == 1 || cat == 2 || cat == 3; }
    private static boolean isBuff(int cat) { return cat == 4 || cat == 9 || cat == 19; }

    private void fillSkills(Spinner sp, JSONArray skills, boolean attack, String none, long selected) {
        List<Long> ids = new ArrayList<>();
        List<String> labels = new ArrayList<>();
        ids.add(0L);
        labels.add(none);
        if (skills != null) for (int i = 0; i < skills.length(); i++) {
            JSONObject k = skills.optJSONObject(i);
            if (k == null) continue;
            int cat = k.optInt("cat");
            if (attack ? !isAttack(cat) : !isBuff(cat)) continue;
            ids.add(k.optLong("id"));
            labels.add(k.optString("name") + "  (" + k.optInt("cost") + " SP)");
        }
        long[] a = new long[ids.size()];
        for (int i = 0; i < a.length; i++) a[i] = ids.get(i);
        setItems(sp, a, labels.toArray(new String[0]), selected);
    }

    private static LinearLayout indent(Context c) {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(Ui.dp(c, 32), 0, 0, Ui.dp(c, 4));
        return l;
    }

    private static TextView label(Context c, String s) {
        TextView t = Ui.text(c, s, 13, Ui.DIM);
        t.setPadding(0, Ui.dp(c, 2), 0, Ui.dp(c, 4));
        return t;
    }

    private static void bindToggle(CheckBox cb, View opts) {
        opts.setVisibility(cb.isChecked() ? VISIBLE : GONE);
        cb.setOnCheckedChangeListener((b, on) -> opts.setVisibility(on ? VISIBLE : GONE));
    }

    // ---------- lưu / nạp lựa chọn ----------
    private void restore() {
        user.setText(prefs.getString("user", ""));
        pass.setText(prefs.getString("pw", ""));
        rememberPw.setChecked(prefs.contains("pw"));
        String sv = prefs.getString("server", null);
        int i = sv == null ? -1 : serverIds.indexOf(sv);
        if (i < 0) i = Math.max(0, serverIds.indexOf("ts_realm"));
        if (!serverIds.isEmpty()) server.setSelection(i);
        cWb.setChecked(prefs.getBoolean("wb", true));
        cWbTickets.setChecked(prefs.getBoolean("wb_tickets", true));
        cWbBuy.setChecked(prefs.getBoolean("wb_buy", false));
        wbGoal.setText(prefs.getString("wb_goal", "5000000"));
        cNk.setChecked(prefs.getBoolean("nk", false));
        cNpc.setChecked(prefs.getBoolean("npc", false));
        npcLosses.setText(prefs.getString("npc_losses0", "0"));
        cPbDon.setChecked(prefs.getBoolean("pb_don", false));
        cPbDoi.setChecked(prefs.getBoolean("pb_doi", false));
        pbLevel.setText(prefs.getString("pb_level", "50"));
        cbQty.setText(prefs.getString("cb_qty", "40"));
        cbSlots.setText(prefs.getString("cb_slots", "3"));
        cbRounds.setText(prefs.getString("cb_rounds", "0"));
        cbBreak.setChecked(prefs.getBoolean("cb_break", true));
        cbKeepVal.setText(prefs.getString("cb_keep_val", "27"));
        cbKeepLv.setText(prefs.getString("cb_keep_lv", "0"));
        for (int k = 0; k < tkNames.length; k++) tkNames[k].setText(prefs.getString("tk_name" + k, ""));
        tkBots.setChecked(prefs.getBoolean("tk_bots", true));
        tkAuto.setChecked(prefs.getBoolean("tk_auto", true));
        if (prefs.getBoolean("tk_cart", false)) tkCart.setChecked(true); else tkUsePet.setChecked(true);
        if (prefs.getBoolean("tk_bots_first", false)) tkBotsFirst.setChecked(true); else tkNamesFirst.setChecked(true);
        tkFails.setText(prefs.getString("tk_fails", "10"));
    }

    private void applyPetSkills(JSONObject lo) {
        if (lo == null) return;
        JSONArray pets = lo.optJSONArray("pets");
        if (pets == null || pets.length() == 0) return;
        String sig = pets.toString();
        if (sig.equals(petSkSig)) return;
        petSkSig = sig;
        Context c = getContext();
        java.util.Map<Long, Long> keep = petSkillChoices();
        petSkBox.removeAllViews();
        petSk.clear();
        for (int i = 0; i < pets.length(); i++) {
            JSONObject p = pets.optJSONObject(i);
            if (p == null) continue;
            long pid = p.optLong("id");
            JSONArray sk = p.optJSONArray("skills");
            List<Long> ids = new ArrayList<>();
            List<String> labels = new ArrayList<>();
            ids.add(0L);
            labels.add("Tự động");
            if (sk != null) for (int j = 0; j < sk.length(); j++) {
                JSONObject k = sk.optJSONObject(j);
                if (k == null || k.optInt("cat") == 0) continue;
                ids.add(k.optLong("id"));
                labels.add(k.optString("name") + "  (" + k.optInt("cost") + " SP)");
            }
            long[] a = new long[ids.size()];
            for (int j = 0; j < a.length; j++) a[j] = ids.get(j);
            Spinner sp = spinner(c);
            Long sel = keep.get(pid);
            setItems(sp, a, labels.toArray(new String[0]), sel != null ? sel : prefs.getLong("petsk_" + pid, 0));
            petSkBox.addView(label(c, p.optString("name")));
            petSkBox.addView(sp, spLp(c));
            petSk.put(pid, sp);
        }
    }

    /** Lựa chọn hiện tại (chưa có ô thì lấy lần lưu trước). */
    private java.util.Map<Long, Long> petSkillChoices() {
        java.util.Map<Long, Long> out = new java.util.HashMap<>();
        for (java.util.Map.Entry<Long, Spinner> e : petSk.entrySet()) out.put(e.getKey(), selectedId(e.getValue()));
        return out;
    }

    private void saveChoices() {
        SharedPreferences.Editor e = prefs.edit()
                .putBoolean("wb", cWb.isChecked()).putBoolean("wb_tickets", cWbTickets.isChecked())
                .putBoolean("wb_buy", cWbBuy.isChecked())
                .putString("wb_goal", wbGoal.getText().toString())
                .putBoolean("nk", cNk.isChecked()).putBoolean("npc", cNpc.isChecked())
                .putString("npc_losses0", npcLosses.getText().toString())
                .putBoolean("pb_don", cPbDon.isChecked()).putBoolean("pb_doi", cPbDoi.isChecked())
                .putString("pb_level", pbLevel.getText().toString())
                .putBoolean("tk_bots", tkBots.isChecked()).putBoolean("tk_auto", tkAuto.isChecked())
                .putBoolean("tk_cart", tkCart.isChecked()).putString("tk_fails", tkFails.getText().toString())
                .putBoolean("tk_bots_first", tkBotsFirst.isChecked());
        for (int i = 0; i < tkNames.length; i++) e.putString("tk_name" + i, tkNames[i].getText().toString().trim());
        loWb.save(e);
        loNpc.save(e);
        loNk.save(e);
        for (java.util.Map.Entry<Long, Long> ps : petSkillChoices().entrySet())
            e.putLong("petsk_" + ps.getKey(), ps.getValue());
        e.apply();
    }

    String savedUser() { return prefs.getString("user", ""); }

    void forget() { prefs.edit().clear().apply(); }

    // ---------- hành động ----------
    private void onLoginClick() {
        if (!"offline".equals(state) && !"error".equals(state)) {
            Py.call(r -> poll(), "logout", tab);
            return;
        }
        String u = user.getText().toString().trim();
        String pw = pass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw) || serverIds.isEmpty()) {
            toast("Nhập tên đăng nhập và mật khẩu");
            return;
        }
        String sv = serverIds.get(server.getSelectedItemPosition());
        SharedPreferences.Editor e = prefs.edit();
        if (remember.isChecked()) e.putString("user", u).putString("server", sv);
        else e.remove("user").remove("server");
        if (rememberPw.isChecked()) e.putString("pw", pw); else e.remove("pw");
        e.apply();
        if (!rememberPw.isChecked()) pass.setText("");
        state = "logging_in";
        refreshButtons();
        Py.call(r -> { if (!r.optBoolean("ok")) toast(r.optString("error")); poll(); },
                "login", tab, u, pw, sv);
    }

    private void onRunClick() {
        JSONArray feats = buildFeats(false);
        if (feats.length() == 0) {
            toast("Chọn ít nhất một hoạt động");
            return;
        }
        saveChoices();
        Py.call(r -> { if (!r.optBoolean("ok")) toast(r.optString("error")); poll(); },
                "run", tab, feats.toString(), buildOpts().toString());
    }

    private JSONArray buildFeats(boolean partyOnly) {
        JSONArray feats = new JSONArray();
        if (cWb.isChecked() && !partyOnly) feats.put("world_boss");
        if (cNk.isChecked()) feats.put("nhi_kieu");
        if (cNpc.isChecked()) feats.put("npc40");
        if (cPbDon.isChecked() && !partyOnly) feats.put("pb_don");
        if (cPbDoi.isChecked() && !partyOnly) feats.put("pb_doi");
        return feats;
    }

    /** Tuỳ chọn chạy của tab này (đội hình 40 NPC / Nhị Kiều, boss, phó bản). */
    JSONObject buildOpts() {
        JSONObject opts = new JSONObject();
        try {
            opts.put("world_boss", loWb.put(new JSONObject())
                    .put("use_tickets", cWbTickets.isChecked() || cWbBuy.isChecked())
                    .put("auto_buy", cWbBuy.isChecked())
                    .put("damage_goal", num(wbGoal, 5000000)));
            opts.put("loadouts", new JSONObject()
                    .put("npc40", loNpc.put(new JSONObject()))
                    .put("nhi_kieu", loNk.put(new JSONObject())));
            opts.put("max_losses", new JSONObject().put("npc40", Math.max(0, num(npcLosses, 0))).put("nhi_kieu", 0));
            opts.put("team_dungeon_level", num(pbLevel, 50));
            JSONArray nm = new JSONArray();
            for (String n : tkNameList()) nm.put(n);
            opts.put("tower2k", new JSONObject().put("names", nm)
                    .put("pet_mode", tkCart.isChecked() ? "cart" : "use")
                    .put("invite_order", tkBotsFirst.isChecked() ? "bots_first" : "names_first")
                    .put("max_fails", Math.max(1, num(tkFails, 10)))
                    .put("auto_start", tkAuto.isChecked()));
            JSONObject ps = new JSONObject();
            for (java.util.Map.Entry<Long, Long> e : petSkillChoices().entrySet())
                if (e.getValue() != 0) ps.put(String.valueOf(e.getKey()), e.getValue());
            opts.put("pet_skills", ps);
        } catch (Exception ignored) {}
        return opts;
    }

    private void onPartyClick() {
        JSONArray feats = buildFeats(true);
        if (!"online".equals(state)) {
            toast("Tab này chưa đăng nhập hoặc đang chạy");
            return;
        }
        saveChoices();
        Py.call(r -> {
            JSONArray all = r.optJSONArray("tabs");
            List<String> ids = new ArrayList<>();
            List<String> names = new ArrayList<>();
            for (int i = 0; all != null && i < all.length(); i++) {
                JSONObject t = all.optJSONObject(i);
                if (t == null || tab.equals(t.optString("tab")) || t.optBoolean("busy")) continue;
                ids.add(t.optString("tab"));
                String nm = t.isNull("char") ? t.optString("user") : t.optString("char");
                names.add(nm + "  (map " + t.optString("map") + ")");
            }
            if (ids.isEmpty()) {
                toast("Không có tab nào khác đang đăng nhập và rảnh");
                return;
            }
            boolean[] pick = new boolean[ids.size()];
            java.util.Arrays.fill(pick, true);
            new android.app.AlertDialog.Builder(getContext())
                    .setTitle("Chọn thành viên party")
                    .setMultiChoiceItems(names.toArray(new String[0]), pick, (d, w, on) -> pick[w] = on)
                    .setPositiveButton("Chạy", (d, w) -> startParty(feats, ids, pick))
                    .setNeutralButton("Chỉ lập party", (d, w) -> formParty(ids, pick))
                    .setNegativeButton("Huỷ", null)
                    .show();
        }, "party_status");
    }

    private void formParty(List<String> ids, boolean[] pick) {
        JSONArray mem = new JSONArray();
        for (int i = 0; i < ids.size(); i++) if (pick[i]) mem.put(ids.get(i));
        if (mem.length() == 0) { toast("Chưa chọn thành viên"); return; }
        toast("Đang mời vào đội — các tab phải đứng cùng map với đội trưởng");
        Py.call(r -> { if (!r.optBoolean("ok")) toast(r.optString("error")); poll(); },
                "form_party", tab, mem.toString());
    }

    private void startParty(JSONArray feats, List<String> ids, boolean[] pick) {
        if (feats.length() == 0) {
            toast("Tick 40 NPC hoặc Nhị Kiều trước (hoặc bấm 'Chỉ lập party')");
            return;
        }
        JSONArray mem = new JSONArray();
        JSONObject opts = buildOpts();
        JSONObject per = new JSONObject();
        try {
            for (int i = 0; i < ids.size(); i++) {
                if (!pick[i]) continue;
                mem.put(ids.get(i));
                JSONObject o = listener.optsOf(ids.get(i));
                if (o != null) per.put(ids.get(i), o);
            }
            opts.put("_tabs", per);
        } catch (Exception ignored) {}
        if (mem.length() == 0) {
            toast("Chưa chọn thành viên");
            return;
        }
        Py.call(r -> { if (!r.optBoolean("ok")) toast(r.optString("error")); poll(); },
                "run_party", tab, mem.toString(), feats.toString(), opts.toString());
    }

    private static long num(EditText e, long def) {
        try { return Long.parseLong(e.getText().toString().trim()); } catch (Exception x) { return def; }
    }

    private void toast(String s) {
        if (!TextUtils.isEmpty(s)) Toast.makeText(getContext(), s, Toast.LENGTH_SHORT).show();
    }

    // ---------- cập nhật từ Python (MainActivity gọi mỗi giây) ----------
    private boolean polling;

    void poll() {
        if (legend) {                                  // TS Legend không có phiên TS Realm để hỏi
            pollLohk();
            if (hnRunning || hnLoading || hnAlive || curSec == SEC_SOUL) pollSoul();
            return;
        }
        if (lkRunning || curSec == SEC_LOHK) pollLohk();
        if (polling) return;                       // lượt trước chưa về thì bỏ qua
        polling = true;
        Py.call(r -> { polling = false; applyStatus(r); }, "status", tab);
    }

    private void applyStatus(JSONObject s) {
        String st = s.optString("state", "offline");
        String ch = s.isNull("char") ? "" : s.optString("char", "");
        boolean changed = !st.equals(state) || !ch.equals(charName);
        state = st;
        charName = ch;
        String line = "● " + Ui.stateText(st);
        String task = s.optString("task", "");
        if (!task.isEmpty()) line += " — " + taskName(task);
        if ("error".equals(st) && !s.optString("error").isEmpty()) line += ": " + s.optString("error");
        stateLine.setText(line);
        stateLine.setTextColor(Ui.stateColor(st));
        StringBuilder sb = new StringBuilder();
        if (!ch.isEmpty()) sb.append("Nhân vật: ").append(ch);
        if (!s.isNull("map") && s.has("map")) sb.append("   ·   Map ").append(s.opt("map"));
        JSONArray boss = s.optJSONArray("boss");
        if (boss != null && !boss.isNull(0)) sb.append("   ·   Boss TG ").append(boss.opt(0)).append("/").append(boss.opt(1));
        charLine.setText(sb.toString());
        JSONObject pt = s.optJSONObject("party");
        if (pt == null) {
            partyLine.setText(ch.isEmpty() ? "" : "Party: chưa vào đội");
        } else {
            JSONArray nm = pt.optJSONArray("names");
            StringBuilder ps = new StringBuilder("Party ").append(pt.optInt("size")).append(" người");
            ps.append(pt.optBoolean("is_leader") ? " (mình là đội trưởng)" : " · đội trưởng " + pt.optString("leader"));
            if (nm != null && nm.length() > 0) {
                ps.append(": ");
                for (int i = 0; i < nm.length(); i++) ps.append(i > 0 ? ", " : "").append(nm.optString(i));
            }
            partyLine.setText(ps.toString());
        }
        noteLine.setText(s.optString("note", ""));
        applyMini(s.optJSONObject("battle"), s.optJSONObject("tower2k"), task);
        applyBattle(s.optJSONObject("wb"), s.optJSONObject("battle"));
        autoStage(s.optJSONObject("battle"));
        applyNpc40(s.optJSONObject("npc40"), "npc40".equals(task));
        applyCombine(s.optJSONObject("combine"));
        apply2k(s.optJSONObject("tower2k"), task);
        JSONObject lo = s.optJSONObject("loadout");
        for (LoadoutBox b : new LoadoutBox[]{loWb, loNpc, loNk}) b.apply(lo);
        applyPetSkills(lo);
        if (changed) {
            boolean in = "online".equals(st) || "running".equals(st);
            if (in && curSec == SEC_ACC) showSection(Math.max(0, Math.min(SEC_ACC - 1, prefs.getInt("section", SEC_RUN))));
            if (!in && !"logging_in".equals(st)) showSection(SEC_ACC);
            refreshButtons();
            if (listener != null) listener.onStateChanged(this);
        }
    }

    /** Một dòng ngắn trên đầu: đang ở tầng 2K nào, đang đánh lượt mấy (khỏi phải mở tab Trận). */
    private void applyMini(JSONObject b, JSONObject t, String task) {
        StringBuilder sb = new StringBuilder();
        if (t != null && "tower2k".equals(task)) {
            if (t.has("floor_no")) sb.append("🗼 ").append(t.optString("label")).append(" · trận ")
                    .append(t.optInt("won")).append("/").append(t.optInt("fights"));
            else sb.append("🗼 ").append(t.optString("state"));
        }
        if (b != null && b.optBoolean("active")) {
            if (sb.length() > 0) sb.append("   ");
            sb.append("⚔ Đang đánh");
            if (b.optInt("turn") > 0) sb.append(" · lượt ").append(b.optInt("turn"));
        }
        fightMini.setText(sb.toString());
        fightMini.setVisibility(sb.length() == 0 ? GONE : VISIBLE);
    }

    // ---------- hợp vật phẩm ----------
    private void loadBag() {
        Py.call(r -> {
            if (!r.optBoolean("ok")) { toast(r.optString("error")); return; }
            JSONArray items = r.optJSONArray("items");
            int n = items == null ? 0 : items.length();
            if (n == 0) { toast("Túi chưa có món nào hợp được"); return; }
            long[] ids = new long[n];
            String[] labels = new String[n];
            for (int i = 0; i < n; i++) {
                JSONObject o = items.optJSONObject(i);
                ids[i] = o.optLong("tid");
                labels[i] = o.optString("name") + (o.optInt("lv") > 0 ? "  (lv" + o.optInt("lv") + ")" : "")
                        + "  ×" + n(o.optLong("qty"));
            }
            setItems(cbItem, ids, labels, prefs.getLong("cb_tid", 0));
        }, "bag_list", tab);
    }

    private void onCombineClick() {
        long tid = selectedId(cbItem);
        if (tid == 0) { toast("Bấm Tải danh sách túi rồi chọn vật phẩm"); return; }
        prefs.edit().putLong("cb_tid", tid).putString("cb_qty", cbQty.getText().toString())
                .putString("cb_slots", cbSlots.getText().toString())
                .putString("cb_rounds", cbRounds.getText().toString())
                .putBoolean("cb_break", cbBreak.isChecked())
                .putString("cb_keep_val", cbKeepVal.getText().toString())
                .putString("cb_keep_lv", cbKeepLv.getText().toString()).apply();
        JSONObject o = new JSONObject();
        try {
            o.put("tid", tid).put("qty", num(cbQty, 40)).put("slots", num(cbSlots, 3)).put("rounds", num(cbRounds, 0))
                    .put("decompose", cbBreak.isChecked())
                    .put("keep_bonus", num(cbKeepVal, 27)).put("keep_level", num(cbKeepLv, 0));
        } catch (Exception ignored) {}
        Py.call(r -> { if (!r.optBoolean("ok")) toast(r.optString("error")); poll(); }, "combine", tab, o.toString());
    }

    private void applyCombine(JSONObject o) {
        if (o == null) { cbLine.setVisibility(GONE); return; }
        boolean run = o.optBoolean("running");
        String name = o.optString("name", "");
        int done = o.optInt("done"), rounds = o.optInt("rounds");
        StringBuilder sb = new StringBuilder(run ? "⚗ Đang hợp " : "Hợp xong ");
        sb.append(name).append(": ").append(done).append(rounds > 0 ? "/" + rounds : "").append(" lần");
        if (o.has("left")) sb.append("  ·  còn ").append(n(o.optLong("left")));
        if (o.has("used")) sb.append("  ·  đã dùng ").append(n(o.optLong("used")));
        if (o.optInt("broken") > 0) sb.append("  ·  đã phân giải ").append(o.optInt("broken")).append(" món");
        if (o.optInt("kept") > 0) sb.append("  ·  ⭐ giữ lại ").append(o.optInt("kept")).append(" món");
        if (!run && o.has("why")) sb.append("\n").append(o.optString("why"));
        cbLine.setText(sb.toString());
        cbLine.setTextColor(run ? Ui.OK : Ui.TEXT);
        cbLine.setVisibility(VISIBLE);
    }

    private double npcDoneAt;

    /** Tầng 40 NPC (từ Thắng Lệnh trong túi) khi đang chạy; chạy xong thì báo đi đổi thưởng. */
    private void applyNpc40(JSONObject o, boolean running) {
        JSONObject done = o == null ? null : o.optJSONObject("done");
        int floor = o == null ? 0 : o.optInt("floor", 0);
        if (running) {
            npcLine.setText("40 NPC: đã qua " + floor + "/40 tầng");
            npcLine.setTextColor(Ui.TEXT);
            npcLine.setVisibility(VISIBLE);
        } else if (done != null) {
            int f = done.optInt("floor", floor);
            npcLine.setText("✅ 40 NPC đã xong (" + done.optString("why", "") + ") — qua " + f
                    + "/40 tầng.\nNhớ đi đổi Thắng Lệnh lấy thưởng nha!");
            npcLine.setTextColor(Ui.OK);
            npcLine.setVisibility(VISIBLE);
            double at = done.optDouble("at", 0);
            if (at > 0 && at != npcDoneAt) {
                if (npcDoneAt != 0 || System.currentTimeMillis() / 1000.0 - at < 120)
                    toast("40 NPC xong: qua " + f + "/40 tầng — đi đổi thưởng nha");
                npcDoneAt = at;
            }
        } else {
            npcLine.setVisibility(GONE);
        }
    }

    private static String n(long v) { return String.format(VI, "%,d", v); }

    private void applyBattle(JSONObject wb, JSONObject b) {
        wbLine.setVisibility(wb == null ? GONE : VISIBLE);
        int rows = b == null ? GONE : VISIBLE;
        for (TextView t : new TextView[]{charRow, petRow, bossRow, recentView}) t.setVisibility(rows);
        if (wb != null) {
            String today = wb.isNull("today") ? "?" : n(wb.optLong("today"));
            wbLine.setText("Dame boss hôm nay: " + today + " / " + n(wb.optLong("goal", 5000000))
                    + "   ·   Vé trong túi: " + wb.optInt("tickets"));
        }
        if (b == null) {
            fightLine.setText("Chưa vào trận");
            charRow.setText(""); petRow.setText(""); bossRow.setText(""); recentView.setText("");
            return;
        }
        boolean on = b.optBoolean("active");
        StringBuilder h = new StringBuilder(on ? "⚔ Đang trong trận" : "Không trong trận");
        if (b.optInt("turn") > 0) h.append("  ·  Lượt ").append(b.optInt("turn"));
        if (!b.isNull("turns_left") && b.has("turns_left")) h.append(" (còn ").append(b.optInt("turns_left")).append(")");
        if (!b.isNull("fight_damage") && b.has("fight_damage")) h.append("  ·  Dame trận ").append(n(b.optLong("fight_damage")));
        fightLine.setText(h.toString());
        fightLine.setTextColor(on ? Ui.OK : Ui.TEXT);
        charRow.setText(side("Nhân vật", b.optJSONObject("char")));
        petRow.setText(side("Pet", b.optJSONObject("pet")));
        bossRow.setText(side("Boss", b.optJSONObject("boss")));
        JSONArray rec = b.optJSONArray("recent");
        StringBuilder r = new StringBuilder();
        if (rec != null) for (int i = rec.length() - 1; i >= 0; i--) {      // mới nhất ở trên
            r.append(rec.optString(i));
            if (i > 0) r.append('\n');
        }
        recentView.setText(r.length() == 0 ? "Chưa có lượt đánh nào" : r.toString());
    }

    private static String side(String role, JSONObject o) {
        if (o == null) return role;
        StringBuilder sb = new StringBuilder(role);
        String name = o.optString("name", "");
        if (!name.isEmpty() && !name.equals(role)) sb.append(": ").append(name);
        if (!o.isNull("hp") && o.has("hp"))
            sb.append("   ❤ ").append(n(o.optLong("hp"))).append("/").append(n(o.optLong("hp_max")));
        String sk = o.optString("skill", "");
        if (!sk.isEmpty()) {
            sb.append("\n   ↳ ").append(sk);
            String tg = o.optString("target", "");
            if (!tg.isEmpty()) sb.append(" → ").append(tg);
            long d = o.optLong("dmg", 0);
            if (d > 0) sb.append("  (-").append(n(d)).append(")");
        }
        return sb.toString();
    }

    // ---------- xuất nhật ký ----------
    private void exportLog() {
        Py.call(r -> {
            if (!r.optBoolean("ok")) { toast("Không xuất được: " + r.optString("error")); return; }
            String src = r.optString("path"), name = r.optString("name");
            new Thread(() -> {
                String msg = saveToDownloads(src, name);
                post(() -> toast(msg));
            }, "export-log").start();
        }, "export_log", tab);
    }

    private String saveToDownloads(String src, String name) {
        try (InputStream in = new FileInputStream(src)) {
            if (Build.VERSION.SDK_INT >= 29) {
                ContentResolver cr = getContext().getContentResolver();
                ContentValues v = new ContentValues();
                v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
                v.put(MediaStore.MediaColumns.MIME_TYPE, "text/plain");
                v.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/TSRealm");
                Uri uri = cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                if (uri == null) return "Không tạo được file trong Download";
                try (OutputStream out = cr.openOutputStream(uri)) { copy(in, out); }
                return "Đã lưu Download/TSRealm/" + name;
            }
            File dir = getContext().getExternalFilesDir(null);
            File f = new File(dir, name);
            try (OutputStream out = new FileOutputStream(f)) { copy(in, out); }
            return "Đã lưu " + f.getAbsolutePath();
        } catch (Exception e) {
            return "Lỗi lưu nhật ký: " + e.getMessage();
        }
    }

    private static void copy(InputStream in, OutputStream out) throws java.io.IOException {
        byte[] buf = new byte[16384];
        int k;
        while ((k = in.read(buf)) > 0) out.write(buf, 0, k);
    }

    private static String taskName(String t) {
        switch (t) {
            case "world_boss": return "Boss Thế Giới";
            case "npc40": return "40 NPC";
            case "nhi_kieu": return "Nhị Kiều";
            case "pb_don": return "Phó bản đơn";
            case "pb_doi": return "Phó bản đội";
            case "combine": return "Hợp vật phẩm";
            case "tower2k": return "2K leo tháp";
            default: return t;
        }
    }

    private void refreshButtons() {
        boolean in = "online".equals(state) || "running".equals(state);
        boolean busy = "logging_in".equals(state);
        btnLogin.setText(in ? "Đăng xuất" : busy ? "Huỷ đăng nhập" : "Đăng nhập");
        btnLogin.setBackground(Ui.round(getContext(), in ? Ui.FIELD : Ui.ACCENT, 10));
        btnLogin.setEnabled(true);
        for (View v : new View[]{user, pass, server, remember, rememberPw}) v.setEnabled(!in && !busy);
        btnLogout.setVisibility(in ? VISIBLE : GONE);
        btnRun.setEnabled("online".equals(state));
        btnRun.setAlpha("online".equals(state) ? 1f : 0.4f);
        btnParty.setEnabled("online".equals(state));
        btnParty.setAlpha("online".equals(state) ? 1f : 0.4f);
        btnStop.setEnabled("running".equals(state));
        btnStop.setAlpha("running".equals(state) ? 1f : 0.4f);
        actCard.setAlpha(in ? 1f : 0.6f);
        boolean online = "online".equals(state), running = "running".equals(state);
        cbLoad.setEnabled(in);
        cbGo.setEnabled(online);
        cbGo.setAlpha(online ? 1f : 0.4f);
        cbStop.setEnabled(running);
        cbStop.setAlpha(running ? 1f : 0.4f);
        cbCard.setAlpha(in ? 1f : 0.6f);
        tkGather.setEnabled(online);
        tkGather.setAlpha(online ? 1f : 0.4f);
        tkStop.setEnabled(running);
        tkStop.setAlpha(running ? 1f : 0.4f);
        tkCard.setAlpha(in ? 1f : 0.6f);
    }

    String title() {
        if (legend) {
            String u = lkUser.getText().toString().trim();
            return u.isEmpty() ? null : u;
        }
        if (!charName.isEmpty()) return charName;
        String u = user.getText().toString().trim();
        return u.isEmpty() ? null : u;
    }
}
