package com.fen.tsrealm;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.webkit.WebView;
import android.widget.FrameLayout;
import android.widget.TextView;
import android.widget.Toast;

/** Màn chơi game TS Legend bản H5 (toàn màn hình). Đóng màn này game vẫn chạy nền cho bot. */
public class H5GameActivity extends Activity {
    private final android.os.Handler handler = new android.os.Handler(android.os.Looper.getMainLooper());
    private TextView botLine;
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (botLine != null) {
                boolean on = H5Bot.running();
                botLine.setVisibility(on ? View.VISIBLE : View.GONE);
                if (on) botLine.setText("🤖 " + H5Bot.status() + "  ·  chạm để dừng");
            }
            handler.postDelayed(this, 1000);
        }
    };
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON | WindowManager.LayoutParams.FLAG_FULLSCREEN);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(0xFF16161A);
        WebView web;
        try {
            web = H5Game.get(this).start(this);
        } catch (Exception e) {
            Toast.makeText(this, "Không mở được game H5: " + e.getMessage(), Toast.LENGTH_LONG).show();
            finish();
            return;
        }
        if (web.getParent() != null) ((FrameLayout) web.getParent()).removeView(web);
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        TextView bot = new TextView(this);
        bot.setText("🤖");
        bot.setTextSize(20);
        bot.setTextColor(Color.WHITE);
        bot.setBackgroundColor(0x66000000);
        bot.setPadding(18, 6, 18, 6);
        bot.setOnClickListener(v -> {
            Intent i = new Intent(this, MainActivity.class);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
            startActivity(i);
        });
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.END);
        root.addView(bot, lp);
        botLine = new TextView(this);
        botLine.setTextSize(12);
        botLine.setTextColor(Color.WHITE);
        botLine.setBackgroundColor(0x88000000);
        botLine.setPadding(14, 4, 14, 4);
        botLine.setOnClickListener(v -> {
            if (H5Bot.running()) { H5Bot.stop(); Toast.makeText(this, "Đã dừng bot phó bản", Toast.LENGTH_SHORT).show(); }
        });
        root.addView(botLine, new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.CENTER_HORIZONTAL));
        handler.post(tick);
        setContentView(root);
        hideBars();
    }

    private void hideBars() {
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    @Override
    public void onWindowFocusChanged(boolean f) {
        super.onWindowFocusChanged(f);
        if (f) hideBars();
    }

    @Override
    protected void onResume() {
        super.onResume();
        H5Game g = H5Game.peek();
        if (g != null) g.pauseRender(false);
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacks(tick);
        H5Game g = H5Game.peek();
        if (g != null) g.detach();      // game vẫn chạy, chỉ gỡ khỏi màn này
        super.onDestroy();
    }
}
