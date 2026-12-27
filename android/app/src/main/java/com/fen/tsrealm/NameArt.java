package com.fen.tsrealm;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Typeface;

/** Vẽ tên nhân vật bằng font giống font trong game, để realm/tap_party.py so với chữ trên màn hình. */
public final class NameArt {
    private static final int SIZE = 40;
    private static Typeface face;

    private NameArt() {}

    /** {rộng, cao, độ đậm 0..255 từng điểm…}; null = không vẽ được. Chữ font không có (Thái, Hoa) thì Android tự lấy font máy. */
    public static synchronized int[] draw(String text) {
        try {
            if (face == null) face = Typeface.createFromAsset(TapService.app().getAssets(), "fonts/SourceSansPro-Semibold.ttf");
            Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
            p.setTypeface(face);
            p.setTextSize(SIZE);
            p.setColor(Color.WHITE);
            int w = (int) Math.ceil(p.measureText(text)) + SIZE, h = SIZE * 3;
            Bitmap b = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
            new Canvas(b).drawText(text, SIZE / 2f, SIZE * 2, p);
            int[] px = new int[w * h], out = new int[w * h + 2];
            b.getPixels(px, 0, w, 0, 0, w, h);
            b.recycle();
            out[0] = w;
            out[1] = h;
            for (int i = 0; i < px.length; i++) out[i + 2] = Color.alpha(px[i]);
            return out;
        } catch (Exception e) {
            return null;
        }
    }
}
