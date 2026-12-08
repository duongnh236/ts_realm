package com.fen.tsrealm;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.MutableContextWrapper;
import android.os.Handler;
import android.os.Looper;
import android.view.ViewGroup;
import android.webkit.ConsoleMessage;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.util.ArrayDeque;

/**
 * Game TS Legend bản H5 chạy trong app: 1 WebView giữ sống cả khi màn game đóng (bot chạy nền),
 * server nội bộ {@link H5Server}, và cầu nối bot -> Lua trong game ({@code window.h5lua.rt.eval}).
 */
final class H5Game {
    interface Res { void on(String result); }

    static final String PAK_NAME = "offline_core.pak";
    private static H5Game inst;
    private static final Handler UI = new Handler(Looper.getMainLooper());

    private final Context app;
    private final MutableContextWrapper ctx;
    private WebView web;
    private H5Server server;
    private int port;
    final ArrayDeque<String> logs = new ArrayDeque<>();
    String quality = "low";

    private H5Game(Context c) {
        app = c.getApplicationContext();
        ctx = new MutableContextWrapper(app);
    }

    static synchronized H5Game get(Context c) {
        if (inst == null) inst = new H5Game(c);
        return inst;
    }

    static H5Game peek() { return inst; }

    // ------------------------------------------------------------ pak
    /** File pak: thư mục riêng của app (adb push / nhập từ máy) hoặc bộ nhớ trong. */
    File pakFile() {
        File ext = app.getExternalFilesDir(null);
        if (ext != null) {
            File f = new File(ext, PAK_NAME);
            if (f.isFile()) return f;
        }
        File f = new File(app.getFilesDir(), PAK_NAME);
        return f.isFile() ? f : null;
    }

    File importTarget() { return new File(app.getFilesDir(), PAK_NAME); }

    /** Chép file pak người dùng chọn vào bộ nhớ app (chạy trên luồng nền). Trả null khi OK, ngược lại là lỗi. */
    String importPak(android.net.Uri uri) {
        File dst = importTarget(), tmp = new File(dst.getPath() + ".part");
        try (java.io.InputStream in = app.getContentResolver().openInputStream(uri);
             java.io.OutputStream out = new java.io.FileOutputStream(tmp)) {
            if (in == null) return "không đọc được file";
            byte[] b = new byte[1 << 16];
            int n;
            while ((n = in.read(b)) > 0) out.write(b, 0, n);
        } catch (Exception e) {
            tmp.delete();
            return e.getMessage();
        }
        try (java.util.zip.ZipFile z = new java.util.zip.ZipFile(tmp)) {
            if (z.getEntry("client/index.html") == null) { tmp.delete(); return "không phải file " + PAK_NAME; }
        } catch (Exception e) {
            tmp.delete();
            return "không phải file " + PAK_NAME;
        }
        dst.delete();
        if (!tmp.renameTo(dst)) return "không lưu được";
        log("📦 Đã nhập " + PAK_NAME + " (" + dst.length() / (1024 * 1024) + " MB)");
        return null;
    }

    String netInfo() {
        if (server == null) return "";
        return "↑" + server.up / 1024 + "KB ↓" + server.down / 1024 + "KB";
    }

    String[] recentLogs(int n) {
        synchronized (logs) {
            java.util.List<String> l = new java.util.ArrayList<>(logs);
            int from = Math.max(0, l.size() - n);
            return l.subList(from, l.size()).toArray(new String[0]);
        }
    }

    boolean running() { return web != null; }

    boolean gameConnected() { return server != null && server.gameConnected(); }

    void log(String s) {
        String line = new java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.US).format(new java.util.Date()) + " " + s;
        synchronized (logs) {
            logs.addLast(line);
            while (logs.size() > 300) logs.removeFirst();
        }
        android.util.Log.i("H5", s);
    }

    // ------------------------------------------------------------ WebView
    @SuppressLint({"SetJavaScriptEnabled"})
    WebView start(Context activity) throws Exception {
        if (web != null) {
            ctx.setBaseContext(activity);
            return web;
        }
        File pak = pakFile();
        if (pak == null) throw new IllegalStateException("chưa có file " + PAK_NAME);
        server = new H5Server(pak, new File(app.getFilesDir(), "h5cache"), this::log);
        port = server.start();
        ctx.setBaseContext(activity);
        if ((app.getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0)
            WebView.setWebContentsDebuggingEnabled(true);
        web = new WebView(ctx);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setTextZoom(100);
        web.setWebViewClient(new WebViewClient());
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onConsoleMessage(ConsoleMessage m) {
                if (m.messageLevel() == ConsoleMessage.MessageLevel.ERROR && !m.message().contains("Failed to load"))
                    log("JS: " + m.message());
                return true;
            }
        });
        web.setBackgroundColor(0xFF16161A);
        web.loadUrl("http://127.0.0.1:" + port + "/?q=" + quality);
        log("▶️ Mở game H5 (chất lượng " + quality + ")");
        return web;
    }

    /** Gỡ WebView khỏi màn đang hiện (game vẫn chạy nền). */
    void detach() {
        if (web == null) return;
        if (web.getParent() instanceof ViewGroup) ((ViewGroup) web.getParent()).removeView(web);
        ctx.setBaseContext(app);
    }

    void stop() {
        if (web != null) {
            detach();
            web.destroy();
            web = null;
        }
        if (server != null) server.stop();
        server = null;
        log("⏹ Đã tắt game H5");
    }

    void pauseRender(boolean pause) {
        if (web == null) return;
        if (pause) web.onPause(); else web.onResume();
    }

    // ------------------------------------------------------------ cầu nối Lua
    /** Chạy Lua trong game, trả chuỗi kết quả (hoặc "ERR:..." / "" khi chưa sẵn sàng). Gọi từ luồng nào cũng được. */
    void lua(String code, Res done) {
        UI.post(() -> {
            if (web == null) { if (done != null) done.on("ERR:game chưa mở"); return; }
            String js = "(function(){try{if(!window.h5lua||!window.h5lua.rt)return 'ERR:chưa nạp xong';"
                    + "var r=window.h5lua.rt.eval(" + JSONObject.quote(code) + ");return r==null?'':String(r);}"
                    + "catch(e){return 'ERR:'+e;}})()";
            web.evaluateJavascript(js, v -> {
                if (done == null) return;
                String r = v;
                try { if (v != null && v.startsWith("\"")) r = new JSONArray("[" + v + "]").getString(0); }
                catch (Exception ignored) {}
                done.on(r == null || "null".equals(r) ? "" : r);
            });
        });
    }

    /** Bản chờ kết quả (chỉ dùng trên luồng nền). */
    String luaNow(String code, long timeoutMs) {
        final String[] out = {null};
        final Object lock = new Object();
        lua(code, r -> { synchronized (lock) { out[0] = r; lock.notifyAll(); } });
        synchronized (lock) {
            long end = System.currentTimeMillis() + timeoutMs;
            while (out[0] == null) {
                long w = end - System.currentTimeMillis();
                if (w <= 0) return "ERR:hết giờ chờ game";
                try { lock.wait(w); } catch (InterruptedException e) { return "ERR:bị ngắt"; }
            }
        }
        return out[0];
    }
}
