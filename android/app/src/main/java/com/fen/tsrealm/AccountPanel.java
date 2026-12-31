package com.fen.tsrealm;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.graphics.Typeface;
import android.text.TextUtils;
import android.view.Gravity;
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
    private LoadoutBox loWb, loNpc, loNk, loFarm;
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
    // Hồn TS Legend (kết nối riêng, tài khoản ở màn đăng nhập TS Legend)
    private EditText hnMax;
    // rút hồn (shop) + số xu + báo hồn hiếm + xuất/nhập danh sách giữ
    static final int REQ_SOUL_IMPORT = 4711;
    private TextView hnCoins, hnRare, hnDrawState, hnCoinGold, hnCoinRainbow;
    private EditText hnTimes;
    private Button hnDraw1, hnDraw10, hnDrawStop;
    private String hnCoin = "gold", hnMode = "";
    private CheckBox hnAutoGold, hnAutoRainbow;
    private int hnRareCount = -1;
    private final CheckBox[] hnQ = new CheckBox[4];
    private CheckBox hnFull, hnAutoLock, hnAlbum;
    private Button hnLoad, hnGo, hnStop;
    private TextView hnState, hnLog, hnHead;
    private JSONObject hnBag;
    private int hnNext, hnPolls, hnRounds = -1;
    private boolean hnRunning, hnLoading, hnAlive, hnLoaded, hnPolling, hnBagBusy;
    private final java.util.ArrayDeque<String> hnLines = new java.util.ArrayDeque<>();
    private final java.util.HashMap<Integer, android.graphics.Bitmap> hnIcons = new java.util.HashMap<>();
    private Button lkGo, lkStop;
    private TextView lkState, lkLog, lkWins, lkTargetLabel, lkMoney;
    // xu đỏ: số dư từ server, nạp / mua, tự nạp khi hết
    private EditText lkTopN, lkAutoGold;
    private CheckBox lkAuto;
    private Button lkTopup;
    private int lkXuNow = -1, lkGoldNow = -1, lkXuBag = -1, lkXuMax = 999, lkXuPrice = 9;
    private boolean lkConnected, lkTopupBusy;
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
        // app mở lại là Python quên rule: gửi ngay, đừng đợi mở trang ⚔ (26/12 bot đánh kiểu Tự động cả buổi)
        if (legend) Py.call(x -> {}, "lg_rules_set", tab, rules().toString());
    }

    // ---------- giao diện ----------
    /** Các mục (tab con) của một tài khoản: chỉ hiện một mục, khỏi phải kéo dài. */
    private static final String[] SECTIONS = {"▶ Chạy", "🗼 2K", "⚔ Đội hình", "📊 Trận", "⚗ Hợp đồ", "🎬 Sân đấu", "🎁 Xổ quà", "👻 Hồn", "👤 Tài khoản", "🏰 Phó bản", "🗼 2K", "🎪 Hoạt động · Event", "⚔ Đội hình & Rule", "🎒 Tủ đồ", "👥 Tổ đội", "📋 Daily", "🎡 Vòng quay", "📅 PB tuần", "🌾 Farm"};
    private static final int SEC_RUN = 0, SEC_2K = 1, SEC_LO = 2, SEC_FIGHT = 3, SEC_CB = 4, SEC_STAGE = 5, SEC_LOHK = 6,
            SEC_SOUL = 7, SEC_ACC = 8, SEC_PB = 9, SEC_LTK = 10, SEC_BOSS = 11, SEC_RULE = 12, SEC_INV = 13, SEC_PARTY = 14, SEC_DAILY = 15, SEC_SPIN = 16, SEC_WEEK = 17, SEC_FARM = 18;

    /** Mục chỉ có ở TS Legend (Lật ô, Hồn, Phó bản, 2K, Boss · Ải). */
    private static boolean legendOnly(int idx) { return idx == SEC_LOHK || idx == SEC_SOUL || idx == SEC_LTK || idx == SEC_BOSS || idx == SEC_RULE || idx == SEC_INV || idx == SEC_PARTY || idx == SEC_DAILY || idx == SEC_WEEK; }
    private final LinearLayout[] secViews = new LinearLayout[SECTIONS.length];
    private final TextView[] secChips = new TextView[SECTIONS.length];
    private int curSec = -1;
    private ScrollView bodyScroll;
    /** Cả trang nằm trong 1 khung cuộn: [thanh của màn ngoài] + đầu trang + thanh mục + nội dung (pageBody). */
    private LinearLayout page, pageBody;

    /** Đặt thanh ``bar`` của màn ngoài (thanh tài khoản, 2 trang VPN) lên đầu trang để nó cuộn theo, và về đầu trang. */
    void hostTop(View bar) {
        if (bar.getParent() != page) {
            if (bar.getParent() instanceof android.view.ViewGroup) ((android.view.ViewGroup) bar.getParent()).removeView(bar);
            page.addView(bar, 0, new LinearLayout.LayoutParams(-1, -2));
        }
        bodyScroll.scrollTo(0, 0);
    }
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

    private final TextView[] xqChip = new TextView[2];
    private final LinearLayout[] xqWrap = new LinearLayout[2];
    private int xqTab;

    /** 🎁 Xổ quà: 0 = 🎰 Lật ô, 1 = 🎡 Vòng quay. */
    private void showXq(int which) {
        if (xqWrap[0] == null) return;
        xqTab = which == 1 ? 1 : 0;
        for (int i = 0; i < 2; i++) {
            xqWrap[i].setVisibility(i == xqTab ? VISIBLE : GONE);
            paint(getContext(), xqChip[i], i == xqTab);
        }
        prefs.edit().putInt("xq_tab", xqTab).apply();
        if (curSec == SEC_LOHK) { if (xqTab == 1) pollSpin(); else pollLohk(); }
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

    private TextView lgOut;
    /** Tab của chế độ 📡 Game thật: dùng kết nối của app game (realm/vpn_tap.py, tab "VPN"), không đăng nhập. */
    boolean vpnTab;

    /** Biến tab này thành bảng điều khiển của chế độ Game thật: chỉ Lật ô, Hồn, Đội hình & Rule. */
    void asVpn() {
        vpnTab = true;
        lkUser.setText("Game thật");                      // giá trị giả cho các bước kiểm tra trong app;
        lkPass.setText("vpn");                            // Python thấy tab VPN đã có kết nối nên không đăng nhập
        if (lgOut != null) lgOut.setVisibility(GONE);
        if (lgSkip != null) lgSkip.setVisibility(GONE);
        for (int i = 0; i < secChips.length; i++)
            if (!legendOnly(i)) secChips[i].setVisibility(GONE);    // đủ mục TS Legend: Lật ô, Hồn, PB, 2K, Boss · Ải · Tháp, Rule
        setLegendIn(true);
        showSection(SEC_LOHK);
    }

    void showSection(int idx) {
        if (idx < 0 || idx >= SECTIONS.length) idx = SEC_RUN;   // mục đã bỏ còn lưu trong prefs
        if (idx == SEC_PB) idx = SEC_DAILY;                      // 🏰 Phó bản đã gộp vào 📋 Daily
        if (idx == SEC_SPIN) { idx = SEC_LOHK; showXq(1); }    // 🎡 Vòng quay nằm trong 🎁 Xổ quà
        if (legend) { if (!legendOnly(idx)) idx = SEC_LOHK; }   // TS Legend: chỉ có Lật ô + Hồn + Phó bản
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
        if (idx == SEC_PB) pollPb();
        if (idx == SEC_LTK) pollLtk();
        if (idx == SEC_BOSS) { pollBoss(); renderEventCal(); pollEventCal(false); }
        if (idx == SEC_PARTY) pollParty();
        if (idx == SEC_WEEK) pollWeek();
        if (idx == SEC_DAILY) { pollDaily(); pollGift(); }
        if (idx == SEC_LOHK && xqTab == 1) pollSpin();
        if (idx == SEC_RULE) pollRule();
        if (idx == SEC_INV && invView != null) invView.poll();
        if (idx == SEC_FARM) loadFarmMaps();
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

        // màn hình nhỏ: đầu trang + thanh mục đứng yên thì chỉ còn một khúc dưới cuộn được -> cho cả trang cuộn chung
        page = new LinearLayout(c);
        page.setOrientation(VERTICAL);
        bodyScroll = new ScrollView(c);
        bodyScroll.setFillViewport(true);
        bodyScroll.addView(page, new ScrollView.LayoutParams(-1, -2));
        addView(bodyScroll, new LinearLayout.LayoutParams(-1, 0, 1f));

        // trạng thái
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
        page.addView(head);

        // thanh mục
        android.widget.HorizontalScrollView hs = new android.widget.HorizontalScrollView(c);
        hs.setHorizontalScrollBarEnabled(false);
        LinearLayout bar = new LinearLayout(c);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setPadding(p, 0, p, Ui.dp(c, 6));
        // 📋 Daily đứng trước 🎰 Lật ô, 👥 Tổ đội đứng trước 🏰 Phó bản
        final int[] chipOrder = {SEC_RUN, SEC_2K, SEC_FARM, SEC_LO, SEC_FIGHT, SEC_CB, SEC_STAGE, SEC_DAILY, SEC_LOHK, SEC_SPIN, SEC_SOUL, SEC_ACC,
                SEC_PARTY, SEC_WEEK, SEC_PB, SEC_LTK, SEC_BOSS, SEC_RULE, SEC_INV};
        for (int k = 0; k < chipOrder.length; k++) {
            final int idx = chipOrder[k];
            secChips[idx] = chip(c, SECTIONS[idx], v -> showSection(idx));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
            lp.rightMargin = Ui.dp(c, 6);
            bar.addView(secChips[idx], lp);
        }
        hs.addView(bar);
        buildLegendGate(c);
        if (legend) {
            page.addView(lgGate, new LinearLayout.LayoutParams(-1, -2));
            page.addView(lgHead);
        }
        lgBar = hs;
        page.addView(hs, new LinearLayout.LayoutParams(-1, -2));
        if (legend) {                                  // không dùng phiên TS Realm: bỏ đầu trang, thanh mục chỉ còn Lật ô + Hồn
            head.setVisibility(GONE);
            for (int i = 0; i < secChips.length; i++) if (!legendOnly(i)) secChips[i].setVisibility(GONE);
        } else {
            secChips[SEC_LOHK].setVisibility(GONE);
            secChips[SEC_SOUL].setVisibility(GONE);
            secChips[SEC_PB].setVisibility(GONE);
            secChips[SEC_LTK].setVisibility(GONE);
            secChips[SEC_BOSS].setVisibility(GONE);
            secChips[SEC_RULE].setVisibility(GONE);
            secChips[SEC_INV].setVisibility(GONE);
            secChips[SEC_PARTY].setVisibility(GONE);
            secChips[SEC_DAILY].setVisibility(GONE);
            secChips[SEC_SPIN].setVisibility(GONE);
            secChips[SEC_WEEK].setVisibility(GONE);
        }

        LinearLayout body = new LinearLayout(c);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(p, 0, p, p + Ui.dp(c, 96));      // chừa dưới cùng: thẻ cuối không bị thanh điều hướng che
        pageBody = body;
        page.addView(body, new LinearLayout.LayoutParams(-1, -2));
        LinearLayout secRun = section(c, body, SEC_RUN), sec2k = section(c, body, SEC_2K),
                secLo = section(c, body, SEC_LO), secFight = section(c, body, SEC_FIGHT),
                secCb = section(c, body, SEC_CB), secStage = section(c, body, SEC_STAGE), secAcc = section(c, body, SEC_ACC);
        LinearLayout secLohk = section(c, body, SEC_LOHK), secSoul = section(c, body, SEC_SOUL), secPb = section(c, body, SEC_PB),
                secLtk = section(c, body, SEC_LTK), secBoss = section(c, body, SEC_BOSS),
                secRule = section(c, body, SEC_RULE), secInv = section(c, body, SEC_INV),
                secParty = section(c, body, SEC_PARTY), secDaily = section(c, body, SEC_DAILY), secSpin = section(c, body, SEC_SPIN),
                secWeek = section(c, body, SEC_WEEK), secFarm = section(c, body, SEC_FARM);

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
        secFarm.addView(buildFarm(c));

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

        // 🎁 Xổ quà = 🎰 Lật ô + 🎡 Vòng quay (chuyển bằng 2 chip trên cùng)
        LinearLayout xqSeg = Ui.row(c);
        xqSeg.setPadding(0, 0, 0, Ui.dp(c, 6));
        xqChip[0] = chip(c, "🎰 Lật ô", v -> showXq(0));
        xqChip[1] = chip(c, "🎡 Vòng quay", v -> showXq(1));
        LinearLayout.LayoutParams xl = new LinearLayout.LayoutParams(-2, -2);
        xl.rightMargin = Ui.dp(c, 6);
        xqSeg.addView(xqChip[0], xl);
        xqSeg.addView(xqChip[1]);
        secLohk.addView(xqSeg);
        for (int i = 0; i < 2; i++) {
            xqWrap[i] = new LinearLayout(c);
            xqWrap[i].setOrientation(LinearLayout.VERTICAL);
            secLohk.addView(xqWrap[i], new LinearLayout.LayoutParams(-1, -2));
        }
        buildLohk(c, xqWrap[0]);
        buildSoul(c, secSoul);
        buildPb(c, secPb);
        buildParty(c, secParty);                       // trước 2K: ô tên / tab bot / thứ tự mời nằm ở 👥 Tổ đội
        buildWeek(c, secWeek);                         // sau 👥 Tổ đội: dùng tên / tab bot của mục đó
        buildLtk(c, secLtk);
        buildBoss(c, secBoss);
        pollEventCal(false);
        buildDaily(c, secDaily);
        buildSpin(c, xqWrap[1]);
        showXq(prefs.getInt("xq_tab", 0));
        buildRule(c, secRule);
        invView = new InvView(c, tab, prefs);
        secInv.addView(invView);
        showLoadout(Math.max(0, Math.min(loViews.length - 1, prefs.getInt("lo_tab", 2))));
        showSection(legend ? prefs.getInt("section", SEC_LOHK) : SEC_ACC);
        if (legend) setLegendIn(false);
    }

    // ---------- Lò Hoàng Kim (TS Legend) ----------
    private void buildLohk(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "Lật ô Lò Hoàng Kim · TS Legend");
        card.addView(Ui.text(c, "Dùng chung kết nối với tab Hồn (đừng mở game cùng tài khoản). Hết xu đỏ thì bấm Nạp xu đỏ, hoặc bật tự nạp bên dưới. "
                + "Bảng có quà đặc biệt đã chọn thì lật vài ô ngẫu nhiên, không thì siêu cấp làm mới (5 vàng). "
                + "Dừng khi đủ số quà, hết vàng hoặc hết xu đỏ.", 12, Ui.DIM));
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
        lkMoney = Ui.text(c, "🪙 Xu đỏ: —   💰 Vàng: —", 16, Ui.TEXT);
        lkMoney.setTypeface(Typeface.DEFAULT_BOLD);
        lkMoney.setBackground(Ui.round(c, Ui.FIELD, 10));
        int mp = Ui.dp(c, 10);
        lkMoney.setPadding(mp, mp, mp, mp);
        LinearLayout.LayoutParams ml = new LinearLayout.LayoutParams(-1, -2);
        ml.topMargin = Ui.dp(c, 6);
        ml.bottomMargin = Ui.dp(c, 6);
        card.addView(lkMoney, ml);
        LinearLayout tr = Ui.row(c);
        lkTopN = Ui.number(c, "trống = nạp đầy lò", "");
        lkTopN.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1f));
        tr.addView(lkTopN);
        lkTopup = Ui.button(c, "🪙  Nạp xu đỏ", Ui.WARN);
        lkTopup.setOnClickListener(v -> onLohkTopup());
        tr.addView(lkTopup);
        card.addView(label(c, "Số xu đỏ muốn nạp (Xu Đỏ trong túi trước, không có thì mua " + lkXuPrice + " vàng/xu)"));
        card.addView(tr);
        LinearLayout.LayoutParams pl = new LinearLayout.LayoutParams(-1, Ui.dp(c, 44));
        pl.bottomMargin = Ui.dp(c, 8);
        card.addView(label(c, "Giải đặc biệt (bảng có quà này ở ô Hoàng Kim hạng 4 mới lật; cùng món hạng thấp chỉ là quà thường)"));
        card.addView(lkPrize, pl);
        Py.call(x -> setLohkPrizes(x.optJSONArray("list")), "lohk_prizes");
        LinearLayout tg = pairFields(c, "Đủ bao nhiêu thì dừng", lkTarget, "Vàng tối đa để làm mới", lkGold);
        lkTargetLabel = (TextView) ((LinearLayout) tg.getChildAt(0)).getChildAt(0);
        card.addView(tg);
        card.addView(pairFields(c, "Xu đỏ tối đa để lật", lkXu, "Số ô lật mỗi bảng", lkPer));
        lkAuto = Ui.check(c, "Hết xu đỏ thì tự nạp (dùng Xu Đỏ trong túi trước)", prefs.getBoolean("lk_auto", false));
        lkAutoGold = Ui.number(c, "0 = chỉ dùng xu trong túi", prefs.getString("lk_auto_gold", "0"));
        LinearLayout ao = indent(c);
        ao.addView(label(c, "Vàng tối đa để mua xu đỏ khi tự nạp (0 = không mua, chỉ dùng xu trong túi)"));
        ao.addView(lkAutoGold);
        card.addView(lkAuto);
        card.addView(ao);
        bindToggle(lkAuto, ao);
        LinearLayout r = Ui.row(c);
        r.setPadding(0, Ui.dp(c, 8), 0, 0);
        lkGo = Ui.button(c, "🎰  Bắt đầu", Ui.OK);
        lkStop = Ui.button(c, "■  Dừng", Ui.BAD);
        lkGo.setOnClickListener(v -> onLohkStart());
        lkStop.setOnClickListener(v -> Py.call(x -> pollLohk(), "lohk_stop", tab));
        r.addView(lkGo);
        r.addView(lkStop);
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
        if (!lkPrizeIds.contains(want)) {              // món đã chọn chưa từng ở ô Hoàng Kim: về Làm Mới Hoàng Kim
            want = list == null ? want : "ff8b";
            if (!lkPrizeIds.contains(want)) { lkPrizeIds.add(want); lkPrizeNames.add("0x" + want); }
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
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Đăng nhập TS Legend trước"); return; }
        if (hnRunning || hnLoading) { toast("Đang ghép / tải hồn — dừng bên Hồn trước"); return; }
        if (pbRunning) { toast("Đang chạy phó bản — dừng phó bản (📋 Daily) trước"); return; }
        if (ltkRunning) { toast("Đang chạy 2K — dừng bên 🗼 2K trước"); return; }
        if (partyRunning) { toast("Tab này đang ở 👥 Tổ đội — dừng bên đó trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
        prefs.edit().putBoolean("lk_auto", lkAuto.isChecked()).putString("lk_auto_gold", lkAutoGold.getText().toString())
                .putString("lk_target", lkTarget.getText().toString())
                .putString("lk_gold", lkGold.getText().toString()).putString("lk_xu", lkXu.getText().toString())
                .putString("lk_per", lkPer.getText().toString()).apply();
        int pi = lkPrize.getSelectedItemPosition();
        String prize = pi >= 0 && pi < lkPrizeIds.size() ? lkPrizeIds.get(pi) : "ff8b";
        JSONObject o = new JSONObject();
        try {
            o.put("target", lkTarget.getText().toString()).put("gold", lkGold.getText().toString())
                    .put("xu", lkXu.getText().toString()).put("per_board", lkPer.getText().toString()).put("prize", prize)
                    .put("auto_topup", lkAuto.isChecked()).put("topup_gold", lkAutoGold.getText().toString());
        } catch (Exception ignored) {}
        lkLines.clear();
        lkNext = 0;
        lkWinCount = -1;
        lkWins.setVisibility(GONE);
        lkLog.setText("");
        lkRunning = true;
        refreshLohk();
        Py.call(x -> { if (!x.optBoolean("ok")) { lkRunning = false; toast(x.optString("error")); } openGame(x); pollLohk(); },
                "lohk_start", tab, u, pw, o.toString());
    }

    // ---------- Đăng nhập TS Legend (màn đầu tiên của tab) ----------
    private LinearLayout lgGate, lgHead;
    private android.widget.HorizontalScrollView lgBar;
    private TextView lgMsg, lgWho;
    private Button lgLogin, lgSkip;
    private CheckBox lgRemember;
    private boolean lgIn, lgLogging;

    private void buildLegendGate(Context c) {
        lgGate = new LinearLayout(c);
        lgGate.setOrientation(VERTICAL);
        int p = Ui.dp(c, 10);
        lgGate.setPadding(p, p, p, p);
        LinearLayout card = Ui.card(c, "🔐 Đăng nhập TS Legend");
        card.addView(Ui.text(c, "Đăng nhập xong mới vào được 🎰 Lật ô, 👻 Hồn và 📋 Daily. App kết nối thẳng tới server TS Legend "
                + "(đừng mở game cùng tài khoản trong lúc dùng).", 12, Ui.DIM));
        lkUser = Ui.field(c, "Tài khoản TS Legend", false);
        lkPass = Ui.field(c, "Mật khẩu", true);
        lkUser.setText(prefs.getString("lk_user", ""));
        lkPass.setText(prefs.getString("lk_pw", ""));
        card.addView(lkUser);
        card.addView(lkPass);
        lgRemember = Ui.check(c, "Nhớ mật khẩu trên máy này", prefs.contains("lk_pw"));
        card.addView(lgRemember);
        LinearLayout r = Ui.row(c);
        lgLogin = Ui.button(c, "Đăng nhập", Ui.ACCENT);
        lgLogin.setOnClickListener(v -> onLegendLogin());
        r.addView(lgLogin);
        card.addView(r);
        lgMsg = Ui.text(c, "", 13, Ui.DIM);
        card.addView(lgMsg);
        lgSkip = Ui.button(c, "Vẫn vào (không kiểm tra)", Ui.FIELD);
        lgSkip.setLayoutParams(new LinearLayout.LayoutParams(-1, Ui.dp(c, 44)));
        lgSkip.setVisibility(GONE);
        lgSkip.setOnClickListener(v -> setLegendIn(true));
        card.addView(lgSkip);
        lgGate.addView(card);

        lgHead = Ui.card(c, null);
        lgHead.setPadding(Ui.dp(c, 12), Ui.dp(c, 8), Ui.dp(c, 12), Ui.dp(c, 8));
        LinearLayout.LayoutParams hl = new LinearLayout.LayoutParams(-1, -2);
        hl.setMargins(p, p, p, Ui.dp(c, 6));
        lgHead.setLayoutParams(hl);
        LinearLayout hr = Ui.row(c);
        lgWho = Ui.text(c, "", 15, Ui.TEXT);
        lgWho.setTypeface(Typeface.DEFAULT_BOLD);
        hr.addView(lgWho, new LinearLayout.LayoutParams(0, -2, 1f));
        TextView out = Ui.text(c, "Đăng xuất", 13, Ui.DIM);
        lgOut = out;
        out.setPadding(Ui.dp(c, 10), Ui.dp(c, 4), Ui.dp(c, 10), Ui.dp(c, 4));
        out.setBackground(Ui.round(c, Ui.FIELD, 12));
        out.setOnClickListener(v -> legendLogout());
        hr.addView(out);
        lgHead.addView(hr);
    }

    private void onLegendLogin() {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Nhập tài khoản + mật khẩu TS Legend"); return; }
        SharedPreferences.Editor e = prefs.edit().putString("lk_user", u);
        if (lgRemember.isChecked()) e.putString("lk_pw", pw); else e.remove("lk_pw");
        e.apply();
        lgLogging = true;
        lgLogin.setEnabled(false);
        lgLogin.setAlpha(0.4f);
        lgSkip.setVisibility(GONE);
        lgMsg.setTextColor(Ui.DIM);
        lgMsg.setText("Đang đăng nhập, đọc túi hồn…");
        hnLoading = true;
        hnLoaded = false;
        Py.call(x -> {
            if (!x.optBoolean("ok")) { hnLoading = false; legendLoginDone(false, x.optString("error")); }
            pollSoul();
        }, "soul_load", tab, u, pw);
    }

    /** Kết quả đăng nhập (gọi từ pollSoul khi soul_load xong). */
    private void legendLoginDone(boolean ok, String err) {
        if (!lgLogging) return;
        lgLogging = false;
        lgLogin.setEnabled(true);
        lgLogin.setAlpha(1f);
        if (ok) { lgMsg.setText(""); setLegendIn(true); return; }
        lgMsg.setTextColor(Ui.BAD);
        lgMsg.setText("❌ " + (TextUtils.isEmpty(err) ? "Đăng nhập không được" : err));
        lgSkip.setVisibility(VISIBLE);                 // phần Hồn chưa thử với server thật: vẫn cho vào Lật ô
    }

    private void setLegendIn(boolean in) {
        if (!legend) return;
        lgIn = in;
        lgGate.setVisibility(in ? GONE : VISIBLE);
        lgHead.setVisibility(in ? VISIBLE : GONE);
        lgBar.setVisibility(in ? VISIBLE : GONE);
        pageBody.setVisibility(in ? VISIBLE : GONE);
        updateLegendHead();
    }

    private void updateLegendHead() {
        if (lgWho == null) return;
        String st = lkRunning ? "● Đang lật ô" : hnRunning ? "● Đang ghép hồn" : hnLoading ? "● Đang đọc túi hồn"
                : hnAlive ? "● Đã kết nối" : vpnTab ? "○ Bật VPN rồi vào game" : "○ Chưa kết nối";
        lgWho.setText("👤 " + lkUser.getText().toString().trim() + "   " + st);
        lgWho.setTextColor(lkRunning || hnRunning || hnLoading ? Ui.OK : hnAlive ? Ui.ACCENT : Ui.TEXT);
    }

    /** Đăng xuất / đổi tài khoản: dừng lật ô + ghép hồn, ngắt kết nối, quay về màn đăng nhập. */
    private void legendLogout() {
        Py.call(null, "soul_logout", tab);
        Py.call(x -> {
            lkRunning = hnRunning = hnLoading = hnAlive = hnLoaded = lgLogging = false;
            hnBag = null;
            showSoulBag();
            if (!lgRemember.isChecked()) lkPass.setText("");
            lkState.setText("Đã đăng xuất");
            hnState.setText("Chưa tải túi hồn");
            lgMsg.setText("");
            lgLogin.setEnabled(true);
            lgLogin.setAlpha(1f);
            refreshLohk();
            refreshSoul();
            setLegendIn(false);
            updateLegendState();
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
            lkConnected = x.optBoolean("connected", lkRunning);
            lkTopupBusy = x.optBoolean("topup_busy");
            lkXuNow = x.isNull("xu_now") ? -1 : x.optInt("xu_now", -1);
            lkGoldNow = x.isNull("gold_now") ? -1 : x.optInt("gold_now", -1);
            lkXuBag = x.isNull("xu_bag") ? -1 : x.optInt("xu_bag", -1);
            lkXuMax = x.optInt("xu_max", lkXuMax);
            lkXuPrice = x.optInt("xu_price", lkXuPrice);
            showLohkMoney();
            if (lkTopupBusy) st += "  ·  đang nạp xu…";
            if (x.optInt("refresh") > 0 || x.optInt("boards") > 0)
                st += "\nLàm mới " + x.optInt("refresh") + " lần  ·  Bảng đã lật " + x.optInt("boards")
                        + "  ·  " + x.optInt("got") + " " + (x.optString("count_name").isEmpty()
                                ? lohkPrizeName() : x.optString("count_name"));
            showLohkWins(x.optJSONArray("wins"));
            lkState.setText(st);
            refreshLohk();
            if (legend && lkRunning && !lgIn) setLegendIn(true);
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

    private void showLohkMoney() {
        if (lkMoney == null) return;
        if (!lkConnected && lkXuNow < 0) {
            lkMoney.setText("🪙 Xu đỏ: —   💰 Vàng: —\n(chưa kết nối TS Legend)");
            lkMoney.setTextColor(Ui.DIM);
            return;
        }
        String t = "🪙 Xu đỏ: " + (lkXuNow < 0 ? "—" : lkXuNow + " / " + lkXuMax)
                + "   💰 Vàng: " + (lkGoldNow < 0 ? "—" : String.format(VI, "%,d", lkGoldNow))
                + "\n🎒 Xu Đỏ trong túi: " + (lkXuBag < 0 ? "—" : lkXuBag);
        lkMoney.setText(t);
        lkMoney.setTextColor(Ui.TEXT);
    }

    /** Nút Nạp xu đỏ: hỏi dùng Xu Đỏ trong túi hay mua bằng vàng (báo giá trước), rồi nạp. */
    private void onLohkTopup() {
        if (lkRunning) { toast("Đang lật — dừng trước, hoặc bật \"Hết xu đỏ thì tự nạp\""); return; }
        if (!lkConnected) { toast("Chưa kết nối TS Legend — đăng nhập lại"); return; }
        int room = lkXuNow < 0 ? lkXuMax : lkXuMax - lkXuNow;
        if (room <= 0) { toast("Lò đã đầy " + lkXuMax + " xu đỏ"); return; }
        int want;
        try { want = Integer.parseInt(lkTopN.getText().toString().trim()); } catch (NumberFormatException e) { want = room; }
        if (want <= 0) { toast("Nhập số xu muốn nạp"); return; }
        int n = Math.min(want, room);
        List<String> labels = new ArrayList<>();
        List<Runnable> acts = new ArrayList<>();
        if (lkXuBag > 0) {
            int nb = Math.min(n, lkXuBag);
            labels.add("🎒 Dùng Xu Đỏ trong túi: nạp " + nb + " xu (túi có " + lkXuBag + ")");
            acts.add(() -> doTopup(nb, "bag", ""));
        }
        int ng = n;
        if (lkGoldNow >= 0) ng = Math.min(n, lkGoldNow / Math.max(1, lkXuPrice));
        if (ng > 0) {
            int price = ng * lkXuPrice, fng = ng;
            labels.add("💰 Mua " + ng + " xu đỏ = " + String.format(VI, "%,d", price) + " vàng"
                    + (lkGoldNow >= 0 ? " (còn " + String.format(VI, "%,d", lkGoldNow) + ")" : ""));
            acts.add(() -> doTopup(fng, "gold", String.valueOf(price)));
        }
        if (labels.isEmpty()) { toast("Không có Xu Đỏ trong túi và không đủ vàng"); return; }
        android.app.AlertDialog ad = new android.app.AlertDialog.Builder(getContext())
                .setTitle("Nạp xu đỏ (lò có " + Math.max(0, lkXuNow) + "/" + lkXuMax + ")")
                .setItems(labels.toArray(new String[0]), (d, w) -> acts.get(w).run())
                .setNegativeButton("Huỷ", null)
                .create();
        overlayIfFloating(ad);
        ad.show();
    }

    private void doTopup(int n, String source, String maxPrice) {
        lkTopupBusy = true;
        refreshLohk();
        Py.call(x -> {
            if (!x.optBoolean("ok")) { lkTopupBusy = false; toast(x.optString("error")); }
            else toast("Đang nạp " + x.optInt("count", n) + " xu đỏ…");
            openGame(x);
            refreshLohk();
            pollLohk();
        }, "lohk_topup", tab, String.valueOf(n), source, maxPrice);
    }

    private void refreshLohk() {
        lkGo.setEnabled(!lkRunning);
        lkGo.setAlpha(lkRunning ? 0.4f : 1f);
        lkStop.setEnabled(lkRunning);
        lkStop.setAlpha(lkRunning ? 1f : 0.4f);
        lkState.setTextColor(lkRunning ? Ui.OK : Ui.DIM);
        for (View v : new View[]{lkTarget, lkGold, lkXu, lkPer, lkPrize, lkAuto, lkAutoGold}) v.setEnabled(!lkRunning);
        boolean canTop = !lkRunning && !lkTopupBusy && lkConnected;
        lkTopup.setEnabled(canTop);
        lkTopup.setAlpha(canTop ? 1f : 0.4f);
    }

    // ---------- Hồn (TS Legend) ----------
    private static final String[] HN_Q_NAMES = {"Trắng", "Xanh lục", "Xanh lam", "Tím"};
    private static final int[] HN_Q_COLORS = {0xFFE6E6E6, 0xFF50C850, 0xFF4682F0, 0xFFAA50DC};
    /** Thứ tự 6 chỉ số trong rSoul (SoulThing.lua). */
    private static final String[] HN_STATS = {"Tấn công", "Phòng thủ", "Trí lực", "Nhanh nhẹn", "Thể chất (HP)", "Năng lượng (SP)"};

    private static int hnColor(int q) { return HN_Q_COLORS[Math.max(0, Math.min(3, q))]; }

    private static String elemName(int e) {
        switch (e) {
            case 1: return "Địa"; case 2: return "Thủy"; case 3: return "Hỏa"; case 4: return "Phong";
            case 7: return "Quang"; case 8: return "Ám"; default: return "";
        }
    }

    /** Bỏ dấu + chữ thường, để tìm "hoa long" ra "Hỏa Long". */
    private static String fold(String s) {
        String t = java.text.Normalizer.normalize(s.replace('đ', 'd').replace('Đ', 'D'), java.text.Normalizer.Form.NFD);
        return t.replaceAll("\\p{M}+", "").toLowerCase(Locale.ROOT).trim();
    }

    // danh mục từ soul_catalog: tên skill gộp (mọi mã cùng tên), 94 hồn
    private final List<JSONObject> catSkills = new ArrayList<>(), catSouls = new ArrayList<>();
    private final java.util.HashMap<Integer, String> skillNames = new java.util.HashMap<>();
    private final java.util.HashMap<Integer, JSONObject> soulInfo = new java.util.HashMap<>();
    // danh sách giữ (mã), lưu trong prefs dạng "1,2,3"
    private final java.util.LinkedHashSet<Integer> keepSkills = new java.util.LinkedHashSet<>(), keepSouls = new java.util.LinkedHashSet<>();
    /** Điều kiện màu cho skill hiếm: mã skill -> bit phẩm (bit0 trắng .. bit3 tím). Không có = mọi màu. */
    private final java.util.HashMap<Integer, Integer> skillQ = new java.util.HashMap<>();
    private LinearLayout hnSkillBox, hnSoulBox;
    private TextView hnSkillToggle, hnSoulToggle;   // bấm để mở / thu gọn danh sách đang giữ
    private boolean hnSkillOpen, hnSoulOpen;
    private EditText hnSearch;
    private final TextView[] hnFilterChips = new TextView[5];
    private int hnFilter = -1;                         // -1 tất cả, 0..3 phẩm
    private android.widget.ListView hnListView;
    private SoulAdapter hnAdapter;

    // ---------- Phó bản đơn TS Legend (realm/pb_api.py, dùng chung kết nối TS Legend) ----------
    private CheckBox pbSweep, pbBuy, pbSolo, pbTeam, pbSmart;
    private EditText pbGold, pbMaxBuys;
    private Button pbGo, pbStop;
    private TextView pbState, pbLog;
    private boolean pbRunning, pbPolling;
    private int pbNext;
    private final java.util.ArrayDeque<String> pbLines = new java.util.ArrayDeque<>();

    private void buildPb(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "🏰 Phó bản đơn + đội · TS Legend");
        card.addView(Ui.text(c, "Dùng hết lượt mọi phó bản hợp cấp: quét nếu đã có dấu quét, chưa có thì tự vào đánh "
                + "(đánh thường cả nhân vật + đồ đệ). PB đội: tự tạo phòng 1 mình (không cần mời), tự đi theo nhiệm vụ PB "
                + "(nói NPC, qua cửa, đánh) tới khi xong. Mỗi tab là 1 tài khoản, nhiều tab chạy cùng lúc được. "
                + "Hết lượt thì mua thêm (PB đơn 50, 100, 150 vàng; PB đội 100, 200, 300 vàng) tới khi server báo đã mua tối đa. "
                + "Dùng chung kết nối với Lật ô / Hồn (đừng mở game cùng tài khoản).", 12, Ui.DIM));
        pbSolo = Ui.check(c, "Phó bản đơn", prefs.getBoolean("pb_solo", true));
        pbTeam = Ui.check(c, "Phó bản đội", prefs.getBoolean("pb_team", true));
        LinearLayout kr = Ui.row(c);
        kr.addView(pbSolo, new LinearLayout.LayoutParams(0, -2, 1f));
        kr.addView(pbTeam, new LinearLayout.LayoutParams(0, -2, 1f));
        card.addView(kr);
        pbSweep = Ui.check(c, "Ưu tiên quét (chưa quét được thì vào đánh)", prefs.getBoolean("pb_sweep", true));
        pbBuy = Ui.check(c, "Hết lượt thì mua thêm lượt tới khi hết lượt mua", prefs.getBoolean("pb_buy", true));
        pbGold = Ui.number(c, "0 = không giới hạn", prefs.getString("pb_gold", "0"));
        pbMaxBuys = Ui.number(c, "0 = tới khi server báo hết", prefs.getString("pb_max_buys", "0"));
        pbSmart = Ui.check(c, "AUTO thông minh khi vào đánh (skill, hồi máu, giải trạng thái…)", smartOn());
        pbSmart.setOnCheckedChangeListener((b, on) -> {
            setSmart(on, true);
        });
        card.addView(pbSweep);
        card.addView(pbBuy);
        LinearLayout bo = indent(c);
        bo.addView(pairFields(c, "Vàng tối đa để mua lượt", pbGold, "Số lượt mua tối đa / PB", pbMaxBuys));
        card.addView(bo);
        bindToggle(pbBuy, bo);
        pbBuy.setOnCheckedChangeListener((b, on) -> {           // lưu ngay: 📋 Daily ở cửa sổ nổi đọc 3 mục này
            bo.setVisibility(on ? VISIBLE : GONE);
            prefs.edit().putBoolean("pb_buy", on).apply();
        });
        onEdit(pbGold, v -> prefs.edit().putString("pb_gold", v).apply());
        onEdit(pbMaxBuys, v -> prefs.edit().putString("pb_max_buys", v).apply());
        LinearLayout r = Ui.row(c);
        r.setPadding(0, Ui.dp(c, 8), 0, 0);
        pbGo = Ui.button(c, "🏰  Bắt đầu", Ui.OK);
        pbStop = Ui.button(c, "■  Dừng", Ui.BAD);
        pbGo.setOnClickListener(v -> onPbStart());
        pbStop.setOnClickListener(v -> Py.call(x -> pollPb(), "pb_stop", tab));
        r.addView(pbGo);
        r.addView(pbStop);
        card.addView(r);
        pbState = Ui.text(c, "Chưa chạy", 13, Ui.DIM);
        pbState.setTypeface(Typeface.DEFAULT_BOLD);
        card.addView(pbState);
        pbLog = Ui.text(c, "", 12, Ui.TEXT);
        pbLog.setTypeface(Typeface.MONOSPACE);
        pbLog.setTextIsSelectable(true);
        card.addView(pbLog);
        sec.addView(card);
        refreshPb();
    }

    /** Game 2.7: bot bấm ngay trên màn hình game nên vừa chạy là đưa game lên trước. Bảng nổi 📋 giữ focus bàn phím: mở lại
     *  game lúc nó còn hiện thì game không nhận lại được focus và đứng hình (26/12 15:48, 3 lần), nên cất bảng trước, và
     *  game đang ở trước rồi thì thôi, đừng mở lại. */
    private void openGame(JSONObject x) {
        if (!x.optBoolean("open_game")) return;
        boolean over = GameOverlay.panelOut();
        GameOverlay.returnPanel();
        if (over && TapService.gameFront()) return;
        Intent g = getContext().getPackageManager().getLaunchIntentForPackage(GameVpn.pkg(getContext()));
        if (g != null) getContext().startActivity(g);
    }

    private void onPbStart() {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (!"VPN".equals(tab) && (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw))) { toast("Đăng nhập TS Legend trước"); return; }
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (hnRunning || hnLoading) { toast("Đang ghép / tải hồn — dừng bên Hồn trước"); return; }
        if (ltkRunning) { toast("Đang chạy 2K — dừng bên 🗼 2K trước"); return; }
        if (partyRunning) { toast("Tab này đang ở 👥 Tổ đội — dừng bên đó trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
        if (!pbSolo.isChecked() && !pbTeam.isChecked()) { toast("Chọn PB đơn hoặc PB đội"); return; }
        prefs.edit().putBoolean("pb_solo", pbSolo.isChecked()).putBoolean("pb_team", pbTeam.isChecked())
                .putBoolean("pb_sweep", pbSweep.isChecked()).putBoolean("pb_buy", pbBuy.isChecked())
                .putBoolean("pb_smart", pbSmart.isChecked())
                .putString("pb_gold", pbGold.getText().toString()).putString("pb_max_buys", pbMaxBuys.getText().toString()).apply();
        JSONObject o = new JSONObject();
        try {
            o.put("kind", pbSolo.isChecked() && pbTeam.isChecked() ? "all" : pbSolo.isChecked() ? "solo" : "team")
                    .put("mode", pbSweep.isChecked() ? "sweep" : "fight").put("buy", pbBuy.isChecked())
                    .put("smart", pbSmart.isChecked())
                    .put("max_gold", pbGold.getText().toString()).put("max_buys", pbMaxBuys.getText().toString());
        } catch (Exception ignored) {}
        pushRules();
        pbLines.clear();
        pbNext = 0;
        pbLog.setText("");
        pbRunning = true;
        refreshPb();
        Py.call(x -> { if (!x.optBoolean("ok")) { pbRunning = false; toast(x.optString("error")); } openGame(x); pollPb(); },
                "pb_start", tab, u, pw, o.toString());
    }

    private void pollPb() {
        if (pbPolling || pbLog == null) return;
        pbPolling = true;
        Py.call(x -> {
            pbPolling = false;
            JSONArray ls = x.optJSONArray("lines");
            if (ls != null) for (int i = 0; i < ls.length(); i++) {
                pbLines.addLast(ls.optString(i));
                while (pbLines.size() > 200) pbLines.removeFirst();
            }
            pbNext = x.optInt("next", pbNext);
            pbRunning = x.optBoolean("running");
            if (ls != null && ls.length() > 0) {
                StringBuilder sb = new StringBuilder();
                java.util.Iterator<String> it = pbLines.descendingIterator();   // mới nhất ở trên
                while (it.hasNext()) sb.append(it.next()).append('\n');
                pbLog.setText(sb.toString());
            }
            String st = pbRunning ? "● Đang chạy phó bản" : (pbLines.isEmpty() ? "Chưa chạy" : "● Đã dừng");
            if (x.optInt("runs") > 0 || x.optInt("bought") > 0)
                st += "\nĐã dùng " + x.optInt("runs") + " lượt  ·  Mua " + x.optInt("bought") + " lượt  ·  "
                        + x.optInt("gold") + " vàng";
            if (!x.isNull("gold_now") && x.has("gold_now"))
                st += "\n💰 Vàng hiện có: " + String.format(VI, "%,d", x.optInt("gold_now"));
            pbState.setText(st);
            refreshPb();
            if (legend && pbRunning && !lgIn) setLegendIn(true);
        }, "pb_status", tab, pbNext);
    }

    private void refreshPb() {
        if (pbGo == null) return;
        pbGo.setEnabled(!pbRunning);
        pbGo.setAlpha(pbRunning ? 0.4f : 1f);
        pbStop.setEnabled(pbRunning);
        pbStop.setAlpha(pbRunning ? 1f : 0.4f);
        pbState.setTextColor(pbRunning ? Ui.OK : Ui.DIM);
        for (View v : new View[]{pbSolo, pbTeam, pbSweep, pbSmart, pbBuy, pbGold, pbMaxBuys}) v.setEnabled(!pbRunning);
    }


    // ---------- 2K TS Legend (realm/ltk_api.py, dùng chung kết nối TS Legend) ----------
    private final EditText[] ltkNames = new EditText[4];
    private CheckBox ltkBots, ltkAuto, ltkSmart;
    private android.widget.RadioButton ltkBotsFirst, ltkCart;
    private EditText ltkFails;
    private Button ltkGather, ltkGo, ltkStop;
    private TextView ltkLine, ltkFloor, ltkStats, ltkHist, ltkAi, ltkLog;
    private LinearLayout ltkMembers;
    private android.widget.ProgressBar ltkBar;
    private static final int LTK_LOG_MAX = 100;
    private boolean ltkRunning, ltkPolling, ltkLeader;
    private int ltkNext;
    private final java.util.ArrayDeque<String> ltkLines = new java.util.ArrayDeque<>();

    private android.widget.RadioButton radio(Context c, android.widget.RadioGroup g, String text) {
        android.widget.RadioButton b = new android.widget.RadioButton(c);
        b.setText(text);
        b.setTextColor(Ui.TEXT);
        b.setTextSize(15);
        b.setButtonTintList(android.content.res.ColorStateList.valueOf(Ui.ACCENT));
        b.setId(View.generateViewId());
        g.addView(b);
        return b;
    }

    private void buildLtk(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "🗼 2K · TS Legend — Chạy luôn");
        card.addView(Ui.text(c, "Bấm ▶ Chạy luôn: bay tới 2K (Nhị Kiều → sảnh → cổng) rồi leo 32 tầng ngay (đánh boss, nói NPC "
                + "chuyển tầng, thua thì đánh lại) → về Cửa Thành. Không mời ai: đi với tổ đội đang có. "
                + "Dùng chung kết nối với Lật ô / Hồn / Daily (chạy 2K thì các mục đó phải dừng).", 12, Ui.DIM));
        TextView pn = Ui.text(c, "👥 Muốn đi đội thì lập đội trước ở mục 👥 Tổ đội (tab bot trong đội tự đi theo + tự đánh), "
                + "rồi bấm ▶ Chạy luôn ở tab đội trưởng.", 13, 0xFF8FC1FF);
        pn.setBackground(Ui.round(c, 0x224C8DFF, 10));
        pn.setPadding(Ui.dp(c, 10), Ui.dp(c, 8), Ui.dp(c, 10), Ui.dp(c, 8));
        pn.setOnClickListener(v -> showSection(SEC_PARTY));
        card.addView(pn);
        ltkAuto = Ui.check(c, "Đủ người thì tự chạy", prefs.getBoolean("ltk_auto", true));
        ltkSmart = Ui.check(c, "🧠 AUTO thông minh (skill theo tình huống: khống chế, AoE, kết liễu, giải trạng thái, "
                + "hồi máu / hồi sinh, khiên, buff; tính SP; lỗi thì đánh thường)", smartOn());
        ltkSmart.setOnCheckedChangeListener((b, on) -> {
            setSmart(on, true);
        });
        card.addView(label(c, "Võ tướng"));
        android.widget.RadioGroup rg = new android.widget.RadioGroup(c);
        android.widget.RadioButton use = radio(c, rg, "Dùng võ tướng đang mang theo");
        ltkCart = radio(c, rg, "Đội ≥ 3 người: cất hết pet vào xe ngựa (cả tab bot)");
        (prefs.getBoolean("ltk_cart", false) ? ltkCart : use).setChecked(true);
        card.addView(rg);
        card.addView(Ui.text(c, "Đội 1–2 người: tab bot tự lấy võ tướng trong xe ngựa ra cho đủ 4 con mang theo (ra trận tối đa).", 12, Ui.DIM));
        ltkFails = Ui.number(c, "10", prefs.getString("ltk_fails", "10"));
        LinearLayout fr = Ui.row(c);
        fr.addView(label(c, "Thua liền bao nhiêu lần thì đứng tại chỗ"), new LinearLayout.LayoutParams(0, -2, 1f));
        LinearLayout.LayoutParams flp = new LinearLayout.LayoutParams(Ui.dp(c, 72), -2);
        flp.leftMargin = Ui.dp(c, 8);
        fr.addView(ltkFails, flp);
        card.addView(fr);
        onEdit(ltkFails, v -> {
            prefs.edit().putString("ltk_fails", v).apply();
            if (ltkRunning && !v.isEmpty()) liveSet("max_fails", v);
        });
        LinearLayout r1 = Ui.row(c);
        ltkGo = Ui.button(c, "▶  Chạy luôn", Ui.OK);
        ltkGo.setOnClickListener(v -> onLtkRun());
        r1.addView(ltkGo);
        card.addView(r1);
        LinearLayout r2 = Ui.row(c);
        ltkStop = Ui.button(c, "■  Dừng 2K", Ui.BAD);
        ltkStop.setOnClickListener(v -> Py.call(x -> pollLtk(), "ltk_stop", tab));
        r2.addView(ltkStop);
        card.addView(r2);
        int gap = Ui.dp(c, 6);
        // --- thẻ trạng thái: tầng x/32 + thanh tiến độ + số trận / thua
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackground(Ui.round(c, Ui.FIELD, 12));
        box.setPadding(gap * 2, gap * 2, gap * 2, gap * 2);
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(-1, -2);
        blp.topMargin = gap * 2;
        card.addView(box, blp);
        ltkFloor = Ui.text(c, "🗼 Chưa chạy", 18, Ui.TEXT);
        ltkFloor.setTypeface(Typeface.DEFAULT_BOLD);
        box.addView(ltkFloor);
        ltkBar = new android.widget.ProgressBar(c, null, android.R.attr.progressBarStyleHorizontal);
        ltkBar.setMax(32);
        ltkBar.setProgress(0);
        ltkBar.setProgressTintList(android.content.res.ColorStateList.valueOf(Ui.ACCENT));
        ltkBar.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(Ui.LINE));
        LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(-1, Ui.dp(c, 10));
        plp.topMargin = gap;
        plp.bottomMargin = gap;
        box.addView(ltkBar, plp);
        ltkStats = Ui.text(c, "", 13, Ui.DIM);
        box.addView(ltkStats);
        ltkLine = Ui.text(c, "", 14, Ui.TEXT);
        LinearLayout.LayoutParams slp = new LinearLayout.LayoutParams(-1, -2);
        slp.topMargin = gap;
        box.addView(ltkLine, slp);
        // --- đội: mỗi người 1 dòng chip
        card.addView(label(c, "👥 Đội"));
        ltkMembers = new LinearLayout(c);
        ltkMembers.setOrientation(LinearLayout.VERTICAL);
        card.addView(ltkMembers);
        card.addView(label(c, "🏁 Tầng đã qua"));
        ltkHist = Ui.text(c, "", 12, 0xFFC9CED6);
        card.addView(label(c, "🧠 Trận đánh"));
        ltkAi = Ui.text(c, "", 12, Ui.TEXT);
        for (TextView t : new TextView[]{ltkHist, ltkAi}) {
            t.setBackground(Ui.round(c, Ui.FIELD, 10));
            t.setPadding(gap * 2, gap, gap, gap);
            t.setLineSpacing(0, 1.15f);
        }
        int hi = card.indexOfChild(ltkMembers) + 2;
        card.addView(ltkHist, hi);
        card.addView(ltkAi);
        card.addView(label(c, "📜 Nhật ký (" + LTK_LOG_MAX + " dòng gần nhất)"));
        ltkLog = Ui.text(c, "", 12, Ui.TEXT);
        ltkLog.setTypeface(Typeface.MONOSPACE);
        ltkLog.setTextIsSelectable(true);
        ltkLog.setLineSpacing(0, 1.1f);
        ltkLog.setBackground(Ui.round(c, 0xFF181B21, 10));
        ltkLog.setPadding(gap * 2, gap, gap, gap);
        card.addView(ltkLog);
        sec.addView(card);
        applyLtk(null);
        refreshLtk();
    }

    // ---------- 👥 Tổ đội TS Legend (realm/party_api.py): chỉ lập đội, chạy thì do phó bản / sự kiện quyết định ----------
    private android.widget.RadioButton partyHome, partyHere;
    private Button partyStart, partyDone, partyStop;
    private TextView partyTitle, partyState, partyLog;
    private LinearLayout partyMembers;
    private boolean partyRunning, partyPolling, partyLeader = true;
    private int partyNext;
    private final java.util.ArrayDeque<String> partyLines = new java.util.ArrayDeque<>();

    private void buildParty(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "👥 Tổ đội · TS Legend — lập đội ở nhà Cửu Sỏi");
        card.addView(Ui.text(c, "Chỉ lập tổ đội: đội trưởng (tab này) tới điểm tập trung, mời tab bot + người ngoài theo tên tới khi đủ. "
                + "Đủ đội thì xong — giữ nguyên tổ đội, rồi chạy phó bản / sự kiện ở mục của nó (📅 PB tuần đặc biệt, ⛩ Tam Giới… "
                + "ở 🎪 Hoạt động). Tab bot trong đội tự nhận lời mời, ở lại trong đội và tự đánh khi vào trận tới khi bấm Dừng. "
                + "2K vẫn tự mời trong tháp (dùng chung tên + tab bot ở đây).", 12, Ui.DIM));
        card.addView(label(c, "📍 Điểm tập trung"));
        android.widget.RadioGroup pg = new android.widget.RadioGroup(c);
        partyHome = radio(c, pg, "🏠 Nhà Cửu Sỏi (từ thành tự đi vào; map khác thì về thành trước)");
        partyHere = radio(c, pg, "📌 Tại chỗ (mọi người tự tới chỗ đội trưởng đứng)");
        ("here".equals(prefs.getString("party_place", "home")) ? partyHere : partyHome).setChecked(true);
        card.addView(pg);
        card.addView(label(c, "🧑 Người ngoài (tên nhân vật, tối đa 4)"));
        for (int i = 0; i < ltkNames.length; i += 2) {
            LinearLayout r = Ui.row(c);
            for (int j = i; j < i + 2; j++) {
                ltkNames[j] = Ui.field(c, "Tên thành viên " + (j + 1), false);
                ltkNames[j].setText(prefs.getString("ltk_name" + j, ""));
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1f);
                lp.bottomMargin = Ui.dp(c, 8);
                if (j > i) lp.leftMargin = Ui.dp(c, 6);
                r.addView(ltkNames[j], lp);
            }
            card.addView(r);
        }
        ltkBots = Ui.check(c, "🤖 Mời cả các tab TS Legend khác đang đăng nhập", prefs.getBoolean("ltk_bots", true));
        card.addView(ltkBots);
        card.addView(label(c, "Thứ tự mời vào đội (vào trước đứng trước)"));
        android.widget.RadioGroup og = new android.widget.RadioGroup(c);
        android.widget.RadioButton nf = radio(c, og, "Người ngoài trước (ô 1 → 4), rồi tab bot");
        ltkBotsFirst = radio(c, og, "Tab bot trước, rồi người ngoài (ô 1 → 4)");
        (prefs.getBoolean("ltk_bots_first", false) ? ltkBotsFirst : nf).setChecked(true);
        card.addView(og);
        LinearLayout r1 = Ui.row(c);
        r1.setPadding(0, Ui.dp(c, 8), 0, 0);
        partyStart = Ui.button(c, "👥  Lập đội", Ui.OK);
        partyDone = Ui.button(c, "✔  Chốt đội", Ui.ACCENT);
        partyStart.setOnClickListener(v -> onPartyStart());
        partyDone.setOnClickListener(v -> Py.call(x -> { if (!x.optBoolean("ok")) toast(x.optString("error")); pollParty(); },
                "party_go", tab));
        r1.addView(partyStart);
        r1.addView(partyDone);
        card.addView(r1);
        LinearLayout r2 = Ui.row(c);
        partyStop = Ui.button(c, "■  Dừng (thả tab bot)", Ui.BAD);
        partyStop.setOnClickListener(v -> Py.call(x -> pollParty(), "party_stop", tab));
        r2.addView(partyStop);
        card.addView(r2);
        int gap = Ui.dp(c, 6);
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackground(Ui.round(c, Ui.FIELD, 12));
        box.setPadding(gap * 2, gap * 2, gap * 2, gap * 2);
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(-1, -2);
        blp.topMargin = gap * 2;
        card.addView(box, blp);
        partyTitle = Ui.text(c, "👥 Chưa lập đội", 18, Ui.TEXT);
        partyTitle.setTypeface(Typeface.DEFAULT_BOLD);
        box.addView(partyTitle);
        partyState = Ui.text(c, "", 14, Ui.TEXT);
        LinearLayout.LayoutParams slp = new LinearLayout.LayoutParams(-1, -2);
        slp.topMargin = gap;
        box.addView(partyState, slp);
        partyMembers = new LinearLayout(c);
        partyMembers.setOrientation(LinearLayout.VERTICAL);
        partyMembers.setPadding(0, gap, 0, 0);
        box.addView(partyMembers);
        card.addView(label(c, "📜 Nhật ký (mới nhất ở trên)"));
        partyLog = Ui.text(c, "", 12, Ui.TEXT);
        partyLog.setTypeface(Typeface.MONOSPACE);
        partyLog.setTextIsSelectable(true);
        partyLog.setLineSpacing(0, 1.1f);
        partyLog.setBackground(Ui.round(c, 0xFF181B21, 10));
        partyLog.setPadding(gap * 2, gap, gap, gap);
        card.addView(partyLog);
        sec.addView(card);
        applyParty(null);
        refreshParty();
    }

    private void onPartyStart() {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Đăng nhập TS Legend trước"); return; }
        if (ltkRunning) { toast("Đang chạy 2K — dừng bên 🗼 2K trước"); return; }
        if (partyRunning) { toast("Tab này đang ở 👥 Tổ đội — dừng bên đó trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
        SharedPreferences.Editor ed = prefs.edit();
        for (int i = 0; i < ltkNames.length; i++) ed.putString("ltk_name" + i, ltkNames[i].getText().toString().trim());
        ed.putBoolean("ltk_bots", ltkBots.isChecked()).putBoolean("ltk_bots_first", ltkBotsFirst.isChecked())
                .putString("party_place", partyHere.isChecked() ? "here" : "home").apply();
        if (!ltkBots.isChecked()) { startParty(u, pw, new JSONArray()); return; }
        Py.call(x -> {
            JSONArray all = x.optJSONArray("tabs");
            JSONArray mem = new JSONArray();
            int room = 4 - ltkNameList().size();
            for (int i = 0; all != null && i < all.length(); i++) {
                JSONObject t = all.optJSONObject(i);
                if (t == null || tab.equals(t.optString("tab")) || t.optBoolean("busy")) continue;
                if (mem.length() >= room) { toast("Tổ đội tối đa 5 người — chỉ mời " + Math.max(0, room) + " tab đầu"); break; }
                mem.put(t.optString("tab"));
            }
            startParty(u, pw, mem);
        }, "ltk_tabs");
    }

    private void startParty(String u, String pw, JSONArray mem) {
        if (mem.length() == 0 && ltkNameList().isEmpty()) { toast("Nhập tên người ngoài hoặc bật mời tab bot"); return; }
        JSONObject o = new JSONObject();
        try {
            JSONArray nm = new JSONArray();
            for (String n : ltkNameList()) nm.put(n);
            o.put("names", nm).put("smart", smartOn()).put("place", partyHere.isChecked() ? "here" : "home")
                    .put("invite_order", ltkBotsFirst.isChecked() ? "bots_first" : "names_first");
        } catch (Exception ignored) {}
        pushRules();
        partyLines.clear();
        partyNext = 0;
        partyLog.setText("");
        partyRunning = true;
        partyLeader = true;
        refreshParty();
        toast("👥 Đang mời đội…");
        Py.call(x -> { if (!x.optBoolean("ok")) { partyRunning = false; toast(x.optString("error")); refreshParty(); } else openGame(x); pollParty(); },
                "party_start", tab, u, pw, mem.toString(), o.toString());
    }

    private void pollParty() {
        if (partyPolling || partyLog == null) return;
        partyPolling = true;
        Py.call(x -> {
            partyPolling = false;
            JSONArray ls = x.optJSONArray("lines");
            if (ls != null) for (int i = 0; i < ls.length(); i++) {
                partyLines.addLast(ls.optString(i));
                while (partyLines.size() > LTK_LOG_MAX) partyLines.removeFirst();
            }
            partyNext = x.optInt("next", partyNext);
            partyRunning = x.optBoolean("running");
            partyLeader = "leader".equals(x.optString("role", "leader"));
            if (ls != null && ls.length() > 0) {
                android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder();
                java.util.Iterator<String> it = partyLines.descendingIterator();
                while (it.hasNext()) {
                    ltkAppend(sb, it.next().replace("  🧠 ", ""));
                    if (it.hasNext()) sb.append('\n');
                }
                partyLog.setText(sb);
            }
            applyParty(x.optJSONObject("party"));
            refreshParty();
        }, "party_status", tab, partyNext);
    }

    private void applyParty(JSONObject p) {
        if (partyTitle == null) return;
        Context c = partyTitle.getContext();
        partyMembers.removeAllViews();
        if (p == null) {
            partyTitle.setText(partyRunning ? "👥 Đang chuẩn bị…" : "👥 Chưa lập đội");
            partyTitle.setTextColor(Ui.TEXT);
            partyState.setText("Chọn điểm tập trung, nhập tên / bật tab bot rồi bấm 👥 Lập đội.");
            return;
        }
        String phase = p.optString("phase");
        int size = Math.max(1, p.optInt("party_size", 1));
        boolean member = !partyLeader;
        partyTitle.setText((member ? "🤖 Thành viên đội " + p.optString("leader") : "👑 Đội trưởng") + "  ·  " + size + "/5 người");
        partyTitle.setTextColor("done".equals(phase) ? Ui.OK : "stopped".equals(phase) ? Ui.WARN : Ui.TEXT);
        String state = p.optString("state");
        if (p.optBoolean("in_battle")) state = "⚔ " + state;
        partyState.setText(state);
        partyState.setTextColor("done".equals(phase) ? Ui.OK : state.startsWith("Lỗi") ? Ui.BAD : Ui.TEXT);
        JSONArray ms = p.optJSONArray("members");
        for (int i = 0; ms != null && i < ms.length(); i++) {
            JSONObject m = ms.optJSONObject(i);
            if (m == null) continue;
            LinearLayout row = Ui.row(c);
            row.setPadding(0, Ui.dp(c, 3), 0, Ui.dp(c, 3));
            TextView nm = Ui.text(c, ("bot".equals(m.optString("kind")) ? "🤖 " : "🧑 ") + m.optString("name"), 14, Ui.TEXT);
            nm.setTypeface(Typeface.DEFAULT_BOLD);
            row.addView(nm, new LinearLayout.LayoutParams(Ui.dp(c, 120), -2));
            String st = m.optString("state");
            int col = m.optBoolean("ok") ? Ui.OK : st.contains("server báo") || st.contains("mất kết nối") ? Ui.WARN
                    : st.startsWith("đã mời") ? Ui.ACCENT : Ui.DIM;
            TextView ch = ltkChip(c, (m.optBoolean("ok") ? "✅ " : "") + st, col);
            ch.setSingleLine(false);
            row.addView(ch, new LinearLayout.LayoutParams(0, -2, 1f));
            partyMembers.addView(row);
        }
        JSONArray bs = p.optJSONArray("bots");
        for (int i = 0; bs != null && i < bs.length(); i++) {
            JSONObject b = bs.optJSONObject(i);
            if (b == null) continue;
            TextView t = Ui.text(c, "🤖 tab " + b.optString("tab") + ": " + (b.optBoolean("running") ? b.optString("state") : "đã dừng"),
                    12, b.optBoolean("running") ? 0xFF8FC1FF : Ui.DIM);
            partyMembers.addView(t);
        }
    }

    private void refreshParty() {
        if (partyStart == null) return;
        partyStart.setEnabled(!partyRunning);
        partyStart.setAlpha(partyRunning ? 0.4f : 1f);
        boolean go = partyRunning && partyLeader;
        partyDone.setEnabled(go);
        partyDone.setAlpha(go ? 1f : 0.4f);
        partyStop.setEnabled(partyRunning);
        partyStop.setAlpha(partyRunning ? 1f : 0.4f);
        partyHome.setEnabled(!partyRunning);
        partyHere.setEnabled(!partyRunning);
        refreshInvite();
    }

    /** Ô tên / tab bot / thứ tự mời dùng chung 👥 Tổ đội + 🗼 2K: khoá khi một trong hai đang chạy. */
    private void refreshInvite() {
        boolean on = !(partyRunning || ltkRunning);
        for (View v : ltkNames) if (v != null) v.setEnabled(on);
        for (View v : new View[]{ltkBots, ltkBotsFirst}) if (v != null) v.setEnabled(on);
    }

    // ---------- 📅 PB tuần TS Legend (realm/week_api.py): thường (tạo phòng, mời, kích) rồi liền tới đặc biệt (tổ đội) ----------
    private final EditText[] weekNames = new EditText[4];
    private CheckBox weekNormal, weekSpecial, weekRecruit;
    private EditText weekLoss;
    private Button weekStart, weekGo, weekStop;
    private TextView weekTitle, weekState, weekParty, weekLog;
    private final TextView[] weekStep = new TextView[3], weekCount = new TextView[2];
    private final android.widget.ProgressBar[] weekBar = new android.widget.ProgressBar[2];
    private LinearLayout weekPeople;
    private boolean weekRunning, weekPolling;
    private int weekNext;
    private String weekPhase = "";
    private final java.util.ArrayDeque<String> weekLines = new java.util.ArrayDeque<>();
    private static final int[] WEEK_COLOR = {0xFF4C8DFF, 0xFFF2B33D};     // thường xanh, đặc biệt vàng

    private void buildWeek(Context c, LinearLayout sec) {
        int gap = Ui.dp(c, 6);
        LinearLayout card = Ui.card(c, "📅 Phó bản tuần · TS Legend");
        card.addView(Ui.text(c, "Đi liền một mạch: PB tuần thường (40 ải, tạo phòng) xong thì ra lập tổ đội rồi đi tiếp PB tuần đặc biệt (40 ải). "
                + "Cái nào tuần này đi rồi thì bot tự bỏ qua.\n📡 Game thật: đi PB tuần đặc biệt trước với tổ đội đang có (fen làm đội trưởng), rồi PB tuần thường. Để trống tên thì đi 1 mình; có tên thì fen mời giúp, đủ người bot tự bấm Bắt đầu. Người lạ vào phòng thì fen tự kích.", 12, Ui.DIM));

        weekNormal = Ui.check(c, "1️⃣ PB tuần thường", prefs.getBoolean("week_normal", true));
        weekNormal.setTypeface(Typeface.DEFAULT_BOLD);
        weekNormal.setTextColor(WEEK_COLOR[0]);
        card.addView(weekNormal);
        card.addView(label(c, "🧑 Người mời vào phòng (tên nhân vật, tối đa 4)"));
        for (int i = 0; i < weekNames.length; i += 2) {
            LinearLayout r = Ui.row(c);
            for (int j = i; j < i + 2; j++) {
                weekNames[j] = Ui.field(c, "Tên người mời " + (j + 1), false);
                weekNames[j].setText(prefs.getString("week_name" + j, ""));
                LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1f);
                lp.bottomMargin = Ui.dp(c, 8);
                if (j > i) lp.leftMargin = gap;
                r.addView(weekNames[j], lp);
            }
            card.addView(r);
        }
        card.addView(Ui.text(c, "Đủ người trong danh sách và đã Sẵn sàng thì bot bắt đầu ngay. Ai vào mà khác tên thì bot kích ra.", 12, Ui.DIM));
        weekRecruit = Ui.check(c, "📢 Rao phòng lên kênh thế giới tới khi đủ người", prefs.getBoolean("week_recruit", true));
        card.addView(weekRecruit);

        weekSpecial = Ui.check(c, "2️⃣ PB tuần đặc biệt", prefs.getBoolean("week_special", true));
        weekSpecial.setTypeface(Typeface.DEFAULT_BOLD);
        weekSpecial.setTextColor(WEEK_COLOR[1]);
        card.addView(weekSpecial);
        weekParty = Ui.text(c, "", 12, 0xFF8FC1FF);
        weekParty.setOnClickListener(v -> showSection(SEC_PARTY));
        card.addView(weekParty);
        card.addView(label(c, "Thua tối đa mỗi phó bản (0 = không giới hạn)"));
        weekLoss = Ui.number(c, "3", prefs.getString("week_loss", "3"));
        card.addView(weekLoss);

        LinearLayout r1 = Ui.row(c);
        r1.setPadding(0, Ui.dp(c, 8), 0, 0);
        weekStart = Ui.button(c, "▶  Đi PB tuần", Ui.OK);
        weekStart.setOnClickListener(v -> onWeekStart());
        weekGo = Ui.button(c, "⏩  Vào luôn", Ui.ACCENT);
        weekGo.setOnClickListener(v -> Py.call(x -> { if (!x.optBoolean("ok")) toast(x.optString("error")); pollWeek(); }, "week_go", tab));
        r1.addView(weekStart);
        r1.addView(weekGo);
        card.addView(r1);
        LinearLayout r2 = Ui.row(c);
        weekStop = Ui.button(c, "■  Dừng", Ui.BAD);
        weekStop.setOnClickListener(v -> Py.call(x -> pollWeek(), "week_stop", tab));
        r2.addView(weekStop);
        card.addView(r2);

        LinearLayout box = new LinearLayout(c);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackground(Ui.round(c, Ui.FIELD, 12));
        box.setPadding(gap * 2, gap * 2, gap * 2, gap * 2);
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(-1, -2);
        blp.topMargin = gap * 2;
        card.addView(box, blp);
        weekTitle = Ui.text(c, "📅 Chưa chạy", 18, Ui.TEXT);
        weekTitle.setTypeface(Typeface.DEFAULT_BOLD);
        box.addView(weekTitle);
        LinearLayout steps = Ui.row(c);
        steps.setPadding(0, gap, 0, gap);
        for (int i = 0; i < 3; i++) {
            weekStep[i] = ltkChip(c, "", Ui.DIM);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
            lp.rightMargin = gap;
            steps.addView(weekStep[i], lp);
        }
        box.addView(steps);
        for (int i = 0; i < 2; i++) {
            weekCount[i] = Ui.text(c, "", 13, WEEK_COLOR[i]);
            box.addView(weekCount[i]);
            weekBar[i] = new android.widget.ProgressBar(c, null, android.R.attr.progressBarStyleHorizontal);
            weekBar[i].setMax(40);
            weekBar[i].setProgressTintList(android.content.res.ColorStateList.valueOf(WEEK_COLOR[i]));
            weekBar[i].setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(Ui.LINE));
            LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(-1, Ui.dp(c, 8));
            plp.topMargin = gap / 2;
            plp.bottomMargin = gap;
            box.addView(weekBar[i], plp);
        }
        weekState = Ui.text(c, "", 14, Ui.TEXT);
        box.addView(weekState);
        weekPeople = new LinearLayout(c);
        weekPeople.setOrientation(LinearLayout.VERTICAL);
        weekPeople.setPadding(0, gap, 0, 0);
        box.addView(weekPeople);

        card.addView(label(c, "📜 Nhật ký (mới nhất ở trên)"));
        weekLog = Ui.text(c, "", 12, Ui.TEXT);
        weekLog.setTypeface(Typeface.MONOSPACE);
        weekLog.setTextIsSelectable(true);
        weekLog.setLineSpacing(0, 1.1f);
        weekLog.setBackground(Ui.round(c, 0xFF181B21, 10));
        weekLog.setPadding(gap * 2, gap, gap, gap);
        card.addView(weekLog);
        sec.addView(card);
        applyWeek(null, -1);
        refreshWeek();
    }

    private List<String> weekNameList() {
        List<String> out = new ArrayList<>();
        for (EditText e : weekNames) {
            String s = e.getText().toString().trim();
            if (!s.isEmpty()) out.add(s);
        }
        return out;
    }

    private void onWeekStart() {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Đăng nhập TS Legend trước"); return; }
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (hnRunning || hnLoading) { toast("Đang ghép / tải hồn — dừng bên Hồn trước"); return; }
        if (spRunning || pbRunning || ltkRunning || bossRunning || dailyRunning || partyRunning) { toast("Đang chạy việc khác — dừng trước"); return; }
        boolean normal = weekNormal.isChecked(), special = weekSpecial.isChecked();
        if (!normal && !special) { toast("Chọn PB tuần thường hoặc đặc biệt"); return; }
        List<String> names = weekNameList();
        if (!vpnTab && normal && names.isEmpty()) { toast("Nhập tên người cần mời vào phòng"); return; }
        if (!vpnTab && special && names.isEmpty() && ltkNameList().isEmpty() && !ltkBots.isChecked()) { toast("Nhập tên người cần mời ở 👥 Tổ đội"); return; }
        SharedPreferences.Editor ed = prefs.edit();
        for (int i = 0; i < weekNames.length; i++) ed.putString("week_name" + i, weekNames[i].getText().toString().trim());
        for (int i = 0; i < ltkNames.length; i++) ed.putString("ltk_name" + i, ltkNames[i].getText().toString().trim());
        ed.putBoolean("week_normal", normal).putBoolean("week_special", special).putBoolean("week_recruit", weekRecruit.isChecked())
                .putString("week_loss", weekLoss.getText().toString().trim()).apply();
        JSONObject o = new JSONObject();
        try {
            JSONObject p = new JSONObject();
            p.put("names", new JSONArray(ltkNameList())).put("bots", ltkBots.isChecked())
                    .put("place", partyHere.isChecked() ? "here" : "home")
                    .put("invite_order", ltkBotsFirst.isChecked() ? "bots_first" : "names_first");
            o.put("normal", normal).put("special", special).put("names", new JSONArray(names))
                    .put("recruit", weekRecruit.isChecked()).put("smart", smartOn())
                    .put("max_losses", weekLoss.getText().toString().trim()).put("party", p);
        } catch (Exception ignored) {}
        pushRules();
        weekLines.clear();
        weekNext = 0;
        weekLog.setText("");
        weekRunning = true;
        refreshWeek();
        toast("📅 Bắt đầu PB tuần…");
        Py.call(x -> { if (!x.optBoolean("ok")) { weekRunning = false; toast(x.optString("error")); refreshWeek(); } openGame(x); pollWeek(); },
                "week_start", tab, u, pw, o.toString());
    }

    private void pollWeek() {
        if (weekPolling || weekLog == null) return;
        weekPolling = true;
        Py.call(x -> {
            weekPolling = false;
            JSONArray ls = x.optJSONArray("lines");
            if (ls != null) for (int i = 0; i < ls.length(); i++) {
                weekLines.addLast(ls.optString(i));
                while (weekLines.size() > LTK_LOG_MAX) weekLines.removeFirst();
            }
            weekNext = x.optInt("next", weekNext);
            weekRunning = x.optBoolean("running");
            if (ls != null && ls.length() > 0) {
                android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder();
                java.util.Iterator<String> it = weekLines.descendingIterator();
                while (it.hasNext()) {
                    ltkAppend(sb, it.next().replace("  🧠 ", ""));
                    if (it.hasNext()) sb.append('\n');
                }
                weekLog.setText(sb);
            }
            applyWeek(x.optJSONObject("week"), x.optInt("normal_done", -1));
            refreshWeek();
        }, "week_status", tab, weekNext);
    }

    private void applyWeek(JSONObject w, int normalDone) {
        if (weekTitle == null) return;
        Context c = getContext();
        List<String> pn = ltkNameList();
        weekParty.setText("👥 Mời vào tổ đội: " + (pn.isEmpty() ? "chưa điền tên, dùng tên ở phòng bên trên" : TextUtils.join(", ", pn))
                + (ltkBots.isChecked() ? " + tab bot rảnh" : "") + ". Bấm đây để sửa ở tab 👥 Tổ đội ›");
        weekPeople.removeAllViews();
        weekPhase = w == null ? "" : w.optString("phase");
        String[] keys = {"normal", "special"}, names = {"PB thường", "PB đặc biệt"};
        for (int i = 0; i < 2; i++) {
            JSONObject p = w == null ? null : w.optJSONObject(keys[i]);
            int done = p != null ? p.optInt("done") : i == 0 && normalDone >= 0 ? normalDone : 0;
            weekBar[i].setProgress(done);
            int cur = p == null || p.isNull("current") ? 0 : p.optInt("current");
            weekCount[i].setText(names[i] + "  " + done + "/40" + (cur > 0 ? "  ·  đang ải " + cur : "")
                    + (p != null && p.optInt("losses") > 0 ? "  ·  thua " + p.optInt("losses") : ""));
        }
        JSONArray st = w == null ? null : w.optJSONArray("steps");
        String[] chips = {"1 · Thường", "2 · Tổ đội", "3 · Đặc biệt"};
        for (int i = 0; i < 3; i++) {
            JSONObject s = st == null ? null : st.optJSONObject(i);
            String v = s == null ? "" : s.optString("state");
            int col = "done".equals(v) ? Ui.OK : "run".equals(v) ? Ui.ACCENT : "fail".equals(v) ? Ui.BAD : "stop".equals(v) ? Ui.WARN : Ui.DIM;
            weekStep[i].setText(("done".equals(v) ? "✅ " : "run".equals(v) ? "▶ " : "fail".equals(v) ? "❌ " : "stop".equals(v) ? "⏹ "
                    : "skip".equals(v) ? "⏭ " : "") + chips[i]);
            weekStep[i].setTextColor(col);
            weekStep[i].setBackground(Ui.round(c, (col & 0x00FFFFFF) | 0x33000000, 99));
        }
        if (w == null) {
            weekTitle.setText(weekRunning ? "📅 Đang chuẩn bị…" : "📅 Chưa chạy");
            weekTitle.setTextColor(Ui.TEXT);
            weekState.setText("Điền tên người cần mời rồi bấm ▶ Đi PB tuần.");
            weekState.setTextColor(Ui.DIM);
            return;
        }
        String note = w.optString("note");
        boolean ok = !weekRunning && note.startsWith("XONG");
        weekTitle.setText("normal".equals(weekPhase) ? "🚪 PB tuần thường" : "party".equals(weekPhase) ? "👥 Đang lập tổ đội"
                : "special".equals(weekPhase) ? "✨ PB tuần đặc biệt" : "guest".equals(weekPhase) ? "🤖 Tab phụ trong phòng"
                : ok ? "🎉 Xong phó bản tuần" : weekRunning ? "📅 Đang chuẩn bị…" : "📅 Đã dừng");
        weekTitle.setTextColor(ok ? Ui.OK : weekRunning ? Ui.TEXT : Ui.WARN);
        weekState.setText((w.optBoolean("in_battle") ? "⚔ " : "") + note);
        weekState.setTextColor(ok ? Ui.OK : note.startsWith("lỗi") ? Ui.BAD : Ui.TEXT);
        for (String k : new String[]{"room", "members"}) {
            JSONArray ms = w.optJSONArray(k);
            for (int i = 0; ms != null && i < ms.length(); i++) {
                JSONObject m = ms.optJSONObject(i);
                if (m == null) continue;
                LinearLayout row = Ui.row(c);
                row.setPadding(0, Ui.dp(c, 3), 0, Ui.dp(c, 3));
                TextView nm = Ui.text(c, "🧑 " + m.optString("name"), 14, Ui.TEXT);
                nm.setTypeface(Typeface.DEFAULT_BOLD);
                row.addView(nm, new LinearLayout.LayoutParams(Ui.dp(c, 130), -2));
                String s = m.optString("state");
                TextView ch = ltkChip(c, (m.optBoolean("ok") ? "✅ " : "") + s,
                        m.optBoolean("ok") ? Ui.OK : s.startsWith("người lạ") ? Ui.BAD : s.startsWith("đã") ? Ui.ACCENT : Ui.DIM);
                ch.setSingleLine(false);
                row.addView(ch, new LinearLayout.LayoutParams(0, -2, 1f));
                weekPeople.addView(row);
            }
        }
    }

    private void refreshWeek() {
        if (weekStart == null) return;
        weekStart.setEnabled(!weekRunning);
        weekStart.setAlpha(weekRunning ? 0.4f : 1f);
        boolean go = weekRunning && ("normal".equals(weekPhase) || "party".equals(weekPhase));
        weekGo.setEnabled(go);
        weekGo.setAlpha(go ? 1f : 0.4f);
        weekStop.setEnabled(weekRunning);
        weekStop.setAlpha(weekRunning ? 1f : 0.4f);
        for (View v : weekNames) v.setEnabled(!weekRunning);
        for (View v : new View[]{weekNormal, weekSpecial, weekRecruit, weekLoss}) v.setEnabled(!weekRunning);
    }

    // ---------- Boss + Ải truyền thuyết TS Legend (realm/boss_api.py, dùng chung kết nối TS Legend) ----------
    private android.widget.RadioButton bossModeBoss, bossModeLegend, bossModeTower, bossModeWorld, bossModeBc, bossModeLd, bossModeTg, bossModeTt, bossModeDn, bossModeTd, bossModeVs;
    private LinearLayout wbBox, wbBody;
    private EditText lgGoal;
    private String wbUnit = "nv";                        // đang xem skill của: "nv" | mã võ tướng
    private final android.widget.RadioButton[] towerEl = new android.widget.RadioButton[5];
    private LinearLayout towerBox;
    private EditText towerTo;
    private CheckBox bossSmart;
    private EditText bossMaxLoss;
    private Button bossGo, bossStop;
    private LinearLayout manualBox;                      // 🎪 "▸ Chạy tay": chọn event + setting, đóng sẵn
    private boolean manualOpen() { return manualBox != null && manualBox.getVisibility() == VISIBLE; }
    private TextView bossTitle, bossStats, bossLine, bossItems, bossAi, bossLog;
    private LinearLayout bossStages;
    private android.widget.ProgressBar bossBar;
    private boolean bossRunning, bossPolling;
    private int bossNext;
    private final java.util.ArrayDeque<String> bossLines = new java.util.ArrayDeque<>();

    // ---------- 📋 Daily TS Legend (realm/daily_api.py): PB đơn → PB đội → Ải → Boss → Boss TG, rồi nhận quà ----------
    static final String[][] DAILY_STEPS = {{"pb_solo", "🏰 Phó bản đơn"}, {"pb_team", "🏰 Phó bản đội"}, {"pb_khan", "🏯 Bình Định Khăn Vàng"}, {"guild", "🏯 Phó bản Bang Hội (Boss quân đoàn)"},
            {"legend", "🏯 Ải truyền thuyết"}, {"boss", "👹 Boss"}, {"world", "🌍 Boss thế giới"}, {"bossdb", "💀 Boss đặc biệt"}, {"escort", "🐎 Vận tiêu (phái khiển)"}};
    private final CheckBox[] dailyPick = new CheckBox[DAILY_STEPS.length];
    private final TextView[] dailyHead = new TextView[DAILY_STEPS.length];
    private final LinearLayout[] dailyBody = new LinearLayout[DAILY_STEPS.length];
    private final LinearLayout[] dailyItems = new LinearLayout[DAILY_STEPS.length];   // mục con (làm mới mỗi lần poll)
    private final boolean[] dailyOpen = new boolean[DAILY_STEPS.length];
    private boolean missionsOpen;
    private TextView dailyState, dailyLog, missionsHead;
    private LinearLayout missionsBody;
    private Button dailyGo, dailyStop, dailyClaim;
    private EditText khanRuns;
    private CheckBox dailyAutoClaim, giftAuto;
    private TextView giftState;
    private Button giftNow;
    private boolean giftPolling;
    private boolean dailyRunning, dailyPolling, dailyClaiming;
    private int dailyNext;
    private final java.util.ArrayDeque<String> dailyLines = new java.util.ArrayDeque<>();

    private void buildDaily(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "📋 Daily");
        card.addView(Ui.text(c, "Bấm ▶ là bot làm lần lượt từ trên xuống: Phó bản đơn → Phó bản đội → Bình Định Khăn Vàng → Phó bản Bang Hội (Boss quân đoàn, 3 lượt) → Ải truyền thuyết → Boss → "
                + "Boss thế giới → Boss đặc biệt (1 trận) → Vận tiêu (nhận chuyến xong + phái tiếp), xong hết thì báo DONE và nhận quà nhiệm vụ "
                + "hằng ngày. Việc nào xong thì có dấu ✓; chạm vào từng dòng để xổ ra xem chi tiết.", 12, Ui.DIM));
        if ("VPN".equals(tab)) card.addView(Ui.text(c, "📱 Game thật (VPN): bot bấm ngay trên màn hình game bằng Trợ năng, nên bấm ▶ là bot mở game lên "
                + "rồi tự làm. Đừng chạm màn hình lúc bot chạy; muốn ngưng thì bấm 📋 trên bảng nổi.", 12, Ui.WARN));
        card.addView(Ui.text(c, "🏰 Phó bản đơn + đội: quét trước (chưa quét được thì vào đánh), hết lượt thì mua thêm lượt tới khi "
                + "hết lượt mua (mua tối đa), thiếu vàng thì dừng. Boss / Ải dùng AUTO thông minh và số lần thua bên "
                + "🎪 Hoạt động; chạm dòng 🌍 Boss thế giới để cài mốc dame, tướng, skill.", 12, 0xFF8FC1FF));
        dailyState = Ui.text(c, "Chưa chạy", 14, Ui.DIM);
        dailyState.setTypeface(Typeface.DEFAULT_BOLD);
        dailyState.setPadding(0, Ui.dp(c, 6), 0, Ui.dp(c, 6));
        card.addView(dailyState);
        for (int i = 0; i < DAILY_STEPS.length; i++) {
            final int k = i;
            LinearLayout row = Ui.row(c);
            row.setPadding(Ui.dp(c, 4), Ui.dp(c, 6), Ui.dp(c, 4), Ui.dp(c, 6));
            row.setBackground(Ui.round(c, Ui.FIELD, 8));
            LinearLayout.LayoutParams rl = new LinearLayout.LayoutParams(-1, -2);
            rl.topMargin = Ui.dp(c, 6);
            dailyPick[i] = Ui.check(c, "", prefs.getBoolean("daily_" + DAILY_STEPS[i][0], true));
            dailyPick[i].setOnCheckedChangeListener((b, on) -> prefs.edit().putBoolean("daily_" + DAILY_STEPS[k][0], on).apply());
            row.addView(dailyPick[i]);
            dailyHead[i] = Ui.text(c, "▸ " + DAILY_STEPS[i][1] + " — chưa chạy", 15, Ui.TEXT);
            row.addView(dailyHead[i], new LinearLayout.LayoutParams(0, -2, 1f));
            final boolean world = "world".equals(DAILY_STEPS[i][0]);
            View.OnClickListener tg = v -> {
                dailyOpen[k] = !dailyOpen[k];
                dailyBody[k].setVisibility(dailyOpen[k] ? VISIBLE : GONE);
                String h = dailyHead[k].getText().toString();
                if (h.length() > 1) dailyHead[k].setText((dailyOpen[k] ? "▾" : "▸") + h.substring(1));
                if (world && dailyOpen[k] && ruleRoster == null) pollRule();
            };
            row.setOnClickListener(tg);
            dailyHead[i].setOnClickListener(tg);
            card.addView(row, rl);
            dailyBody[i] = new LinearLayout(c);
            dailyBody[i].setOrientation(LinearLayout.VERTICAL);
            dailyBody[i].setPadding(Ui.dp(c, world ? 12 : 28), Ui.dp(c, 2), Ui.dp(c, 4), Ui.dp(c, 2));
            dailyBody[i].setVisibility(GONE);
            dailyItems[i] = new LinearLayout(c);
            dailyItems[i].setOrientation(LinearLayout.VERTICAL);
            dailyBody[i].addView(dailyItems[i]);
            if (world) {
                // 🌍 Boss thế giới: xổ dòng này ra là cài luôn mốc dame + tướng + skill (dùng chung khung của 🎪 Hoạt động)
                TextView wt = Ui.text(c, "⚙ Cài Boss thế giới (không cài thì dùng mặc định)", 13, Ui.ACCENT);
                wt.setTypeface(Typeface.DEFAULT_BOLD);
                wt.setPadding(0, Ui.dp(c, 6), 0, 0);
                dailyBody[i].addView(wt);
                if (wbBox.getParent() != null) ((android.view.ViewGroup) wbBox.getParent()).removeView(wbBox);
                wbBox.setVisibility(VISIBLE);
                dailyBody[i].addView(wbBox);
            }
            if ("pb_khan".equals(DAILY_STEPS[i][0])) {           // số lượt nằm ngay dưới dòng, khỏi xổ ra
                khanRuns = Ui.number(c, "1", prefs.getString("khan_runs", "1"));
                onEdit(khanRuns, v -> prefs.edit().putString("khan_runs", v).apply());
                LinearLayout kr = Ui.row(c);
                kr.setPadding(Ui.dp(c, 28), Ui.dp(c, 2), Ui.dp(c, 4), 0);
                kr.addView(Ui.text(c, "Số lượt Khăn Vàng mỗi ngày (lượt đầu miễn phí, từ lượt 2 mua bằng vàng)", 12, Ui.DIM),
                        new LinearLayout.LayoutParams(0, -2, 1f));
                kr.addView(khanRuns, new LinearLayout.LayoutParams(Ui.dp(c, 64), -2));
                card.addView(kr);
            }
            card.addView(dailyBody[i]);
        }
        dailyAutoClaim = Ui.check(c, "🎁 Xong thì tự nhận quà nhiệm vụ hằng ngày", prefs.getBoolean("daily_claim", true));
        card.addView(dailyAutoClaim);
        LinearLayout br = Ui.row(c);
        br.setPadding(0, Ui.dp(c, 8), 0, 0);
        dailyGo = Ui.button(c, "▶  Chạy Daily", Ui.OK);
        dailyStop = Ui.button(c, "■  Dừng", Ui.BAD);
        dailyGo.setOnClickListener(v -> onDailyStart());
        dailyStop.setOnClickListener(v -> Py.call(x -> pollDaily(), "daily_stop", tab));
        br.addView(dailyGo);
        br.addView(dailyStop);
        card.addView(br);
        sec.addView(card);

        LinearLayout mc = Ui.card(c, "🎁 Nhiệm vụ hằng ngày");
        LinearLayout mr = Ui.row(c);
        mr.setPadding(Ui.dp(c, 4), Ui.dp(c, 6), Ui.dp(c, 4), Ui.dp(c, 6));
        mr.setBackground(Ui.round(c, Ui.FIELD, 8));
        missionsHead = Ui.text(c, "▸ 9 nhiệm vụ (chạm để xem)", 15, Ui.TEXT);
        mr.addView(missionsHead, new LinearLayout.LayoutParams(-1, -2));
        mr.setOnClickListener(v -> { missionsOpen = !missionsOpen; missionsBody.setVisibility(missionsOpen ? VISIBLE : GONE);
            missionsHead.setText((missionsOpen ? "▾ " : "▸ ") + "9 nhiệm vụ (chạm để " + (missionsOpen ? "thu lại)" : "xem)")); });
        mc.addView(mr);
        missionsBody = new LinearLayout(c);
        missionsBody.setOrientation(LinearLayout.VERTICAL);
        missionsBody.setPadding(Ui.dp(c, 12), Ui.dp(c, 2), Ui.dp(c, 4), Ui.dp(c, 2));
        missionsBody.setVisibility(GONE);
        mc.addView(missionsBody);
        dailyClaim = Ui.button(c, "🎁  Nhận hết quà", Ui.ACCENT);
        dailyClaim.setOnClickListener(v -> Py.call(x -> { if (!x.optBoolean("ok")) toast(x.optString("error")); pollDaily(); },
                "daily_claim", tab));
        LinearLayout dcr = Ui.row(c);
        dcr.addView(dailyClaim);
        mc.addView(dcr);
        sec.addView(mc);

        // 🎁 Quà bạn bè (realm/legend_gifts.py): tự nhận + tặng sau khi vào game, nút nhận hết ngay (kèm đồ trong thư)
        LinearLayout gc = Ui.card(c, "🎁 Quà bạn bè");
        gc.addView(Ui.text(c, "Bật thì vài giây sau khi vào game bot nhận hết quà bạn tặng, tặng quà cho mọi bạn chưa tặng "
                + "và lấy đồ đính kèm trong thư; trong ngày bạn nào tặng thêm thì tự nhận tiếp.", 12, Ui.DIM));
        giftAuto = Ui.check(c, "🎁 Tự nhận + tặng quà bạn bè", prefs.getBoolean("gift_auto", true));
        giftAuto.setOnCheckedChangeListener((b, on) -> {
            prefs.edit().putBoolean("gift_auto", on).apply();
            Py.call(this::renderGift, "gift_auto", tab, String.valueOf(on));
        });
        gc.addView(giftAuto);
        giftState = Ui.text(c, "Chưa kết nối", 13, Ui.TEXT);
        giftState.setPadding(0, Ui.dp(c, 4), 0, Ui.dp(c, 4));
        gc.addView(giftState);
        giftNow = Ui.button(c, "🎁  Nhận hết quà", Ui.ACCENT);
        giftNow.setOnClickListener(v -> Py.call(x -> { if (!x.optBoolean("ok")) toast(x.optString("error")); pollGift(); },
                "gift_now", tab));
        LinearLayout gr = Ui.row(c);
        gr.addView(giftNow);
        gc.addView(gr);
        sec.addView(gc);
        Py.call(this::renderGift, "gift_auto", tab, String.valueOf(giftAuto.isChecked()));

        LinearLayout lc = Ui.card(c, "Nhật ký Daily");
        dailyLog = Ui.text(c, "", 12, Ui.DIM);
        lc.addView(dailyLog);
        sec.addView(lc);
    }

    private void onDailyStart() { onDailyStart(null); }

    /** Mốc dame Boss TG đang cài (ô trong dropdown 🌍 của Daily), bỏ dấu chấm / phẩy người dùng gõ. */
    private String goalText() {
        String g = lgGoal != null ? lgGoal.getText().toString() : prefs.getString("lg_wb_goal", "100000");
        g = g.replaceAll("[^0-9]", "");
        if (g.isEmpty()) g = "0";
        prefs.edit().putString("lg_wb_goal", g).apply();
        return g;
    }

    /** only = các việc Daily cần chạy (null = theo ô tick); Đi ngay Boss TG / Boss đặc biệt chỉ chạy đúng việc đó. */
    private void onDailyStart(String[] only) {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (!"VPN".equals(tab) && (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw))) { toast("Đăng nhập TS Legend trước"); return; }
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (hnRunning || hnLoading) { toast("Đang ghép / tải hồn — dừng bên Hồn trước"); return; }
        if (pbRunning) { toast("Đang chạy phó bản — dừng phó bản (📋 Daily) trước"); return; }
        if (ltkRunning) { toast("Đang chạy 2K — dừng bên 🗼 2K trước"); return; }
        if (partyRunning) { toast("Tab này đang ở 👥 Tổ đội — dừng bên đó trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
        boolean vpn = "VPN".equals(tab);
        JSONObject o = new JSONObject();
        try {
            JSONArray st = new JSONArray();
            if (only != null) for (String k : only) st.put(k);
            else for (int i = 0; i < DAILY_STEPS.length; i++) if (dailyPick[i].isChecked()) st.put(DAILY_STEPS[i][0]);
            if (st.length() == 0) { toast("Chọn ít nhất 1 việc"); return; }
            prefs.edit().putBoolean("daily_claim", dailyAutoClaim.isChecked()).apply();
            o.put("steps", st).put("claim", dailyAutoClaim.isChecked())
                    .put("pb_mode", "sweep").put("pb_buy", !vpn || prefs.getBoolean("pb_buy", true))
                    .put("max_gold", vpn ? prefs.getString("pb_gold", "0") : "").put("max_buys", vpn ? prefs.getString("pb_max_buys", "0") : "")
                    .put("smart", prefs.getBoolean("boss_smart", true)).put("max_losses", prefs.getString("boss_max_loss", "3"))
                    .put("khan_runs", khanRuns.getText().toString().trim()).put("pet", prefs.getInt("wb_pet", 0)).put("wb_rules", wbRules())
                    .put("wb_goal", goalText());
        } catch (Exception ignored) {}
        pushRules();
        dailyLines.clear();
        dailyNext = 0;
        dailyRunning = true;
        refreshDaily();
        Py.call(x -> {
            if (!x.optBoolean("ok")) { dailyRunning = false; toast(x.optString("error")); refreshDaily(); }
            openGame(x);
            pollDaily();
        }, "daily_start", tab, u, pw, o.toString());
    }

    private void pollDaily() {
        if (dailyPolling || dailyLog == null) return;
        dailyPolling = true;
        Py.call(x -> {
            dailyPolling = false;
            JSONArray ls = x.optJSONArray("lines");
            if (ls != null) for (int i = 0; i < ls.length(); i++) {
                dailyLines.addLast(ls.optString(i));
                while (dailyLines.size() > 150) dailyLines.removeFirst();
            }
            dailyNext = x.optInt("next", dailyNext);
            dailyRunning = x.optBoolean("running");
            dailyClaiming = x.optBoolean("claiming");
            if (ls != null && ls.length() > 0) {
                StringBuilder sb = new StringBuilder();
                java.util.Iterator<String> it = dailyLines.descendingIterator();
                while (it.hasNext()) sb.append(it.next()).append('\n');
                dailyLog.setText(sb.toString());
            }
            Context c = getContext();
            JSONArray steps = x.optJSONArray("steps");
            int done = 0, total = 0;
            if (steps != null) for (int i = 0; i < steps.length() && i < DAILY_STEPS.length; i++) {
                JSONObject s = steps.optJSONObject(i);
                if (s == null) continue;
                String state = s.optString("state");
                boolean ok = "xong".equals(state), run = "đang chạy".equals(state);
                if (dailyPick[i].isChecked()) { total++; if (ok) done++; }
                JSONArray items = s.optJSONArray("items");
                int idone = 0, n = items == null ? 0 : items.length();
                for (int j = 0; j < n; j++) if (items.optJSONObject(j).optBoolean("done")) idone++;
                String head = (dailyOpen[i] ? "▾ " : "▸ ") + (ok ? "✅ " : run ? "⏳ " : "") + DAILY_STEPS[i][1] + " — " + state
                        + (n > 0 ? "  (" + idone + "/" + n + ")" : "");
                dailyHead[i].setText(head);
                dailyHead[i].setTextColor(ok ? Ui.OK : run ? Ui.ACCENT : "lỗi".equals(state) ? Ui.BAD : Ui.TEXT);
                dailyItems[i].removeAllViews();
                if (!s.optString("note").isEmpty()) dailyItems[i].addView(Ui.text(c, s.optString("note"), 12, Ui.DIM));
                for (int j = 0; j < n; j++) {
                    JSONObject it = items.optJSONObject(j);
                    boolean d = it.optBoolean("done");
                    dailyItems[i].addView(Ui.text(c, (d ? "✓ " : "○ ") + it.optString("name") + " — " + it.optString("state"),
                            13, d ? Ui.OK : Ui.DIM));
                }
            }
            JSONArray ms = x.optJSONArray("missions");
            if (ms != null) {
                missionsBody.removeAllViews();
                int got = 0;
                for (int j = 0; j < ms.length(); j++) {
                    JSONObject m = ms.optJSONObject(j);
                    boolean cl = m.optBoolean("claimed");
                    if (cl) got++;
                    String note = m.optString("manual");
                    missionsBody.addView(Ui.text(c, (cl ? "🎁 " : "○ ") + m.optString("name") + " ×" + m.optInt("need")
                            + (cl ? " — đã nhận quà" : note.isEmpty() ? "" : " — " + note), 13, cl ? Ui.OK : Ui.DIM));
                }
                missionsHead.setText((missionsOpen ? "▾ " : "▸ ") + "9 nhiệm vụ" + (got > 0 ? " — đã nhận " + got + "/9" : "")
                        + " (chạm để " + (missionsOpen ? "thu lại)" : "xem)"));
            }
            String st = dailyRunning ? "● Đang chạy Daily" : dailyClaiming ? "● Đang nhận quà"
                    : (total > 0 && done == total ? "🎉 DONE — xong hết" : dailyLines.isEmpty() ? "Chưa chạy" : "● Đã dừng");
            if (total > 0) st += "  ·  " + done + "/" + total + " việc";
            dailyState.setText(st);
            refreshDaily();
            if (legend && dailyRunning && !lgIn) setLegendIn(true);
        }, "daily_status", tab, dailyNext);
    }

    private void pollGift() {
        if (giftPolling || giftState == null) return;
        giftPolling = true;
        Py.call(x -> { giftPolling = false; renderGift(x); }, "gift_status", tab);
    }

    private void renderGift(JSONObject x) {
        if (giftState == null) return;
        boolean busy = x.optBoolean("busy");
        String st;
        if (!x.optBoolean("connected")) st = "Chưa kết nối";
        else if (!x.optBoolean("known")) st = "Chưa có danh sách bạn (vào game lại để bot đọc)";
        else st = x.optInt("friends") + " bạn · đã tặng " + x.optInt("gave") + " · đã nhận " + x.optInt("got")
                + " · chờ nhận " + x.optInt("pending") + (x.optInt("mails") > 0 ? " · thư có quà " + x.optInt("mails") : "");
        if (busy) st = "● Đang nhận / tặng…\n" + st;
        String last = x.optString("last");
        if (!last.isEmpty()) st += "\n" + last;
        giftState.setText(st);
        giftNow.setEnabled(!busy);
        giftNow.setAlpha(busy ? 0.4f : 1f);
    }

    private void refreshDaily() {
        if (dailyGo == null) return;
        dailyGo.setEnabled(!dailyRunning);
        dailyGo.setAlpha(dailyRunning ? 0.4f : 1f);
        dailyStop.setEnabled(dailyRunning);
        dailyStop.setAlpha(dailyRunning ? 1f : 0.4f);
        dailyClaim.setEnabled(!dailyClaiming);
        dailyClaim.setAlpha(dailyClaiming ? 0.4f : 1f);
        dailyState.setTextColor(dailyRunning ? Ui.OK : Ui.DIM);
        for (CheckBox b : dailyPick) b.setEnabled(!dailyRunning);
    }

    // ---------- 🎡 Vòng Quay (TS Legend) ----------
    private TextView spMoney, spState, spLog, spWins, spPrizeBtn;
    private LinearLayout spBoard;
    private EditText spBuyN, spTarget, spGold, spBuyGold;
    private CheckBox spAuto;
    private android.widget.RadioButton spX1, spX2, spX3;
    private Button spGo, spStop, spBuy, spOpen;
    private boolean spRunning, spPolling;
    private String spBusy = "";
    private int spNext;
    private final java.util.ArrayDeque<String> spLines = new java.util.ArrayDeque<>();
    private final java.util.List<String> spPrizeIds = new java.util.ArrayList<>();
    private final java.util.List<String> spPrizeNames = new java.util.ArrayList<>();
    private final java.util.Set<String> spWant = new java.util.HashSet<>();

    private void buildSpin(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "🎡 Vòng Quay (xổ quà)");
        card.addView(Ui.text(c, "Bảng có 16 ô, 1 ô siêu cấp. Bot làm mới bảng (3 vàng, lượt miễn phí thì không tốn) tới khi ô siêu cấp là "
                + "quà đã chọn rồi quay theo kiểu bên dưới; quay xong bảng tự đổi thì lặp lại. Dùng chung kết nối với Lật ô / Hồn.", 12, Ui.DIM));
        spMoney = Ui.text(c, "🎡 Xu quay: —   🪙 Xu Vàng trong túi: —   💰 Vàng: —", 15, Ui.TEXT);
        spMoney.setTypeface(Typeface.DEFAULT_BOLD);
        spMoney.setBackground(Ui.round(c, Ui.FIELD, 10));
        int mp = Ui.dp(c, 10);
        spMoney.setPadding(mp, mp, mp, mp);
        LinearLayout.LayoutParams ml = new LinearLayout.LayoutParams(-1, -2);
        ml.topMargin = ml.bottomMargin = Ui.dp(c, 6);
        card.addView(spMoney, ml);
        card.addView(label(c, "Mua xu quay (Xu Vàng trong túi trước, không có thì 9 vàng/xu)"));
        LinearLayout br = Ui.row(c);
        spBuyN = Ui.number(c, "trống = hết Xu Vàng trong túi", "");
        spBuyN.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1f));
        br.addView(spBuyN);
        spBuy = Ui.button(c, "🪙  Mua xu", Ui.WARN);
        spBuy.setOnClickListener(v -> {
            String n = spBuyN.getText().toString().trim();
            Py.call(x -> { if (!x.optBoolean("ok")) toast(x.optString("error")); openGame(x); pollSpin(); }, "spin_buy", tab, n, "auto");
        });
        br.addView(spBuy);
        card.addView(br);

        card.addView(label(c, "Quà siêu cấp cần (không chọn = siêu cấp nào cũng quay)"));
        spPrizeBtn = Ui.text(c, "🎁 Bất kỳ quà siêu cấp  ▾", 15, Ui.TEXT);
        spPrizeBtn.setBackground(Ui.round(c, Ui.FIELD, 8));
        spPrizeBtn.setPadding(mp, mp, mp, mp);
        spPrizeBtn.setOnClickListener(v -> pickSpinPrizes());
        card.addView(spPrizeBtn, new LinearLayout.LayoutParams(-1, -2));
        for (String s : prefs.getString("sp_want", "").split(",")) if (!s.trim().isEmpty()) spWant.add(s.trim());
        Py.call(x -> {
            JSONArray l = x.optJSONArray("list");
            spPrizeIds.clear();
            spPrizeNames.clear();
            if (l != null) for (int i = 0; i < l.length(); i++) {
                JSONObject o = l.optJSONObject(i);
                spPrizeIds.add(o.optString("id"));
                spPrizeNames.add(o.optString("name"));
            }
            updateSpinPrize();
        }, "spin_prizes");

        card.addView(label(c, "Ra quà siêu cấp cần thì"));
        android.widget.RadioGroup mg = new android.widget.RadioGroup(c);
        spX3 = radio(c, mg, "🎡×3  Quay 3 lần (6 xu)");
        spX2 = radio(c, mg, "✖2  Nhân đôi (2 xu)");
        spX1 = radio(c, mg, "🎡  Quay 1 lần (1 xu)");
        String m = prefs.getString("sp_mode", "x3");
        ("x1".equals(m) ? spX1 : "x2".equals(m) ? spX2 : spX3).setChecked(true);
        card.addView(mg);
        spTarget = Ui.number(c, "0 = không giới hạn", prefs.getString("sp_target", "1"));
        spGold = Ui.number(c, "0 = tới khi hết", prefs.getString("sp_gold", "300"));
        card.addView(pairFields(c, "Trúng siêu cấp bao nhiêu lần thì dừng", spTarget, "Vàng tối đa để làm mới", spGold));
        spAuto = Ui.check(c, "Hết xu quay thì tự mua (Xu Vàng trong túi trước)", prefs.getBoolean("sp_auto", false));
        spBuyGold = Ui.number(c, "0 = chỉ dùng Xu Vàng trong túi", prefs.getString("sp_buy_gold", "0"));
        LinearLayout ao = indent(c);
        ao.addView(label(c, "Vàng tối đa để mua xu khi tự mua (0 = không mua bằng vàng)"));
        ao.addView(spBuyGold);
        card.addView(spAuto);
        card.addView(ao);
        bindToggle(spAuto, ao);

        LinearLayout r = Ui.row(c);
        r.setPadding(0, Ui.dp(c, 8), 0, 0);
        spGo = Ui.button(c, "🎡  Bắt đầu", Ui.OK);
        spStop = Ui.button(c, "■  Dừng", Ui.BAD);
        spOpen = Ui.button(c, "🔄  Xem bảng", Ui.ACCENT);
        spGo.setOnClickListener(v -> onSpinStart());
        spStop.setOnClickListener(v -> Py.call(x -> pollSpin(), "spin_stop", tab));
        spOpen.setOnClickListener(v -> Py.call(x -> { if (!x.optBoolean("ok")) toast(x.optString("error")); openGame(x); pollSpin(); }, "spin_open", tab));
        r.addView(spGo);
        r.addView(spStop);
        r.addView(spOpen);
        card.addView(r);
        spState = Ui.text(c, "Chưa chạy", 13, Ui.DIM);
        spState.setTypeface(Typeface.DEFAULT_BOLD);
        card.addView(spState);
        spWins = Ui.text(c, "", 15, 0xFF2B2100);
        spWins.setTypeface(Typeface.DEFAULT_BOLD);
        spWins.setBackground(Ui.round(c, 0xFFFFC83D, 10));
        spWins.setPadding(mp, mp, mp, mp);
        spWins.setVisibility(GONE);
        LinearLayout.LayoutParams wl = new LinearLayout.LayoutParams(-1, -2);
        wl.topMargin = wl.bottomMargin = Ui.dp(c, 8);
        card.addView(spWins, wl);
        sec.addView(card);

        LinearLayout bc = Ui.card(c, "Bảng hiện tại");
        spBoard = new LinearLayout(c);
        spBoard.setOrientation(LinearLayout.VERTICAL);
        spBoard.addView(Ui.text(c, "Bấm 🔄 Xem bảng để tải.", 12, Ui.DIM));
        bc.addView(spBoard);
        sec.addView(bc);

        LinearLayout lc = Ui.card(c, "Nhật ký Vòng Quay");
        spLog = Ui.text(c, "", 12, Ui.TEXT);
        spLog.setTypeface(Typeface.MONOSPACE);
        spLog.setTextIsSelectable(true);
        lc.addView(spLog);
        sec.addView(lc);
        refreshSpin();
    }

    private void updateSpinPrize() {
        if (spPrizeBtn == null) return;
        if (spWant.isEmpty()) { spPrizeBtn.setText("🎁 Bất kỳ quà siêu cấp  ▾"); return; }
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < spPrizeIds.size(); i++) if (spWant.contains(spPrizeIds.get(i))) {
            if (b.length() > 0) b.append(", ");
            b.append(spPrizeNames.get(i));
        }
        if (b.length() == 0) b.append(spWant.size()).append(" món");
        spPrizeBtn.setText("🎁 " + b + "  ▾");
    }

    private void pickSpinPrizes() {
        if (spPrizeIds.isEmpty()) { toast("Chưa có danh sách quà — bấm 🔄 Xem bảng rồi thử lại"); return; }
        String[] names = spPrizeNames.toArray(new String[0]);
        boolean[] on = new boolean[names.length];
        for (int i = 0; i < on.length; i++) on[i] = spWant.contains(spPrizeIds.get(i));
        android.app.AlertDialog ad = new android.app.AlertDialog.Builder(getContext())
                .setTitle("Quà siêu cấp cần (bỏ trống = bất kỳ)")
                .setMultiChoiceItems(names, on, (d, w, ch) -> on[w] = ch)
                .setPositiveButton("Lưu", (d, w) -> {
                    spWant.clear();
                    for (int i = 0; i < on.length; i++) if (on[i]) spWant.add(spPrizeIds.get(i));
                    prefs.edit().putString("sp_want", TextUtils.join(",", spWant)).apply();
                    updateSpinPrize();
                })
                .setNeutralButton("Bỏ chọn hết", (d, w) -> {
                    spWant.clear();
                    prefs.edit().putString("sp_want", "").apply();
                    updateSpinPrize();
                })
                .setNegativeButton("Huỷ", null)
                .create();
        overlayIfFloating(ad);
        ad.show();
    }

    private void onSpinStart() {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Đăng nhập TS Legend trước"); return; }
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (hnRunning || hnLoading) { toast("Đang ghép / tải hồn — dừng bên Hồn trước"); return; }
        if (pbRunning || ltkRunning || bossRunning || dailyRunning || partyRunning || weekRunning) { toast("Đang chạy việc khác — dừng trước"); return; }
        String mode = spX1.isChecked() ? "x1" : spX2.isChecked() ? "x2" : "x3";
        prefs.edit().putString("sp_mode", mode).putString("sp_target", spTarget.getText().toString())
                .putString("sp_gold", spGold.getText().toString()).putBoolean("sp_auto", spAuto.isChecked())
                .putString("sp_buy_gold", spBuyGold.getText().toString()).apply();
        JSONObject o = new JSONObject();
        try {
            o.put("want", new JSONArray(spWant)).put("mode", mode).put("target", spTarget.getText().toString())
                    .put("max_gold", spGold.getText().toString()).put("auto_buy", spAuto.isChecked())
                    .put("buy_gold", spBuyGold.getText().toString());
        } catch (Exception ignored) {}
        spRunning = true;
        refreshSpin();
        Py.call(x -> { if (!x.optBoolean("ok")) { spRunning = false; toast(x.optString("error")); refreshSpin(); } openGame(x); pollSpin(); },
                "spin_start", tab, u, pw, o.toString());
    }

    private void pollSpin() {
        if (spPolling || spLog == null) return;
        spPolling = true;
        Py.call(x -> {
            spPolling = false;
            JSONArray ls = x.optJSONArray("lines");
            if (ls != null && ls.length() > 0) {
                for (int i = 0; i < ls.length(); i++) {
                    spLines.addLast(ls.optString(i));
                    while (spLines.size() > 150) spLines.removeFirst();
                }
                StringBuilder sb = new StringBuilder();
                java.util.Iterator<String> it = spLines.descendingIterator();
                while (it.hasNext()) sb.append(it.next()).append('\n');
                spLog.setText(sb.toString());
            }
            spNext = x.optInt("next", spNext);
            spRunning = x.optBoolean("running");
            spBusy = x.optString("busy");
            spMoney.setText("🎡 Xu quay: " + (x.isNull("coins") ? "—" : x.optInt("coins"))
                    + "   🪙 Xu Vàng trong túi: " + (x.isNull("bag") ? "—" : x.optInt("bag"))
                    + "   💰 Vàng: " + (x.isNull("gold") ? "—" : x.optInt("gold")));
            JSONArray bd = x.optJSONArray("board");
            Context c = getContext();
            if (bd != null && bd.length() > 0) {
                spBoard.removeAllViews();
                for (int i = 0; i < bd.length(); i++) {
                    JSONObject e = bd.optJSONObject(i);
                    int t = e.optInt("tier");
                    boolean top = t == 1, want = top && (spWant.isEmpty() || spWant.contains(e.optString("id")));
                    String tag = t == 1 ? "⭐ Siêu cấp" : t == 2 ? "◆ Cao" : t == 5 ? "● Khá" : "· Thường";
                    spBoard.addView(Ui.text(c, String.format("%2d  %s — %s x%d%s", e.optInt("pos"), tag, e.optString("name"),
                            e.optInt("qty"), top ? (want ? "  ✅ đúng quà cần" : "  ✗ chưa phải quà cần") : ""),
                            top ? 15 : 13, top ? (want ? Ui.OK : Ui.WARN) : t == 2 ? Ui.ACCENT : Ui.DIM));
                }
            }
            JSONArray wins = x.optJSONArray("wins");
            if (wins != null && wins.length() > 0) {
                StringBuilder w = new StringBuilder("🌟 Trúng siêu cấp " + wins.length() + " lần:");
                for (int i = 0; i < wins.length(); i++) {
                    JSONObject o = wins.optJSONObject(i);
                    w.append("\n").append(o.optString("time")).append("  ").append(o.optString("name"))
                            .append(" (").append(o.optString("mode")).append(")");
                }
                spWins.setText(w.toString());
                spWins.setVisibility(VISIBLE);
            }
            String st = spRunning ? "● Đang chạy · làm mới " + x.optInt("resets") + " lần · quay " + x.optInt("spins") + " lần"
                    : !spBusy.isEmpty() ? "● Đang " + spBusy
                    : !x.optString("reason").isEmpty() ? "■ " + x.optString("reason") : spLines.isEmpty() ? "Chưa chạy" : "● Đã dừng";
            spState.setText(st);
            refreshSpin();
            if (legend && spRunning && !lgIn) setLegendIn(true);
        }, "spin_status", tab, spNext);
    }

    private void refreshSpin() {
        if (spGo == null) return;
        boolean busy = spRunning || !spBusy.isEmpty();
        spGo.setEnabled(!busy);
        spGo.setAlpha(busy ? 0.4f : 1f);
        spStop.setEnabled(spRunning);
        spStop.setAlpha(spRunning ? 1f : 0.4f);
        spBuy.setEnabled(!busy);
        spBuy.setAlpha(busy ? 0.4f : 1f);
        spOpen.setEnabled(!busy);
        spOpen.setAlpha(busy ? 0.4f : 1f);
        spState.setTextColor(spRunning ? Ui.OK : Ui.DIM);
    }

    // ---------- 📆 Lịch sự kiện theo server TS Legend (realm/event_schedule.py: S:077-001/002 lúc đăng nhập + bảng tuần) ----------
    // mỗi sự kiện {name, days, mask (bit0 = Thứ 2 … bit6 = CN), start "HH:MM" | "" (cả ngày), end, note, mode (chế độ bot | null)}
    private static final String[] WEEKDAY = {"Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"};
    private static final String WIKI_URL = "https://cdn.tsmth.org/wiki/vi.html#events-schedule";
    private JSONArray evCal = new JSONArray();
    private LinearLayout evCalTimed, evCalAllDay, evCalCols;
    private Flow evCalDays;
    private TextView evCalTimedHead;
    private int evDay = -1, evDayOf = -1;   // tab ngày đang chọn (Thứ 2 = 0) · ngày lúc chọn
    private TextView evCalHead, evCalSrc;
    private Button evChainBtn;
    private String bossPath = "";           // 40 ải đặc biệt: "hell" / "heaven" theo dòng Đi ngay đã bấm, "" = tự chọn              // ⏩ Đi lần lượt: chỉ hiện khi hôm nay có từ 2 event bot chạy nối được
    private boolean evCalPolling;
    private final java.util.Map<String, android.widget.RadioButton> evRadio = new java.util.HashMap<>();
    private final java.util.Map<String, String> evRadioText = new java.util.HashMap<>();

    private static int hm(String t) {
        try { String[] p = t.split(":"); return Integer.parseInt(p[0].trim()) * 60 + Integer.parseInt(p[1].trim()); }
        catch (Exception e) { return -1; }
    }

    /** Đang trong giờ mở? start/end trống = cả ngày; end < start = qua đêm (vd 05:01–04:59). */
    private static boolean evOpen(JSONObject e, int min) {
        int a = hm(e.optString("start")), b = hm(e.optString("end"));
        if (a < 0 || b < 0) return true;
        return a <= b ? min >= a && min < b : min >= a || min < b;
    }

    private static String evHours(JSONObject e) {
        String a = e.optString("start");
        return a.isEmpty() ? "cả ngày" : a + "–" + e.optString("end");
    }

    /** 📆 Bảng hoạt động giống "Bảng nhiệm vụ › Hoạt động" trong game: tab T2…CN, Theo giờ + Cả ngày, nút Đi ngay. */
    private void buildEventCal(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "📆 Lịch hoạt động · Đi ngay");
        LinearLayout hr = Ui.row(c);
        evCalHead = Ui.text(c, "", 13, Ui.TEXT);
        evCalHead.setTypeface(Typeface.DEFAULT_BOLD);
        hr.addView(evCalHead, new LinearLayout.LayoutParams(0, -2, 1f));
        hr.addView(Ui.text(c, "Giờ GMT+7", 11, Ui.DIM));
        card.addView(hr);
        evCalDays = new Flow(c, Ui.dp(c, 6));
        evCalDays.setPadding(0, Ui.dp(c, 6), 0, Ui.dp(c, 4));
        card.addView(evCalDays);
        // điện thoại dọc: 2 cột xếp chồng; màn rộng (ngang / tablet) thì đứng cạnh nhau như trong game
        boolean wide = getResources().getConfiguration().screenWidthDp >= 600;
        evCalCols = new LinearLayout(c);
        evCalCols.setOrientation(wide ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        LinearLayout left = new LinearLayout(c), right = new LinearLayout(c);
        left.setOrientation(LinearLayout.VERTICAL);
        right.setOrientation(LinearLayout.VERTICAL);
        evCalTimedHead = label(c, "Theo giờ");
        left.addView(evCalTimedHead);
        evCalTimed = new LinearLayout(c);
        evCalTimed.setOrientation(LinearLayout.VERTICAL);
        left.addView(evCalTimed);
        right.addView(label(c, "Cả ngày · trạng thái hôm nay"));
        evCalAllDay = new LinearLayout(c);
        evCalAllDay.setOrientation(LinearLayout.VERTICAL);
        right.addView(evCalAllDay);
        if (wide) {
            LinearLayout.LayoutParams l1 = new LinearLayout.LayoutParams(0, -2, 1.2f), l2 = new LinearLayout.LayoutParams(0, -2, 1f);
            l1.rightMargin = Ui.dp(c, 6);
            l2.leftMargin = Ui.dp(c, 6);
            evCalCols.addView(left, l1);
            evCalCols.addView(right, l2);
        } else {
            evCalCols.addView(left, new LinearLayout.LayoutParams(-1, -2));
            evCalCols.addView(right, new LinearLayout.LayoutParams(-1, -2));
        }
        card.addView(evCalCols);
        evChainBtn = Ui.button(c, "⏩  Đi lần lượt các event hôm nay", Ui.ACCENT);
        evChainBtn.setOnClickListener(v -> goChain());
        evChainBtn.setVisibility(GONE);
        LinearLayout.LayoutParams cblp = new LinearLayout.LayoutParams(-1, -2);
        cblp.topMargin = Ui.dp(c, 8);
        card.addView(evChainBtn, cblp);
        LinearLayout row = Ui.row(c);
        row.setPadding(0, Ui.dp(c, 8), 0, 0);
        TextView hint = Ui.text(c, "Đi ngay: 1 event · ⏩ Đi lần lượt: nhiều event 1 lượt", 11, Ui.DIM);
        TextView reload = Ui.text(c, "⟳ Tải lại", 12, 0xFF8FC1FF);
        TextView open = Ui.text(c, "🌐 Wiki", 12, 0xFF8FC1FF);
        row.addView(hint, new LinearLayout.LayoutParams(0, -2, 1f));
        row.addView(reload);
        LinearLayout.LayoutParams olp = new LinearLayout.LayoutParams(-2, -2);
        olp.leftMargin = Ui.dp(c, 16);
        row.addView(open, olp);
        reload.setOnClickListener(v -> pollEventCal(true));
        open.setOnClickListener(v -> {
            try { getContext().startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(WIKI_URL))); }
            catch (Exception ex) { toast("Không mở được trình duyệt"); }
        });
        card.addView(row);
        evCalSrc = Ui.text(c, "", 11, Ui.DIM);
        card.addView(evCalSrc);
        sec.addView(card);
    }

    /** Hỏi lịch (bản đã lưu trả ngay; cũ thì Python tải lại nền) — đang tải thì hỏi lại sau 3 giây. */
    private void pollEventCal(boolean force) {
        if (evCalPolling) return;
        evCalPolling = true;
        if (force && evCalSrc != null) evCalSrc.setText("Đang đọc lịch server…");
        Py.call(r -> {
            evCalPolling = false;
            JSONArray a = r.optJSONArray("events");
            if (a != null && a.length() > 0) evCal = a;
            renderEventCal();
            String err = r.optString("error");
            String src = r.optString("updated") + (err.isEmpty() ? "" : " · lỗi: " + err);
            if (evCalSrc != null) evCalSrc.setText("Nguồn: server game (giờ VN) · " + src);
            if (r.optBoolean("refreshing")) postDelayed(() -> { if (curSec == SEC_BOSS) pollEventCal(false); }, 3000);
        }, "event_schedule", force);
    }

    /** Mỗi phút vẽ lại khi đang mở tab này: "Còn 3 giờ" tự đếm, tới giờ thì hiện Đi ngay. */
    private final Runnable evTick = new Runnable() {
        @Override public void run() {
            if (curSec != SEC_BOSS) return;
            renderEventCal();
            postDelayed(this, 60_000);
        }
    };

    private List<EventBoard.Ev> evList() {
        List<EventBoard.Ev> out = new ArrayList<>();
        for (int i = 0; i < evCal.length(); i++) {
            JSONObject e = evCal.optJSONObject(i);
            if (e == null) continue;
            out.add(new EventBoard.Ev(e.optString("name"), e.optInt("mask"), e.optString("start"), e.optString("end"),
                    e.optString("note"), e.isNull("mode") ? null : e.optString("mode", null)));
        }
        return out;
    }

    /** Một dòng của bảng: giờ | tên + ghi chú | Đi ngay hoặc trạng thái (Còn x giờ / Còn n ngày / Đã hết). */
    private View evRowView(Context c, EventBoard.Row r, boolean timed) {
        boolean dim = r.kind == EventBoard.DONE;
        int p = Ui.dp(c, 8);
        LinearLayout t = new LinearLayout(c);
        t.setOrientation(LinearLayout.HORIZONTAL);
        t.setGravity(Gravity.CENTER_VERTICAL);
        t.setBackground(Ui.round(c, Ui.FIELD, 10));
        t.setPadding(p, p, p, p);
        if (timed) {
            StringBuilder h = new StringBuilder();
            for (String s : r.hours) h.append(h.length() > 0 ? "\n" : "").append(s);
            TextView hv = Ui.text(c, h.toString(), 12, dim ? Ui.OFF : Ui.TEXT);
            hv.setTypeface(Typeface.DEFAULT_BOLD);
            t.addView(hv, new LinearLayout.LayoutParams(Ui.dp(c, 88), -2));
        }
        LinearLayout mid = new LinearLayout(c);
        mid.setOrientation(LinearLayout.VERTICAL);
        mid.setPadding(timed ? p / 2 : 0, 0, p, 0);
        TextView nm = Ui.text(c, r.name, 14, dim ? Ui.DIM : 0xFFFFFFFF);
        nm.setTypeface(Typeface.DEFAULT_BOLD);
        mid.addView(nm);
        if (!r.note.isEmpty()) {
            TextView nt = Ui.text(c, r.note, 11, dim ? Ui.OFF : Ui.DIM);
            nt.setMaxLines(2);
            nt.setEllipsize(android.text.TextUtils.TruncateAt.END);
            mid.addView(nt);
        }
        t.addView(mid, new LinearLayout.LayoutParams(0, -2, 1f));
        TextView st = Ui.text(c, r.status, 12, 0xFFFFFFFF);
        st.setTypeface(Typeface.DEFAULT_BOLD);
        st.setGravity(Gravity.CENTER);
        if (r.canGo()) {
            st.setPadding(p + p / 2, p - 2, p + p / 2, p - 2);
            st.setBackground(Ui.round(c, Ui.ACCENT, 99));
            st.setOnClickListener(v -> goEvent(r.mode, r.name));    // chỉ nút Đi ngay; chạm / vuốt dòng không chạy gì
        } else {
            st.setTextColor(r.kind == EventBoard.OPEN ? Ui.OK : r.kind == EventBoard.WAIT ? Ui.WARN : Ui.DIM);
        }
        t.addView(st);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = Ui.dp(c, 5);
        t.setLayoutParams(lp);
        return t;
    }

    /** Vẽ lại bảng: tab ngày, cột Theo giờ của ngày đang chọn, cột Cả ngày của hôm nay; radio chế độ ghi trạng thái hôm nay. */
    private void renderEventCal() {
        if (evCalTimed == null) return;
        Context c = getContext();
        java.util.Calendar now = java.util.Calendar.getInstance(java.util.TimeZone.getTimeZone("Asia/Ho_Chi_Minh"));
        int wd = (now.get(java.util.Calendar.DAY_OF_WEEK) + 5) % 7;   // Thứ 2 = 0 … CN = 6
        int min = now.get(java.util.Calendar.HOUR_OF_DAY) * 60 + now.get(java.util.Calendar.MINUTE);
        if (evDay < 0 || evDay > 6 || evDayOf != wd) { evDay = wd; evDayOf = wd; }   // qua ngày mới thì về Hôm nay
        evCalHead.setText(String.format(Locale.US, "Hôm nay %s %02d/%02d", WEEKDAY[wd],
                now.get(java.util.Calendar.DAY_OF_MONTH), now.get(java.util.Calendar.MONTH) + 1));
        evCalDays.removeAllViews();
        for (int d = 0; d < 7; d++) {
            final int day = d;
            boolean sel = d == evDay;
            TextView chip = Ui.text(c, EventBoard.dayLabel(d, wd), 13, sel ? 0xFFFFFFFF : (d == wd ? Ui.ACCENT : Ui.DIM));
            chip.setTypeface(Typeface.DEFAULT_BOLD);
            int p = Ui.dp(c, 7);
            chip.setPadding(p + p / 2, p / 2 + 1, p + p / 2, p / 2 + 1);
            chip.setBackground(Ui.round(c, sel ? Ui.ACCENT : Ui.FIELD, 99));
            chip.setOnClickListener(v -> { evDay = day; renderEventCal(); });
            evCalDays.addView(chip);
        }
        List<EventBoard.Ev> all = evList();
        evCalTimedHead.setText("Theo giờ · " + EventBoard.DAY_SHORT[evDay]);
        evCalTimed.removeAllViews();
        evCalAllDay.removeAllViews();
        if (all.isEmpty()) {
            evCalTimed.addView(Ui.text(c, "Chưa có lịch — đăng nhập TS Legend để server gửi lịch.", 12, Ui.DIM));
        } else {
            List<EventBoard.Row> tr = EventBoard.timed(all, evDay, wd, min);
            if (tr.isEmpty()) evCalTimed.addView(Ui.text(c, "Không có hoạt động theo giờ.", 12, Ui.DIM));
            for (EventBoard.Row r : tr) evCalTimed.addView(evRowView(c, r, true));
            List<EventBoard.Row> ar = EventBoard.allDay(all, wd, min);
            if (ar.isEmpty()) evCalAllDay.addView(Ui.text(c, "Không có.", 12, Ui.DIM));
            for (EventBoard.Row r : ar) evCalAllDay.addView(evRowView(c, r, false));
        }
        if (evChainBtn != null) {
            int n = all.isEmpty() ? 0 : EventBoard.chainToday(all, wd, min).size();
            evChainBtn.setVisibility(n >= 2 ? VISIBLE : GONE);
            evChainBtn.setText("⏩  Đi lần lượt các event hôm nay (" + n + ")");
        }
        removeCallbacks(evTick);
        if (curSec == SEC_BOSS) postDelayed(evTick, 60_000);
        for (java.util.Map.Entry<String, android.widget.RadioButton> en : evRadio.entrySet()) {
            JSONObject e = null;
            for (int i = 0; i < evCal.length(); i++) {        // nhiều dòng cùng chế độ (Thiên / Địa): ưu tiên dòng hôm nay
                JSONObject x = evCal.optJSONObject(i);
                if (x == null || !en.getKey().equals(x.optString("mode"))) continue;
                if (e == null || ((e.optInt("mask") >> wd & 1) == 0 && (x.optInt("mask") >> wd & 1) != 0)) e = x;
            }
            android.widget.RadioButton rb = en.getValue();
            String base = evRadioText.get(en.getKey());
            if (e == null) { rb.setText(base); rb.setAlpha(1f); continue; }
            boolean today = (e.optInt("mask") >> wd & 1) != 0;
            boolean on = today && evOpen(e, min);
            rb.setText(base + (on ? "  🟢 đang mở" : today ? "  🟡 hôm nay " + evHours(e) : "  (" + e.optString("days") + ")"));
            rb.setAlpha(today ? 1f : 0.75f);
        }
    }

    private void buildBoss(Context c, LinearLayout sec) {
        buildEventCal(c, sec);
        LinearLayout outer = Ui.card(c, "🎪 Hoạt động · Event");
        // Bình thường chạy bằng Đi ngay ở 📆 Lịch hoạt động (đủ setting); khung này còn trạng thái / nhật ký / Dừng.
        // Phần chọn event + setting gói vào "▸ Chạy tay" đóng sẵn (cần cho event không có trên lịch, vd Bách Chiến).
        TextView manT = Ui.text(c, "▸ Chạy tay (chọn event + setting)", 13, 0xFF8FC1FF);
        manT.setTypeface(Typeface.DEFAULT_BOLD);
        manT.setPadding(0, Ui.dp(c, 4), 0, Ui.dp(c, 4));
        outer.addView(manT);
        LinearLayout card = new LinearLayout(c);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setVisibility(GONE);
        outer.addView(card, new LinearLayout.LayoutParams(-1, -2));
        manT.setOnClickListener(v -> {
            boolean on = !manualOpen();
            manualBox.setVisibility(on ? VISIBLE : GONE);
            manT.setText(on ? "▾ Chạy tay (chọn event + setting)" : "▸ Chạy tay (chọn event + setting)");
        });
        manualBox = card;
        card.addView(Ui.text(c, "Tháp Luân Hồi, Vực Sâu Địa Tầng và các event (PB tuần đặc biệt, 40 NPC, Tam Giới, Đường Thiên Giới 40 ải, 18 Tầng Địa Ngục, 18 Tầng Thiên Đường). Boss, Ải truyền thuyết, Boss thế giới "
                + "nằm bên 📋 Daily. Thua đủ số lần cài bên dưới thì dừng. "
                + "Dùng chung kết nối với Lật ô / Hồn / Daily / 2K (chạy cái này thì các mục đó phải dừng).", 12, Ui.DIM));
        card.addView(label(c, "Chế độ"));
        android.widget.RadioGroup mg = new android.widget.RadioGroup(c);
        bossModeBoss = radio(c, mg, "👹 Đánh Boss (Boss 1 → 6)");
        bossModeLegend = radio(c, mg, "🏯 Ải truyền thuyết (Ải 1 → 5)");
        bossModeBoss.setVisibility(GONE);                // Boss + Ải truyền thuyết chạy ở 📋 Daily
        bossModeLegend.setVisibility(GONE);
        bossModeTower = radio(c, mg, "🗼 Tháp Luân Hồi (leo tầng tiếp theo → 100)");
        bossModeVs = radio(c, mg, "🕳 Vực Sâu Địa Tầng (leo tầng kế → 100, thưởng lần đầu mỗi tuần qua thư)");
        bossModeVs.setTextColor(0xFF9FE870);
        bossModeWorld = radio(c, mg, "🌍 Boss thế giới (1 tướng + skill riêng)");
        bossModeWorld.setVisibility(GONE);               // Boss thế giới chạy + cài ở 📋 Daily
        bossModeBc = radio(c, mg, "📅 PB tuần đặc biệt — Bách Chiến Đặc Biệt 40 ải (1 tuần 1 lần)");
        bossModeLd = radio(c, mg, "🥊 40 NPC — Lôi Đài 40 tầng (tự đánh)");
        bossModeTg = radio(c, mg, "⛩ Vượt Tam Giới 20 cửa");
        bossModeTt = radio(c, mg, "🌌 40 ải đặc biệt: Đường Địa Ngục (T5) / Thiên Giới (T3) · T7 cả 2, đi 1 đường là đủ · 08–23h, thua đánh lại ngay");
        bossModeDn = radio(c, mg, "🔥 18 Tầng Địa Ngục (T5 · T7 · 08–23h, Diêm Vương đánh 1 lần rồi về thành)");
        bossModeTd = radio(c, mg, "☁️ 18 Tầng Thiên Đường (T3 · T7 · 08–23h, Ngọc Đế đánh 1 lần rồi về thành)");
        bossModeBc.setTextColor(0xFFFFC857);
        bossModeLd.setTextColor(0xFFFF8A3D);
        bossModeTg.setTextColor(0xFFB98CFF);
        bossModeTt.setTextColor(0xFF7FD8FF);
        bossModeDn.setTextColor(0xFFFF6B5A);
        bossModeTd.setTextColor(0xFFBFE3FF);
        evRadio.put("loidai", bossModeLd);
        evRadioText.put("loidai", bossModeLd.getText().toString());
        evRadio.put("tower", bossModeTower);
        evRadioText.put("tower", bossModeTower.getText().toString());
        evRadio.put("tamgioi", bossModeTg);
        evRadioText.put("tamgioi", bossModeTg.getText().toString());
        evRadio.put("thiengioi", bossModeTt);
        evRadioText.put("thiengioi", bossModeTt.getText().toString());
        evRadio.put("dianguc", bossModeDn);
        evRadioText.put("dianguc", bossModeDn.getText().toString());
        evRadio.put("thienduong", bossModeTd);
        evRadioText.put("thienduong", bossModeTd.getText().toString());
        evRadio.put("vucsau", bossModeVs);
        evRadioText.put("vucsau", bossModeVs.getText().toString());
        evRadio.put("bcdb", bossModeBc);
        evRadioText.put("bcdb", bossModeBc.getText().toString());
        String bm = prefs.getString("boss_mode", "boss");
        ("tower".equals(bm) ? bossModeTower : "vucsau".equals(bm) ? bossModeVs
                : "bcdb".equals(bm) ? bossModeBc : "loidai".equals(bm) ? bossModeLd : "tamgioi".equals(bm) ? bossModeTg
                : "thiengioi".equals(bm) ? bossModeTt : "dianguc".equals(bm) ? bossModeDn : "thienduong".equals(bm) ? bossModeTd
                : bossModeLd).setChecked(true);
        card.addView(mg);
        TextView evNote = Ui.text(c, "📅 ⛩ 🔥 ☁️ đi theo tổ đội: lập đội trước ở mục 👥 Tổ đội (nhà Cửu Sỏi), rồi bấm Bắt đầu ở tab "
                + "đội trưởng — tab bot trong đội tự đánh. Xong 1 ải / cửa là đi tiếp ngay, không đứng chờ.", 12, 0xFF8FC1FF);
        evNote.setOnClickListener(v -> showSection(SEC_PARTY));
        card.addView(evNote);
        // Tháp Luân Hồi: hệ quái + leo tới tầng
        towerBox = new LinearLayout(c);
        towerBox.setOrientation(LinearLayout.VERTICAL);
        TextView elLabel = label(c, "🗼 Hệ quái trong tháp (tự chọn = hệ \"đánh yếu\" hôm nay theo NPC)");
        towerBox.addView(elLabel);
        android.widget.RadioGroup eg = new android.widget.RadioGroup(c);
        eg.setOrientation(android.widget.RadioGroup.HORIZONTAL);
        String[] en = {"Tự chọn", "Thổ", "Thủy", "Hỏa", "Phong"};
        int elSel = prefs.getInt("tower_el", 0);
        for (int i = 0; i < en.length; i++) {
            towerEl[i] = radio(c, eg, en[i]);
            if (i == elSel) towerEl[i].setChecked(true);
        }
        towerBox.addView(eg);
        towerTo = Ui.number(c, "100", prefs.getString("tower_to", "100"));
        LinearLayout tr = Ui.row(c);
        tr.addView(label(c, "Leo tới tầng (tối đa 100)"), new LinearLayout.LayoutParams(0, -2, 1f));
        tr.addView(towerTo, new LinearLayout.LayoutParams(Ui.dp(c, 72), -2));
        towerBox.addView(tr);
        card.addView(towerBox);
        Runnable towerVis = () -> {                      // Vực Sâu: chỉ ô "leo tới tầng", không chọn hệ
            boolean vs = bossModeVs.isChecked();
            towerBox.setVisibility(bossModeTower.isChecked() || vs ? VISIBLE : GONE);
            elLabel.setVisibility(vs ? GONE : VISIBLE);
            eg.setVisibility(vs ? GONE : VISIBLE);
        };
        towerVis.run();
        // Boss thế giới: chọn 1 tướng + skill nhân vật / tướng (gọn: 1 ô thả xuống + chip)
        wbBox = new LinearLayout(c);
        wbBox.setOrientation(LinearLayout.VERTICAL);
        wbBody = new LinearLayout(c);
        wbBody.setOrientation(LinearLayout.VERTICAL);
        wbBox.addView(wbBody);
        LinearLayout gr = new LinearLayout(c);
        gr.setOrientation(LinearLayout.HORIZONTAL);
        gr.setGravity(Gravity.CENTER_VERTICAL);
        gr.setPadding(0, Ui.dp(c, 8), 0, 0);
        gr.addView(label(c, "🎯 Dừng khi tổng dame hôm nay đạt"), new LinearLayout.LayoutParams(0, -2, 1f));
        lgGoal = Ui.number(c, "0 = đánh hết lượt", prefs.getString("lg_wb_goal", "100000"));
        gr.addView(lgGoal, new LinearLayout.LayoutParams(Ui.dp(c, 110), -2));
        wbBox.addView(gr);
        onEdit(lgGoal, v -> prefs.edit().putString("lg_wb_goal", v).apply());   // gõ tay cũng lưu, Daily đọc lại
        Flow gp = new Flow(c, Ui.dp(c, 6));
        gp.setPadding(0, Ui.dp(c, 6), 0, 0);
        for (String[] pr : new String[][]{{"100.000", "100000"}, {"300.000", "300000"}, {"500.000", "500000"},
                {"1.000.000", "1000000"}, {"Đánh hết lượt", "0"}}) {
            TextView t = ltkChip(c, pr[0], "0".equals(pr[1]) ? Ui.DIM : Ui.ACCENT);
            t.setOnClickListener(v -> { lgGoal.setText(pr[1]); prefs.edit().putString("lg_wb_goal", pr[1]).apply(); });
            gp.addView(t);
        }
        wbBox.addView(gp);
        wbBox.addView(Ui.text(c, "Mốc 100.000 = nhận thư thưởng. Đạt mốc là thôi, khỏi phí lượt.", 11, Ui.DIM));
        renderWb();                                      // wbBox nằm ở 📋 Daily (buildDaily), không ở tab này
        mg.setOnCheckedChangeListener((g, id) -> towerVis.run());
        bossSmart = Ui.check(c, "🧠 AUTO thông minh (skill vũ khí / hồn, khống chế, hồi máu, hồi sinh…; tắt thì đánh thường)",
                smartOn());
        bossSmart.setOnCheckedChangeListener((b, on) -> {
            setSmart(on, true);
        });
        bossMaxLoss = Ui.number(c, "3", prefs.getString("boss_max_loss", "3"));
        LinearLayout fr = Ui.row(c);
        fr.addView(label(c, "Số lần thua tối đa (0 = không giới hạn)"), new LinearLayout.LayoutParams(0, -2, 1f));
        LinearLayout.LayoutParams flp = new LinearLayout.LayoutParams(Ui.dp(c, 72), -2);
        flp.leftMargin = Ui.dp(c, 8);
        fr.addView(bossMaxLoss, flp);
        card.addView(fr);
        onEdit(bossMaxLoss, v -> {
            prefs.edit().putString("boss_max_loss", v).apply();
            if (bossRunning && !v.isEmpty()) liveSet("max_losses", v);
        });
        LinearLayout r = Ui.row(c);
        r.setPadding(0, Ui.dp(c, 8), 0, 0);
        bossGo = Ui.button(c, "⚔  Bắt đầu", Ui.OK);
        bossStop = Ui.button(c, "■  Dừng", Ui.BAD);
        bossGo.setOnClickListener(v -> onBossStart());
        bossStop.setOnClickListener(v -> Py.call(x -> pollBoss(), "boss_stop", tab));
        r.addView(bossGo);
        card.addView(r);
        card = outer;                                    // từ đây: phần luôn hiện (Dừng + trạng thái + nhật ký)
        LinearLayout sr = Ui.row(c);
        sr.setPadding(0, Ui.dp(c, 4), 0, 0);
        sr.addView(bossStop);
        card.addView(sr);
        int gap = Ui.dp(c, 6);
        // --- thẻ trạng thái
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackground(Ui.round(c, Ui.FIELD, 12));
        box.setPadding(gap * 2, gap * 2, gap * 2, gap * 2);
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(-1, -2);
        blp.topMargin = gap * 2;
        card.addView(box, blp);
        bossTitle = Ui.text(c, "👹 Chưa chạy", 18, Ui.TEXT);
        bossTitle.setTypeface(Typeface.DEFAULT_BOLD);
        box.addView(bossTitle);
        bossBar = new android.widget.ProgressBar(c, null, android.R.attr.progressBarStyleHorizontal);
        bossBar.setMax(6);
        bossBar.setProgress(0);
        bossBar.setProgressTintList(android.content.res.ColorStateList.valueOf(Ui.OK));
        bossBar.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(Ui.LINE));
        LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(-1, Ui.dp(c, 10));
        plp.topMargin = gap;
        plp.bottomMargin = gap;
        box.addView(bossBar, plp);
        bossStats = Ui.text(c, "", 13, Ui.DIM);
        box.addView(bossStats);
        bossLine = Ui.text(c, "", 14, Ui.TEXT);
        LinearLayout.LayoutParams slp = new LinearLayout.LayoutParams(-1, -2);
        slp.topMargin = gap;
        box.addView(bossLine, slp);
        card.addView(label(c, "🎯 Từng mã"));
        bossStages = new LinearLayout(c);
        bossStages.setOrientation(LinearLayout.VERTICAL);
        card.addView(bossStages);
        card.addView(label(c, "🎁 Đồ nhận được (trong túi)"));
        bossItems = Ui.text(c, "", 13, 0xFFFFC857);
        card.addView(label(c, "🧠 Trận đánh"));
        bossAi = Ui.text(c, "", 12, Ui.TEXT);
        for (TextView t : new TextView[]{bossItems, bossAi}) {
            t.setBackground(Ui.round(c, Ui.FIELD, 10));
            t.setPadding(gap * 2, gap, gap, gap);
            t.setLineSpacing(0, 1.15f);
        }
        card.addView(bossItems, card.getChildCount() - 1);
        card.addView(bossAi);
        card.addView(label(c, "📜 Nhật ký (100 dòng mới nhất ở trên)"));
        bossLog = Ui.text(c, "", 12, Ui.TEXT);
        bossLog.setTypeface(Typeface.MONOSPACE);
        bossLog.setTextIsSelectable(true);
        bossLog.setLineSpacing(0, 1.1f);
        bossLog.setBackground(Ui.round(c, 0xFF181B21, 10));
        bossLog.setPadding(gap * 2, gap, gap, gap);
        card.addView(bossLog);
        sec.addView(card);
        applyBoss(null);
        refreshBoss();
    }

    private LinearLayout numRow(Context c, String text, EditText field) {
        LinearLayout r = Ui.row(c);
        r.addView(label(c, text), new LinearLayout.LayoutParams(0, -2, 1f));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(c, 96), -2);
        lp.leftMargin = Ui.dp(c, 8);
        r.addView(field, lp);
        return r;
    }

    /**
     * Nút Đi ngay trên bảng 📆 Lịch hoạt động: hiện đủ setting của event đó (giống khung 🎪 Hoạt động · Event / 🗼 2K /
     * 📋 Daily, điền sẵn giá trị đang lưu), bấm ▶ Chạy thì ghi setting về khung đó rồi chạy đúng như nút Bắt đầu.
     */
    private void goEvent(String mode, String name) {
        if (mode == null) return;
        if (bossRunning || ltkRunning || dailyRunning || weekRunning) { toast("Đang chạy việc khác — bấm Dừng trước rồi Đi ngay lại"); return; }
        boolean ltk = "2k".equals(mode), daily = "world".equals(mode) || "bossdb".equals(mode);
        if (!ltk && !daily && evRadio.get(mode) == null) { toast(name + ": bot chưa làm được"); return; }
        Context c = getContext();
        LinearLayout box = Ui.card(c, "▶ Đi ngay: " + name);
        box.addView(Ui.text(c, "Setting dưới đây là của khung " + (ltk ? "🗼 2K" : "🎪 Hoạt động · Event")
                + " — sửa ở đây cũng lưu luôn bên đó.", 12, Ui.DIM));
        CheckBox smart = Ui.check(c, "🧠 AUTO thông minh", ltk ? ltkSmart.isChecked() : bossSmart.isChecked());
        box.addView(smart);
        EditText loss = null, floor = null, fails = null, goal = null;
        CheckBox cart = null;
        android.widget.RadioButton[] el = null;
        if (ltk) {
            cart = Ui.check(c, "Đội ≥ 3 người: cất hết pet vào xe ngựa", ltkCart.isChecked());
            box.addView(cart);
            fails = Ui.number(c, "10", ltkFails.getText().toString());
            box.addView(numRow(c, "Thua liền bao nhiêu lần thì đứng tại chỗ", fails));
        } else {
            loss = Ui.number(c, "3", bossMaxLoss.getText().toString());
            box.addView(numRow(c, "Số lần thua tối đa (0 = không giới hạn)", loss));
        }
        if ("tower".equals(mode)) {
            box.addView(label(c, "🗼 Hệ quái trong tháp (tự chọn = hệ \"đánh yếu\" hôm nay)"));
            android.widget.RadioGroup eg = new android.widget.RadioGroup(c);
            eg.setOrientation(android.widget.RadioGroup.HORIZONTAL);
            el = new android.widget.RadioButton[towerEl.length];
            for (int i = 0; i < towerEl.length; i++) {
                el[i] = radio(c, eg, towerEl[i].getText().toString());
                if (towerEl[i].isChecked()) el[i].setChecked(true);
            }
            box.addView(eg);
        }
        if ("tower".equals(mode) || "vucsau".equals(mode)) {
            floor = Ui.number(c, "100", towerTo.getText().toString());
            box.addView(numRow(c, "Leo tới tầng (tối đa 100)", floor));
        }
        if ("world".equals(mode)) {
            goal = Ui.number(c, "0 = đánh hết lượt", lgGoal.getText().toString());
            box.addView(numRow(c, "🎯 Dừng khi tổng dame hôm nay đạt (0 = hết lượt)", goal));
        }
        if ("bcdb".equals(mode) || "tamgioi".equals(mode) || "dianguc".equals(mode) || "thienduong".equals(mode))
            box.addView(Ui.text(c, "Đi theo tổ đội: lập đội trước ở 👥 Tổ đội, rồi bấm Chạy ở tab đội trưởng.", 12, 0xFF8FC1FF));
        if (daily) box.addView(Ui.text(c, "Chạy ở 📋 Daily, chỉ làm đúng việc này.", 12, 0xFF8FC1FF));
        LinearLayout br = Ui.row(c);
        br.setPadding(0, Ui.dp(c, 8), 0, 0);
        Button run = Ui.button(c, "▶  Chạy", Ui.OK);
        Button cancel = Ui.button(c, "Huỷ", Ui.LINE);
        br.addView(cancel);
        br.addView(run);
        android.app.Dialog d = popup(box, br);
        cancel.setOnClickListener(v -> d.dismiss());
        final EditText fLoss = loss, fFloor = floor, fFails = fails, fGoal = goal;
        final CheckBox fCart = cart;
        final android.widget.RadioButton[] fEl = el;
        run.setOnClickListener(v -> {
            d.dismiss();
            // ghi về khung gốc trước, để lần sau / nút Bắt đầu dùng đúng setting vừa chọn
            if (ltk) {
                ltkSmart.setChecked(smart.isChecked());
                if (fCart.isChecked()) ltkCart.setChecked(true);
                else if (ltkCart.getParent() instanceof android.widget.RadioGroup) {
                    android.widget.RadioGroup g = (android.widget.RadioGroup) ltkCart.getParent();
                    for (int i = 0; i < g.getChildCount(); i++)
                        if (g.getChildAt(i) != ltkCart && g.getChildAt(i) instanceof android.widget.RadioButton)
                            ((android.widget.RadioButton) g.getChildAt(i)).setChecked(true);
                }
                ltkFails.setText(fFails.getText().toString().trim());
                showSection(SEC_LTK);
                onLtkRun();
                return;
            }
            bossSmart.setChecked(smart.isChecked());
            bossMaxLoss.setText(fLoss.getText().toString().trim());
            if (fEl != null) for (int i = 0; i < fEl.length; i++) if (fEl[i].isChecked()) towerEl[i].setChecked(true);
            if (fFloor != null) towerTo.setText(fFloor.getText().toString().trim());
            if (fGoal != null) lgGoal.setText(fGoal.getText().toString().trim());
            int el2 = 0;
            for (int i = 0; i < towerEl.length; i++) if (towerEl[i].isChecked()) el2 = i;
            prefs.edit().putBoolean("boss_smart", smart.isChecked()).putString("boss_max_loss", bossMaxLoss.getText().toString())
                    .putInt("tower_el", el2).putString("tower_to", towerTo.getText().toString())
                    .putString("lg_wb_goal", lgGoal.getText().toString()).apply();
            if (daily) {                                 // Boss thế giới / Boss đặc biệt: 📋 Daily chỉ làm đúng việc đó
                showSection(SEC_DAILY);
                onDailyStart(new String[]{mode});
                return;
            }
            evRadio.get(mode).setChecked(true);
            bossPath = !"thiengioi".equals(mode) ? "" : name.contains("Địa Ngục") || name.contains("(Địa)") ? "hell"
                    : name.contains("Thiên Giới") ? "heaven" : "";
            onBossStart();
            bossPath = "";
            if (bossRunning && bossStop != null && bodyScroll != null)  // kéo xuống thẻ trạng thái để xem bot chạy
                bodyScroll.post(() -> {
                    int y = 0;
                    for (View w = bossStop; w != null && w != bodyScroll; w = w.getParent() instanceof View ? (View) w.getParent() : null) y += w.getTop();
                    bodyScroll.smoothScrollTo(0, Math.max(0, y - Ui.dp(getContext(), 80)));
                });
        });
    }

    private static final String[] CHAIN_NUM = {"①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨"};

    /**
     * ⏩ Đi lần lượt các event hôm nay: một hộp chọn event (tick theo thứ tự muốn đi, số ①②③ là thứ tự bot chạy) + setting
     * chung (AUTO thông minh, thua tối đa mỗi event, leo tới tầng), rồi ▶ Chạy cả chuỗi trên 1 luồng ở 🎪 Hoạt động.
     * Python (realm/boss_api.run_chain) lo phần chờ giờ mở, bỏ event đã xong / hết giờ, sang event kế, Dừng là dừng cả chuỗi.
     */
    private void goChain() {
        if (bossRunning || ltkRunning || dailyRunning || weekRunning) { toast("Đang chạy việc khác — bấm Dừng trước"); return; }
        java.util.Calendar now = java.util.Calendar.getInstance(java.util.TimeZone.getTimeZone("Asia/Ho_Chi_Minh"));
        int wd = (now.get(java.util.Calendar.DAY_OF_WEEK) + 5) % 7;
        int min = now.get(java.util.Calendar.HOUR_OF_DAY) * 60 + now.get(java.util.Calendar.MINUTE);
        List<EventBoard.Pick> picks = EventBoard.chainToday(evList(), wd, min);
        if (picks.size() < 2) { toast("Hôm nay chưa có đủ event để đi lần lượt"); return; }
        if (evChainBtn != null) evChainBtn.setEnabled(false);
        Py.call(r -> {                                   // event đã xong hôm nay (tài khoản này) thì bỏ tick, không chạy lại
            if (evChainBtn != null) evChainBtn.setEnabled(true);
            JSONObject done = r.optJSONObject("done");
            showChain(picks, done == null ? new JSONObject() : done);
        }, "boss_done_today", lkUser.getText().toString().trim());
    }

    private void showChain(List<EventBoard.Pick> picks, JSONObject done) {
        Context c = getContext();
        LinearLayout box = Ui.card(c, "⏩ Đi lần lượt hôm nay");
        box.addView(Ui.text(c, "Tick theo thứ tự muốn đi — số ①②③ là thứ tự bot chạy. Xong, thua đủ giới hạn hay tới giờ đóng "
                + "thì tự sang event kế; event chưa tới giờ thì bot chờ. ■ Dừng là dừng cả chuỗi.", 12, Ui.DIM));
        // lần trước chọn gì (thứ tự) thì tick lại y vậy; chưa có thì tick sẵn các event theo giờ
        List<String> saved = new ArrayList<>();
        for (String m : prefs.getString("chain_sel", "").split(",")) if (!m.isEmpty()) saved.add(m);
        List<String> order = new ArrayList<>();
        for (String m : saved)
            for (EventBoard.Pick p : picks) if (p.mode.equals(m) && !done.has(m) && !order.contains(m)) order.add(m);
        if (order.isEmpty()) for (EventBoard.Pick p : picks) if (!p.allDay && !done.has(p.mode)) order.add(p.mode);
        List<CheckBox> boxes = new ArrayList<>();
        Button run = Ui.button(c, "▶  Chạy", Ui.OK);
        LinearLayout floorRow = new LinearLayout(c);
        TextView party = Ui.text(c, "📅 ⛩ 🔥 ☁️ đi theo tổ đội: lập đội trước ở 👥 Tổ đội rồi chạy ở tab đội trưởng.", 12, 0xFF8FC1FF);
        TextView ttLast = Ui.text(c, "🌌 Đường Thiên Giới thua là đánh lại tới khi qua 40 tầng hoặc tới giờ đóng — nên tick cuối "
                + "để không giữ chân event sau.", 12, Ui.WARN);
        Runnable relabel = () -> {
            boolean climb = false, team = false;
            for (int i = 0; i < picks.size(); i++) {
                EventBoard.Pick p = picks.get(i);
                int k = order.indexOf(p.mode);
                String at = done.optString(p.mode, "");
                boxes.get(i).setText((k >= 0 ? CHAIN_NUM[Math.min(k, CHAIN_NUM.length - 1)] + " " : "") + p.name
                        + "\n" + (at.isEmpty() ? p.when() : "✅ xong hôm nay lúc " + at));
                if (k >= 0 && ("tower".equals(p.mode) || "vucsau".equals(p.mode))) climb = true;
                if (k >= 0 && ("bcdb".equals(p.mode) || "tamgioi".equals(p.mode) || "dianguc".equals(p.mode)
                        || "thienduong".equals(p.mode))) team = true;
            }
            floorRow.setVisibility(climb ? VISIBLE : GONE);
            party.setVisibility(team ? VISIBLE : GONE);
            int tt = order.indexOf("thiengioi");
            ttLast.setVisibility(tt >= 0 && tt < order.size() - 1 ? VISIBLE : GONE);
            run.setText(order.isEmpty() ? "▶  Chạy" : "▶  Chạy " + order.size() + " event");
            run.setEnabled(!order.isEmpty());
            run.setAlpha(order.isEmpty() ? 0.4f : 1f);
        };
        for (EventBoard.Pick p : picks) {
            CheckBox cb = Ui.check(c, p.name, order.contains(p.mode));
            boolean isDone = done.has(p.mode);
            cb.setEnabled(!isDone);
            cb.setAlpha(isDone ? 0.5f : 1f);
            cb.setOnCheckedChangeListener((b, on) -> {
                order.remove(p.mode);
                if (on) order.add(p.mode);            // tick sau thì đi sau
                relabel.run();
            });
            boxes.add(cb);
            box.addView(cb);
        }
        CheckBox smart = Ui.check(c, "🧠 AUTO thông minh", bossSmart.isChecked());
        box.addView(smart);
        EditText loss = Ui.number(c, "3", bossMaxLoss.getText().toString());
        box.addView(numRow(c, "Thua tối đa mỗi event (0 = không giới hạn)", loss));
        EditText floor = Ui.number(c, "100", towerTo.getText().toString());
        floorRow.setOrientation(LinearLayout.VERTICAL);
        floorRow.addView(numRow(c, "Tháp / Vực Sâu: leo tới tầng", floor));
        box.addView(floorRow);
        box.addView(party);
        box.addView(ttLast);
        box.addView(Ui.text(c, "Boss TG / Boss đặc biệt (📋 Daily) và 2K chạy riêng bằng Đi ngay, chưa vào chuỗi.", 11, Ui.DIM));
        LinearLayout br = Ui.row(c);
        br.setPadding(0, Ui.dp(c, 8), 0, 0);
        Button cancel = Ui.button(c, "Huỷ", Ui.LINE);
        br.addView(cancel);
        br.addView(run);
        relabel.run();
        android.app.Dialog d = popup(box, br);
        cancel.setOnClickListener(v -> d.dismiss());
        run.setOnClickListener(v -> {
            if (order.isEmpty()) return;
            d.dismiss();
            bossSmart.setChecked(smart.isChecked());
            bossMaxLoss.setText(loss.getText().toString().trim());
            if (floorRow.getVisibility() == VISIBLE) towerTo.setText(floor.getText().toString().trim());
            JSONArray chain = new JSONArray();
            for (String m : order)
                for (EventBoard.Pick p : picks)
                    if (p.mode.equals(m)) {
                        JSONObject it = new JSONObject();
                        try { it.put("mode", p.mode).put("title", p.name).put("start", p.start).put("end", p.end); }
                        catch (Exception ignored) {}
                        chain.put(it);
                    }
            prefs.edit().putString("chain_sel", TextUtils.join(",", order)).apply();
            onBossStart(chain);
            if (bossRunning && bossStop != null && bodyScroll != null)  // kéo xuống thẻ trạng thái để xem bot chạy
                bodyScroll.post(() -> {
                    int y = 0;
                    for (View w = bossStop; w != null && w != bodyScroll; w = w.getParent() instanceof View ? (View) w.getParent() : null) y += w.getTop();
                    bodyScroll.smoothScrollTo(0, Math.max(0, y - Ui.dp(getContext(), 80)));
                });
        });
    }

    private void onBossStart() { onBossStart(null); }

    /** chain = ⏩ Đi lần lượt [{mode, title, start, end}] (null = chạy 1 chế độ đang chọn). */
    private void onBossStart(JSONArray chain) {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (!"VPN".equals(tab) && (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw))) { toast("Đăng nhập TS Legend trước"); return; }
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (hnRunning || hnLoading) { toast("Đang ghép / tải hồn — dừng bên Hồn trước"); return; }
        if (pbRunning) { toast("Đang chạy phó bản — dừng phó bản (📋 Daily) trước"); return; }
        if (ltkRunning) { toast("Đang chạy 2K — dừng bên 🗼 2K trước"); return; }
        if (partyRunning) { toast("Tab này đang ở 👥 Tổ đội — dừng bên đó trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        String mode = bossModeTower.isChecked() ? "tower" : bossModeVs.isChecked() ? "vucsau"
                : bossModeWorld.isChecked() ? "world" : bossModeBc.isChecked() ? "bcdb" : bossModeLd.isChecked() ? "loidai"
                : bossModeTg.isChecked() ? "tamgioi" : bossModeTt.isChecked() ? "thiengioi"
                : bossModeDn.isChecked() ? "dianguc" : bossModeTd.isChecked() ? "thienduong" : "loidai";
        int el = 0;
        for (int i = 0; i < towerEl.length; i++) if (towerEl[i].isChecked()) el = i;
        if (chain != null) mode = "chain";
        prefs.edit().putString("boss_mode", chain != null ? prefs.getString("boss_mode", "loidai") : mode)
                .putBoolean("boss_smart", bossSmart.isChecked())
                .putString("boss_max_loss", bossMaxLoss.getText().toString().trim())
                .putInt("tower_el", el).putString("tower_to", towerTo.getText().toString().trim())
                .putString("lg_wb_goal", lgGoal.getText().toString().trim()).apply();
        JSONObject o = new JSONObject();
        try {
            o.put("mode", mode).put("smart", bossSmart.isChecked()).put("max_losses", bossMaxLoss.getText().toString().trim())
                    .put("element", el).put("to_floor", towerTo.getText().toString().trim())
                    .put("pet", prefs.getInt("wb_pet", 0)).put("wb_rules", wbRules())
                    .put("wb_goal", lgGoal.getText().toString().trim());
            if (chain != null) o.put("chain", chain);
            else if ("thiengioi".equals(mode) && !bossPath.isEmpty()) o.put("path", bossPath);
        } catch (Exception ignored) {}
        pushRules();
        bossLines.clear();
        bossNext = 0;
        bossLog.setText("");
        bossRunning = true;
        refreshBoss();
        Py.call(x -> { if (!x.optBoolean("ok")) { bossRunning = false; toast(x.optString("error")); refreshBoss(); } openGame(x); pollBoss(); },
                "boss_start", tab, u, pw, o.toString());
    }

    private void pollBoss() {
        if (bossPolling || bossLog == null) return;
        bossPolling = true;
        Py.call(x -> {
            bossPolling = false;
            JSONArray ls = x.optJSONArray("lines");
            if (ls != null) for (int i = 0; i < ls.length(); i++) {
                bossLines.addLast(ls.optString(i));
                while (bossLines.size() > LTK_LOG_MAX) bossLines.removeFirst();
            }
            bossNext = x.optInt("next", bossNext);
            bossRunning = x.optBoolean("running");
            if (ls != null && ls.length() > 0) {
                android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder();
                java.util.Iterator<String> it = bossLines.descendingIterator();
                while (it.hasNext()) {
                    ltkAppend(sb, it.next().replace("  🧠 ", ""));
                    if (it.hasNext()) sb.append('\n');
                }
                bossLog.setText(sb);
            }
            applyBoss(x.optJSONObject("boss"));
            refreshBoss();
            if (legend && bossRunning && !lgIn) setLegendIn(true);
        }, "boss_status", tab, bossNext);
    }

    private void applyBoss(JSONObject b) {
        if (bossTitle == null) return;
        Context c = getContext();
        if (b == null) {
            bossTitle.setText(bossRunning ? "👹 Đang chuẩn bị…" : "👹 Chưa chạy");
            bossStats.setText("Chọn chế độ rồi bấm Bắt đầu.");
            bossLine.setText("");
            bossItems.setText("Chưa có");
            bossAi.setText("—");
            bossStages.removeAllViews();
            bossBar.setProgress(0);
            return;
        }
        boolean legendMode = "legend".equals(b.optString("mode"));
        boolean vsMode = "vucsau".equals(b.optString("mode"));
        boolean towerMode = "tower".equals(b.optString("mode")) || vsMode;
        boolean worldMode = "world".equals(b.optString("mode"));
        String bmode = b.optString("mode");
        boolean evMode = "bcdb".equals(bmode) || "loidai".equals(bmode) || "tamgioi".equals(bmode) || "thiengioi".equals(bmode)
                || "dianguc".equals(bmode) || "thienduong".equals(bmode);
        String icon = worldMode ? "🌍 " : vsMode ? "🕳 " : towerMode ? "🗼 " : legendMode ? "🏯 " : "bcdb".equals(bmode) ? "📅 "
                : "loidai".equals(bmode) ? "🥊 " : "tamgioi".equals(bmode) ? "⛩ " : "thiengioi".equals(bmode) ? "🌌 "
                : "dianguc".equals(bmode) ? "🔥 " : "thienduong".equals(bmode) ? "☁️ " : "👹 ";
        JSONArray stages = b.optJSONArray("stages");
        int total = stages == null ? 0 : stages.length(), cleared = 0;
        if (stages != null) for (int i = 0; i < stages.length(); i++) {
            JSONObject s = stages.optJSONObject(i);
            if (s != null && s.optInt("done") >= s.optInt("max", 1)) cleared++;
        }
        if (worldMode) {
            JSONArray tr = b.optJSONArray("tries");
            bossTitle.setText(icon + "Boss thế giới" + (tr != null ? "  · lần " + tr.optInt(0) + "/" + tr.optInt(1) : "")
                    + (b.optString("boss_el").isEmpty() || b.isNull("boss_el") ? "" : "  · hệ " + b.optString("boss_el")));
        } else if (towerMode) {
            int fl = b.optInt("floor");
            bossTitle.setText(icon + b.optString("title") + (fl > 0 ? "  · tầng " + fl + "/100" : ""));
        } else bossTitle.setText(icon + b.optString("title") + "  " + cleared + "/" + total);
        JSONObject ch = b.optJSONObject("chain");        // ⏩ Đi lần lượt: "⏩ 2/3 · 🔥 18 Tầng Địa Ngục …"
        if (ch != null) bossTitle.setText("⏩ " + Math.max(1, ch.optInt("i")) + "/" + ch.optInt("n") + " · " + bossTitle.getText());
        bossBar.setMax(Math.max(1, total));
        bossBar.setProgress(cleared);
        int ml = b.optInt("max_losses");
        bossStats.setText("⚔ " + b.optInt("fights") + " trận  ·  ✅ thắng " + b.optInt("wins") + "  ·  💀 thua "
                + b.optInt("losses") + "/" + (ml > 0 ? String.valueOf(ml) : "∞") + "  ·  " + (evMode ? "⏳ còn " : "🎟 còn lượt ")
                + b.optInt("left"));
        if (worldMode) {
            JSONArray tr = b.optJSONArray("tries");
            bossBar.setMax(tr != null ? Math.max(1, tr.optInt(1)) : 5);
            bossBar.setProgress(tr != null ? tr.optInt(0) : 0);
            bossStats.setText("💥 cao nhất " + String.format(VI, "%,d", b.optLong("best")) + "  ·  tổng hôm nay "
                    + String.format(VI, "%,d", b.optLong("total")) + "  ·  🏅 hạng " + (b.optInt("rank") > 0 ? b.optInt("rank") : "?"));
        }
        String state = b.optString("state");
        if (b.optBoolean("in_battle")) state = "⚔ " + state;
        bossLine.setText(state);
        bossLine.setTextColor(state.contains("XONG") ? Ui.OK : state.startsWith("dừng") || state.startsWith("lỗi")
                || state.startsWith("Lỗi") || state.contains("mất kết nối") ? Ui.BAD : Ui.TEXT);
        // từng mã: tên + chip trạng thái
        bossStages.removeAllViews();
        int from = 0, to = stages == null ? 0 : stages.length();
        if (towerMode) from = Math.max(0, to - 8);
        else if (evMode && to > 8) {                   // 40 ải / 20 cửa: chỉ hiện quanh ải đang tới (3 đã qua + 5 sắp tới)
            int k = 0;
            while (k < to && stages.optJSONObject(k) != null && stages.optJSONObject(k).optInt("done") >= 1) k++;
            from = Math.max(0, Math.min(k - 3, to - 8));
            to = from + 8;
        }
        if (stages != null) for (int i = from; i < to; i++) {
            JSONObject s = stages.optJSONObject(i);
            if (s == null) continue;
            LinearLayout row = Ui.row(c);
            row.setPadding(0, Ui.dp(c, 3), 0, Ui.dp(c, 3));
            TextView nm = Ui.text(c, (s.optBoolean("current") ? "▶ " : "") + s.optString("name"), 14,
                    s.optBoolean("current") ? Ui.ACCENT : Ui.TEXT);
            nm.setTypeface(Typeface.DEFAULT_BOLD);
            row.addView(nm, new LinearLayout.LayoutParams(Ui.dp(c, 84), -2));
            String chip;
            int col;
            if (worldMode) {
                chip = s.optBoolean("current") && s.optInt("done") == 0 ? "⚔ đang đánh · " + String.format(VI, "%,d", s.optLong("dmg"))
                        : "💥 " + String.format(VI, "%,d", s.optLong("dmg")) + " dame";
                col = s.optBoolean("current") && s.optInt("done") == 0 ? Ui.ACCENT : 0xFFFFC857;
            }
            else if (s.optInt("wins") > 0) { chip = "✅ đã thắng"; col = Ui.OK; }
            else if (s.optInt("done") >= s.optInt("max", 1)) { chip = evMode ? "✔ đã qua" : "✔ đã qua hôm nay"; col = Ui.DIM; }
            else if (s.optBoolean("skip")) { chip = "⏭ " + s.optString("note"); col = Ui.WARN; }
            else if (s.optBoolean("current")) { chip = "⚔ đang đánh"; col = Ui.ACCENT; }
            else { chip = evMode ? "⏳ chưa đánh" : "🎟 còn lượt"; col = 0xFF8FC1FF; }
            row.addView(ltkChip(c, chip, col));
            if (s.optInt("losses") > 0) {
                TextView l = ltkChip(c, "💀 thua " + s.optInt("losses"), Ui.BAD);
                LinearLayout.LayoutParams llp = new LinearLayout.LayoutParams(-2, -2);
                llp.leftMargin = Ui.dp(c, 6);
                row.addView(l, llp);
            }
            bossStages.addView(row);
        }
        // đồ nhận được + số đang có trong túi
        JSONArray it = b.optJSONArray("items");
        if (it == null || it.length() == 0) bossItems.setText("Chưa có");
        else {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < it.length(); i++) {
                JSONObject o = it.optJSONObject(i);
                if (o == null) continue;
                if (sb.length() > 0) sb.append('\n');
                sb.append("• ").append(o.optString("name")).append("  +").append(String.format(VI, "%,d", o.optLong("got")));
                if (o.optLong("bag") > 0) sb.append("   (túi: ").append(String.format(VI, "%,d", o.optLong("bag"))).append(')');
            }
            bossItems.setText(sb.toString());
        }
        JSONArray ai = b.optJSONArray("ai");
        if (ai == null || ai.length() == 0) bossAi.setText("—");
        else {
            android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder();
            for (int i = ai.length() - 1; i >= 0; i--) {
                ltkAppend(sb, ai.optString(i));
                if (i > 0) sb.append('\n');
            }
            bossAi.setText(sb);
        }
    }

    private void refreshBoss() {
        if (bossGo == null) return;
        bossGo.setEnabled(!bossRunning);
        bossGo.setAlpha(bossRunning ? 0.4f : 1f);
        bossStop.setEnabled(bossRunning);
        bossStop.setAlpha(bossRunning ? 1f : 0.4f);
        for (View v : new View[]{bossModeBoss, bossModeLegend, bossModeTower, bossSmart, bossMaxLoss, towerTo}) v.setEnabled(!bossRunning);
        for (View v : towerEl) if (v != null) v.setEnabled(!bossRunning);
        for (View v : new View[]{bossModeWorld, bossModeBc, bossModeLd, bossModeTg, bossModeTt, bossModeDn, bossModeTd, bossModeVs}) if (v != null) v.setEnabled(!bossRunning);
    }

    // ---------- Đội hình xuất trận + rule AUTO từng đơn vị (realm/rules_api.py) ----------
    private static final String[] RULE_KEYS = {"smart", "power", "effect", "support", "pick"};
    private static final String[] RULE_LABELS = {"🧠 Tự động", "💥 Sức Mạnh", "🌀 Hiệu Ứng", "💚 Hỗ Trợ", "🎯 Skill chọn"};
    private static final int[] RULE_COLORS = {0xFF8FA3BF, 0xFFFF8A3D, 0xFFB98CFF, 0xFF4FD68B, 0xFF4C8DFF};
    private static final String[] RULE_HELP = {
            "Như cũ: hồi sinh → hồi máu → giải → khống chế → buff → đánh skill dame cao nhất.",
            "Chỉ đánh. Chọn vài skill dame bên dưới: bot tự đổi theo tình huống (đông quái đánh lan, ít quái đòn đơn). Không chọn = dùng hết skill dame.",
            "Gây hiệu ứng trước (không khống chế lại con đang dính, hụt nhiều lần thì bỏ con đó), xong thì đánh bằng skill dame mạnh nhất.",
            "Lo cho phe mình: hồi sinh, hồi máu dưới ngưỡng, giải, khiên / buff lần lượt cho người chưa có. Không ai cần thì đánh bằng skill dame mạnh nhất.",
            "Chỉ dùng skill bạn chọn bên dưới, bot chọn theo tình huống mỗi lượt (đông quái đánh lan, 1 con / boss đòn đơn mạnh nhất, khống chế con chưa dính, buff người chưa có). Thứ tự ①② chỉ để ưu tiên khi ngang nhau."};
    private LinearLayout ruleList;
    private TextView ruleState, ruleDeployLog, ruleSummary;
    private Button ruleLoad, ruleDeploy;
    private JSONObject ruleRules;                       // "nv" | mã võ tướng -> {mode, skills}
    private JSONObject ruleRoster;
    private final java.util.LinkedHashSet<String> ruleDeploySel = new java.util.LinkedHashSet<>();
    private boolean rulePolling, ruleDeploying;
    private long ruleTouchedAt;
    private int ruleTick;
    private String ruleShown = "";                      // chỉ vẽ lại thẻ khi đội hình / chọn đổi                         // vừa bấm ra trận / nghỉ: chưa lấy lại theo server
    private final Runnable ruleDeployNow = this::onRuleDeploy;

    private JSONObject rules() {
        if (ruleRules == null) {
            try { ruleRules = new JSONObject(prefs.getString("lg_rules", "{}")); } catch (Exception e) { ruleRules = new JSONObject(); }
        }
        return ruleRules;
    }

    private JSONObject ruleOf(String key) {
        JSONObject r = rules().optJSONObject(key);
        if (r == null) {
            r = new JSONObject();
            try { r.put("mode", "smart").put("skills", new JSONArray()); rules().put(key, r); } catch (Exception ignored) {}
        }
        return r;
    }

    interface OnText { void on(String v); }

    /** Gõ xong 0,8 giây thì gọi ``f`` (số lần thua… đổi lúc đang chạy). */
    private void onEdit(EditText e, OnText f) {
        final Runnable[] job = new Runnable[1];
        e.addTextChangedListener(new android.text.TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void afterTextChanged(android.text.Editable s) {
                if (job[0] != null) removeCallbacks(job[0]);
                final String v = s.toString().trim();
                job[0] = () -> f.on(v);
                postDelayed(job[0], 800);
            }
        });
    }

    /** Đổi setting lúc bot đang chạy: gửi Python áp dụng ngay (realm/rules_api.lg_live_set). */
    private void liveSet(String key, Object val) {
        JSONObject o = new JSONObject();
        try { o.put(key, val); } catch (Exception ignored) {}
        Py.call(x -> {
            JSONArray d = x.optJSONArray("done");
            if (d != null && d.length() > 0) toast("✓ Áp dụng ngay: " + d.optString(0));
        }, "lg_live_set", tab, o.toString());
    }

    private CheckBox lgSmart;
    private boolean smartSyncing;

    /** Công tắc 🧠 AUTO thông minh chung (⚔ Đội hình & Rule) cho mọi chức năng của tab; mặc định theo ô Boss cũ. */
    boolean smartOn() {
        return prefs.getBoolean("lg_smart", prefs.getBoolean("boss_smart", true));
    }

    Runnable smartWatch;                                 // VpnPanel: đổi theo ô AUTO của trang 📡

    /** Chỗ DUY NHẤT đổi công tắc 🧠 AUTO: ⚔ Đội hình & Rule, trang 📡, nút 🧠 cửa sổ nổi, hộp Đi ngay đều gọi vào đây nên
     *  luôn giống nhau. Lưu công tắc chung + các ô cũ (các chức năng vẫn đọc); đang chạy thì áp dụng ngay (liveSet). */
    void setSmart(boolean on, boolean pushVpn) {
        if (smartSyncing) return;
        prefs.edit().putBoolean("lg_smart", on).putBoolean("pb_smart", on).putBoolean("ltk_smart", on)
                .putBoolean("boss_smart", on).apply();
        smartSyncing = true;
        for (CheckBox b : new CheckBox[]{lgSmart, pbSmart, ltkSmart, bossSmart})
            if (b != null && b.isChecked() != on) b.setChecked(on);
        smartSyncing = false;
        if (pbRunning || ltkRunning || bossRunning || dailyRunning || weekRunning) liveSet("smart", on);
        if (smartWatch != null) smartWatch.run();
        if (pushVpn && "VPN".equals(tab))                // chạy tay trong game thật: AUTO đánh hộ theo rule
            Py.call(x -> {}, "vpn_auto", String.valueOf(on), "");
    }

    /** Lưu rule (theo tab) + gửi cho Python để AUTO thông minh dùng ngay, cả trận đang chạy. */
    private void pushRules() {
        prefs.edit().putString("lg_rules", rules().toString()).apply();
        Py.call(x -> {}, "lg_rules_set", tab, rules().toString());
    }

    private void buildRule(Context c, LinearLayout sec) {
        LinearLayout card = Ui.card(c, "⚔ Đội hình & Rule · AUTO thông minh");
        lgSmart = Ui.check(c, "🧠 AUTO thông minh — 1 công tắc cho mọi chức năng (Phó bản, 2K, Tháp, Boss TG, event…)"
                + ("VPN".equals(tab) ? ". Cùng 1 công tắc với nút 🧠 ở cửa sổ nổi và trang 📡. Tắt = auto của game hoặc fen tự đánh, bot không ra lệnh."
                    : ". Tắt = đánh thường."), smartOn());
        lgSmart.setTypeface(Typeface.DEFAULT_BOLD);
        lgSmart.setOnCheckedChangeListener((b, on) -> {
            if (smartSyncing) return;
            setSmart(on, true);
            toast(on ? "🧠 AUTO thông minh: bật" : "VPN".equals(tab) ? "AUTO tắt: dùng auto của game hoặc tự đánh"
                    : "AUTO thông minh: tắt (đánh thường)");
        });
        card.addView(lgSmart);
        card.addView(Ui.text(c, "Bấm ⚔ / 💤 trên võ tướng để cho ra trận / nghỉ (tối đa 4) — gửi lên game ngay, cả lúc bot đang "
                + "chạy: ngoài trận đổi liền, trong trận gọi thêm ngay còn cho nghỉ thì đợi hết trận. Rule + skill chọn cho "
                + "nhân vật và từng võ tướng cũng ăn ngay ở 2K, Hoạt động, Daily khi bật AUTO thông minh.", 12, Ui.DIM));
        LinearLayout r = Ui.row(c);
        r.setPadding(0, Ui.dp(c, 8), 0, 0);
        ruleLoad = Ui.button(c, "⟳  Tải đội hình", Ui.ACCENT);
        ruleDeploy = Ui.button(c, "💤  Cho nghỉ hết", Ui.WARN);
        ruleLoad.setOnClickListener(v -> pollRule());
        ruleDeploy.setOnClickListener(v -> {
            ruleDeploySel.clear();
            ruleTouchedAt = System.currentTimeMillis();
            renderRule();
            onRuleDeploy();
        });
        r.addView(ruleLoad);
        r.addView(ruleDeploy);
        card.addView(r);
        ruleSummary = Ui.text(c, "", 14, Ui.TEXT);
        ruleSummary.setTypeface(Typeface.DEFAULT_BOLD);
        ruleSummary.setPadding(0, Ui.dp(c, 8), 0, 0);
        card.addView(ruleSummary);
        ruleState = Ui.text(c, "Đăng nhập TS Legend rồi bấm ⟳ Tải đội hình.", 12, Ui.DIM);
        card.addView(ruleState);
        ruleDeployLog = Ui.text(c, "", 12, 0xFFC9CED6);
        ruleDeployLog.setTypeface(Typeface.MONOSPACE);
        card.addView(ruleDeployLog);
        card.addView(teamBox(c));
        sec.addView(card);
        ruleList = new LinearLayout(c);
        ruleList.setOrientation(LinearLayout.VERTICAL);
        sec.addView(ruleList);
    }

    private void pollRule() {
        if (rulePolling || ruleList == null) return;
        rulePolling = true;
        Py.call(x -> {
            rulePolling = false;
            JSONObject d = x.optJSONObject("deploy");
            if (d != null) {
                JSONArray ls = d.optJSONArray("lines");
                StringBuilder sb = new StringBuilder();
                if (ls != null) for (int i = Math.max(0, ls.length() - 8); i < ls.length(); i++) sb.append(ls.optString(i)).append('\n');
                ruleDeployLog.setText(sb.toString().trim());
                ruleDeploying = d.optBoolean("running");
            }
            if (!x.optBoolean("ok")) {
                ruleState.setText("⚠ " + x.optString("error"));
                ruleState.setTextColor(Ui.WARN);
                refreshRule();
                return;
            }
            ruleState.setTextColor(Ui.DIM);
            String busy = x.optString("busy");
            boolean fight = x.optBoolean("battle");
            ruleState.setText((busy.isEmpty() ? "" : "● Đang chạy " + busy + " — đổi gì cũng ăn ngay.  ")
                    + (fight ? "⚔ Đang trong trận: cho nghỉ sẽ làm sau trận. " : "")
                    + (x.optBoolean("pending") ? "⏳ Còn việc đổi đội hình đợi hết trận. " : "")
                    + "Bấm ô rule để đổi, chip skill (rule 🎯) để chọn / bỏ, giữ lâu chip xem hiệu ứng.");
            ruleRoster = x;
            renderWb();
            String sel0 = ruleDeploySel.toString();
            if (!ruleDeploying && System.currentTimeMillis() - ruleTouchedAt > 4000) {   // lấy theo game
                ruleDeploySel.clear();
                JSONArray ps = x.optJSONArray("pets");
                java.util.TreeMap<Integer, String> ord = new java.util.TreeMap<>();
                if (ps != null) for (int i = 0; i < ps.length(); i++) {
                    JSONObject p = ps.optJSONObject(i);
                    if (p.optBoolean("fight")) ord.put(p.optInt("order"), p.optString("key"));
                }
                ruleDeploySel.addAll(ord.values());
            }
            JSONObject y;
            try { y = new JSONObject(x.toString()); y.remove("deploy"); y.remove("busy"); } catch (Exception e) { y = x; }
            String shown = y.toString() + ruleDeploySel;
            if (!shown.equals(ruleShown) || !sel0.equals(ruleDeploySel.toString())) {
                ruleShown = shown;
                renderRule();
            }
            refreshRule();
        }, "lg_roster", tab);
    }

    private void refreshRule() {
        if (ruleDeploy == null) return;
        ruleDeploy.setText(ruleDeploying ? "⏳  Đang đổi…" : "💤  Cho nghỉ hết");
    }

    private void onRuleDeploy() {
        if (ruleRoster == null) { toast("Bấm ⟳ Tải đội hình trước"); return; }
        JSONArray keys = new JSONArray();
        for (String k : ruleDeploySel) keys.put(k);
        ruleDeploying = true;
        refreshRule();
        Py.call(x -> {
            if (!x.optBoolean("ok")) { ruleDeploying = false; toast(x.optString("error")); refreshRule(); return; }
            ruleTouchedAt = System.currentTimeMillis();
            for (int i = 1; i <= 8; i++) postDelayed(this::pollRule, i * 1500L);
        }, "lg_deploy", tab, keys.toString());
    }

    private static int elColor(int el) {
        switch (el) {
            case 1: return 0xFFC08A4A;   // Địa
            case 2: return 0xFF4C9BFF;   // Thủy
            case 3: return 0xFFFF6A4C;   // Hỏa
            case 4: return 0xFF46C988;   // Phong
            case 7: return 0xFFFFD45C;   // Quang
            case 8: return 0xFF9B6BFF;   // Ám
            default: return 0xFF8A93A3;
        }
    }

    private static String elName(int el) {
        switch (el) {
            case 1: return "Địa";
            case 2: return "Thủy";
            case 3: return "Hỏa";
            case 4: return "Phong";
            case 7: return "Quang";
            case 8: return "Ám";
            default: return "";
        }
    }

    private static int roleColor(String role) {
        switch (role) {
            case "dmg": return 0xFFFF9E64;
            case "aoe": return 0xFFFF5C7A;
            case "cc": return 0xFFB98CFF;
            case "debuff": return 0xFFFF8AD8;
            case "heal": return 0xFF5EE39B;
            case "revive": return 0xFF2BF0C8;
            case "cleanse": return 0xFF7FD4FF;
            case "buff": case "shield": return 0xFFFFD45C;
            case "sp": return 0xFF6FB6FF;
            default: return 0xFF9AA0AA;
        }
    }

    private static String roleLabel(String role) {
        switch (role) {
            case "dmg": return "đánh";
            case "aoe": return "đánh lan";
            case "cc": return "khống chế";
            case "debuff": return "làm yếu";
            case "heal": return "hồi máu";
            case "revive": return "hồi sinh";
            case "cleanse": return "giải";
            case "buff": return "buff";
            case "shield": return "khiên";
            case "sp": return "hồi SP";
            default: return "khác";
        }
    }

    private void renderRule() {
        Context c = getContext();
        ruleList.removeAllViews();
        if (ruleRoster == null) return;
        JSONArray pets = ruleRoster.optJSONArray("pets"), cart = ruleRoster.optJSONArray("cart");
        int max = ruleRoster.optInt("max", 4);
        ruleSummary.setText("⚔ Ra trận " + ruleDeploySel.size() + "/" + max + "  ·  🐴 Xe ngựa "
                + (cart == null ? 0 : cart.length()) + " con");
        JSONObject nv = ruleRoster.optJSONObject("nv");
        if (nv != null) ruleList.addView(unitCard(c, nv, "nv", "👤", null, max));
        if (pets != null) for (int i = 0; i < pets.length(); i++) {
            JSONObject p = pets.optJSONObject(i);
            ruleList.addView(unitCard(c, p, String.valueOf(p.optInt("npc")), null,
                    p.optInt("order", -1) == 0 ? "⭐ Dẫn đầu" : p.optBoolean("fight") ? "⚔ Đang ra trận" : "💤 Đang nghỉ", max));
        }
        if (cart != null && cart.length() > 0) {
            TextView h = label(c, "🐴 Trong xe ngựa — bấm 💤 Nghỉ để lấy ra và cho ra trận (đang mang đủ 4 thì đổi với con đang nghỉ)");
            h.setPadding(Ui.dp(c, 4), Ui.dp(c, 12), 0, Ui.dp(c, 4));
            ruleList.addView(h);
            for (int i = 0; i < cart.length(); i++) {
                JSONObject p = cart.optJSONObject(i);
                ruleList.addView(unitCard(c, p, String.valueOf(p.optInt("npc")), null, "🐴 Xe ngựa", max));
            }
        }
    }

    /** Thẻ 1 đơn vị: ảnh chữ cái theo hệ, tên, cấp, nút ra trận, chọn rule, chip skill. */
    private View unitCard(Context c, JSONObject u, String ruleKey, String icon, String badge, int max) {
        int gap = Ui.dp(c, 6);
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(gap * 2, gap * 2, gap * 2, gap * 2);
        final String key = u.optString("key");
        boolean isPet = !"nv".equals(ruleKey);
        boolean on = !isPet || ruleDeploySel.contains(key);
        int el = u.optInt("el");
        box.setBackground(Ui.round(c, on ? Ui.CARD : 0xFF1A1C22, 14));
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(-1, -2);
        blp.topMargin = gap * 2;
        box.setLayoutParams(blp);
        // đầu thẻ
        LinearLayout head = Ui.row(c);
        head.setGravity(android.view.Gravity.CENTER_VERTICAL);
        String name = u.optString("name");
        TextView av = Ui.text(c, icon != null ? icon : (name.isEmpty() ? "?" : name.substring(0, 1).toUpperCase()), 18, 0xFFFFFFFF);
        av.setTypeface(Typeface.DEFAULT_BOLD);
        av.setGravity(android.view.Gravity.CENTER);
        av.setBackground(Ui.round(c, icon != null ? 0xFF3A4252 : elColor(el), 99));
        int sz = Ui.dp(c, 40);
        head.addView(av, new LinearLayout.LayoutParams(sz, sz));
        LinearLayout nm = new LinearLayout(c);
        nm.setOrientation(LinearLayout.VERTICAL);
        nm.setPadding(gap * 2, 0, gap, 0);
        TextView t1 = Ui.text(c, name, 16, on ? Ui.TEXT : Ui.DIM);
        t1.setTypeface(Typeface.DEFAULT_BOLD);
        nm.addView(t1);
        String sub = (u.optInt("lv") > 0 ? "Cấp " + u.optInt("lv") : (isPet ? "" : "Nhân vật"))
                + (elName(el).isEmpty() ? "" : "  ·  " + elName(el)) + (badge != null ? "  ·  " + badge : "");
        nm.addView(Ui.text(c, sub, 12, Ui.DIM));
        head.addView(nm, new LinearLayout.LayoutParams(0, -2, 1f));
        if (isPet) {
            TextView go = ltkChip(c, on ? "⚔ Ra trận" : "💤 Nghỉ", on ? Ui.OK : Ui.DIM);
            go.setOnClickListener(v -> {
                if (ruleDeploySel.contains(key)) ruleDeploySel.remove(key);
                else if (ruleDeploySel.size() >= max) { toast("Tối đa " + max + " võ tướng ra trận"); return; }
                else ruleDeploySel.add(key);
                ruleTouchedAt = System.currentTimeMillis();
                renderRule();
                removeCallbacks(ruleDeployNow);          // bấm liền nhiều con: gửi 1 lần sau 0,6 giây
                postDelayed(ruleDeployNow, 600);
            });
            head.addView(go);
        }
        box.addView(head);
        // chọn rule
        final JSONObject rule = ruleOf(ruleKey);
        String mode = rule.optString("mode", "smart");
        Flow seg = new Flow(c, gap);
        seg.setPadding(0, gap * 2, 0, 0);
        int mi = 0;
        for (int i = 0; i < RULE_KEYS.length; i++) {
            final String mk = RULE_KEYS[i];
            boolean sel = mk.equals(mode);
            if (sel) mi = i;
            TextView ch = Ui.text(c, RULE_LABELS[i], 13, sel ? 0xFFFFFFFF : RULE_COLORS[i]);
            ch.setTypeface(sel ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
            ch.setPadding(gap * 2, gap, gap * 2, gap);
            android.graphics.drawable.GradientDrawable g = Ui.round(c, sel ? RULE_COLORS[i] : (RULE_COLORS[i] & 0x00FFFFFF) | 0x22000000, 99);
            ch.setBackground(g);
            ch.setOnClickListener(v -> {
                try {
                    rule.put("mode", mk);
                    pruneSel(rule, mk, u.optJSONArray("skills"));
                } catch (Exception ignored) {}
                pushRules();
                renderRule();
            });
            seg.addView(ch);
        }
        box.addView(seg);
        TextView help = Ui.text(c, RULE_HELP[mi], 12, RULE_COLORS[mi]);
        help.setPadding(0, gap, 0, gap);
        box.addView(help);
        // chip skill
        JSONArray sks = u.optJSONArray("skills");
        if (sks == null || sks.length() == 0) {
            box.addView(Ui.text(c, "Chưa thấy skill (đăng nhập lại để server gửi danh sách)", 12, Ui.DIM));
            return box;
        }
        java.util.List<JSONObject> all = new java.util.ArrayList<>();
        for (int i = 0; i < sks.length(); i++) if (sks.optJSONObject(i) != null) all.add(sks.optJSONObject(i));
        if ("pick".equals(mode)) {
            JSONArray picked = rule.optJSONArray("skills");
            java.util.List<Integer> order = new java.util.ArrayList<>();
            if (picked != null) for (int i = 0; i < picked.length(); i++) order.add(picked.optInt(i));
            Flow fl = new Flow(c, gap);
            for (JSONObject s : all) {
                int pos = order.indexOf(s.optInt("id"));
                String mark = pos < 0 ? null : pos < 9 ? new String(Character.toChars(0x2460 + pos)) : String.valueOf(pos + 1);
                fl.addView(skillChip(c, s, mark, pos >= 0, pos < 0, v -> toggleSkill(rule, "skills", s.optInt("id"))));
            }
            box.addView(fl);
            if (order.isEmpty())
                box.addView(Ui.text(c, "⚠ Chưa chọn skill nào: bấm chip để chọn (thứ tự bấm = ưu tiên khi ngang nhau)", 12, Ui.WARN));
            return box;
        }
        if ("smart".equals(mode)) {                       // chỉ xem: bot tự lo hết
            Flow fl = new Flow(c, gap);
            for (JSONObject s : all) fl.addView(skillChip(c, s, null, false, false,
                    v -> toast("Chọn rule 💥 / 🌀 / 💚 / 🎯 để tự chọn skill")));
            box.addView(fl);
            return box;
        }
        // Sức Mạnh / Hiệu Ứng / Hỗ Trợ: chỉ skill đúng nhóm của rule (rảnh thì bot tự đánh bằng skill dame mạnh nhất)
        JSONObject selAll = rule.optJSONObject("sel");
        JSONArray sel = selAll == null ? null : selAll.optJSONArray(mode);
        java.util.Set<Integer> chosen = new java.util.HashSet<>();
        if (sel != null) for (int i = 0; i < sel.length(); i++) chosen.add(sel.optInt(i));
        String mainCat = mode;                          // power | effect | support: chỉ hiện skill đúng nhóm
        java.util.List<JSONObject> main = new java.util.ArrayList<>();
        java.util.Set<Integer> mainIds = new java.util.HashSet<>();
        for (JSONObject s : all) if (s.optString("cat").equals(mainCat)) { main.add(s); mainIds.add(s.optInt("id")); }
        chosen.retainAll(mainIds);                      // chip cũ khác nhóm (bản trước) không tính
        final String selKey = mode;
        int ruleCol = RULE_COLORS[mi];
        TextView h1 = Ui.text(c, ("power".equals(mode) ? "💥 Skill dame (kể cả đốt / độc)" : "effect".equals(mode)
                ? "🌀 Skill khống chế / làm yếu" : "💚 Skill hỗ trợ phe mình") + (chosen.isEmpty() ? "  ·  chưa chọn = dùng hết" : "  ·  đã chọn " + chosen.size()), 12, ruleCol);
        h1.setPadding(0, gap, 0, gap / 2);
        box.addView(h1);
        Flow f1 = new Flow(c, gap);
        for (JSONObject s : main) {
            boolean y = chosen.contains(s.optInt("id"));
            f1.addView(skillChip(c, s, y ? "✓" : null, y, !chosen.isEmpty() && !y, v -> toggleSel(rule, selKey, s.optInt("id"))));
        }
        if (main.isEmpty()) f1.addView(Ui.text(c, "Đơn vị này không có skill thuộc nhóm này", 12, Ui.DIM));
        box.addView(f1);
        String how;
        switch (mode) {
            case "power": how = "Mỗi lượt tính dame từng skill đã chọn × số con trúng: quái đông → đánh lan, còn ít / boss → đòn đơn mạnh nhất (skill chưa đo dame thì thỉnh thoảng đánh thử để so số thật)."; break;
            case "effect": how = "Khống chế / làm yếu con chưa bị dính trước; con nào cũng dính rồi thì đánh bằng skill dame mạnh nhất của đơn vị."; break;
            default: how = "Hồi sinh → hồi máu khi có người dưới ngưỡng → giải khống chế → buff / khiên lần lượt cho người chưa có (ưu tiên người đánh dame) → ai cũng có rồi thì đánh bằng skill dame mạnh nhất.";
        }
        TextView hw = Ui.text(c, how, 11, Ui.DIM);
        hw.setPadding(0, gap, 0, 0);
        box.addView(hw);
        return box;
    }

    // ---------- 🌍 Boss thế giới: tướng + skill ----------
    private JSONObject wbRules() {
        try { return new JSONObject(prefs.getString("wb_rules", "{}")); } catch (Exception e) { return new JSONObject(); }
    }

    private void renderWb() {
        if (wbBody == null) return;
        Context c = getContext();
        int gap = Ui.dp(c, 6);
        wbBody.removeAllViews();
        LinearLayout hr = Ui.row(c);
        hr.setGravity(android.view.Gravity.CENTER_VERTICAL);
        hr.addView(label(c, "🌍 Tướng đánh boss"), new LinearLayout.LayoutParams(0, -2, 1f));
        TextView rl = ltkChip(c, "⟳ Tải", Ui.ACCENT);
        rl.setOnClickListener(v -> pollRule());
        hr.addView(rl);
        wbBody.addView(hr);
        JSONArray pets = ruleRoster == null ? null : ruleRoster.optJSONArray("pets");
        if (pets == null) {
            wbBody.addView(Ui.text(c, "Bấm ⟳ Tải để lấy võ tướng đang mang theo (cần đang đăng nhập / bật VPN).", 12, Ui.DIM));
            return;
        }
        final java.util.List<JSONObject> list = new java.util.ArrayList<>();
        java.util.List<String> names = new java.util.ArrayList<>();
        names.add("— Không mang tướng —");
        list.add(null);
        int cur = prefs.getInt("wb_pet", 0), at = 0;
        for (int i = 0; i < pets.length(); i++) {
            JSONObject p = pets.optJSONObject(i);
            if (p == null) continue;
            list.add(p);
            names.add(p.optString("name") + (p.optInt("lv") > 0 ? "  ·  Cấp " + p.optInt("lv") : "")
                    + (elName(p.optInt("el")).isEmpty() ? "" : "  ·  " + elName(p.optInt("el"))));
            if (p.optInt("npc") == cur) at = list.size() - 1;
        }
        Spinner sp = new Spinner(c);
        sp.setBackground(Ui.round(c, Ui.FIELD, 8));
        sp.setPadding(Ui.dp(c, 6), 0, 0, 0);
        ArrayAdapter<String> ad = new ArrayAdapter<String>(c, android.R.layout.simple_spinner_item, names) {
            @Override public View getView(int pos, View cv, android.view.ViewGroup parent) {
                TextView t = (TextView) super.getView(pos, cv, parent);
                t.setTextColor(Ui.TEXT);
                t.setTextSize(14);
                return t;
            }
        };
        ad.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        sp.setAdapter(ad);
        sp.setSelection(at);
        final int at0 = at;
        sp.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(android.widget.AdapterView<?> parent, View view, int pos, long id) {
                if (pos == at0) return;
                JSONObject p = list.get(pos);
                prefs.edit().putInt("wb_pet", p == null ? 0 : p.optInt("npc")).apply();
                if (!"nv".equals(wbUnit)) wbUnit = p == null ? "nv" : String.valueOf(p.optInt("npc"));
                post(() -> renderWb());
            }
            @Override public void onNothingSelected(android.widget.AdapterView<?> parent) {}
        });
        wbBody.addView(sp, new LinearLayout.LayoutParams(-1, Ui.dp(c, 40)));
        // chọn đơn vị để xem skill: Nhân vật | tướng đã chọn
        final JSONObject pet = list.get(at);
        if (pet == null) wbUnit = "nv";
        else if (!"nv".equals(wbUnit)) wbUnit = String.valueOf(pet.optInt("npc"));
        Flow seg = new Flow(c, gap);
        seg.setPadding(0, gap * 2, 0, gap);
        String[][] units = pet == null ? new String[][]{{"nv", "👤 Nhân vật"}}
                : new String[][]{{"nv", "👤 Nhân vật"}, {String.valueOf(pet.optInt("npc")), "🐉 " + pet.optString("name")}};
        for (String[] uo : units) {
            boolean sel = uo[0].equals(wbUnit);
            TextView ch = Ui.text(c, uo[1], 13, sel ? 0xFFFFFFFF : Ui.ACCENT);
            ch.setTypeface(sel ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
            ch.setPadding(gap * 2, gap, gap * 2, gap);
            ch.setBackground(Ui.round(c, sel ? Ui.ACCENT : (Ui.ACCENT & 0x00FFFFFF) | 0x22000000, 99));
            final String uk = uo[0];
            ch.setOnClickListener(v -> { wbUnit = uk; renderWb(); });
            seg.addView(ch);
        }
        wbBody.addView(seg);
        JSONObject unit = "nv".equals(wbUnit) ? (ruleRoster == null ? null : ruleRoster.optJSONObject("nv")) : pet;
        if (unit == null) return;
        final JSONObject all = wbRules();
        JSONObject r0 = all.optJSONObject(wbUnit);
        if (r0 == null) r0 = new JSONObject();
        final JSONObject rule = r0;
        boolean pick = "pick".equals(rule.optString("mode"));
        Flow mf = new Flow(c, gap);
        for (String[] m : new String[][]{{"smart", "🧠 Tự động (ưu tiên dame boss)"}, {"pick", "🎯 Chọn skill"}}) {
            boolean sel = m[0].equals(pick ? "pick" : "smart");
            TextView ch = Ui.text(c, m[1], 12, sel ? 0xFFFFFFFF : 0xFF8FA3BF);
            ch.setPadding(gap * 2, gap, gap * 2, gap);
            ch.setBackground(Ui.round(c, sel ? 0xFF4C8DFF : 0x228FA3BF, 99));
            final String mk = m[0];
            ch.setOnClickListener(v -> {
                try {
                    rule.put("mode", mk);
                    all.put(wbUnit, rule);
                } catch (Exception ignored) {}
                prefs.edit().putString("wb_rules", all.toString()).apply();
                renderWb();
            });
            mf.addView(ch);
        }
        wbBody.addView(mf);
        if (!pick) {
            wbBody.addView(Ui.text(c, "Bot tự chọn skill dame boss cao nhất (đo dame thật sau vài trận), tránh đánh vào phản đòn / khiên.", 11, Ui.DIM));
            return;
        }
        JSONArray sks = unit.optJSONArray("skills");
        JSONArray picked = rule.optJSONArray("skills");
        java.util.List<Integer> order = new java.util.ArrayList<>();
        if (picked != null) for (int i = 0; i < picked.length(); i++) order.add(picked.optInt(i));
        Flow fl = new Flow(c, gap);
        fl.setPadding(0, gap, 0, 0);
        if (sks != null) for (int i = 0; i < sks.length(); i++) {
            final JSONObject s = sks.optJSONObject(i);
            if (s == null) continue;
            int pos = order.indexOf(s.optInt("id"));
            String mark = pos < 0 ? null : pos < 9 ? new String(Character.toChars(0x2460 + pos)) : String.valueOf(pos + 1);
            fl.addView(skillChip(c, s, mark, pos >= 0, pos < 0, v -> {
                JSONArray nx = new JSONArray();
                boolean had = false;
                for (int x : order) { if (x == s.optInt("id")) had = true; else nx.put(x); }
                if (!had) nx.put(s.optInt("id"));
                try {
                    rule.put("skills", nx);
                    all.put(wbUnit, rule);
                } catch (Exception ignored) {}
                prefs.edit().putString("wb_rules", all.toString()).apply();
                renderWb();
            }));
        }
        wbBody.addView(fl);
        wbBody.addView(Ui.text(c, order.isEmpty() ? "⚠ Bấm chip để chọn (thứ tự bấm = thứ tự ưu tiên ①②)"
                : "Mỗi lượt chọn theo tình huống trong các skill đã chọn (boss: đòn mạnh nhất theo dame đo thật, ①② ưu tiên khi ngang); hết SP thì đánh thường.", 11, order.isEmpty() ? Ui.WARN : Ui.DIM));
    }

    /** Chip 1 skill: tên + VK / Hồn, vai · SP · hệ số. ``mark`` hiện trước tên (①, ✓). */
    private TextView skillChip(Context c, JSONObject s, String mark, boolean hi, boolean dim, View.OnClickListener click) {
        int gap = Ui.dp(c, 6);
        String role = s.optString("role");
        int col = roleColor(role);
        StringBuilder lb = new StringBuilder();
        if (mark != null) lb.append(mark).append(' ');
        lb.append(s.optString("name"));
        android.text.SpannableStringBuilder sp = new android.text.SpannableStringBuilder(lb);
        ltkPaint(sp, 0, sp.length(), col, true);
        String tag = s.optString("tag");
        if (!tag.isEmpty()) {
            int a = sp.length();
            sp.append("  ").append(tag);
            ltkPaint(sp, a, sp.length(), "VK".equals(tag) ? LTK_VK : LTK_SOUL, true);
        }
        int a = sp.length();
        double pw = s.optDouble("power");
        sp.append("\n").append(roleLabel(role)).append(" · ").append(String.valueOf(s.optInt("sp"))).append(" SP");
        if (pw > 0) sp.append(" · ×").append(String.format(VI, "%.2f", pw));
        if (s.optInt("n") > 1) sp.append(" · ").append(String.valueOf(s.optInt("n"))).append(" con");
        if (s.optBoolean("effect") && "power".equals(s.optString("cat"))) sp.append(" · ✦kèm hiệu ứng");
        if (s.optBoolean("team")) sp.append(" · cả đội");
        if (s.optBoolean("boss_immune")) sp.append(" · Boss miễn");
        ltkPaint(sp, a, sp.length(), 0xFF9AA0AA, false);
        sp.setSpan(new android.text.style.RelativeSizeSpan(0.82f), a, sp.length(), android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        TextView ch = new TextView(c);
        ch.setText(sp);
        ch.setTextSize(13);
        ch.setPadding(gap * 2, gap, gap * 2, gap);
        android.graphics.drawable.GradientDrawable g = Ui.round(c, hi ? (col & 0x00FFFFFF) | 0x33000000 : Ui.FIELD, 10);
        g.setStroke(Ui.dp(c, hi ? 2 : 1), hi ? col : Ui.LINE);
        ch.setBackground(g);
        ch.setAlpha(dim ? 0.6f : 1f);
        ch.setOnClickListener(click);
        ch.setOnLongClickListener(v -> {
            String fx = s.optString("fx");
            toast(s.optString("name") + ": " + (fx.isEmpty() ? roleLabel(role) + ", " + s.optInt("sp") + " SP" : fx));
            return true;
        });
        return ch;
    }

    /** Bấm chip ở rule Skill chọn: thêm vào cuối / bỏ ra (thứ tự bấm = thứ tự ưu tiên). */
    private void toggleSkill(JSONObject rule, String key, int sid) {
        JSONArray cur = rule.optJSONArray(key);
        JSONArray nx = new JSONArray();
        boolean had = false;
        if (cur != null) for (int k = 0; k < cur.length(); k++) {
            if (cur.optInt(k) == sid) had = true;
            else nx.put(cur.optInt(k));
        }
        if (!had) nx.put(sid);
        try { rule.put(key, nx); } catch (Exception ignored) {}
        pushRules();
        renderRule();
    }

    /** Bấm chip ở ô của rule Sức Mạnh / Hiệu Ứng / Hỗ Trợ: rule.sel[mode]. */
    private void toggleSel(JSONObject rule, String mode, int sid) {
        try {
            JSONObject sel = rule.optJSONObject("sel");
            if (sel == null) { sel = new JSONObject(); rule.put("sel", sel); }
            if (sel.optJSONArray(mode) == null) sel.put(mode, new JSONArray());
            JSONObject tmp = new JSONObject().put("x", sel.optJSONArray(mode));
            JSONArray cur = tmp.optJSONArray("x");
            JSONArray nx = new JSONArray();
            boolean had = false;
            for (int k = 0; k < cur.length(); k++) {
                if (cur.optInt(k) == sid) had = true;
                else nx.put(cur.optInt(k));
            }
            if (!had) nx.put(sid);
            sel.put(mode, nx);
        } catch (Exception ignored) {}
        pushRules();
        renderRule();
    }

    /** Ngưỡng chung cả đội (rules._team). Lần đầu lấy ngưỡng cũ đặt ở nhân vật. */
    private JSONObject teamRule() {
        JSONObject t = rules().optJSONObject("_team");
        if (t == null) {
            t = new JSONObject();
            JSONObject nv = rules().optJSONObject("nv");
            try {
                t.put("auto", true).put("hp", nv == null ? 60 : nv.optInt("hp", 60))
                        .put("mp", nv == null ? 40 : nv.optInt("mp", 40));
                rules().put("_team", t);
            } catch (Exception ignored) {}
        }
        t.remove("regen");                              // bản cũ: Cam Lâm… tưởng là hồi theo lượt (thật ra hồi HP + SP ngay)
        return t;
    }

    /** Tự buff máu / mana cho cả đội: 1 công tắc + 1 bộ ngưỡng chung cho mọi đơn vị, mọi rule. */
    private View teamBox(Context c) {
        final JSONObject t = teamRule();
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(0, Ui.dp(c, 10), 0, 0);
        CheckBox on = Ui.check(c, "💚 Tự buff máu / mana cho cả đội — đơn vị nào có skill hồi máu, hồi HP + SP (Cam Lâm, "
                + "Thanh Lưu, Miêu Thủy…), hồi SP, hồi sinh cũng tự dùng cho người dưới ngưỡng (thấp nhất trước), ở mọi rule, "
                + "không cần chọn skill từng đơn vị", t.optBoolean("auto", true));
        on.setOnCheckedChangeListener((b, y) -> {
            try { t.put("auto", y); } catch (Exception ignored) {}
            pushRules();
        });
        box.addView(on);
        CheckBox it = Ui.check(c, "🧪 Dùng vật phẩm khi không có skill hồi — cả đội không ai dùng được skill hồi máu / hồi SP "
                + "thì nhân vật dùng thuốc trong túi (món nhỏ nhất đủ bù) cho người dưới ngưỡng", t.optBoolean("item", true));
        it.setOnCheckedChangeListener((b, y) -> {
            try { t.put("item", y); } catch (Exception ignored) {}
            pushRules();
        });
        box.addView(it);
        box.addView(pctRow(c, t, "hp", "❤ Hồi máu khi có người dưới (%)", 60, 5, 95));
        box.addView(pctRow(c, t, "mp", "💧 Hồi mana (SP) khi có người dưới (%)", 40, 5, 95));
        box.addView(Ui.text(c, "Ngưỡng chung cho cả đội. Cam Lâm, Thanh Lưu, Miêu Thủy hồi HP + SP cả đội ngay: dùng khi có người dưới ❤ hoặc dưới 💧.", 11, Ui.DIM));
        return box;
    }

    /** Đổi rule: bỏ các skill đã tick không còn hợp nhóm của rule mới (Sức Mạnh / Hiệu Ứng / Hỗ Trợ). */
    private void pruneSel(JSONObject rule, String mode, JSONArray skills) throws Exception {
        JSONObject sel = rule.optJSONObject("sel");
        JSONArray cur = sel == null ? null : sel.optJSONArray(mode);
        if (cur == null || skills == null || !("power".equals(mode) || "effect".equals(mode) || "support".equals(mode))) return;
        java.util.Map<Integer, String> cat = new java.util.HashMap<>();
        for (int i = 0; i < skills.length(); i++) {
            JSONObject s = skills.optJSONObject(i);
            if (s != null) cat.put(s.optInt("id"), s.optString("cat"));
        }
        JSONArray nx = new JSONArray();
        for (int i = 0; i < cur.length(); i++) if (mode.equals(cat.get(cur.optInt(i)))) nx.put(cur.optInt(i));
        sel.put(mode, nx);
    }

    private View pctRow(Context c, JSONObject rule, String key, String label, int def, int lo, int hi) {
        LinearLayout r = Ui.row(c);
        r.setGravity(android.view.Gravity.CENTER_VERTICAL);
        r.setPadding(0, Ui.dp(c, 8), 0, 0);
        r.addView(Ui.text(c, label, 13, Ui.TEXT), new LinearLayout.LayoutParams(0, -2, 1f));
        EditText e = Ui.number(c, String.valueOf(def), String.valueOf(rule.optInt(key, def)));
        r.addView(e, new LinearLayout.LayoutParams(Ui.dp(c, 64), -2));
        onEdit(e, v -> {
            try {
                int x = Math.max(lo, Math.min(hi, Integer.parseInt(v)));
                rule.put(key, x);
                pushRules();
            } catch (Exception ignored) {}
        });
        return r;
    }

    // ---- tô màu nhật ký 2K
    private static final java.util.regex.Pattern LTK_ACT = java.util.regex.Pattern.compile(
            "\\[L(\\d+)\\] (.+?) -> (.+?) \\(([^)]*)\\) @(\\(\\d+, ?\\d+\\))");
    private static final java.util.regex.Pattern LTK_TIME = java.util.regex.Pattern.compile("^\\d\\d:\\d\\d:\\d\\d ");

    private static int ltkWhyColor(String why) {
        switch (why) {
            case "dmg": return 0xFFFF9E64;       // đánh đơn: cam
            case "aoe": return 0xFFFF5C7A;       // đánh lan: đỏ hồng
            case "control": return 0xFFB98CFF;   // khống chế: tím
            case "heal": return 0xFF5EE39B;      // hồi máu: xanh lá
            case "revive": return 0xFF2BF0C8;    // hồi sinh: ngọc
            case "cleanse": return 0xFF7FD4FF;   // giải trạng thái: xanh trời
            case "buff": return 0xFFFFD45C;      // khiên / buff: vàng
            case "dispel": return 0xFFFF8AD8;    // xoá khiên địch: hồng
            case "effect": return 0xFFFF8AD8;    // làm yếu / đòn kèm hiệu ứng
            case "sp": return 0xFF6FB6FF;        // hồi SP
            case "hồi": return 0xFF5EE39B;       // hồi máu
            case "hồi SP": return 0xFF6FB6FF;    // hồi SP
            case "item": return 0xFFE0A0FF;      // dùng vật phẩm
            default: return 0xFF9AA0AA;          // đánh thường / dự phòng
        }
    }

    private static String ltkWhyLabel(String why) {
        switch (why) {
            case "dmg": return "đánh";
            case "aoe": return "đánh lan";
            case "control": return "khống chế";
            case "heal": return "hồi máu";
            case "revive": return "hồi sinh";
            case "cleanse": return "giải";
            case "buff": return "khiên/buff";
            case "dispel": return "xoá khiên";
            case "effect": return "hiệu ứng";
            case "sp": return "hồi SP";
            case "hồi": return "hồi máu";
            case "item": return "thuốc";
            default: return why;
        }
    }

    private static void ltkPaint(android.text.SpannableStringBuilder sb, int from, int to, int color, boolean bold) {
        if (from >= to) return;
        sb.setSpan(new android.text.style.ForegroundColorSpan(color), from, to, android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        if (bold) sb.setSpan(new android.text.style.StyleSpan(Typeface.BOLD), from, to,
                android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
    }

    /** 1 dòng nhật ký -> chữ có màu: giờ mờ; lệnh AUTO: tên (NV vàng, võ tướng xanh) + skill theo vai + ô đích. */
    private static void ltkAppend(android.text.SpannableStringBuilder sb, String line) {
        int start = sb.length();
        java.util.regex.Matcher tm = LTK_TIME.matcher(line);
        String rest = line;
        if (tm.find()) {
            sb.append(line, 0, tm.end());
            ltkPaint(sb, start, sb.length(), 0xFF6B717C, false);
            rest = line.substring(tm.end());
        }
        java.util.regex.Matcher m = LTK_ACT.matcher(rest);
        if (m.find()) {
            sb.append("L").append(m.group(1)).append(' ');
            ltkPaint(sb, sb.length() - m.group(1).length() - 2, sb.length(), 0xFF6B717C, false);
            String who = m.group(2);
            int a = sb.length();
            sb.append(who);
            ltkPaint(sb, a, sb.length(), "NV".equals(who) ? 0xFFFFC857 : 0xFF6FD3FF, true);
            sb.append(" → ");
            String why = m.group(4), whyCode = why, whyMore = "";
            int dot = why.indexOf('·');
            if (dot > 0) { whyCode = why.substring(0, dot); whyMore = " " + why.substring(dot + 1); }
            int col = ltkWhyColor(whyCode);
            a = sb.length();
            ltkSkill(sb, m.group(3), col);
            a = sb.length();
            sb.append(" ·").append(ltkWhyLabel(whyCode)).append(whyMore).append(' ');
            ltkPaint(sb, a, sb.length(), col, false);
            a = sb.length();
            sb.append("@").append(m.group(5).replace(" ", ""));
            ltkPaint(sb, a, sb.length(), 0xFF8A93A3, false);
            String tail = rest.substring(m.end());
            int ri = tail.indexOf('‹'), rj = tail.indexOf('›');
            if (ri >= 0 && rj > ri) {                      // rule đang dùng: ‹Sức Mạnh›
                String rn = tail.substring(ri + 1, rj);
                int rc = 0xFF8FA3BF;
                for (int k = 0; k < RULE_LABELS.length; k++) if (RULE_LABELS[k].endsWith(rn)) rc = RULE_COLORS[k];
                sb.append(' ');
                a = sb.length();
                sb.append(' ').append(rn).append(' ');
                sb.setSpan(new android.text.style.BackgroundColorSpan((rc & 0x00FFFFFF) | 0x33000000), a, sb.length(),
                        android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                ltkPaint(sb, a, sb.length(), rc, true);
            }
            return;
        }
        int li = rest.indexOf("📋 ");
        int ci = li < 0 ? -1 : rest.indexOf(": ", li);
        if (li >= 0 && ci > 0) {                       // đầu trận: "📋 Võ tướng: skill [VK], skill [Hồn], …"
            sb.append("📋 ");
            int a = sb.length();
            sb.append(rest.substring(li + 3, ci));
            ltkPaint(sb, a, sb.length(), 0xFF6FD3FF, true);
            sb.append(": ");
            String[] sks = rest.substring(ci + 2).split(", ");
            for (int i = 0; i < sks.length; i++) {
                if (i > 0) sb.append(", ");
                ltkSkill(sb, sks[i], 0xFFC9CED6);
            }
            return;
        }
        int a = sb.length();
        sb.append(rest);
        int col = 0;
        boolean bold = false;
        if (rest.contains("THẮNG") || rest.contains("XONG") || rest.contains("đã đồng ý") || rest.contains("đủ đội")) {
            col = Ui.OK; bold = rest.contains("XONG");
        } else if (rest.contains("THUA") || rest.contains("thua trận") || rest.contains("dừng") || rest.contains("không ")
                || rest.contains("từ chối") || rest.contains("lỗi")) {
            col = Ui.BAD;
        } else if (rest.matches(".*Tầng \\d+/\\d+.*— \\d+ trận.*")) {
            col = Ui.ACCENT; bold = true;
        } else if (rest.contains("🎁")) {
            col = 0xFFFFC857; bold = true;
        } else if (rest.contains("⚠") || rest.contains("chưa ")) {
            col = Ui.WARN;
        } else if (rest.contains("mời") || rest.contains("đội")) {
            col = 0xFF8FC1FF;
        }
        if (col != 0) ltkPaint(sb, a, sb.length(), col, bold);
    }

    private static final int LTK_VK = 0xFFFFB13B, LTK_SOUL = 0xFFE36BFF;   // nhãn skill vũ khí chuyên dụng / hồn

    /** Tên skill (tô màu theo vai) + nhãn [VK] / [Hồn] nền màu riêng. */
    private static void ltkSkill(android.text.SpannableStringBuilder sb, String name, int col) {
        String tag = null;
        int k = name.lastIndexOf(" [");
        if (k > 0 && name.endsWith("]")) {
            tag = name.substring(k + 2, name.length() - 1);
            name = name.substring(0, k);
        }
        int a = sb.length();
        sb.append(name);
        ltkPaint(sb, a, sb.length(), col, true);
        if (tag != null) {
            int tc = "VK".equals(tag) ? LTK_VK : LTK_SOUL;
            sb.append(' ');
            a = sb.length();
            sb.append(' ').append(tag).append(' ');
            sb.setSpan(new android.text.style.BackgroundColorSpan((tc & 0x00FFFFFF) | 0x40000000), a, sb.length(),
                    android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            ltkPaint(sb, a, sb.length(), tc, true);
        }
    }

    private TextView ltkChip(Context c, String text, int color) {
        TextView t = Ui.text(c, text, 12, color);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        int p = Ui.dp(c, 6);
        t.setPadding(p + p / 2, p / 2, p + p / 2, p / 2);
        android.graphics.drawable.GradientDrawable g = Ui.round(c, (color & 0x00FFFFFF) | 0x33000000, 99);
        t.setBackground(g);
        return t;
    }

    /** ▶ Chạy luôn: bay tới 2K, vào cổng, leo luôn với tổ đội đang có (không mời ai — lập đội ở 👥 Tổ đội). */
    private void onLtkRun() {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Đăng nhập TS Legend trước"); return; }
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (hnRunning || hnLoading) { toast("Đang ghép / tải hồn — dừng bên Hồn trước"); return; }
        if (pbRunning) { toast("Đang chạy phó bản — dừng phó bản (📋 Daily) trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
        if (partyRunning) { toast("Đang lập tổ đội — đợi đủ đội hoặc dừng bên 👥 Tổ đội trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        prefs.edit().putBoolean("ltk_smart", ltkSmart.isChecked()).putBoolean("ltk_cart", ltkCart.isChecked())
                .putString("ltk_fails", ltkFails.getText().toString()).apply();
        JSONObject o = new JSONObject();
        try {
            o.put("names", new JSONArray()).put("auto_start", true).put("smart", ltkSmart.isChecked())
                    .put("pet_mode", ltkCart.isChecked() ? "cart" : "use").put("max_fails", ltkFails.getText().toString());
        } catch (Exception ignored) {}
        pushRules();
        ltkLines.clear();
        ltkNext = 0;
        ltkLog.setText("");
        ltkRunning = true;
        ltkLeader = true;
        refreshLtk();
        toast("2K: bay tới tháp và leo luôn");
        Py.call(x -> { if (!x.optBoolean("ok")) { ltkRunning = false; toast(x.optString("error")); refreshLtk(); } else openGame(x); pollLtk(); },
                "ltk_start", tab, u, pw, "[]", o.toString());
    }

    private void onLtkGather() {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Đăng nhập TS Legend trước"); return; }
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (hnRunning || hnLoading) { toast("Đang ghép / tải hồn — dừng bên Hồn trước"); return; }
        if (pbRunning) { toast("Đang chạy phó bản — dừng phó bản (📋 Daily) trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
        if (partyRunning) { toast("Đang lập tổ đội — dừng bên 👥 Tổ đội trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        SharedPreferences.Editor ed = prefs.edit();
        for (int i = 0; i < ltkNames.length; i++) ed.putString("ltk_name" + i, ltkNames[i].getText().toString().trim());
        ed.putBoolean("ltk_bots", ltkBots.isChecked()).putBoolean("ltk_auto", ltkAuto.isChecked())
                .putBoolean("ltk_smart", ltkSmart.isChecked()).putBoolean("ltk_bots_first", ltkBotsFirst.isChecked())
                .putBoolean("ltk_cart", ltkCart.isChecked()).putString("ltk_fails", ltkFails.getText().toString()).apply();
        if (!ltkBots.isChecked()) { startLtk(u, pw, new JSONArray()); return; }
        Py.call(x -> {
            JSONArray all = x.optJSONArray("tabs");
            JSONArray mem = new JSONArray();
            int room = 4 - ltkNameList().size();
            for (int i = 0; all != null && i < all.length(); i++) {
                JSONObject t = all.optJSONObject(i);
                if (t == null || tab.equals(t.optString("tab")) || t.optBoolean("busy")) continue;
                if (mem.length() >= room) { toast("Party tối đa 5 người — chỉ mời " + Math.max(0, room) + " tab đầu"); break; }
                mem.put(t.optString("tab"));
            }
            startLtk(u, pw, mem);
        }, "ltk_tabs");
    }

    private List<String> ltkNameList() {
        List<String> out = new ArrayList<>();
        for (EditText e : ltkNames) {
            String n = e.getText().toString().trim();
            if (!n.isEmpty()) out.add(n);
        }
        return out;
    }

    private void startLtk(String u, String pw, JSONArray mem) {
        JSONObject o = new JSONObject();
        try {
            JSONArray nm = new JSONArray();
            for (String n : ltkNameList()) nm.put(n);
            o.put("names", nm).put("auto_start", ltkAuto.isChecked()).put("smart", ltkSmart.isChecked())
                    .put("invite_order", ltkBotsFirst.isChecked() ? "bots_first" : "names_first")
                    .put("pet_mode", ltkCart.isChecked() ? "cart" : "use").put("max_fails", ltkFails.getText().toString());
        } catch (Exception ignored) {}
        pushRules();
        ltkLines.clear();
        ltkNext = 0;
        ltkLog.setText("");
        ltkRunning = true;
        ltkLeader = true;
        refreshLtk();
        toast(mem.length() == 0 && ltkNameList().isEmpty() ? "2K: đi một mình" : "2K: đang vào tháp và mời đội…");
        Py.call(x -> { if (!x.optBoolean("ok")) { ltkRunning = false; toast(x.optString("error")); refreshLtk(); } else openGame(x); pollLtk(); },
                "ltk_start", tab, u, pw, mem.toString(), o.toString());
    }

    private void pollLtk() {
        if (ltkPolling || ltkLog == null) return;
        ltkPolling = true;
        Py.call(x -> {
            ltkPolling = false;
            JSONArray ls = x.optJSONArray("lines");
            if (ls != null) for (int i = 0; i < ls.length(); i++) {
                ltkLines.addLast(ls.optString(i));
                while (ltkLines.size() > LTK_LOG_MAX) ltkLines.removeFirst();
            }
            ltkNext = x.optInt("next", ltkNext);
            ltkRunning = x.optBoolean("running");
            ltkLeader = "leader".equals(x.optString("role", "leader"));
            if (ls != null && ls.length() > 0) {
                android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder();
                java.util.Iterator<String> it = ltkLines.descendingIterator();
                while (it.hasNext()) {
                    ltkAppend(sb, it.next().replace("  🧠 ", ""));
                    if (it.hasNext()) sb.append('\n');
                }
                ltkLog.setText(sb);
            }
            applyLtk(x.optJSONObject("tower2k"));
            refreshLtk();
            if (legend && ltkRunning && !lgIn) setLegendIn(true);
        }, "ltk_status", tab, ltkNext);
    }

    private void applyLtk(JSONObject t) {
        Context c = ltkFloor.getContext();
        if (t == null) {
            ltkFloor.setText(ltkRunning ? "🗼 Đang chạy 2K…" : "🗼 Chưa chạy");
            ltkBar.setProgress(0);
            ltkStats.setText("Bấm ▶ Chạy luôn để bắt đầu");
            ltkLine.setText("");
            ltkMembers.removeAllViews();
            ltkHist.setText("Chưa qua tầng nào");
            ltkAi.setText("");
            return;
        }
        String phase = t.optString("phase");
        int floorNo = t.optInt("floor_no"), floors = t.optInt("floors", 32);
        if (floorNo > 0) {
            ltkFloor.setText("🗼 Tầng " + floorNo + "/" + floors + "  ·  map " + t.optInt("scene"));
            ltkBar.setMax(Math.max(1, floors));
            ltkBar.setProgress("done".equals(phase) ? floors : Math.max(0, floorNo - 1));
        } else {
            ltkFloor.setText("done".equals(phase) ? "🗼 Xong 2K" : "🗼 Chuẩn bị");
            ltkBar.setProgress("done".equals(phase) ? ltkBar.getMax() : 0);
        }
        int tint = "done".equals(phase) ? Ui.OK : "stopped".equals(phase) ? Ui.WARN : Ui.ACCENT;
        ltkBar.setProgressTintList(android.content.res.ColorStateList.valueOf(tint));
        JSONArray hi = t.optJSONArray("history");
        int passed = hi == null ? 0 : hi.length();
        android.text.SpannableStringBuilder st = new android.text.SpannableStringBuilder();
        if (floorNo > 0) {
            int a = st.length();
            st.append("⚔ ").append(String.valueOf(t.optInt("won"))).append("/").append(String.valueOf(t.optInt("fights")))
                    .append(" trận");
            ltkPaint(st, a, st.length(), Ui.OK, true);
            st.append("   ");
            a = st.length();
            int fails = t.optInt("fails");
            st.append("✖ thua liền ").append(String.valueOf(fails)).append("/").append(String.valueOf(t.optInt("max_fails", 10)));
            ltkPaint(st, a, st.length(), fails > 0 ? Ui.BAD : Ui.DIM, fails > 0);
            st.append("   ");
        }
        int a = st.length();
        st.append("🏁 đã qua ").append(String.valueOf(passed)).append(" tầng");
        ltkPaint(st, a, st.length(), 0xFF8FC1FF, false);
        ltkStats.setText(st);
        String state = t.optString("state", "");
        if (t.optBoolean("in_battle") && !state.contains("Đang trong trận")) state += (state.isEmpty() ? "" : "\n") + "⚔ Đang trong trận";
        ltkLine.setText(state);
        ltkLine.setTextColor("done".equals(phase) ? Ui.OK : "stopped".equals(phase) ? Ui.WARN : Ui.TEXT);
        // đội
        ltkMembers.removeAllViews();
        JSONArray m = t.optJSONArray("members");
        if (m == null || m.length() == 0) {
            ltkMembers.addView(Ui.text(c, "member".equals(phase) ? "Tab này là thành viên, đi theo đội trưởng"
                    : "Không mời ai — đi một mình", 13, Ui.DIM));
        } else for (int i = 0; i < m.length(); i++) {
            JSONObject o = m.optJSONObject(i);
            if (o == null) continue;
            boolean ok = o.optBoolean("ok");
            LinearLayout row = Ui.row(c);
            row.setBackground(Ui.round(c, Ui.FIELD, 10));
            int p = Ui.dp(c, 6);
            row.setPadding(p * 2, p, p, p);
            row.setGravity(android.view.Gravity.CENTER_VERTICAL);
            int pos = o.optInt("pos");
            row.addView(ltkChip(c, ok ? (pos > 0 ? "ô " + pos : "✓") : "…", ok ? Ui.OK : Ui.WARN));
            TextView nm = Ui.text(c, "  " + o.optString("name"), 14, Ui.TEXT);
            nm.setTypeface(Typeface.DEFAULT_BOLD);
            row.addView(nm);
            boolean bot = "bot".equals(o.optString("kind"));
            TextView kd = ltkChip(c, bot ? "tab bot" : "người ngoài", bot ? 0xFF6FD3FF : 0xFFB98CFF);
            LinearLayout.LayoutParams klp = new LinearLayout.LayoutParams(-2, -2);
            klp.leftMargin = p;
            row.addView(kd, klp);
            LinearLayout col = new LinearLayout(c);
            col.setOrientation(LinearLayout.VERTICAL);
            col.addView(row);
            String s2 = o.optString("state");
            if (!ok || !s2.startsWith("đã vào đội")) {
                TextView sv = Ui.text(c, s2, 12, s2.contains("server báo") ? Ui.BAD : Ui.DIM);
                sv.setPadding(p * 2, 0, p, p);
                col.addView(sv);
            }
            col.setBackground(Ui.round(c, Ui.FIELD, 10));
            row.setBackground(null);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
            lp.topMargin = p;
            ltkMembers.addView(col, lp);
        }
        // tầng đã qua
        android.text.SpannableStringBuilder hs = new android.text.SpannableStringBuilder();
        if (hi != null) for (int i = hi.length() - 1; i >= 0; i--) {
            JSONObject o = hi.optJSONObject(i);
            if (o == null) continue;
            int s = o.optInt("secs");
            int b = hs.length();
            hs.append("✓ ").append(o.optString("label"));
            ltkPaint(hs, b, hs.length(), Ui.OK, false);
            b = hs.length();
            hs.append("  ").append(String.valueOf(o.optInt("fights"))).append(" trận · ")
                    .append(String.valueOf(s / 60)).append("p").append(String.format(VI, "%02d", s % 60)).append("s");
            ltkPaint(hs, b, hs.length(), Ui.DIM, false);
            if (i > 0) hs.append('\n');
        }
        if (hs.length() == 0) hs.append("Chưa qua tầng nào");
        ltkHist.setText(hs);
        // AUTO
        JSONArray ai = t.optJSONArray("ai");
        android.text.SpannableStringBuilder as = new android.text.SpannableStringBuilder();
        a = as.length();
        as.append(t.optBoolean("smart", true) ? "🧠 AUTO thông minh" : "Đánh thường");
        ltkPaint(as, a, as.length(), Ui.ACCENT, true);
        a = as.length();
        as.append(" · ").append(String.valueOf(t.optInt("battles"))).append(" trận");
        ltkPaint(as, a, as.length(), Ui.DIM, false);
        if (ai != null) for (int i = ai.length() - 1; i >= 0; i--) {
            as.append('\n');
            ltkAppend(as, ai.optString(i));
        }
        ltkAi.setText(as);
    }

    private void refreshLtk() {
        if (ltkGo == null) return;
        ltkGo.setEnabled(!ltkRunning);
        ltkGo.setAlpha(ltkRunning ? 0.4f : 1f);
        ltkStop.setEnabled(ltkRunning);
        ltkStop.setAlpha(ltkRunning ? 1f : 0.4f);
        refreshInvite();
        for (View v : new View[]{ltkAuto, ltkSmart, ltkCart, ltkFails}) v.setEnabled(!ltkRunning);
    }

    private void buildSoul(Context c, LinearLayout sec) {
        // hồn hiếm vừa ghép / rút ra (khung vàng như giải đặc biệt bên Lật ô)
        hnRare = Ui.text(c, "", 15, 0xFF2B2100);
        hnRare.setTypeface(Typeface.DEFAULT_BOLD);
        hnRare.setBackground(Ui.round(c, 0xFFFFC83D, 10));
        int rp = Ui.dp(c, 10);
        hnRare.setPadding(rp, rp, rp, rp);
        hnRare.setTextIsSelectable(true);
        hnRare.setVisibility(GONE);
        LinearLayout.LayoutParams rl = new LinearLayout.LayoutParams(-1, -2);
        rl.topMargin = rl.bottomMargin = Ui.dp(c, 8);
        sec.addView(hnRare, rl);

        // rút hồn từ shop
        LinearLayout dc = Ui.card(c, "🎲 Rút hồn (shop)");
        dc.addView(Ui.text(c, "Rút hồn bằng xu vàng (Xu Linh Hồn) hoặc xu 7 màu (Xu Linh Hồn Huyễn Sắc): rút 1 lần tốn 1 xu, "
                + "rút 10 lần tốn 10 xu. Xu rơi ra khi rút được cộng lại vào số xu. Hồn ra trùng danh sách giữ "
                + "(skill hiếm / hồn cần giữ ở phần Ghép hồn) sẽ được báo khung vàng và tự khoá nếu bật.", 12, Ui.DIM));
        hnCoins = Ui.text(c, "🟡 Xu vàng: —   🌈 Xu 7 màu: —", 15, Ui.TEXT);
        hnCoins.setTypeface(Typeface.DEFAULT_BOLD);
        hnCoins.setPadding(0, Ui.dp(c, 6), 0, Ui.dp(c, 6));
        dc.addView(hnCoins);
        // quay + ghép tự động tới hết xu
        dc.addView(label(c, "🔁 Quay + ghép tự động: quay tới đầy túi hồn → ghép tới khi hết bộ 3 (theo phẩm + danh sách giữ "
                + "ở phần Ghép hồn) → quay tiếp, lặp tới khi hết xu"));
        LinearLayout ar = Ui.row(c);
        hnAutoGold = Ui.check(c, "🟡 Xu vàng", prefs.getBoolean("hn_auto_gold", true));
        hnAutoRainbow = Ui.check(c, "🌈 Xu 7 màu", prefs.getBoolean("hn_auto_rainbow", true));
        ar.addView(hnAutoGold);
        ar.addView(hnAutoRainbow);
        dc.addView(ar);
        Button autoBtn = Ui.button(c, "🔁 Quay + ghép FULL tới hết xu", Ui.OK);
        autoBtn.setOnClickListener(v -> onSoulAuto());
        LinearLayout abr = Ui.row(c);                  // Ui.button rộng 0 + weight: phải nằm trong hàng ngang mới hiện
        abr.addView(autoBtn);
        dc.addView(abr);
        dc.addView(label(c, "— hoặc rút tay từng lượt (túi đầy thì dừng, phải ghép bớt) —"));
        dc.addView(label(c, "Rút bằng"));
        LinearLayout cr = Ui.row(c);
        hnCoin = prefs.getString("hn_coin", "gold");
        hnCoinGold = chip(c, "🟡 Xu vàng", v -> { hnCoin = "gold"; prefs.edit().putString("hn_coin", hnCoin).apply(); paintCoin(); });
        hnCoinRainbow = chip(c, "🌈 Xu 7 màu", v -> { hnCoin = "rainbow"; prefs.edit().putString("hn_coin", hnCoin).apply(); paintCoin(); });
        LinearLayout.LayoutParams cl = new LinearLayout.LayoutParams(-2, -2);
        cl.rightMargin = Ui.dp(c, 8);
        cr.addView(hnCoinGold, cl);
        cr.addView(hnCoinRainbow, cl);
        dc.addView(cr);
        hnTimes = Ui.number(c, "1", prefs.getString("hn_times", "1"));
        dc.addView(label(c, "Số lượt rút liên tiếp (dừng sớm khi hết xu)"));
        dc.addView(hnTimes);
        LinearLayout dr = Ui.row(c);
        dr.setPadding(0, Ui.dp(c, 8), 0, 0);
        hnDraw1 = Ui.button(c, "🎲 Rút 1 lần (1 xu)", Ui.OK);
        hnDraw10 = Ui.button(c, "🎲 Rút 10 lần (10 xu)", Ui.ACCENT);
        hnDraw1.setOnClickListener(v -> onSoulDraw(1));
        hnDraw10.setOnClickListener(v -> onSoulDraw(10));
        dr.addView(hnDraw1);
        dr.addView(hnDraw10);
        dc.addView(dr);
        LinearLayout ds = Ui.row(c);
        hnDrawStop = Ui.button(c, "■  Dừng rút", Ui.BAD);
        hnDrawStop.setOnClickListener(v -> Py.call(x -> pollSoul(), "soul_stop", tab));
        ds.addView(hnDrawStop);
        dc.addView(ds);
        hnDrawState = Ui.text(c, "", 13, Ui.DIM);
        hnDrawState.setTypeface(Typeface.DEFAULT_BOLD);
        dc.addView(hnDrawState);
        sec.addView(dc);
        paintCoin();

        // ghép hồn
        LinearLayout cc = Ui.card(c, "⚗ Ghép hồn");
        cc.addView(Ui.text(c, "Ghép 3 hồn cùng phẩm chất → 1 hồn (miễn phí). Cơ hội lên phẩm: Trắng 25% · Xanh lục 5% · "
                + "Xanh lam 1% · Tím 0%. Phẩm thấp ghép trước; không bao giờ đụng tới hồn đang khoá, đang mang, "
                + "đã đánh dấu Hiếm, đã cường hoá hoặc nằm trong danh sách giữ.", 12, Ui.DIM));
        cc.addView(label(c, "Phẩm chất được đem đi ghép"));
        for (int q = 0; q < 4; q++) {
            hnQ[q] = Ui.check(c, HN_Q_NAMES[q], prefs.getBoolean("hn_q" + q, q < 3));
            hnQ[q].setTextColor(hnColor(q));
            final int qq = q;
            hnQ[q].setOnCheckedChangeListener((b, on) -> {
                prefs.edit().putBoolean("hn_q" + qq, on).apply();
                if (qq == 3 && on) toast("Hồn Tím ghép không bao giờ lên phẩm (0%) — chỉ đổi 3 tím lấy 1 tím khác");
            });
            cc.addView(hnQ[q]);
        }
        cc.addView(Ui.text(c, "⚠ Tím: ghép không lên phẩm được nữa, chỉ nên tick khi muốn đổi tím xấu lấy tím khác.", 12, Ui.WARN));
        hnMax = Ui.number(c, "0 = tới khi hết bộ 3", prefs.getString("hn_max", "0"));
        cc.addView(label(c, "Số lần ghép tối đa (0 = không giới hạn)"));
        cc.addView(hnMax);
        hnFull = Ui.check(c, "Giữ hồn đủ ô skill (lục 2 · lam 3 · tím 4 skill)", prefs.getBoolean("hn_full", true));
        hnAutoLock = Ui.check(c, "Tự khoá hồn hiếm trong game khi ghép ra", prefs.getBoolean("hn_autolock", true));
        cc.addView(hnFull);
        cc.addView(hnAutoLock);

        // danh sách giữ: skill + hồn, chọn bằng ô có tìm kiếm
        keepSkills.addAll(parseIds(prefs.getString("hn_skills", "")));
        parseSkillQ(prefs.getString("hn_skill_q", ""));
        keepSouls.addAll(parseIds(prefs.getString("hn_ids", "")));
        cc.addView(keepHeader(c, "Skill hiếm cần giữ (hồn có skill này không bị ghép)", "＋ Chọn skill", v -> pickSkill()));
        hnSkillToggle = keepToggle(c, v -> { hnSkillOpen = !hnSkillOpen; refreshKeep(); });
        cc.addView(hnSkillToggle);
        hnSkillBox = new LinearLayout(c);
        hnSkillBox.setOrientation(VERTICAL);
        cc.addView(hnSkillBox);
        cc.addView(keepHeader(c, "Hồn cần giữ", "＋ Chọn hồn", v -> pickSoul()));
        hnSoulToggle = keepToggle(c, v -> { hnSoulOpen = !hnSoulOpen; refreshKeep(); });
        cc.addView(hnSoulToggle);
        hnSoulBox = new LinearLayout(c);
        hnSoulBox.setOrientation(VERTICAL);
        cc.addView(hnSoulBox);
        LinearLayout xr = Ui.row(c);
        xr.setPadding(0, Ui.dp(c, 6), 0, 0);
        Button exp = Ui.button(c, "📤 Xuất danh sách giữ", Ui.ACCENT);
        Button imp = Ui.button(c, "📥 Nạp danh sách giữ", Ui.ACCENT);
        exp.setOnClickListener(v -> onSoulExport());
        imp.setOnClickListener(v -> onSoulImport());
        xr.addView(exp);
        xr.addView(imp);
        cc.addView(xr);
        cc.addView(Ui.text(c, "Xuất ra Download/TSRealm (gồm skill hiếm, hồn cần giữ, hồn đánh dấu Hiếm, phẩm ghép). "
                + "Sang máy mới: chép file qua rồi bấm Nạp.", 12, Ui.DIM));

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
        hnLog.setMaxLines(12);
        cc.addView(hnLog);

        // bộ sưu tập
        LinearLayout col = Ui.card(c, "📚 Bộ sưu tập hồn");
        hnHead = Ui.text(c, "Chưa có túi hồn.", 13, Ui.DIM);
        col.addView(hnHead);
        LinearLayout lr = Ui.row(c);
        hnLoad = Ui.button(c, "⟳  Tải lại túi hồn", Ui.ACCENT);
        hnLoad.setOnClickListener(v -> onSoulLoad());
        lr.addView(hnLoad);
        col.addView(lr);
        hnSearch = Ui.field(c, "🔍 Tìm tên hồn hoặc skill", false);
        hnSearch.addTextChangedListener(new android.text.TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int n) {}
            @Override public void onTextChanged(CharSequence s, int a, int b, int n) {}
            @Override public void afterTextChanged(android.text.Editable s) { showSoulBag(); }
        });
        col.addView(hnSearch);
        android.widget.HorizontalScrollView fs = new android.widget.HorizontalScrollView(c);
        fs.setHorizontalScrollBarEnabled(false);
        LinearLayout fr = new LinearLayout(c);
        String[] fl = {"Tất cả", "Tím", "Xanh lam", "Xanh lục", "Trắng"};
        int[] fq = {-1, 3, 2, 1, 0};
        for (int i = 0; i < 5; i++) {
            final int q = fq[i];
            hnFilterChips[i] = chip(c, fl[i], v -> { hnFilter = q; paintFilters(); showSoulBag(); });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
            lp.rightMargin = Ui.dp(c, 6);
            fr.addView(hnFilterChips[i], lp);
        }
        fs.addView(fr);
        col.addView(fs);
        hnAlbum = Ui.check(c, "Album: cả 94 hồn (hồn chưa có hiện mờ)", false);
        hnAlbum.setOnCheckedChangeListener((b, on) -> showSoulBag());
        col.addView(hnAlbum);
        hnAdapter = new SoulAdapter();
        hnListView = new android.widget.ListView(c);
        hnListView.setAdapter(hnAdapter);
        hnListView.setDivider(new android.graphics.drawable.ColorDrawable(Ui.LINE));
        hnListView.setDividerHeight(1);
        hnListView.setNestedScrollingEnabled(true);
        hnListView.setOnTouchListener((v, e) -> {       // cuộn danh sách, không cuộn cả trang
            v.getParent().requestDisallowInterceptTouchEvent(true);
            return false;
        });
        hnListView.setOnItemClickListener((parent, v, pos, id) -> {
            JSONObject o = hnAdapter.getItem(pos);
            if (o.has("sn")) showSoulInfo(o);
            else if (o.optInt("count") > 0) {          // album: lọc ra các hồn này
                hnAlbum.setChecked(false);
                hnSearch.setText(o.optString("name"));
            } else toast("Chưa có " + o.optString("name"));
        });
        TextView empty = Ui.text(c, "Không có hồn nào.", 13, Ui.DIM);
        empty.setPadding(0, Ui.dp(c, 12), 0, Ui.dp(c, 12));
        col.addView(empty);
        hnListView.setEmptyView(empty);
        // cao tối đa nửa màn hình: luôn còn chỗ ngoài danh sách để kéo cả trang xuống phần Ghép hồn
        int lh = Math.min(Ui.dp(c, 460), (int) (getResources().getDisplayMetrics().heightPixels * 0.5f));
        col.addView(hnListView, new LinearLayout.LayoutParams(-1, lh));
        col.addView(Ui.text(c, "Chạm một hồn để xem chi tiết, đánh dấu Hiếm, khoá trong game hoặc giữ skill của nó.", 12, Ui.DIM));
        sec.addView(col);
        sec.addView(cc);
        paintFilters();
        refreshKeep();
        refreshSoul();
        Py.call(this::setCatalog, "soul_catalog");
    }

    private LinearLayout keepHeader(Context c, String title, String btn, View.OnClickListener click) {
        LinearLayout r = Ui.row(c);
        r.setPadding(0, Ui.dp(c, 8), 0, Ui.dp(c, 2));
        r.addView(label(c, title), new LinearLayout.LayoutParams(0, -2, 1f));
        TextView b = chip(c, btn, click);
        paint(c, b, true);
        r.addView(b);
        return r;
    }

    /** Dòng bấm được kiểu dropdown: ▸ đóng (tóm tắt tên) / ▾ mở danh sách đầy đủ. */
    private TextView keepToggle(Context c, View.OnClickListener click) {
        TextView t = Ui.text(c, "", 13, Ui.ACCENT);
        int p = Ui.dp(c, 8);
        t.setPadding(p, Ui.dp(c, 6), p, Ui.dp(c, 6));
        t.setBackground(Ui.round(c, Ui.FIELD, 8));
        t.setMaxLines(2);
        t.setEllipsize(android.text.TextUtils.TruncateAt.END);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.bottomMargin = Ui.dp(c, 4);
        t.setLayoutParams(lp);
        t.setOnClickListener(click);
        return t;
    }

    /** Cập nhật dòng dropdown + ẩn/hiện danh sách. */
    private static void paintToggle(TextView t, LinearLayout box, boolean open, int n, String unit, java.util.Collection<String> names) {
        if (n == 0) { t.setVisibility(GONE); box.setVisibility(VISIBLE); return; }
        t.setVisibility(VISIBLE);
        box.setVisibility(open ? VISIBLE : GONE);
        if (open) { t.setText("▾ Thu gọn (" + n + " " + unit + ")"); return; }
        StringBuilder sb = new StringBuilder("▸ " + n + " " + unit + ": ");
        int k = 0;
        for (String s : names) { if (k++ > 0) sb.append(", "); sb.append(s); }
        t.setText(sb.toString());
    }

    private static java.util.List<Integer> parseIds(String s) {
        List<Integer> out = new ArrayList<>();
        for (String t : s.split("[,;]")) {
            try { out.add(Integer.parseInt(t.trim())); } catch (NumberFormatException ignored) {}
        }
        return out;
    }

    private static String joinIds(java.util.Collection<Integer> ids) {
        StringBuilder sb = new StringBuilder();
        for (Integer i : ids) { if (sb.length() > 0) sb.append(','); sb.append(i); }
        return sb.toString();
    }

    private void setCatalog(JSONObject x) {
        if (!x.optBoolean("ok")) return;
        catSkills.clear();
        catSouls.clear();
        JSONArray sk = x.optJSONArray("skills"), so = x.optJSONArray("souls");
        if (sk != null) for (int i = 0; i < sk.length(); i++) {
            JSONObject o = sk.optJSONObject(i);
            catSkills.add(o);
            JSONArray ids = o.optJSONArray("ids");
            if (ids != null) for (int k = 0; k < ids.length(); k++) skillNames.put(ids.optInt(k), o.optString("name"));
        }
        if (so != null) for (int i = 0; i < so.length(); i++) {
            JSONObject o = so.optJSONObject(i);
            catSouls.add(o);
            soulInfo.put(o.optInt("id"), o);
        }
        refreshKeep();
    }

    /** Vẽ lại danh sách skill/hồn đang giữ (mỗi dòng có ✕ để bỏ). */
    private void refreshKeep() {
        Context c = getContext();
        hnSkillBox.removeAllViews();
        hnSoulBox.removeAllViews();
        // skill: gộp theo tên (một tên có thể nhiều mã)
        java.util.LinkedHashMap<String, List<Integer>> byName = new java.util.LinkedHashMap<>();
        for (Integer id : keepSkills) {
            String n = skillNames.containsKey(id) ? skillNames.get(id) : "Skill " + id;
            if (!byName.containsKey(n)) byName.put(n, new ArrayList<>());
            byName.get(n).add(id);
        }
        for (java.util.Map.Entry<String, List<Integer>> e : byName.entrySet()) {
            List<Integer> ids = e.getValue();
            int m = qMask(ids.get(0));
            View row = keepRow(c, skillIconView(c, ids, e.getKey(), 28), e.getKey(),
                    (m == 15 ? "mọi màu" : "chỉ hồn " + qMaskText(m)) + " · chạm để chọn màu", m == 15 ? Ui.TEXT : hnColor(topQ(m)), v -> {
                keepSkills.removeAll(ids);
                for (Integer id : ids) skillQ.remove(id);
                saveKeep();
            });
            row.setOnClickListener(v -> pickSkillQ(e.getKey(), ids));
            hnSkillBox.addView(row);
        }
        if (keepSkills.isEmpty()) hnSkillBox.addView(Ui.text(c, "Chưa chọn skill nào.", 12, Ui.OFF));
        paintToggle(hnSkillToggle, hnSkillBox, hnSkillOpen, byName.size(), "skill đang giữ", byName.keySet());
        List<String> soulNames = new ArrayList<>();
        for (Integer id : keepSouls) {
            JSONObject o = soulInfo.get(id);
            int q = o == null ? 0 : o.optInt("quality");
            soulNames.add(o == null ? "Hồn " + id : o.optString("name"));
            hnSoulBox.addView(keepRow(c, soulIconView(c, id, q, false, 32), o == null ? "Hồn " + id : o.optString("name"),
                    HN_Q_NAMES[q], hnColor(q), v -> { keepSouls.remove(id); saveKeep(); }));
        }
        if (keepSouls.isEmpty()) hnSoulBox.addView(Ui.text(c, "Chưa chọn hồn nào.", 12, Ui.OFF));
        paintToggle(hnSoulToggle, hnSoulBox, hnSoulOpen, keepSouls.size(), "hồn đang giữ", soulNames);
        refreshSoul();
    }

    private int qMask(int id) {
        Integer m = skillQ.get(id);
        return m == null ? 15 : m;
    }

    private static int topQ(int m) {
        for (int q = 3; q >= 0; q--) if ((m >> q & 1) != 0) return q;
        return 0;
    }

    private static String qMaskText(int m) {
        StringBuilder b = new StringBuilder();
        for (int q = 0; q < 4; q++) if ((m >> q & 1) != 0) b.append(b.length() > 0 ? ", " : "").append(HN_Q_NAMES[q]);
        return b.toString();
    }

    private String skillQText() {
        StringBuilder b = new StringBuilder();
        for (java.util.Map.Entry<Integer, Integer> e : skillQ.entrySet()) {
            if (e.getValue() == 15) continue;
            if (b.length() > 0) b.append(',');
            b.append(e.getKey()).append(':').append(e.getValue());
        }
        return b.toString();
    }

    private void parseSkillQ(String s) {
        for (String t : String.valueOf(s).split("[,;]")) {
            String[] p = t.trim().split(":");
            if (p.length != 2) continue;
            try {
                int m = Integer.parseInt(p[1].trim()) & 15;
                if (m != 0 && m != 15) skillQ.put(Integer.parseInt(p[0].trim()), m);
            } catch (NumberFormatException ignored) {}
        }
    }

    /** Chọn màu hồn mà skill hiếm này mới tính là hiếm (vd chỉ giữ khi hồn Lam / Tím, hồn Trắng / Lục vẫn ghép). */
    private void pickSkillQ(String name, List<Integer> ids) {
        int m0 = qMask(ids.get(0));
        boolean[] on = new boolean[4];
        for (int q = 0; q < 4; q++) on[q] = (m0 >> q & 1) != 0;
        android.app.AlertDialog ad = new android.app.AlertDialog.Builder(getContext())
                .setTitle("Giữ \"" + name + "\" khi hồn màu:")
                .setMultiChoiceItems(HN_Q_NAMES, on, (d, w, ch) -> on[w] = ch)
                .setPositiveButton("Lưu", (d, w) -> {
                    int m = 0;
                    for (int q = 0; q < 4; q++) if (on[q]) m |= 1 << q;
                    if (m == 0) { toast("Chọn ít nhất 1 màu (bỏ skill thì bấm ✕)"); return; }
                    for (Integer id : ids) { if (m == 15) skillQ.remove(id); else skillQ.put(id, m); }
                    saveKeep();
                })
                .setNegativeButton("Huỷ", null)
                .create();
        overlayIfFloating(ad);             // bảng nổi trên game (Game thật): hộp thoại thường không hiện được
        ad.show();
    }

    private View keepRow(Context c, View icon, String name, String sub, int color, View.OnClickListener remove) {
        LinearLayout r = Ui.row(c);
        r.setPadding(Ui.dp(c, 8), Ui.dp(c, 4), Ui.dp(c, 4), Ui.dp(c, 4));
        r.setBackground(Ui.round(c, Ui.FIELD, 8));
        LinearLayout.LayoutParams rl = new LinearLayout.LayoutParams(-1, -2);
        rl.bottomMargin = Ui.dp(c, 4);
        r.setLayoutParams(rl);
        r.addView(icon);
        TextView t = Ui.text(c, name, 14, color);
        r.addView(t, new LinearLayout.LayoutParams(0, -2, 1f));
        r.addView(Ui.text(c, sub, 11, Ui.DIM));
        TextView x = Ui.text(c, "  ✕  ", 16, Ui.BAD);
        x.setOnClickListener(remove);
        r.addView(x);
        return r;
    }

    private void saveKeep() {
        skillQ.keySet().retainAll(keepSkills);
        prefs.edit().putString("hn_skills", joinIds(keepSkills)).putString("hn_ids", joinIds(keepSouls))
                .putString("hn_skill_q", skillQText()).apply();
        refreshKeep();
        if (hnBag != null) loadSoulBag();              // lý do "Giữ" trong bộ sưu tập đổi theo
    }

    // ---- ô chọn có tìm kiếm ----
    private interface Pick { void on(JSONObject item); }

    /** Hộp thoại chọn: ô tìm (bỏ dấu) + danh sách; chạm để thêm, hộp vẫn mở để chọn tiếp. */
    private void pickDialog(String title, List<JSONObject> items, boolean souls, Pick pick) {
        Context c = getContext();
        if (items.isEmpty()) { toast("Đang tải danh mục, thử lại sau giây lát"); Py.call(this::setCatalog, "soul_catalog"); return; }
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(VERTICAL);
        int p = Ui.dp(c, 14);
        box.setPadding(p, p, p, p);
        box.setBackground(Ui.round(c, Ui.CARD, 14));
        TextView tt = Ui.text(c, title, 16, Ui.TEXT);
        tt.setTypeface(Typeface.DEFAULT_BOLD);
        tt.setPadding(0, 0, 0, Ui.dp(c, 8));
        box.addView(tt);
        EditText q = Ui.field(c, "🔍 Gõ tên hoặc mã (không cần dấu)", false);
        box.addView(q);
        List<JSONObject> shown = new ArrayList<>(items);
        android.widget.BaseAdapter ad = new android.widget.BaseAdapter() {
            @Override public int getCount() { return shown.size(); }
            @Override public JSONObject getItem(int i) { return shown.get(i); }
            @Override public long getItemId(int i) { return i; }
            @Override public View getView(int i, View v, android.view.ViewGroup parent) {
                JSONObject o = shown.get(i);
                LinearLayout r = Ui.row(c);
                r.setPadding(Ui.dp(c, 4), Ui.dp(c, 8), Ui.dp(c, 4), Ui.dp(c, 8));
                if (souls) r.addView(soulIconView(c, o.optInt("id"), o.optInt("quality"), false, 36));
                else r.addView(skillIconView(c, o.optJSONArray("ids"), o.optString("name"), 36));
                boolean on = souls ? keepSouls.contains(o.optInt("id")) : keepSkills.contains(o.optInt("id"));
                TextView n = Ui.text(c, (on ? "✓ " : "") + o.optString("name"), 15,
                        souls ? hnColor(o.optInt("quality")) : (on ? Ui.OK : Ui.TEXT));
                r.addView(n, new LinearLayout.LayoutParams(0, -2, 1f));
                r.addView(Ui.text(c, o.optString("hint"), 11, Ui.DIM));
                return r;
            }
        };
        android.widget.ListView lv = new android.widget.ListView(c);
        lv.setAdapter(ad);
        lv.setDivider(new android.graphics.drawable.ColorDrawable(Ui.LINE));
        lv.setDividerHeight(1);
        box.addView(lv, new LinearLayout.LayoutParams(-1, Ui.dp(c, 380), 1f));   // màn hình thấp thì danh sách co lại, nút Xong vẫn hiện
        q.addTextChangedListener(new android.text.TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int n) {}
            @Override public void onTextChanged(CharSequence s, int a, int b, int n) {}
            @Override public void afterTextChanged(android.text.Editable s) {
                String f = fold(s.toString());
                shown.clear();
                for (JSONObject o : items) {
                    if (f.isEmpty() || fold(o.optString("name")).contains(f) || o.optString("ids", o.optString("id")).contains(f))
                        shown.add(o);
                }
                ad.notifyDataSetChanged();
            }
        });
        lv.setOnItemClickListener((parent, v, i, id) -> { pick.on(shown.get(i)); ad.notifyDataSetChanged(); });
        Button close = Ui.button(c, "Xong", Ui.ACCENT);
        close.setLayoutParams(new LinearLayout.LayoutParams(-1, Ui.dp(c, 46)));
        box.addView(close);
        android.app.Dialog d = popup(box);
        close.setOnClickListener(v -> d.dismiss());
    }

    /** Đang nằm trong bảng nổi 📋 trên game (cửa sổ overlay) thì hộp thoại thường bật ở app phía sau game, người dùng
     *  không thấy (vd chọn skill / hồn giữ lại khi Lật hồn): cho hộp thoại thành cửa sổ overlay để nổi lên trên game. */
    boolean inOverlay() {
        View r = getRootView();
        android.view.ViewGroup.LayoutParams lp = r == null ? null : r.getLayoutParams();
        if (!(lp instanceof android.view.WindowManager.LayoutParams)) return false;
        int t = ((android.view.WindowManager.LayoutParams) lp).type;
        return t == (android.os.Build.VERSION.SDK_INT >= 26 ? android.view.WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : android.view.WindowManager.LayoutParams.TYPE_PHONE);
    }

    void overlayIfFloating(android.app.Dialog d) {
        if (!inOverlay() || d.getWindow() == null) return;
        d.getWindow().setType(android.os.Build.VERSION.SDK_INT >= 26
                ? android.view.WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                : android.view.WindowManager.LayoutParams.TYPE_PHONE);
    }

    /** Hộp thoại dài: phần setting (thẻ card) cuộn được, hàng nút ghim ở đáy nên màn hình nhỏ / xoay ngang vẫn bấm được. */
    private android.app.Dialog popup(LinearLayout card, View buttons) {
        Context c = getContext();
        LinearLayout outer = new LinearLayout(c);
        outer.setOrientation(LinearLayout.VERTICAL);
        outer.setBackground(card.getBackground());
        outer.setPadding(card.getPaddingLeft(), card.getPaddingTop(), card.getPaddingRight(), card.getPaddingBottom());
        card.setBackground(null);
        card.setPadding(0, 0, 0, 0);
        ScrollView sv = new ScrollView(c);
        sv.setScrollbarFadingEnabled(false);             // luôn hiện thanh cuộn để biết còn nội dung bên dưới
        sv.addView(card, new android.widget.FrameLayout.LayoutParams(-1, -2));
        outer.addView(sv, new LinearLayout.LayoutParams(-1, -2, 1f));   // cao quá màn hình thì chỉ phần này co lại
        outer.addView(buttons, new LinearLayout.LayoutParams(-1, -2));
        android.app.Dialog d = popup(outer);
        if (d.getWindow() != null)                       // mở bàn phím nhập số thì hộp co lại, nút không bị che
            d.getWindow().setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        return d;
    }

    private android.app.Dialog popup(View content) {
        android.app.Dialog d = new android.app.Dialog(getContext());
        d.requestWindowFeature(android.view.Window.FEATURE_NO_TITLE);
        d.setContentView(content);
        overlayIfFloating(d);
        d.show();
        if (d.getWindow() != null) {
            d.getWindow().setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(0));
            int w = (int) (getResources().getDisplayMetrics().widthPixels * 0.92f);
            d.getWindow().setLayout(w, android.view.ViewGroup.LayoutParams.WRAP_CONTENT);
        }
        return d;
    }

    /** Số hồn trong túi có từng skill (mã) — để ô chọn skill đưa skill đang có lên đầu. */
    private java.util.HashMap<Integer, Integer> bagSkillCount() {
        java.util.HashMap<Integer, Integer> m = new java.util.HashMap<>();
        JSONArray souls = hnBag == null ? null : hnBag.optJSONArray("souls");
        if (souls != null) for (int i = 0; i < souls.length(); i++) {
            JSONArray sk = souls.optJSONObject(i).optJSONArray("skills");
            if (sk != null) for (int k = 0; k < sk.length(); k++) {
                int id = sk.optJSONObject(k).optInt("id");
                m.put(id, (m.containsKey(id) ? m.get(id) : 0) + 1);
            }
        }
        return m;
    }

    private void pickSkill() {
        java.util.HashMap<Integer, Integer> inBag = bagSkillCount();
        List<JSONObject> have = new ArrayList<>(), rest = new ArrayList<>();
        for (JSONObject o : catSkills) {
            int n = 0;
            JSONArray ids = o.optJSONArray("ids");
            if (ids != null) for (int k = 0; k < ids.length(); k++) {
                Integer v = inBag.get(ids.optInt(k));
                if (v != null) n += v;
            }
            JSONObject it = new JSONObject();
            try {
                it.put("id", o.optInt("id")).put("name", o.optString("name")).put("ids", o.optJSONArray("ids"))
                        .put("hint", n > 0 ? "túi có " + n + " hồn" : "mã " + o.optInt("id"));
            } catch (Exception ignored) {}
            (n > 0 ? have : rest).add(it);
        }
        have.addAll(rest);
        pickDialog("Chọn skill hiếm cần giữ (skill có trong túi ở trên cùng)", have, false, it -> {
            JSONArray ids = it.optJSONArray("ids");
            boolean on = keepSkills.contains(it.optInt("id"));
            if (ids != null) for (int k = 0; k < ids.length(); k++) {
                if (on) keepSkills.remove(ids.optInt(k)); else keepSkills.add(ids.optInt(k));
            }
            toast((on ? "Bỏ giữ " : "Giữ ") + it.optString("name"));
            saveKeep();
        });
    }

    private void pickSoul() {
        List<JSONObject> items = new ArrayList<>();
        for (JSONObject o : catSouls) {
            JSONObject it = new JSONObject();
            try {
                it.put("id", o.optInt("id")).put("name", o.optString("name")).put("quality", o.optInt("quality"))
                        .put("hint", HN_Q_NAMES[Math.max(0, Math.min(3, o.optInt("quality")))]);
            } catch (Exception ignored) {}
            items.add(it);
        }
        pickDialog("Chọn hồn cần giữ", items, true, it -> {
            int id = it.optInt("id");
            boolean on = keepSouls.contains(id);
            if (on) keepSouls.remove(id); else keepSouls.add(id);
            toast((on ? "Bỏ giữ " : "Giữ ") + it.optString("name"));
            saveKeep();
        });
    }

    private void paintFilters() {
        int[] fq = {-1, 3, 2, 1, 0};
        for (int i = 0; i < 5; i++) paint(getContext(), hnFilterChips[i], fq[i] == hnFilter);
    }

    private JSONObject soulOpts() {
        JSONObject o = new JSONObject();
        try {
            JSONArray qs = new JSONArray();
            for (int q = 0; q < 4; q++) if (hnQ[q].isChecked()) qs.put(q);
            o.put("qualities", qs).put("max", hnMax.getText().toString())
                    .put("keep_skills", joinIds(keepSkills)).put("keep_ids", joinIds(keepSouls))
                    .put("skill_q", skillQText())
                    .put("full_slots", hnFull.isChecked()).put("auto_lock", hnAutoLock.isChecked());
        } catch (Exception ignored) {}
        return o;
    }

    private void saveSoulOpts() {
        prefs.edit().putString("hn_max", hnMax.getText().toString()).putBoolean("hn_full", hnFull.isChecked())
                .putBoolean("hn_autolock", hnAutoLock.isChecked()).apply();
    }

    private void onSoulLoad() {
        String u = lkUser.getText().toString().trim();
        String pw = lkPass.getText().toString();
        if (TextUtils.isEmpty(u) || TextUtils.isEmpty(pw)) { toast("Đăng nhập TS Legend trước"); return; }
        if (lkRunning) { toast("Đang lật ô bằng tài khoản này — dừng Lật ô trước"); return; }
        if (pbRunning) { toast("Đang chạy phó bản — dừng phó bản (📋 Daily) trước"); return; }
        if (ltkRunning) { toast("Đang chạy 2K — dừng bên 🗼 2K trước"); return; }
        if (partyRunning) { toast("Tab này đang ở 👥 Tổ đội — dừng bên đó trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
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
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (pbRunning) { toast("Đang chạy phó bản — dừng phó bản (📋 Daily) trước"); return; }
        if (ltkRunning) { toast("Đang chạy 2K — dừng bên 🗼 2K trước"); return; }
        if (partyRunning) { toast("Tab này đang ở 👥 Tổ đội — dừng bên đó trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
        saveSoulOpts();
        hnRunning = true;
        hnRounds = -1;
        refreshSoul();
        Py.call(x -> { if (!x.optBoolean("ok")) { hnRunning = false; toast(x.optString("error")); } pollSoul(); },
                "soul_start", tab, soulOpts().toString());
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
            // tải lại túi khi vừa đọc xong / vừa ghép xong / đang ghép thì vài lượt một lần
            if ("rút".equals(x.optString("mode"))) rounds = x.optInt("draws");
            boolean reload = (loaded && !hnLoaded) || (wasBusy && !hnRunning && !hnLoading && loaded)
                    || (hnRunning && rounds != hnRounds && ++hnPolls % 5 == 0);
            hnLoaded = loaded;
            hnRounds = rounds;
            hnMode = x.optString("mode");
            showSoulCoins(x.optJSONObject("coins"));
            showSoulRare(x.optJSONArray("rare"), x.optInt("rare_count"));
            if (hnDrawState != null) {
                String ds = "";
                if (hnRunning && "rút".equals(hnMode)) ds = "● Đang rút";
                if ("rút".equals(hnMode) && (x.optInt("draws") > 0 || hnRunning)) {
                    JSONObject cd = x.optJSONObject("coin_drop");
                    ds += (ds.isEmpty() ? "" : "\n") + "Đã rút " + x.optInt("draws") + " lượt  ·  " + x.optInt("souls_got") + " hồn"
                            + (cd == null ? "" : "  ·  xu rơi ra +" + cd.optInt("gold") + " vàng, +" + cd.optInt("rainbow") + " 7 màu");
                    if (!hnRunning && !x.optString("reason").isEmpty()) ds += "\nDừng vì: " + x.optString("reason");
                }
                if ("quay + ghép".equals(hnMode) && (hnRunning || x.optInt("cycles") > 0)) {
                    ds = (hnRunning ? "● Đang quay + ghép tự động, vòng " : "Quay + ghép: ") + x.optInt("cycles")
                            + "\nĐã quay " + x.optInt("draws") + " lượt  ·  " + x.optInt("souls_got") + " hồn  ·  ghép "
                            + x.optInt("rounds") + " lần";
                    if (!hnRunning && !x.optString("reason").isEmpty()) ds += "\nDừng vì: " + x.optString("reason");
                }
                hnDrawState.setText(ds);
                hnDrawState.setTextColor(hnRunning ? Ui.OK : Ui.DIM);
            }
            String st;
            if (hnLoading) st = "● Đang đăng nhập, đọc túi hồn…";
            else if (hnRunning && "rút".equals(hnMode)) st = "● Đang rút hồn (xem phần Rút hồn)";
            else if (hnRunning && "quay + ghép".equals(hnMode)) st = "● Đang quay + ghép tự động (xem phần Rút hồn)";
            else if (hnRunning) st = "● Đang ghép";
            else if (hnAlive) st = "● Đã kết nối";
            else st = loaded ? "● Mất kết nối" : "Chưa tải túi hồn";
            if ("ghép".equals(hnMode) || hnMode.isEmpty()) {
                if (rounds > 0 || hnRunning) st += "\nĐã ghép " + rounds + " lần  ·  lên phẩm " + x.optInt("up") + " lần";
                if (!x.optString("reason").isEmpty() && !hnRunning) st += "\nDừng vì: " + x.optString("reason");
            }
            if (!x.optString("error").isEmpty()) st += "\n❌ " + x.optString("error");
            hnState.setText(st);
            if (lgLogging && !hnLoading) legendLoginDone(hnAlive, x.optString("error"));
            else if (legend && hnAlive && !lgIn && !lgLogging) setLegendIn(true);
            refreshSoul();
            updateLegendState();
            if (reload) loadSoulBag();
        }, "soul_status", tab, hnNext);
    }

    private void paintCoin() {
        if (hnCoinGold == null) return;
        paint(getContext(), hnCoinGold, "gold".equals(hnCoin));
        paint(getContext(), hnCoinRainbow, "rainbow".equals(hnCoin));
    }

    private void showSoulCoins(JSONObject co) {
        if (hnCoins == null) return;
        if (co == null || !co.optBoolean("known")) {
            hnCoins.setText("🟡 Xu vàng: —   🌈 Xu 7 màu: —" + (hnAlive ? "" : "\n(bấm ⟳ Tải lại túi hồn để đọc số xu)"));
            hnCoins.setTextColor(Ui.DIM);
            return;
        }
        hnCoins.setText("🟡 Xu vàng: " + String.format(VI, "%,d", co.optInt("gold"))
                + "   🌈 Xu 7 màu: " + String.format(VI, "%,d", co.optInt("rainbow")));
        hnCoins.setTextColor(Ui.TEXT);
    }

    /** Khung vàng: hồn hiếm (nằm trong danh sách giữ) vừa ghép / rút ra, mới nhất trên cùng; toast khi có hồn mới. */
    private void showSoulRare(JSONArray r, int total) {
        if (hnRare == null || r == null) return;
        if (total == hnRareCount) return;
        boolean fresh = hnRareCount >= 0 && total > hnRareCount;
        hnRareCount = total;
        if (total == 0) { hnRare.setVisibility(GONE); return; }
        StringBuilder sb = new StringBuilder("🌟 HỒN HIẾM: " + total + " con");
        for (int i = r.length() - 1; i >= 0; i--) {
            JSONObject o = r.optJSONObject(i);
            if (o == null) continue;
            int q = Math.max(0, Math.min(3, o.optInt("quality")));
            sb.append("\n").append("rút".equals(o.optString("src")) ? "🎲 " : "⚗ ").append(o.optString("t")).append("  ")
                    .append(o.optString("name")).append(" [").append(HN_Q_NAMES[q]).append("]");
            JSONArray sk = o.optJSONArray("skills");
            if (sk != null && sk.length() > 0) {
                sb.append("  ·  ");
                for (int k = 0; k < sk.length(); k++) {
                    if (k > 0) sb.append(", ");
                    sb.append(sk.optJSONObject(k).optString("name")).append(" Lv").append(sk.optJSONObject(k).optInt("lv"));
                }
            }
            sb.append("\n      ↳ ").append(o.optString("reason"));
        }
        hnRare.setText(sb.toString());
        hnRare.setVisibility(VISIBLE);
        if (fresh) {
            JSONObject last = r.optJSONObject(r.length() - 1);
            toast("🌟 Ra hồn hiếm: " + (last == null ? "" : last.optString("name")) + "!");
        }
    }

    private void onSoulDraw(int n) {
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (pbRunning) { toast("Đang chạy phó bản — dừng phó bản (📋 Daily) trước"); return; }
        if (ltkRunning) { toast("Đang chạy 2K — dừng bên 🗼 2K trước"); return; }
        if (partyRunning) { toast("Tab này đang ở 👥 Tổ đội — dừng bên đó trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
        if (hnRunning) { toast("Đang ghép / rút — dừng trước"); return; }
        if (!hnAlive) { toast("Chưa kết nối — bấm ⟳ Tải lại túi hồn trước"); return; }
        prefs.edit().putString("hn_times", hnTimes.getText().toString()).apply();
        JSONObject o = soulOpts();
        try {
            o.put("coin", hnCoin).put("n", n).put("times", hnTimes.getText().toString());
        } catch (Exception ignored) {}
        hnRunning = true;
        hnMode = "rút";
        refreshSoul();
        Py.call(x -> { if (!x.optBoolean("ok")) { hnRunning = false; toast(x.optString("error")); } pollSoul(); },
                "soul_draw", tab, o.toString());
    }

    private void onSoulAuto() {
        if (lkRunning) { toast("Đang lật ô — dừng Lật ô trước"); return; }
        if (pbRunning) { toast("Đang chạy phó bản — dừng phó bản (📋 Daily) trước"); return; }
        if (ltkRunning) { toast("Đang chạy 2K — dừng bên 🗼 2K trước"); return; }
        if (partyRunning) { toast("Tab này đang ở 👥 Tổ đội — dừng bên đó trước"); return; }
        if (weekRunning) { toast("Đang đi PB tuần — dừng bên 📅 PB tuần trước"); return; }
        if (bossRunning) { toast("Đang đánh Boss / Ải — dừng bên 🎪 Hoạt động trước"); return; }
        if (hnRunning) { toast("Đang ghép / rút — dừng trước"); return; }
        if (!hnAlive) { toast("Chưa kết nối — bấm ⟳ Tải lại túi hồn trước"); return; }
        prefs.edit().putBoolean("hn_auto_gold", hnAutoGold.isChecked())
                .putBoolean("hn_auto_rainbow", hnAutoRainbow.isChecked()).apply();
        JSONObject o = soulOpts();
        try {
            JSONArray cs = new JSONArray();
            if (hnAutoGold.isChecked()) cs.put("gold");
            if (hnAutoRainbow.isChecked()) cs.put("rainbow");
            if (cs.length() == 0) { toast("Chọn ít nhất 1 loại xu"); return; }
            o.put("coins", cs);
        } catch (Exception ignored) {}
        hnRunning = true;
        hnMode = "quay + ghép";
        refreshSoul();
        Py.call(x -> { if (!x.optBoolean("ok")) { hnRunning = false; toast(x.optString("error")); } pollSoul(); },
                "soul_auto", tab, o.toString());
    }

    private void onSoulExport() {
        Py.call(x -> {
            if (!x.optBoolean("ok")) { toast("Không xuất được: " + x.optString("error")); return; }
            String name = x.optString("name"), text = x.optString("text");
            int ns = x.optInt("skills"), nh = x.optInt("souls"), np = x.optInt("protected");
            new Thread(() -> {
                String msg;
                try {
                    File tmp = new File(getContext().getCacheDir(), name);
                    try (OutputStream out = new FileOutputStream(tmp)) { out.write(text.getBytes(java.nio.charset.StandardCharsets.UTF_8)); }
                    msg = saveToDownloads(tmp.getAbsolutePath(), name) + " (" + ns + " skill, " + nh + " hồn, " + np + " hồn đánh dấu)";
                    tmp.delete();
                } catch (Exception e) {
                    msg = "Lỗi xuất: " + e.getMessage();
                }
                String m = msg;
                post(() -> toast(m));
            }, "soul-export").start();
        }, "soul_export", tab, soulOpts().toString());
    }

    private void onSoulImport() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        try {
            ((android.app.Activity) getContext()).startActivityForResult(i, REQ_SOUL_IMPORT);
        } catch (Exception e) {
            toast("Không mở được chọn file: " + e.getMessage());
        }
    }

    /** MainActivity gọi khi chọn xong file danh sách giữ. */
    void onSoulImportPicked(Uri uri) {
        new Thread(() -> {
            String text;
            try (InputStream in = getContext().getContentResolver().openInputStream(uri)) {
                java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream();
                copy(in, b);
                text = b.toString("UTF-8");
            } catch (Exception e) {
                String m = "Không đọc được file: " + e.getMessage();
                post(() -> toast(m));
                return;
            }
            String t = text;
            post(() -> Py.call(x -> {
                if (!x.optBoolean("ok")) { toast(x.optString("error")); return; }
                JSONArray sk = x.optJSONArray("keep_skills"), so = x.optJSONArray("keep_souls");
                int a = 0, b = 0;
                if (sk != null) for (int k = 0; k < sk.length(); k++) if (keepSkills.add(sk.optInt(k))) a++;
                if (so != null) for (int k = 0; k < so.length(); k++) if (keepSouls.add(so.optInt(k))) b++;
                JSONObject op = x.optJSONObject("options");
                if (op != null) {
                    JSONArray qs = op.optJSONArray("qualities");
                    if (qs != null) for (int q = 0; q < 4; q++) {
                        boolean on = false;
                        for (int k = 0; k < qs.length(); k++) on |= qs.optInt(k) == q;
                        hnQ[q].setChecked(on);
                    }
                    if (op.has("full_slots")) hnFull.setChecked(op.optBoolean("full_slots"));
                    if (op.has("auto_lock")) hnAutoLock.setChecked(op.optBoolean("auto_lock"));
                    if (op.has("skill_q")) parseSkillQ(op.optString("skill_q"));
                    saveSoulOpts();
                }
                saveKeep();
                toast("Đã nạp: +" + a + " skill, +" + b + " hồn, " + x.optInt("protected") + " hồn đánh dấu Hiếm");
                if (hnBag != null) loadSoulBag();
            }, "soul_import", tab, t));
        }, "soul-import").start();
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
    private android.widget.ImageView soulIconView(Context c, int id, int q, boolean dim, int sizeDp) {
        android.widget.ImageView iv = new android.widget.ImageView(c);
        setSoulIcon(iv, id, q, dim);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(c, sizeDp), Ui.dp(c, sizeDp));
        lp.rightMargin = Ui.dp(c, 10);
        iv.setLayoutParams(lp);
        return iv;
    }

    private void setSoulIcon(android.widget.ImageView iv, int id, int q, boolean dim) {
        Context c = iv.getContext();
        android.graphics.Bitmap b = soulIcon(id);
        iv.setImageBitmap(b);
        iv.setScaleType(android.widget.ImageView.ScaleType.FIT_CENTER);
        android.graphics.drawable.GradientDrawable g = Ui.round(c, 0xFF101216, 8);
        g.setStroke(Ui.dp(c, 2), hnColor(q));
        iv.setBackground(g);
        int p = Ui.dp(c, 3);
        iv.setPadding(p, p, p, p);
        iv.setAlpha(dim ? 0.3f : 1f);
    }

    /** Lọc theo ô tìm + phẩm chất, đổ vào ListView (hồn trong túi, hoặc Album 94 hồn). */
    private void showSoulBag() {
        List<JSONObject> rows = new ArrayList<>();
        if (hnBag == null) {
            hnHead.setText("Chưa có túi hồn — đăng nhập xong app tự tải, hoặc bấm ⟳.");
            hnHead.setTextColor(Ui.DIM);
            hnAdapter.set(rows);
            return;
        }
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
        String f = fold(hnSearch.getText().toString());
        JSONArray src = hnAlbum.isChecked() ? album : hnBag.optJSONArray("souls");
        if (src != null) for (int i = 0; i < src.length(); i++) {
            JSONObject o = src.optJSONObject(i);
            if (hnFilter >= 0 && o.optInt("quality") != hnFilter) continue;
            if (!f.isEmpty()) {
                StringBuilder hay = new StringBuilder(fold(o.optString("name")));
                JSONArray sk = o.optJSONArray("skills");
                if (sk != null) for (int k = 0; k < sk.length(); k++) hay.append(' ').append(fold(sk.optJSONObject(k).optString("name")));
                if (!hay.toString().contains(f)) continue;
            }
            rows.add(o);
        }
        hnAdapter.set(rows);
    }

    /** ListView bộ sưu tập: dòng gọn (hình, tên + sao, skill, nhãn), tái dùng view. */
    private final class SoulAdapter extends android.widget.BaseAdapter {
        private List<JSONObject> rows = new ArrayList<>();

        void set(List<JSONObject> r) { rows = r; notifyDataSetChanged(); }
        @Override public int getCount() { return rows.size(); }
        @Override public JSONObject getItem(int i) { return rows.get(i); }
        @Override public long getItemId(int i) { return i; }

        @Override public View getView(int i, View v, android.view.ViewGroup parent) {
            Context c = getContext();
            if (v == null) {
                LinearLayout row = Ui.row(c);
                row.setPadding(Ui.dp(c, 2), Ui.dp(c, 6), Ui.dp(c, 2), Ui.dp(c, 6));
                row.addView(soulIconView(c, 0, 0, false, 44));
                LinearLayout txt = new LinearLayout(c);
                txt.setOrientation(VERTICAL);
                TextView name = Ui.text(c, "", 15, Ui.TEXT);
                name.setTypeface(Typeface.DEFAULT_BOLD);
                name.setSingleLine(true);
                name.setEllipsize(TextUtils.TruncateAt.END);
                LinearLayout strip = Ui.row(c);          // tối đa 4 hình skill nhỏ + tên skill
                strip.setPadding(0, Ui.dp(c, 2), 0, Ui.dp(c, 2));
                for (int k = 0; k < 4; k++) {
                    android.widget.ImageView si = new android.widget.ImageView(c);
                    LinearLayout.LayoutParams sl = new LinearLayout.LayoutParams(Ui.dp(c, 22), Ui.dp(c, 22));
                    sl.rightMargin = Ui.dp(c, 3);
                    strip.addView(si, sl);
                }
                TextView sub = Ui.text(c, "", 12, Ui.TEXT);
                sub.setSingleLine(true);
                sub.setEllipsize(TextUtils.TruncateAt.END);
                sub.setPadding(Ui.dp(c, 3), 0, 0, 0);
                strip.addView(sub, new LinearLayout.LayoutParams(0, -2, 1f));
                TextView badge = Ui.text(c, "", 12, Ui.WARN);
                badge.setSingleLine(true);
                badge.setEllipsize(TextUtils.TruncateAt.END);
                txt.addView(name);
                txt.addView(strip);
                txt.addView(badge);
                row.addView(txt, new LinearLayout.LayoutParams(0, -2, 1f));
                v = row;
            }
            LinearLayout row = (LinearLayout) v;
            android.widget.ImageView icon = (android.widget.ImageView) row.getChildAt(0);
            LinearLayout txt = (LinearLayout) row.getChildAt(1);
            LinearLayout strip = (LinearLayout) txt.getChildAt(1);
            TextView name = (TextView) txt.getChildAt(0), sub = (TextView) strip.getChildAt(4), badge = (TextView) txt.getChildAt(2);
            JSONArray skl = o_skills(rows.get(i));
            for (int k = 0; k < 4; k++) {
                android.widget.ImageView si = (android.widget.ImageView) strip.getChildAt(k);
                JSONObject so = skl == null ? null : skl.optJSONObject(k);
                si.setVisibility(so == null ? GONE : VISIBLE);
                if (so != null) si.setImageBitmap(skillBitmap(so.optInt("id"), so.optString("name")));
            }
            JSONObject o = rows.get(i);
            int q = o.optInt("quality");
            if (!o.has("sn")) {                        // dòng Album
                int n = o.optInt("count");
                setSoulIcon(icon, o.optInt("id"), q, n == 0);
                name.setText(o.optString("name"));
                name.setTextColor(n > 0 ? hnColor(q) : Ui.OFF);
                sub.setText(n > 0 ? "Có " + n + " hồn" : "Chưa có");
                sub.setTextColor(n > 0 ? Ui.TEXT : Ui.OFF);
                badge.setVisibility(GONE);
                return row;
            }
            setSoulIcon(icon, o.optInt("id"), q, false);
            StringBuilder nm = new StringBuilder(o.optString("name"));
            int star = o.optInt("star");
            if (star > 0) { nm.append("  "); for (int k = 0; k < star; k++) nm.append('★'); }
            if (o.optInt("lv") > 1) nm.append("  +").append(o.optInt("lv"));
            name.setText(nm.toString());
            name.setTextColor(hnColor(q));
            JSONArray sk = o.optJSONArray("skills");
            StringBuilder ks = new StringBuilder();
            if (sk != null) for (int k = 0; k < sk.length(); k++) {
                if (k > 0) ks.append(" · ");
                ks.append(sk.optJSONObject(k).optString("name"));
            }
            sub.setText(ks.length() == 0 ? "không skill" : ks);
            sub.setTextColor(Ui.TEXT);
            String b = soulBadges(o);
            badge.setText(b);
            badge.setVisibility(b.isEmpty() ? GONE : VISIBLE);
            return row;
        }
    }

    private static JSONArray o_skills(JSONObject o) { return o.has("sn") ? o.optJSONArray("skills") : null; }

    // ---- hình skill: assets/skill_icons/<mã>.png; skill không có hình thì vẽ ô chữ cái ----
    private final java.util.HashMap<Integer, android.graphics.Bitmap> skIcons = new java.util.HashMap<>();
    private static final int[] SK_FALLBACK = {0xFF6B5B3E, 0xFF2E5E8C, 0xFF8C3B2E, 0xFF3E7A4A, 0xFF5E4A8C, 0xFF7A6A2E};

    private boolean hasSkillIcon(int id) {
        try (InputStream in = getContext().getAssets().open("skill_icons/" + id + ".png")) { return true; }
        catch (Exception e) { return false; }
    }

    private android.graphics.Bitmap skillBitmap(int id, String name) {
        if (skIcons.containsKey(id)) return skIcons.get(id);
        android.graphics.Bitmap b = null;
        try (InputStream in = getContext().getAssets().open("skill_icons/" + id + ".png")) {
            b = android.graphics.BitmapFactory.decodeStream(in);
        } catch (Exception ignored) {}
        if (b == null) {                               // không có hình trong game: ô màu + chữ cái đầu
            b = android.graphics.Bitmap.createBitmap(64, 64, android.graphics.Bitmap.Config.ARGB_8888);
            android.graphics.Canvas cv = new android.graphics.Canvas(b);
            android.graphics.Paint pt = new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);
            pt.setColor(SK_FALLBACK[Math.abs(id) % SK_FALLBACK.length]);
            cv.drawRoundRect(new android.graphics.RectF(2, 2, 62, 62), 12, 12, pt);
            pt.setColor(0xFFFFFFFF);
            pt.setTextSize(34);
            pt.setTypeface(Typeface.DEFAULT_BOLD);
            pt.setTextAlign(android.graphics.Paint.Align.CENTER);
            String t = name == null || name.trim().isEmpty() ? "?" : name.trim().substring(0, 1).toUpperCase(VI);
            cv.drawText(t, 32, 32 - (pt.descent() + pt.ascent()) / 2, pt);
        }
        skIcons.put(id, b);
        return b;
    }

    /** Hình skill; nhiều mã cùng tên thì lấy mã đầu tiên có hình. */
    private android.widget.ImageView skillIconView(Context c, JSONArray ids, String name, int sizeDp) {
        int id = ids == null || ids.length() == 0 ? 0 : ids.optInt(0);
        if (ids != null) for (int k = 0; k < ids.length(); k++) if (hasSkillIcon(ids.optInt(k))) { id = ids.optInt(k); break; }
        return skillIconView(c, id, name, sizeDp);
    }

    private android.widget.ImageView skillIconView(Context c, List<Integer> ids, String name, int sizeDp) {
        return skillIconView(c, new JSONArray(ids), name, sizeDp);
    }

    private android.widget.ImageView skillIconView(Context c, int id, String name, int sizeDp) {
        android.widget.ImageView iv = new android.widget.ImageView(c);
        iv.setImageBitmap(skillBitmap(id, name));
        iv.setScaleType(android.widget.ImageView.ScaleType.FIT_CENTER);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(c, sizeDp), Ui.dp(c, sizeDp));
        lp.rightMargin = Ui.dp(c, 8);
        iv.setLayoutParams(lp);
        return iv;
    }

    private static String soulBadges(JSONObject s) {
        StringBuilder b = new StringBuilder();
        if (s.optBoolean("protected")) b.append("⭐ Hiếm  ");
        if (s.optBoolean("locked")) b.append("🔒 Khoá  ");
        if (s.optInt("equip") != 0) b.append("🛡 Đang mang  ");
        String keep = s.optString("keep");
        if (!keep.isEmpty() && !s.optBoolean("protected") && !s.optBoolean("locked") && s.optInt("equip") == 0)
            b.append("Giữ: ").append(keep);
        return b.toString().trim();
    }

    /** Popup chi tiết hồn: hình lớn, phẩm, hệ, sao, skill, 6 chỉ số + các nút Hiếm / Khoá / Giữ. */
    private void showSoulInfo(JSONObject s) {
        Context c = getContext();
        int q = s.optInt("quality");
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(VERTICAL);
        int p = Ui.dp(c, 16);
        box.setPadding(p, p, p, p);
        android.graphics.drawable.GradientDrawable bg = Ui.round(c, Ui.CARD, 16);
        bg.setStroke(Ui.dp(c, 2), hnColor(q));
        box.setBackground(bg);

        LinearLayout top = Ui.row(c);
        top.addView(soulIconView(c, s.optInt("id"), q, false, 88));
        LinearLayout tt = new LinearLayout(c);
        tt.setOrientation(VERTICAL);
        TextView nm = Ui.text(c, s.optString("name"), 20, hnColor(q));
        nm.setTypeface(Typeface.DEFAULT_BOLD);
        tt.addView(nm);
        StringBuilder l2 = new StringBuilder(HN_Q_NAMES[Math.max(0, Math.min(3, q))]);
        String el = elemName(s.optInt("elem"));
        if (!el.isEmpty()) l2.append("  ·  Hệ ").append(el);
        l2.append("  ·  Cấp ").append(s.optInt("lv", 1));
        tt.addView(Ui.text(c, l2.toString(), 13, Ui.TEXT));
        int star = s.optInt("star");
        StringBuilder st = new StringBuilder();
        for (int k = 0; k < 5; k++) st.append(k < star ? '★' : '☆');
        tt.addView(Ui.text(c, st.toString(), 15, Ui.WARN));
        String b = soulBadges(s);
        if (!b.isEmpty()) tt.addView(Ui.text(c, b, 12, Ui.WARN));
        top.addView(tt, new LinearLayout.LayoutParams(0, -2, 1f));
        box.addView(top);

        TextView h1 = Ui.text(c, "Skill", 14, Ui.TEXT);
        h1.setTypeface(Typeface.DEFAULT_BOLD);
        h1.setPadding(0, Ui.dp(c, 12), 0, Ui.dp(c, 4));
        box.addView(h1);
        JSONArray sk = s.optJSONArray("skills");
        if (sk == null || sk.length() == 0) box.addView(Ui.text(c, "Không có skill", 13, Ui.DIM));
        else for (int k = 0; k < sk.length(); k++) {
            JSONObject o = sk.optJSONObject(k);
            boolean kept = keepSkills.contains(o.optInt("id"));
            LinearLayout sr = Ui.row(c);
            sr.setPadding(0, Ui.dp(c, 3), 0, Ui.dp(c, 3));
            sr.addView(skillIconView(c, o.optInt("id"), o.optString("name"), 34));
            LinearLayout st2 = new LinearLayout(c);
            st2.setOrientation(VERTICAL);
            TextView sn1 = Ui.text(c, (kept ? "✦ " : "") + o.optString("name") + "  Lv" + o.optInt("lv"), 15, kept ? Ui.OK : Ui.TEXT);
            sn1.setTypeface(Typeface.DEFAULT_BOLD);
            st2.addView(sn1);
            st2.addView(Ui.text(c, "mã " + o.optInt("id") + (kept ? "  ·  đang giữ" : ""), 11, Ui.DIM));
            sr.addView(st2, new LinearLayout.LayoutParams(0, -2, 1f));
            box.addView(sr);
        }

        TextView h2 = Ui.text(c, "Chỉ số  (gốc + thêm = tổng)", 14, Ui.TEXT);
        h2.setTypeface(Typeface.DEFAULT_BOLD);
        h2.setPadding(0, Ui.dp(c, 12), 0, Ui.dp(c, 4));
        box.addView(h2);
        JSONArray base = s.optJSONArray("base"), now = s.optJSONArray("now");
        for (int k = 0; k < HN_STATS.length; k++) {
            int a = base == null ? 0 : base.optInt(k), d = now == null ? 0 : now.optInt(k);
            LinearLayout r = Ui.row(c);
            r.addView(Ui.text(c, HN_STATS[k], 13, Ui.DIM), new LinearLayout.LayoutParams(0, -2, 1f));
            TextView v = Ui.text(c, a + " + " + d + " = " + (a + d), 14, Ui.TEXT);
            v.setTypeface(Typeface.MONOSPACE);
            r.addView(v);
            box.addView(r);
        }

        TextView h3 = Ui.text(c, "Thao tác", 14, Ui.TEXT);
        h3.setTypeface(Typeface.DEFAULT_BOLD);
        h3.setPadding(0, Ui.dp(c, 12), 0, Ui.dp(c, 4));
        box.addView(h3);
        ScrollView sv = new ScrollView(c);
        sv.addView(box);
        String sn = s.optString("sn");
        boolean prot = s.optBoolean("protected"), locked = s.optBoolean("locked");
        android.app.Dialog[] dlg = new android.app.Dialog[1];
        LinearLayout r1 = Ui.row(c);
        Button bProt = Ui.button(c, prot ? "Bỏ Hiếm" : "⭐ Đánh dấu Hiếm", prot ? Ui.FIELD : Ui.WARN);
        bProt.setOnClickListener(v -> Py.call(x -> { toast(prot ? "Đã bỏ Hiếm" : "Đã đánh dấu Hiếm — không đem ghép");
            dlg[0].dismiss(); loadSoulBag(); }, "soul_protect", tab, sn, prot ? "false" : "true"));
        Button bLock = Ui.button(c, locked ? "🔓 Mở khoá" : "🔒 Khoá trong game", locked ? Ui.FIELD : Ui.ACCENT);
        bLock.setEnabled(hnAlive);
        bLock.setAlpha(hnAlive ? 1f : 0.4f);
        bLock.setOnClickListener(v -> Py.call(x -> {
            toast(x.optBoolean("ok") ? (locked ? "Đã mở khoá" : "Đã khoá trong game") : x.optString("error"));
            dlg[0].dismiss(); loadSoulBag(); }, "soul_lock", tab, sn, locked ? "false" : "true"));
        r1.addView(bProt);
        r1.addView(bLock);
        box.addView(r1);
        if (sk != null) for (int k = 0; k < sk.length(); k++) {
            JSONObject o = sk.optJSONObject(k);
            int id = o.optInt("id");
            boolean kept = keepSkills.contains(id);
            Button bk = Ui.button(c, (kept ? "Bỏ giữ skill " : "✦ Giữ mọi hồn có skill ") + o.optString("name"), Ui.FIELD);
            bk.setLayoutParams(new LinearLayout.LayoutParams(-1, Ui.dp(c, 44)));
            bk.setOnClickListener(v -> {
                // cùng tên = cùng skill: thêm/bỏ mọi mã cùng tên
                String n = o.optString("name");
                List<Integer> ids = new ArrayList<>();
                for (java.util.Map.Entry<Integer, String> e : skillNames.entrySet()) if (e.getValue().equals(n)) ids.add(e.getKey());
                if (ids.isEmpty()) ids.add(id);
                if (kept) keepSkills.removeAll(ids); else keepSkills.addAll(ids);
                toast((kept ? "Bỏ giữ " : "Giữ ") + n);
                saveKeep();
                dlg[0].dismiss();
            });
            box.addView(bk);
        }
        int sid = s.optInt("id");
        boolean keptSoul = keepSouls.contains(sid);
        Button bs = Ui.button(c, (keptSoul ? "Bỏ giữ mọi hồn " : "Giữ mọi hồn ") + s.optString("name"), Ui.FIELD);
        bs.setLayoutParams(new LinearLayout.LayoutParams(-1, Ui.dp(c, 44)));
        bs.setOnClickListener(v -> {
            if (keptSoul) keepSouls.remove(sid); else keepSouls.add(sid);
            saveKeep();
            dlg[0].dismiss();
        });
        box.addView(bs);
        Button close = Ui.button(c, "Đóng", Ui.ACCENT);
        close.setLayoutParams(new LinearLayout.LayoutParams(-1, Ui.dp(c, 46)));
        box.addView(close);
        dlg[0] = popup(sv);
        close.setOnClickListener(v -> dlg[0].dismiss());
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
        for (View v : new View[]{hnMax, hnFull, hnAutoLock}) v.setEnabled(!hnRunning);
        for (CheckBox q : hnQ) q.setEnabled(!hnRunning);
        hnSkillBox.setAlpha(hnRunning ? 0.5f : 1f);
        hnSoulBox.setAlpha(hnRunning ? 0.5f : 1f);
        if (hnDraw1 != null) {
            boolean can = !busy && hnAlive;
            for (Button b : new Button[]{hnDraw1, hnDraw10}) { b.setEnabled(can); b.setAlpha(can ? 1f : 0.4f); }
            boolean drawing = hnRunning && "rút".equals(hnMode);
            hnDrawStop.setEnabled(drawing);
            hnDrawStop.setAlpha(drawing ? 1f : 0.4f);
            hnTimes.setEnabled(!hnRunning);
        }
    }

    /** TS Legend: chấm màu trên tab + giữ dịch vụ nền khi đang lật ô / ghép hồn / còn kết nối. */
    private void updateLegendState() {
        if (!legend) return;
        updateLegendHead();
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
        }, "realm_party_status");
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

    // ---------- 🌾 đi farm quái (realm/farm.py) ----------
    private static final String FARM_PREFIX = "lo_farm_";
    private static final long SKILL_NORMAL = 10000;
    private LinearLayout fmCard;
    private Spinner fmMap, fmSpot;
    private EditText fmHpC, fmSpC, fmHpP, fmSpP, fmFill;
    private CheckBox fmStopEmpty, fmStill;
    private Button fmGo, fmStop;
    private TextView fmLine, fmInfo;
    /** Map -> số bãi quái (từ ``farm_maps``); null = chưa tải. */
    private java.util.Map<Long, Integer> fmSpots;
    private long fmLast;
    /** Skill đi farm của từng pet (mang theo): mã pet -> ô chọn. */
    private LinearLayout fmPetBox;
    private final java.util.LinkedHashMap<Long, Spinner> fmPetSk = new java.util.LinkedHashMap<>();
    private String fmPetSig = "";

    private LinearLayout buildFarm(Context c) {
        fmCard = Ui.card(c, "Đi farm quái");
        fmCard.addView(label(c, "Bản đồ (xếp theo cấp quái)"));
        fmMap = spinner(c);
        fmSpot = spinner(c);
        setItems(fmMap, new long[]{0}, new String[]{"(đang tải danh sách bản đồ)"}, 0);
        fmMap.setTag(null);                               // chưa có danh sách thật: giữ lựa chọn đã lưu
        fmCard.addView(fmMap, spLp(c));
        fmCard.addView(label(c, "Bãi quái"));
        fmCard.addView(fmSpot, spLp(c));
        fillFarmSpots(0, 0);
        fmSpot.setTag(null);
        fmMap.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(android.widget.AdapterView<?> p, View v, int pos, long id) {
                if (fmSpots == null || farmMap() == fmLast) return;
                fmLast = farmMap();                       // đổi bản đồ: số bãi của bản đồ cũ không còn nghĩa
                fillFarmSpots(fmLast, 0);
            }
            @Override public void onNothingSelected(android.widget.AdapterView<?> p) {}
        });
        fmStill = Ui.check(c, "Tới bãi thì đứng yên, không chạy vòng tìm quái", false);
        fmCard.addView(fmStill);
        fmCard.addView(Ui.text(c, "Chọn \"Chỗ đang đứng\" thì bot luôn đứng yên một chỗ, chờ quái tới.", 12, Ui.DIM));
        fmHpC = Ui.number(c, "0 = không ăn", "50");
        fmSpC = Ui.number(c, "0 = không ăn", "20");
        fmHpP = Ui.number(c, "0 = không ăn", "50");
        fmSpP = Ui.number(c, "0 = không ăn", "20");
        fmFill = Ui.number(c, "90", "90");
        fmCard.addView(pairFields(c, "Nhân vật: máu dưới % thì ăn", fmHpC, "Nhân vật: mana dưới %", fmSpC));
        fmCard.addView(pairFields(c, "Pet: máu dưới % thì ăn", fmHpP, "Pet: mana dưới %", fmSpP));
        fmCard.addView(label(c, "Ăn tới bao nhiêu %"));
        fmCard.addView(fmFill);
        fmCard.addView(Ui.text(c, "Ăn giữa hai trận, 0 = không ăn. Mức của pet tính cho cả võ tướng phụ. "
                + "Ba Đậu Yêu còn hạn thì server tự đầy sau mỗi trận nên bot không ăn thuốc; hết hạn thì ăn theo setup này.",
                12, Ui.DIM));
        fmStopEmpty = Ui.check(c, "Hết thuốc máu thì dừng", true);
        fmCard.addView(fmStopEmpty);
        loFarm = new LoadoutBox(c, fmCard, "Pet và skill đi farm", FARM_PREFIX);
        TextView ph = Ui.text(c, "Skill đánh của từng pet", 14, Ui.TEXT);
        ph.setTypeface(Typeface.DEFAULT_BOLD);
        ph.setPadding(0, Ui.dp(c, 6), 0, Ui.dp(c, 2));
        fmCard.addView(ph);
        LinearLayout r0 = Ui.row(c);
        Button all = Ui.button(c, "Tất cả pet dùng Đấu Vật", Ui.FIELD);
        all.setOnClickListener(v -> { for (Spinner sp : fmPetSk.values()) sp.setSelection(1); });
        r0.addView(all);
        fmCard.addView(r0);
        fmPetBox = new LinearLayout(c);
        fmPetBox.setOrientation(LinearLayout.VERTICAL);
        fmPetBox.addView(Ui.text(c, "Đăng nhập để thấy danh sách pet", 12, Ui.DIM));
        fmCard.addView(fmPetBox);
        LinearLayout r = Ui.row(c);
        fmGo = Ui.button(c, "🌾  Đi farm", Ui.OK);
        fmStop = Ui.button(c, "■  Dừng", Ui.BAD);
        fmGo.setOnClickListener(v -> onFarmClick());
        fmStop.setOnClickListener(v -> Py.call(x -> poll(), "stop", tab));
        r.addView(fmGo);
        r.addView(fmStop);
        fmCard.addView(r);
        int gap = Ui.dp(c, 6);
        fmLine = Ui.text(c, "", 15, Ui.TEXT);
        fmLine.setTypeface(Typeface.DEFAULT_BOLD);
        fmInfo = Ui.text(c, "", 13, Ui.TEXT);
        for (TextView t : new TextView[]{fmLine, fmInfo}) {
            t.setBackground(Ui.round(c, Ui.FIELD, 8));
            t.setPadding(gap + gap, gap, gap, gap);
            t.setVisibility(GONE);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
            lp.topMargin = gap;
            fmCard.addView(t, lp);
        }
        return fmCard;
    }

    /** Mỗi pet mang theo một ô chọn skill, dùng khi nó ra trận lẫn khi làm võ tướng phụ. */
    private void applyFarmPets(JSONObject lo) {
        JSONArray pets = lo == null ? null : lo.optJSONArray("pets");
        if (pets == null || pets.length() == 0 || pets.toString().equals(fmPetSig)) return;
        fmPetSig = pets.toString();
        Context c = getContext();
        java.util.Map<Long, Long> keep = new java.util.HashMap<>();
        for (java.util.Map.Entry<Long, Spinner> e : fmPetSk.entrySet()) keep.put(e.getKey(), selectedId(e.getValue()));
        fmPetBox.removeAllViews();
        fmPetSk.clear();
        for (int i = 0; i < pets.length(); i++) {
            JSONObject p = pets.optJSONObject(i);
            if (p == null) continue;
            long pid = p.optLong("id");
            Long sel = keep.get(pid);                     // chưa chọn cho farm thì lấy skill ở mục Skill võ tướng
            if (sel == null) sel = prefs.getLong("fm_petsk_" + pid, prefs.getLong("petsk_" + pid, 0));
            Spinner sp = spinner(c);
            fillSkills(sp, p.optJSONArray("skills"), true, "Tự động", sel, true);
            fmPetBox.addView(label(c, p.optString("name")));
            fmPetBox.addView(sp, spLp(c));
            fmPetSk.put(pid, sp);
        }
    }

    private JSONObject farmPetSkills() throws org.json.JSONException {
        JSONObject o = new JSONObject();
        for (java.util.Map.Entry<Long, Spinner> e : fmPetSk.entrySet())
            if (selectedId(e.getValue()) != 0) o.put(String.valueOf(e.getKey()), selectedId(e.getValue()));
        return o;
    }

    /** Chưa tải được danh sách bản đồ thì lấy lựa chọn đã lưu. */
    private long farmMap() { return fmMap.getTag() == null ? prefs.getLong("fm_map", 0) : selectedId(fmMap); }

    private long farmSpot() { return fmSpot.getTag() == null ? prefs.getLong("fm_spot", 0) : selectedId(fmSpot); }

    private void fillFarmSpots(long map, long selected) {
        Integer cnt = fmSpots == null ? null : fmSpots.get(map);
        int n = cnt == null ? 0 : cnt;
        long[] ids = new long[n + 1];
        String[] labels = new String[n + 1];
        labels[0] = n == 0 ? "Quanh chỗ đang đứng" : "Tự chọn (hết quái thì đổi bãi)";
        for (int i = 1; i <= n; i++) {
            ids[i] = i;
            labels[i] = "Bãi " + i;
        }
        setItems(fmSpot, ids, labels, selected);
        fmSpot.setEnabled(n > 0);
        fmSpot.setAlpha(n > 0 ? 1f : 0.5f);
    }

    private void loadFarmMaps() {
        if (fmSpots != null) return;
        Py.call(r -> {
            JSONArray maps = r.optJSONArray("maps");
            if (!r.optBoolean("ok") || maps == null) { toast(r.optString("error")); return; }
            int n = maps.length();
            long keepMap = farmMap(), keepSpot = farmSpot();
            long[] ids = new long[n + 1];
            String[] labels = new String[n + 1];
            labels[0] = "Chỗ đang đứng";
            java.util.Map<Long, Integer> cnt = new java.util.HashMap<>();
            for (int i = 0; i < n; i++) {
                JSONObject m = maps.optJSONObject(i);
                int lo = m.optInt("lo"), hi = m.optInt("hi");
                ids[i + 1] = m.optLong("id");
                cnt.put(ids[i + 1], m.optInt("spots"));
                String nm = m.optString("name").replaceAll("\\s+\\d+(-\\d+)?$", "");       // tên đã kèm cấp ở cuối
                labels[i + 1] = (lo > 0 ? "Cấp " + lo + (hi > lo ? "-" + hi : "") + " · " : "") + nm
                        + (m.optBoolean("soul") ? "  (quái mạnh)" : "");
            }
            fmSpots = cnt;
            fmLast = cnt.containsKey(keepMap) ? keepMap : 0;
            setItems(fmMap, ids, labels, keepMap);
            fillFarmSpots(fmLast, keepSpot);
        }, "farm_maps");
    }

    private void onFarmClick() {
        saveChoices();
        JSONArray feats = new JSONArray();
        feats.put("farm");
        Py.call(r -> { if (!r.optBoolean("ok")) toast(r.optString("error")); poll(); },
                "run", tab, feats.toString(), buildOpts().toString());
    }

    /** Dòng trạng thái: đang làm gì, mấy trận, thuốc còn, hạn Ba Đậu Yêu. */
    private void applyFarm(JSONObject f) {
        fmLine.setVisibility(f == null || !f.has("state") ? GONE : VISIBLE);
        fmInfo.setVisibility(f == null ? GONE : VISIBLE);
        if (f == null) return;
        boolean run = f.optBoolean("running");
        fmLine.setText(f.optString("state"));
        fmLine.setTextColor(run ? Ui.OK : Ui.TEXT);
        StringBuilder sb = new StringBuilder();
        if (f.has("state")) {
            if (!f.optString("map_name").isEmpty()) sb.append(f.optString("map_name"));
            if (f.optInt("spot") > 0) sb.append(" · bãi ").append(f.optInt("spot"));
            if (sb.length() > 0) sb.append('\n');
            sb.append(f.optInt("fights")).append(" trận · ").append(f.optInt("minutes")).append(" phút");
            if (f.optInt("kicks") > 0) sb.append(" · về thành ").append(f.optInt("kicks")).append(" lần");
            JSONObject p = f.optJSONObject("potions");
            if (p != null) sb.append("\nThuốc trong túi: ").append(n(p.optLong("hp"))).append(" máu · ")
                    .append(n(p.optLong("sp"))).append(" mana");
            sb.append('\n');
        }
        if (!f.optString("start_hp").isEmpty())
            sb.append("Đầu trận gần nhất (máu/mana): ").append(f.optString("start_hp")).append('\n');
        String bd = f.optString("ba_dau");
        if (bd.isEmpty()) sb.append("Ba Đậu Yêu: không có hoặc đã hết hạn, ăn thuốc theo setup");
        else sb.append("Ba Đậu Yêu còn ").append(bd).append(f.optBoolean("ba_dau_soon") ? ", sắp hết hạn!" : "")
                .append(f.optInt("unfilled") > 0 ? " (nhưng có con không được đầy máu/mana, con đó vẫn ăn thuốc)" : " (không cần ăn thuốc)");
        fmInfo.setText(sb.toString());
    }

    // ---------- đội hình theo chế độ (Boss TG / 40 NPC / Nhị Kiều / Farm) ----------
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

        /** Boss TG lưu khoá mới: bản cũ còn giữ ngầm lựa chọn từ lúc ô này bị ẩn, không được tự sống lại. */
        final String charKey;

        /** ``withSkills`` false (Boss TG): chỉ chọn skill đánh của nhân vật, pet tự đánh skill mạnh nhất. */
        LoadoutBox(Context c, LinearLayout box, String title, String prefix, boolean withSkills) {
            this.prefix = prefix;
            this.withSkills = withSkills;
            this.charKey = withSkills ? "char_skill" : "char_atk";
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
            box.addView(label(c, "Skill đánh mặc định của nhân vật"));
            box.addView(charSkill, spLp(c));
            if (withSkills && !farm()) {
                box.addView(label(c, "Skill đánh của pet"));
                box.addView(petSkill, spLp(c));
            }
            box.addView(label(c, "Buff của nhân vật"));
            box.addView(pair(c, charBuff, charBuffTgt));
            box.addView(label(c, "Buff của pet"));
            box.addView(pair(c, petBuff, petBuffTgt));
            for (int i = 0; i < partyPets.length; i++) partyPets[i] = spinner(c);
            if (withSkills && !farm()) {
                box.addView(label(c, "Võ tướng xuất chiến khi đi party (theo thứ tự)"));
                for (Spinner sp : partyPets) box.addView(sp, spLp(c));
                box.addView(Ui.text(c, "Đi party mỗi người chỉ ra vài con (10 ô trừ số người): pet ra trận + các con chọn ở đây.",
                        12, Ui.DIM));
            }
            box.addView(Ui.text(c, withSkills
                    ? "Thiếu SP / chưa học thì bot tự đánh. Hồi sinh, giải khống chế, giải buff địch luôn ưu tiên trước."
                    : "Nhân vật đánh skill đã chọn; để Tự động hoặc thiếu SP thì bot chọn skill mạnh nhất. Pet tự đánh. Ưu tiên giải Đẩu Chuyển, hồi sinh, giải khống chế, giải buff boss; SP dưới 30% thì hồi SP. Hồi đầy trước mỗi trận, hết thuốc thì dừng.", 12, Ui.DIM));
            String[] tg = {"lên Pet", "lên Nhân vật"};
            setItems(charBuffTgt, new long[]{1, 2}, tg, prefs.getLong(prefix + "char_buff_tgt", 1));
            setItems(petBuffTgt, new long[]{1, 2}, tg, prefs.getLong(prefix + "pet_buff_tgt", 1));
            pet.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
                @Override public void onItemSelected(android.widget.AdapterView<?> p, View v, int pos, long id) { fillPetSkills(); }
                @Override public void onNothingSelected(android.widget.AdapterView<?> p) {}
            });
            enable(false);
        }

        /** Đi farm: có thêm "Đấu Vật", skill từng pet chọn riêng ở dưới, không có danh sách võ tướng khi đi party. */
        private boolean farm() { return FARM_PREFIX.equals(prefix); }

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
            fillSkills(petSkill, sk, true, "Tự động", keepSkill, false);
            fillSkills(petBuff, sk, false, "Không buff", keepBuff, false);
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
            long keepCS = keep(charSkill, charKey);
            long keepCB = keep(charBuff, "char_buff");
            fillSkills(charSkill, withSkills ? cs : damageOnly(cs), true, "Tự động", keepCS, farm());
            fillSkills(charBuff, cs, false, "Không buff", keepCB, false);
            fillPetSkills();
            enable(cs != null && cs.length() > 0);
        }

        void save(SharedPreferences.Editor e) {
            if (pet.getTag() != null) {
                e.putLong(prefix + "pet", selectedId(pet)).putLong(prefix + charKey, selectedId(charSkill))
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
                    .put("char_skill", keep(charSkill, charKey))
                    .put("pet_skill", withSkills && !farm() ? keep(petSkill, "pet_skill") : 0)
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

    /** Boss TG: bước đánh chỉ nhận skill gây dame, skill khống chế bot tự lo. */
    private static JSONArray damageOnly(JSONArray skills) {
        JSONArray out = new JSONArray();
        if (skills != null) for (int i = 0; i < skills.length(); i++) {
            JSONObject k = skills.optJSONObject(i);
            if (k != null && k.optInt("cat") != 3) out.put(k);
        }
        return out;
    }

    private void fillSkills(Spinner sp, JSONArray skills, boolean attack, String none, long selected, boolean normal) {
        List<Long> ids = new ArrayList<>();
        List<String> labels = new ArrayList<>();
        ids.add(0L);
        labels.add(none);
        if (normal) {
            ids.add(SKILL_NORMAL);
            labels.add("Đấu Vật (đánh thường)  (0 SP)");
        }
        if (skills != null) for (int i = 0; i < skills.length(); i++) {
            JSONObject k = skills.optJSONObject(i);
            if (k == null || normal && k.optLong("id") == SKILL_NORMAL) continue;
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
        fmHpC.setText(prefs.getString("fm_hp_char", "50"));
        fmSpC.setText(prefs.getString("fm_sp_char", "20"));
        fmHpP.setText(prefs.getString("fm_hp_pet", "50"));
        fmSpP.setText(prefs.getString("fm_sp_pet", "20"));
        fmFill.setText(prefs.getString("fm_fill", "90"));
        fmStopEmpty.setChecked(prefs.getBoolean("fm_stop_empty", true));
        fmStill.setChecked(prefs.getBoolean("fm_still", false));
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
        loFarm.save(e);
        for (java.util.Map.Entry<Long, Spinner> ps : fmPetSk.entrySet())
            e.putLong("fm_petsk_" + ps.getKey(), selectedId(ps.getValue()));
        e.putString("fm_hp_char", fmHpC.getText().toString()).putString("fm_sp_char", fmSpC.getText().toString())
                .putString("fm_hp_pet", fmHpP.getText().toString()).putString("fm_sp_pet", fmSpP.getText().toString())
                .putString("fm_fill", fmFill.getText().toString())
                .putBoolean("fm_stop_empty", fmStopEmpty.isChecked()).putBoolean("fm_still", fmStill.isChecked())
                .putLong("fm_map", farmMap()).putLong("fm_spot", farmSpot());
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
                    .put("nhi_kieu", loNk.put(new JSONObject()))
                    .put("farm", loFarm.put(new JSONObject())));
            opts.put("farm", new JSONObject().put("map", farmMap()).put("spot", farmSpot())
                    .put("hp_char", num(fmHpC, 50)).put("sp_char", num(fmSpC, 20))
                    .put("hp_pet", num(fmHpP, 50)).put("sp_pet", num(fmSpP, 20)).put("fill", num(fmFill, 90))
                    .put("stop_no_potion", fmStopEmpty.isChecked()).put("still", fmStill.isChecked())
                    .put("pet_skills", farmPetSkills()));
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
        }, "realm_party_status");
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
    private InvView invView;
    private int invTick;

    void poll() {
        if (legend) {                                  // TS Legend không có phiên TS Realm để hỏi
            pollLohk();
            if (hnRunning || hnLoading || hnAlive || lgLogging || curSec == SEC_SOUL) pollSoul();
            if (pbRunning || curSec == SEC_PB) pollPb();
            if (ltkRunning || curSec == SEC_LTK) pollLtk();
            if (bossRunning || curSec == SEC_BOSS) pollBoss();
            if (partyRunning || curSec == SEC_PARTY) pollParty();
            if (weekRunning || curSec == SEC_WEEK) pollWeek();
            if (dailyRunning || curSec == SEC_DAILY) pollDaily();
            if (curSec == SEC_DAILY) pollGift();
            if (spRunning || !spBusy.isEmpty() || (curSec == SEC_LOHK && xqTab == 1)) pollSpin();
            if (ruleDeploying || (curSec == SEC_RULE && ++ruleTick % 3 == 0)) pollRule();   // xem đội hình đổi trong game
            if (curSec == SEC_INV && invView != null && ++invTick % 2 == 0) invView.poll();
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
        applyFarm(s.optJSONObject("farm"));
        JSONObject lo = s.optJSONObject("loadout");
        for (LoadoutBox b : new LoadoutBox[]{loWb, loNpc, loNk, loFarm}) b.apply(lo);
        applyPetSkills(lo);
        applyFarmPets(lo);
        if (changed) {
            boolean in = "online".equals(st) || "running".equals(st);
            int last = prefs.getInt("section", SEC_RUN);
            if (in && curSec == SEC_ACC) showSection(last == SEC_FARM ? SEC_FARM : Math.max(0, Math.min(SEC_ACC - 1, last)));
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
        if ("farm".equals(task)) sb.append("🌾 Farm");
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

    String saveToDownloads(String src, String name) {
        try (InputStream in = new FileInputStream(src)) {
            if (Build.VERSION.SDK_INT >= 29) {
                ContentResolver cr = getContext().getContentResolver();
                ContentValues v = new ContentValues();
                v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
                v.put(MediaStore.MediaColumns.MIME_TYPE, name.endsWith(".zip") ? "application/zip" : name.endsWith(".pcap") ? "application/octet-stream" : "text/plain");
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
            case "farm": return "Farm";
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
        fmGo.setEnabled(online);
        fmGo.setAlpha(online ? 1f : 0.4f);
        fmStop.setEnabled(running);
        fmStop.setAlpha(running ? 1f : 0.4f);
        fmCard.setAlpha(in ? 1f : 0.6f);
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
