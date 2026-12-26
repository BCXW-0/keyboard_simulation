package com.keyboardsimulation.ime;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

final class RelayUi {
    static final int BACKGROUND = Color.rgb(241, 245, 250);
    static final int INK = Color.rgb(23, 37, 59);
    static final int MUTED = Color.rgb(75, 95, 120);
    static final int BLUE = Color.rgb(23, 78, 166);
    static final int RED = Color.rgb(166, 36, 36);
    private RelayUi() {}

    static int dp(Context context, int value) {
        return Math.round(value * context.getResources().getDisplayMetrics().density);
    }

    static LinearLayout column(Context context) {
        LinearLayout result = new LinearLayout(context);
        result.setOrientation(LinearLayout.VERTICAL);
        return result;
    }

    static TextView text(Context context, String value, int size, boolean bold) {
        TextView result = new TextView(context);
        result.setText(value);
        result.setTextSize(size);
        result.setTextColor(bold ? INK : MUTED);
        if (bold) result.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        result.setPadding(0, dp(context, 4), 0, dp(context, 4));
        return result;
    }

    static Button button(Context context, String value, boolean primary, View.OnClickListener listener) {
        Button result = new Button(context);
        result.setText(value);
        result.setTextSize(14);
        result.setAllCaps(false);
        result.setMinHeight(dp(context, 48));
        result.setMinimumHeight(dp(context, 48));
        result.setMinWidth(0);
        result.setMinimumWidth(0);
        result.setGravity(Gravity.CENTER);
        result.setPadding(dp(context, 10), dp(context, 4), dp(context, 10), dp(context, 4));
        result.setBackground(round(context, primary ? BLUE : Color.WHITE, primary ? BLUE : 0xFF9AAAC0));
        int[][] states = new int[][] { new int[] {-android.R.attr.state_enabled}, new int[] {} };
        result.setBackgroundTintList(new ColorStateList(states, new int[] { 0xFFDFE6EF, primary ? BLUE : Color.WHITE }));
        result.setTextColor(new ColorStateList(states, new int[] { 0xFF586A80, primary ? Color.WHITE : BLUE }));
        result.setOnClickListener(listener);
        return result;
    }

    static GradientDrawable round(Context context, int color, int border) {
        GradientDrawable background = new GradientDrawable();
        background.setColor(color);
        background.setCornerRadius(dp(context, 10));
        background.setStroke(dp(context, 1), border);
        return background;
    }

    static void row(LinearLayout parent, View... children) {
        LinearLayout row = new LinearLayout(parent.getContext());
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setOrientation(LinearLayout.HORIZONTAL);
        for (int i = 0; i < children.length; i++) {
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1);
            if (i > 0) params.setMarginStart(dp(parent.getContext(), 8));
            row.addView(children[i], params);
        }
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(parent.getContext(), 6);
        parent.addView(row, params);
    }
}
