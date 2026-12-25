package com.fen.tsrealm;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;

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
        if (res == RESULT_OK && data != null) ShotService.start(this, res, data);
        finish();
    }
}
