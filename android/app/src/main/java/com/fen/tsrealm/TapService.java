package com.fen.tsrealm;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Context;
import android.content.Intent;
import android.graphics.Path;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.accessibility.AccessibilityEvent;

import java.util.Random;

/**
 * Trợ năng: chạm thật lên màn hình game (hộp thoại nói chuyện UICheck của TS Legend đóng khi chạm vào Image_Mask /
 * Image_BG -> game tự gửi C:014-006 "đi tiếp" như người bấm OK). Người dùng tự bật ở Cài đặt › Trợ năng.
 */
public class TapService extends AccessibilityService {
    private static volatile TapService self;

    static android.content.Context app() { return self; }
    private final Random rnd = new Random();

    @Override
    protected void onServiceConnected() {
        self = this;
    }

    @Override
    public void onDestroy() {
        if (self == this) self = null;
        super.onDestroy();
    }

    @Override
    public boolean onUnbind(Intent intent) {
        if (self == this) self = null;
        return super.onUnbind(intent);
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent e) {
        if (e.getEventType() != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED || e.getPackageName() == null) return;
        String p = e.getPackageName().toString();
        if (p.equals("com.android.systemui")) return;
        // bảng nổi của bot nằm trên game: chỉ tính khi mở hẳn app bot
        if (p.equals(getPackageName()) && !String.valueOf(e.getClassName()).endsWith("Activity")) return;
        // bàn phím, thông báo nổi, thanh công cụ của máy ảo: lớp khung của Android, không phải màn hình của app
        if (String.valueOf(e.getClassName()).startsWith("android.")) return;
        front = p;
    }

    private static volatile String front = "";

    /**
     * Bot chạm được vào game không: game đang ở phía trước, hoặc game vẫn hiện thành cửa sổ trên màn hình dù app khác đang giữ
     * tiêu điểm (máy ảo cloud mở app / game khác thành cửa sổ nổi, 28/12: trước đây bot coi như game bị che và ngưng chạm).
     * Từng cú chạm vẫn xem chỗ đó có bị cửa sổ app khác đè không (``blocked``), để không chạm nhầm vào app khác.
     */
    public static boolean gameFront() {
        TapService s = self;
        if (s == null) return false;
        return gameOnTop() || gameShown(s);
    }

    /** Game đúng Bundle ID đang ở phía trước (đang giữ tiêu điểm / nằm trên cùng). Bảng nổi chỉ hiện lúc này. */
    public static boolean gameOnTop() {
        TapService s = self;
        return s != null && isGamePkg(s, frontPkg());
    }

    /**
     * Bảng nổi của bot có nên hiện không: chỉ khi game đúng Bundle ID đang ở phía trước. Chưa bật Trợ năng thì không biết app nào
     * đang mở, nên cứ hiện như trước.
     */
    public static boolean overlayWanted() {
        TapService s = self;
        if (s == null) return true;
        String p = frontPkg();
        return p.isEmpty() || isGamePkg(s, p);
    }

    /**
     * Các cửa sổ app đang hiện trên màn hình: {lớp, trái, trên, phải, dưới} px (cho WinCover), và ở ô cuối chỉ số cửa sổ game
     * đúng Bundle ID (-1 = không thấy). null = không hỏi được Android.
     */
    private static int[][] appWins(TapService s) {
        try {
            java.util.List<android.view.accessibility.AccessibilityWindowInfo> all = s.getWindows();
            java.util.ArrayList<int[]> out = new java.util.ArrayList<>();
            int game = -1;
            android.graphics.Rect r = new android.graphics.Rect();
            for (android.view.accessibility.AccessibilityWindowInfo w : all) {
                if (w.getType() != android.view.accessibility.AccessibilityWindowInfo.TYPE_APPLICATION) continue;
                w.getBoundsInScreen(r);
                if (game < 0 && isGame(s, w.getRoot())) game = out.size();
                out.add(new int[]{w.getLayer(), r.left, r.top, r.right, r.bottom});
            }
            out.add(new int[]{game});
            return out.toArray(new int[0][]);
        } catch (Exception e) {
            return null;
        }
    }

    /** Game hiện trên màn hình (dù app khác đang giữ tiêu điểm) mà không bị cửa sổ app khác phủ kín. */
    private static boolean gameShown(TapService s) {
        int[][] w = appWins(s);
        if (w == null) return false;
        return WinCover.shown(java.util.Arrays.copyOf(w, w.length - 1), w[w.length - 1][0]);
    }

