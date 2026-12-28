package com.fen.tsrealm;

import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;

import java.nio.ByteBuffer;

/**
 * Nhìn màn hình cho Android 8-10 (máy ảo cloud): Trợ năng chỉ chụp được từ Android 11 nên ở đây dùng quyền "quay màn hình"
 * của Android, người dùng đồng ý 1 lần mỗi lần mở app (ShotActivity). Chỉ giữ khung hình mới nhất trong bộ nhớ để đọc màu
 * vài vùng nhỏ (TapService.colors); không lưu ảnh, không quay phim.
 */
public class ShotService extends Service {
    static final int NID = 9;
    private static final String CODE = "code", DATA = "data", STOP = "stop";
    private static volatile ShotService self;

    private final Object lock = new Object();
    private HandlerThread thread;
    private Handler io;
    private MediaProjection projection;
    private VirtualDisplay display;
    private ImageReader reader;
    private Image last;
    private int w, h;

    static boolean ready() {
        ShotService s = self;
        return s != null && s.projection != null;
    }

    static void start(Context c, int code, Intent data) {
        c.startForegroundService(new Intent(c, ShotService.class).putExtra(CODE, code).putExtra(DATA, data));
    }

    @Override
    public int onStartCommand(Intent in, int flags, int startId) {
        if (in == null || in.getBooleanExtra(STOP, false)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        // Android 10: phải là dịch vụ nền trước loại mediaProjection rồi mới được xin MediaProjection
        if (Build.VERSION.SDK_INT >= 29) startForeground(NID, note(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        else startForeground(NID, note());
        if (projection != null) return START_NOT_STICKY;
        try {
            Intent data = in.getParcelableExtra(DATA);
            MediaProjection p = ((MediaProjectionManager) getSystemService(MEDIA_PROJECTION_SERVICE))
                    .getMediaProjection(in.getIntExtra(CODE, Activity.RESULT_CANCELED), data);
            thread = new HandlerThread("shot");
            thread.start();
            io = new Handler(thread.getLooper());
            p.registerCallback(new MediaProjection.Callback() {
                @Override public void onStop() {
                    stopSelf();
                }
            }, io);
            projection = p;
            fit();
            self = this;
        } catch (Exception e) {
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    /** Khung hình theo đúng cỡ màn hình lúc này; xoay ngang / dọc thì làm lại. true = vừa làm mới, phải đợi khung hình. */
    private boolean fit() {
        Point m = TapService.screen(this);
        synchronized (lock) {
            if (reader != null && m.x == w && m.y == h) return false;
            ImageReader old = reader, now = ImageReader.newInstance(m.x, m.y, PixelFormat.RGBA_8888, 3);
            now.setOnImageAvailableListener(this::keep, io);
            int dpi = getResources().getDisplayMetrics().densityDpi;
            if (display == null) {
                display = projection.createVirtualDisplay("tsrealm", m.x, m.y, dpi,
                        DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, now.getSurface(), null, io);
            } else {
                display.resize(m.x, m.y, dpi);
                display.setSurface(now.getSurface());
            }
            reader = now;
            w = m.x;
            h = m.y;
            if (last != null) last.close();
            last = null;
            if (old != null) old.close();
            return true;
        }
    }

    /** Màn hình đổi thì có khung hình mới: giữ cái mới nhất, trả cái cũ. */
    private void keep(ImageReader r) {
        synchronized (lock) {
            if (r != reader) return;
            try {
                Image i = r.acquireLatestImage();
                if (i == null) return;
                if (last != null) last.close();
                last = i;
            } catch (Exception ignored) {}
        }
    }

    /** Như TapService.colors: ``boxes`` = các bộ (tâm x, tâm y, rộng, cao) px, trả R G B trung bình từng vùng, null = chưa có hình. */
    static int[] colors(int[] boxes) {
        return read(im -> means(im, boxes));
    }

    /** Như TapService.gray. */
    static byte[] gray(int x, int y, int w, int h) {
        return read(im -> {
            if (x < 0 || y < 0 || x + w > im.getWidth() || y + h > im.getHeight()) return null;
            Image.Plane p = im.getPlanes()[0];
            ByteBuffer b = p.getBuffer();
            int row = p.getRowStride(), px = p.getPixelStride();
            byte[] out = new byte[w * h];
            for (int j = 0, i = 0; j < h; j++)
                for (int k = 0, at = (y + j) * row + x * px; k < w; k++, at += px)
                    out[i++] = TapService.gray(b.get(at) & 255, b.get(at + 1) & 255, b.get(at + 2) & 255);
            return out;
        });
    }

    private static <T> T read(java.util.function.Function<Image, T> fn) {
        ShotService s = self;
        if (s == null || s.projection == null) return null;
        try {
            s.fit();
            for (int k = 0; k < 40; k++) {                      // tối đa 2 giây đợi khung hình đầu
                synchronized (s.lock) {
                    if (s.last != null) return fn.apply(s.last);
                }
                Thread.sleep(50);
            }
        } catch (Exception ignored) {}
        return null;
    }

    private static int[] means(Image im, int[] boxes) {
        Image.Plane p = im.getPlanes()[0];
        ByteBuffer b = p.getBuffer();
        int row = p.getRowStride(), px = p.getPixelStride();
        int[] out = new int[boxes.length / 4 * 3];
        for (int k = 0; k + 3 < boxes.length; k += 4) {
            int x0 = Math.max(0, boxes[k] - boxes[k + 2] / 2), y0 = Math.max(0, boxes[k + 1] - boxes[k + 3] / 2);
            int x1 = Math.min(im.getWidth(), x0 + boxes[k + 2]), y1 = Math.min(im.getHeight(), y0 + boxes[k + 3]);
            if (x1 <= x0 || y1 <= y0) return null;
            long r = 0, g = 0, l = 0;
            for (int y = y0; y < y1; y++) {
                for (int x = x0; x < x1; x++) {
                    int at = y * row + x * px;
                    r += b.get(at) & 255;
                    g += b.get(at + 1) & 255;
                    l += b.get(at + 2) & 255;
                }
            }
            int n = (x1 - x0) * (y1 - y0);
            out[k / 4 * 3] = (int) (r / n);
            out[k / 4 * 3 + 1] = (int) (g / n);
            out[k / 4 * 3 + 2] = (int) (l / n);
        }
        return out;
    }

    private Notification note() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm.getNotificationChannel(BotService.CH) == null)
            nm.createNotificationChannel(new NotificationChannel(BotService.CH, "TS Realm chạy nền", NotificationManager.IMPORTANCE_LOW));
        PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, ShotService.class).putExtra(STOP, true),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(this, BotService.CH)
                .setSmallIcon(R.drawable.ic_launcher)
                .setContentTitle("Bot đang nhìn màn hình game")
                .setContentText("Để chạy Daily và event. Không lưu hình.")
                .setOngoing(true)
                .addAction(new Notification.Action.Builder(null, "Tắt", stop).build())
                .build();
    }

    @Override
    public void onDestroy() {
        if (self == this) self = null;
        synchronized (lock) {
            if (display != null) display.release();
            if (last != null) last.close();
            if (reader != null) reader.close();
            display = null;
            last = null;
            reader = null;
        }
        MediaProjection p = projection;
        projection = null;
        if (p != null) try { p.stop(); } catch (Exception ignored) {}
        if (thread != null) thread.quitSafely();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
