package com.fen.tsrealm;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;

/** Màn trong suốt chỉ để hiện hộp Android hỏi quyền nhìn màn hình (ShotService), trả lời xong thì đóng, về lại game. */
public class ShotActivity extends Activity {
    static void ask(Context c) {
        c.startActivity(new Intent(c, ShotActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        if (b == null) startActivityForResult(
                ((MediaProjectionManager) getSystemService(MEDIA_PROJECTION_SERVICE)).createScreenCaptureIntent(), 1);
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (res == RESULT_OK && data != null) {
            ShotService.start(this, res, data);
            backToGame(getApplicationContext());
        }
        finish();
    }

    /** Cho phép xong thì về game để bot tự chạy tiếp; xin quyền từ cửa sổ nổi thì game đã ở ngay dưới, khỏi mở lại. */
    private static void backToGame(Context c) {
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            if (TapService.gameFront()) return;
            GameOverlay.returnPanel();
            Intent g = c.getPackageManager().getLaunchIntentForPackage(GameVpn.pkg(c));
            if (g != null) c.startActivity(g);
        }, 800);
    }
}