    /**
     * Điểm (x, y) px có bị cửa sổ của app khác nằm trên game đè lên không (game chạy dạng cửa sổ, người dùng đang mở app khác).
     * Chạm vào đó là chạm nhầm sang app kia, nên bot không chạm. Không thấy cửa sổ game thì không chặn (như trước).
     */
    private static boolean blocked(TapService s, float x, float y) {
        int[][] w = appWins(s);
        if (w == null) return false;
        return WinCover.blocked(java.util.Arrays.copyOf(w, w.length - 1), w[w.length - 1][0], (int) x, (int) y);
    }

    private static volatile int skipped;            // số cú chạm bot bỏ vì chỗ đó đang bị cửa sổ app khác đè (taps())

    /**
     * Tên gói app đang ở phía trước, "" = chưa biết. Hỏi thẳng Android cửa sổ đang hoạt động (chỉ đọc tên gói). Sự kiện đổi
     * cửa sổ chỉ là dự phòng: bàn phím, thanh công cụ nổi của máy ảo cũng báo sự kiện, còn lúc chúng đóng thì game không
     * báo lại, nên trước đây bot tưởng game không ở phía trước (máy ảo cloud 25/12).
     */
    public static String frontPkg() {
        TapService s = self;
        if (s == null) return "";
        try {
            android.view.accessibility.AccessibilityNodeInfo n = s.getRootInActiveWindow();
            String p = n == null || n.getPackageName() == null ? "" : n.getPackageName().toString();
            if (isGame(s, n)) return p;
            // thanh cạnh màn hình, bong bóng nổi của app khác đang giữ tiêu điểm: xem app nào thật sự nằm trên cùng
            String top = topApp(s);
            if (!top.isEmpty()) return top;
            if (!p.isEmpty() && !p.equals("com.android.systemui") && !p.equals(s.getPackageName())) return p;
        } catch (Exception ignored) {}
        return front;
    }

    /** Tên gói của cửa sổ app nằm trên cùng, bỏ qua các lớp nổi (chúng không phải cửa sổ app). "" = không hỏi được. */
    private static String topApp(TapService s) {
        android.view.accessibility.AccessibilityWindowInfo best = null;
        for (android.view.accessibility.AccessibilityWindowInfo w : s.getWindows())
            if (w.getType() == android.view.accessibility.AccessibilityWindowInfo.TYPE_APPLICATION
                    && (best == null || w.getLayer() > best.getLayer())) best = w;
        android.view.accessibility.AccessibilityNodeInfo n = best == null ? null : best.getRoot();
        return n == null || n.getPackageName() == null ? "" : n.getPackageName().toString();
    }

    /**
     * Phần màn hình game đang vẽ: {trái, trên, rộng, cao} px, null = không hỏi được. Game chạy trong cửa sổ nhỏ (máy ảo cloud, chia
     * đôi màn hình) thì khác cả màn hình: lấy khung nội dung của cửa sổ game, bỏ thanh tiêu đề. Chỉ đọc khung, không đọc chữ.
     */
    public static int[] window() {
        TapService s = self;
        if (s == null) return null;
        try {
            android.view.accessibility.AccessibilityNodeInfo root = s.getRootInActiveWindow();
            if (!isGame(s, root)) {                          // bàn phím, cửa sổ khác đang giữ tiêu điểm: tìm trong mọi cửa sổ
                root = null;
                for (android.view.accessibility.AccessibilityWindowInfo w : s.getWindows()) {
                    android.view.accessibility.AccessibilityNodeInfo n = w.getRoot();
                    if (isGame(s, n)) {
                        root = n;
                        break;
                    }
                }
            }
            if (root == null) return null;
            android.graphics.Rect r = new android.graphics.Rect();
            java.util.List<android.view.accessibility.AccessibilityNodeInfo> in =
                    root.findAccessibilityNodeInfosByViewId("android:id/content");
            (in == null || in.isEmpty() ? root : in.get(0)).getBoundsInScreen(r);
            return r.width() < 200 || r.height() < 100 ? null : new int[]{r.left, r.top, r.width(), r.height()};
        } catch (Exception e) {
            return null;
        }
    }

