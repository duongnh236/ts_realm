package com.fen.tsrealm;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;

/** Xếp con theo hàng, hết chỗ thì xuống dòng (chip skill). */
class Flow extends ViewGroup {
    private final int gap;

    Flow(Context c, int gapPx) {
        super(c);
        gap = gapPx;
    }

    @Override
    protected void onMeasure(int wSpec, int hSpec) {
        int full = MeasureSpec.getSize(wSpec);
        int maxW = Math.max(1, full - getPaddingLeft() - getPaddingRight());
        int x = 0, y = 0, rowH = 0;
        for (int i = 0; i < getChildCount(); i++) {
            View v = getChildAt(i);
            if (v.getVisibility() == GONE) continue;
            v.measure(MeasureSpec.makeMeasureSpec(maxW, MeasureSpec.AT_MOST), MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
            int w = v.getMeasuredWidth(), h = v.getMeasuredHeight();
            if (x > 0 && x + w > maxW) {
                x = 0;
                y += rowH + gap;
                rowH = 0;
            }
            x += w + gap;
            rowH = Math.max(rowH, h);
        }
        setMeasuredDimension(full, y + rowH + getPaddingTop() + getPaddingBottom());   // tính cả padding: không cắt hàng đầu / cuối
    }

    @Override
    protected void onLayout(boolean changed, int l, int t, int r, int b) {
        int maxW = r - l - getPaddingLeft() - getPaddingRight();
        int x = 0, y = 0, rowH = 0;
        int px = getPaddingLeft(), py = getPaddingTop();
        for (int i = 0; i < getChildCount(); i++) {
            View v = getChildAt(i);
            if (v.getVisibility() == GONE) continue;
            int w = v.getMeasuredWidth(), h = v.getMeasuredHeight();
            if (x > 0 && x + w > maxW) {
                x = 0;
                y += rowH + gap;
                rowH = 0;
            }
            v.layout(px + x, py + y, px + x + w, py + y + h);
            x += w + gap;
            rowH = Math.max(rowH, h);
        }
    }
}
