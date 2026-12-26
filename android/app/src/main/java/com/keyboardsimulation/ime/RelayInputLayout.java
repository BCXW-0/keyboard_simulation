package com.keyboardsimulation.ime;

import android.content.Context;
import android.widget.LinearLayout;

/** Keeps the IME's weighted scrolling area bounded after the framework installs WRAP_CONTENT. */
final class RelayInputLayout extends LinearLayout {
    private int preferredHeight;

    RelayInputLayout(Context context) {
        super(context);
        setOrientation(VERTICAL);
    }

    void setPreferredHeight(int height) {
        preferredHeight = height;
        setMinimumHeight(height);
    }

    @Override protected void onMeasure(int widthSpec, int heightSpec) {
        int mode = MeasureSpec.getMode(heightSpec);
        if (preferredHeight > 0 && mode != MeasureSpec.EXACTLY) {
            int height = mode == MeasureSpec.AT_MOST
                ? Math.min(preferredHeight, MeasureSpec.getSize(heightSpec)) : preferredHeight;
            heightSpec = MeasureSpec.makeMeasureSpec(height, MeasureSpec.EXACTLY);
        }
        super.onMeasure(widthSpec, heightSpec);
    }
}