    private static boolean isGame(TapService s, android.view.accessibility.AccessibilityNodeInfo n) {
        return n != null && n.getPackageName() != null && isGamePkg(s, n.getPackageName().toString());
    }

    /** Đúng app game đang chọn ở 📡 › 🎮 Bundle ID (mặc định bản chính thức). Bản game khác trên máy không tính là game. */
    private static boolean isGamePkg(Context c, String p) {
        return p != null && !p.isEmpty() && p.equals(GameVpn.pkg(c));
    }

    /** Bot nhìn được màu nút chưa (📋 Daily cần): Android 11 trở lên bằng Trợ năng, dưới đó bằng ShotService. */
    public static boolean canShot() {
        return android.os.Build.VERSION.SDK_INT >= 30 || ShotService.ready();
    }

    /** Android 8-10: hiện hộp xin quyền nhìn màn hình. */
    public static boolean askShot() {
        TapService s = self;
        if (s == null || canShot()) return false;
        try {
            ShotActivity.ask(s);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    @Override
    public void onInterrupt() {}

    /** Python / app gọi: đã bật Trợ năng cho TS Realm chưa. */
    public static boolean ready() {
        return self != null;
    }

    /**
     * Chạm 1 lần ở tỉ lệ (fx, fy) của màn hình (lệch ngẫu nhiên vài chục px, giữ 60–140ms như ngón tay).
     * Hộp thoại nói chuyện phủ lớp mặt nạ cả màn hình nên chạm vùng giữa-trái (ngoài bảng nổi của bot) là đóng.
     */
    public static boolean tap(float fx, float fy) {
        TapService s = self;
        if (s == null) return false;
        DisplayMetrics m = s.getResources().getDisplayMetrics();
        float x = m.widthPixels * fx + (s.rnd.nextFloat() - 0.5f) * m.widthPixels * 0.04f;
        float y = m.heightPixels * fy + (s.rnd.nextFloat() - 0.5f) * m.heightPixels * 0.04f;
        if (blocked(s, x, y)) { skipped++; return false; }
        Path p = new Path();
        p.moveTo(x, y);
        p.lineTo(x + s.rnd.nextInt(3), y + s.rnd.nextInt(3));
        GestureDescription g = new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(p, 0, 60 + s.rnd.nextInt(80)))
                .build();
        return s.dispatchGesture(g, null, null);
    }

    /** Cỡ màn hình thật (cả vùng tai thỏ / thanh điều hướng) — cùng hệ toạ độ với getRawX và dispatchGesture. */
    public static float ratio() {
        TapService s = self;
        if (s == null) return 2400f / 1080f;
        android.graphics.Point p = screen(s);
        return p.x / (float) p.y;
    }

    public static int high() {
        TapService s = self;
        return s == null ? 1080 : screen(s).y;
    }

    static android.graphics.Point screen(Context c) {
        android.graphics.Point p = new android.graphics.Point();
        ((android.view.WindowManager) c.getSystemService(Context.WINDOW_SERVICE)).getDefaultDisplay().getRealSize(p);
        return p;
    }

    /** Chạm đúng điểm (fx, fy) tỉ lệ màn hình thật: nút trong trận, vị trí ở realm/tap_fight.layout. */
    public static boolean tapAt(float fx, float fy) {
        TapService s = self;
        if (s == null) return false;
        android.graphics.Point m = screen(s);
        if (blocked(s, m.x * fx, m.y * fy)) { skipped++; return false; }    // cửa sổ app khác đang đè chỗ này
        Path p = new Path();
        p.moveTo(m.x * fx, m.y * fy);
        if (GameOverlay.panelOpen() && underBar(s, (int) (m.x * fx), (int) (m.y * fy))) {
            // phím điều hướng đang hiện đè lên nút: thu bảng 📋 để game giữ tiêu điểm và ẩn chúng, rồi mới chạm
            android.os.Handler h = new android.os.Handler(android.os.Looper.getMainLooper());
            h.post(GameOverlay::returnPanel);
            h.postDelayed(() -> { if (!underBar(s, (int) (m.x * fx), (int) (m.y * fy))) press(s, p); }, 900);
            return true;
        }
        if (GameOverlay.clearFor(m.x * fx, m.y * fy)) {
            new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(() -> press(s, p), 150);
            return true;
        }
        return press(s, p);
    }

    /** Điểm (x, y) đang nằm dưới thanh hệ thống (phím điều hướng) không? Chạm vào đó là thoát khỏi game. */
    private static boolean underBar(TapService s, int x, int y) {
        try {
            android.graphics.Point m = screen(s);
            android.graphics.Rect r = new android.graphics.Rect();
            for (android.view.accessibility.AccessibilityWindowInfo w : s.getWindows()) {
                if (w.getType() != android.view.accessibility.AccessibilityWindowInfo.TYPE_SYSTEM) continue;
                w.getBoundsInScreen(r);
                if (r.contains(x, y) && (long) r.width() * r.height() < (long) m.x * m.y / 4) return true;
            }
        } catch (Exception ignored) {}
        return false;
    }

    private static boolean press(TapService s, Path p) {
        return stroke(s, p, 80);
    }

    private static volatile int fine, cut;

    /** Số cú bấm Android báo đã xong / bị huỷ từ lúc mở app (ghi vào nhật ký khi bấm mà game không đổi gì). */
    public static String taps() {
        return fine + " cú xong, " + cut + " cú bị huỷ" + (skipped > 0 ? ", " + skipped + " cú bỏ vì app khác đè lên game" : "");
    }

    private static boolean stroke(TapService s, Path p, int ms) {
        return s.dispatchGesture(new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(p, 0, ms)).build(), new GestureResultCallback() {
            @Override public void onCompleted(GestureDescription g) { fine++; }

            @Override public void onCancelled(GestureDescription g) { cut++; }
        }, null);
    }

    /** Vuốt thẳng giữa 2 điểm (tỉ lệ màn hình thật): cuộn danh sách trong bảng của game (realm/tap_setup). */
    public static boolean swipe(float x1, float y1, float x2, float y2) {
        TapService s = self;
        if (s == null) return false;
        android.graphics.Point m = screen(s);
        if (blocked(s, m.x * x1, m.y * y1) || blocked(s, m.x * x2, m.y * y2)) { skipped++; return false; }
        Path p = new Path();
        p.moveTo(m.x * x1, m.y * y1);
        p.lineTo(m.x * x2, m.y * y2);
        if (GameOverlay.clearFor(m.x * x1, m.y * y1)) {
            new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(() -> stroke(s, p, 350), 150);
            return true;
        }
        return stroke(s, p, 350);
    }

    /** Giữ ngón tay từ điểm đầu kéo thẳng tới điểm cuối trong ``ms`` mili giây: cần gạt đi bộ của game (realm/tap_old). */
    public static boolean drag(float x1, float y1, float x2, float y2, int ms) {
        TapService s = self;
        if (s == null) return false;
        android.graphics.Point m = screen(s);
        if (blocked(s, m.x * x1, m.y * y1) || blocked(s, m.x * x2, m.y * y2)) { skipped++; return false; }
        Path p = new Path();
        p.moveTo(m.x * x1, m.y * y1);
        p.lineTo(m.x * x2, m.y * y2);
        if (GameOverlay.clearFor(m.x * x1, m.y * y1)) {
            new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(() -> stroke(s, p, ms), 150);
            return true;
        }
        return stroke(s, p, ms);
    }

    private static long shotAt = 0;                  // lần chụp trước: Android từ chối nếu chụp dày hơn 1/3 giây

    /**
     * Màu trung bình của vài vùng nhỏ trên màn hình (bot nhìn xem bảng nào đang mở, realm/tap_daily). ``boxes`` = các bộ 4 số
     * (tâm x, tâm y, rộng, cao) theo px; trả 3 số R G B cho mỗi vùng, null = không chụp được. Bảng nổi của bot chỉ
     * ẩn khi che một vùng cần xem. Gọi từ luồng nền. Không lưu ảnh.
     */
    public static int[] colors(int[] boxes) {
        int[] v = shot(boxes, b -> means(b, boxes), () -> ShotService.colors(boxes));
        return v == null || v.length == 0 ? null : v;
    }

    /** Ảnh xám (1 byte mỗi px, từng hàng từ trên xuống) của vùng (x, y, w, h) px, cho realm/tap_eye dò nút. Không lưu ảnh. */
    public static byte[] gray(int x, int y, int w, int h) {
        return shot(new int[]{x + w / 2, y + h / 2, w, h}, b -> {
            if (x < 0 || y < 0 || x + w > b.getWidth() || y + h > b.getHeight()) return null;
            int[] px = new int[w * h];
            b.getPixels(px, 0, w, x, y, w, h);
            byte[] out = new byte[px.length];
            for (int i = 0; i < px.length; i++) out[i] = gray((px[i] >> 16) & 255, (px[i] >> 8) & 255, px[i] & 255);
            return out;
        }, () -> ShotService.gray(x, y, w, h));
    }

    static byte gray(int r, int g, int b) {
        return (byte) ((299 * r + 587 * g + 114 * b + 500) / 1000);
    }

    /** Chụp 1 lần rồi đọc bằng ``read`` (Android 11 trở lên) hoặc ``old`` (ShotService). ``boxes``: chỗ cần nhìn, bảng nổi che thì ẩn. */
    private static <T> T shot(int[] boxes, java.util.function.Function<android.graphics.Bitmap, T> read,
                              java.util.function.Supplier<T> old) {
        TapService s = self;
        if (s == null) return null;
        if (android.os.Build.VERSION.SDK_INT < 30) {
            if (!ShotService.ready()) return null;
            boolean over = GameOverlay.hideFor(boxes);
            try {
                if (over) Thread.sleep(150);                 // đợi khung hình không còn bảng nổi
                return old.get();
            } catch (InterruptedException e) {
                return null;
            } finally {
                if (over) GameOverlay.reveal();
            }
        }
        boolean hid = GameOverlay.hideFor(boxes);
        final java.util.concurrent.SynchronousQueue<java.util.Optional<T>> q = new java.util.concurrent.SynchronousQueue<>();
        try {
            Thread.sleep(Math.max(hid ? 60 : 0, shotAt + 350 - android.os.SystemClock.uptimeMillis()));   // đợi bảng nổi ẩn xong
            shotAt = android.os.SystemClock.uptimeMillis();
            s.takeScreenshot(android.view.Display.DEFAULT_DISPLAY, r -> new Thread(r).start(), new TakeScreenshotCallback() {
                @Override public void onSuccess(ScreenshotResult r) {
                    T out = null;
                    try {
                        android.hardware.HardwareBuffer hb = r.getHardwareBuffer();
                        android.graphics.Bitmap hw = android.graphics.Bitmap.wrapHardwareBuffer(hb, r.getColorSpace());
                        android.graphics.Bitmap b = hw.copy(android.graphics.Bitmap.Config.ARGB_8888, false);
                        hb.close();
                        out = read.apply(b);
                        b.recycle();
                    } catch (Exception ignored) {}
                    offer(out);
                }

                @Override public void onFailure(int code) {
                    offer(null);
                }

                private void offer(T v) {
                    try { q.offer(java.util.Optional.ofNullable(v), 1, java.util.concurrent.TimeUnit.SECONDS); } catch (InterruptedException ignored) {}
                }
            });
            java.util.Optional<T> v = q.poll(3, java.util.concurrent.TimeUnit.SECONDS);
            return v == null ? null : v.orElse(null);
        } catch (Exception e) {
            return null;
        } finally {
            if (hid) GameOverlay.reveal();
        }
    }

    private static int[] means(android.graphics.Bitmap b, int[] boxes) {
        int[] out = new int[boxes.length / 4 * 3];
        for (int k = 0; k + 3 < boxes.length; k += 4) {
            int x0 = Math.max(0, boxes[k] - boxes[k + 2] / 2), y0 = Math.max(0, boxes[k + 1] - boxes[k + 3] / 2);
            int w = Math.min(boxes[k + 2], b.getWidth() - x0), h = Math.min(boxes[k + 3], b.getHeight() - y0);
            if (w <= 0 || h <= 0) return new int[0];
            int[] px = new int[w * h];
            b.getPixels(px, 0, w, x0, y0, w, h);
            long r = 0, g = 0, l = 0;
            for (int p : px) { r += (p >> 16) & 255; g += (p >> 8) & 255; l += p & 255; }
            out[k / 4 * 3] = (int) (r / px.length);
            out[k / 4 * 3 + 1] = (int) (g / px.length);
            out[k / 4 * 3 + 2] = (int) (l / px.length);
        }
        return out;
    }

    static void openSettings(Context c) {
        Intent i = new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        c.startActivity(i);
    }
}
