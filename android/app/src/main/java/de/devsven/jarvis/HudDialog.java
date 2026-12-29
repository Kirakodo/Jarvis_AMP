package de.devsven.jarvis;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Rückfragen und Hinweise der App im Jarvis-Look (statt der grauen Android-Fenster).
 * Wird für Fehler beim Verbinden und für alert/confirm/prompt von Webseiten in der App genutzt.
 */
final class HudDialog {
    interface Done { void done(boolean ok, String value); }

    private HudDialog() {}

    /** Rückgabe: das offene Fenster (null, wenn die App gerade schließt), damit es sich von selbst schließen lässt. */
    static Dialog show(Activity a, String tag, String title, String text, String input,
                     String ok, String cancel, boolean danger, Done cb) {
        if (a.isFinishing()) { cb.done(false, null); return null; }
        Dialog d = new Dialog(a);
        d.requestWindowFeature(Window.FEATURE_NO_TITLE);
        d.setCancelable(cancel != null);
        boolean[] fired = {false};
        EditText[] field = {null};
        Runnable no = () -> { if (!fired[0]) { fired[0] = true; cb.done(false, null); } };

        int pad = dp(a, 18);
        LinearLayout box = new LinearLayout(a);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackground(new Hud.Frame(a));
        box.setPadding(pad, dp(a, 16), pad, dp(a, 14));

        int accent = danger ? Hud.BAD : Hud.CYAN;
        TextView t = new TextView(a);
        t.setText("●  " + (tag == null ? "J.A.R.V.I.S · RÜCKFRAGE" : tag));
        t.setTextColor(accent);
        t.setTypeface(Hud.mono(a));
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10.5f);
        t.setLetterSpacing(0.22f);
        box.addView(t);

        if (title != null && !title.isEmpty()) {
            TextView h = new TextView(a);
            h.setText(title);
            h.setTextColor(Hud.TEXT);
            h.setTypeface(Hud.sans(a));
            h.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
            h.setPadding(0, dp(a, 10), 0, 0);
            box.addView(h);
        }
        if (text != null && !text.isEmpty()) {
            TextView m = new TextView(a);
            m.setText(text);
            m.setTextColor(Hud.TEXT);
            m.setTypeface(Hud.sans(a));
            m.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
            m.setLineSpacing(0, 1.15f);
            m.setPadding(0, dp(a, 8), 0, 0);
            box.addView(m);
        }
        if (input != null) {
            EditText e = new EditText(a);
            e.setText(input);
            e.setSelectAllOnFocus(true);
            e.setInputType(InputType.TYPE_CLASS_TEXT);
            e.setTextColor(Hud.TEXT);
            e.setTypeface(Hud.sans(a));
            e.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
            GradientDrawable g = new GradientDrawable();
            g.setColor(Color.argb(90, 0, 0, 0));
            g.setCornerRadius(dp(a, 8));
            g.setStroke(dp(a, 1), Hud.CYAN);
            e.setBackground(g);
            e.setPadding(dp(a, 11), dp(a, 9), dp(a, 11), dp(a, 9));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            lp.topMargin = dp(a, 12);
            box.addView(e, lp);
            field[0] = e;
        }

        LinearLayout row = new LinearLayout(a);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.END);
        LinearLayout.LayoutParams rl = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        rl.topMargin = dp(a, 16);
        if (cancel != null) row.addView(button(a, cancel, false, Hud.MUTED), weight(a, false));
        row.addView(button(a, ok, true, accent), weight(a, true));
        box.addView(row, rl);

        View cancelBtn = cancel != null ? row.getChildAt(0) : null;
        View okBtn = row.getChildAt(row.getChildCount() - 1);
        okBtn.setOnClickListener(v -> {
            if (!fired[0]) { fired[0] = true; cb.done(true, field[0] == null ? null : field[0].getText().toString()); }
            d.dismiss();
        });
        if (cancelBtn != null) cancelBtn.setOnClickListener(v -> { no.run(); d.dismiss(); });
        d.setOnDismissListener(x -> no.run());

        d.setContentView(box);
        Window w = d.getWindow();
        if (w != null) {
            w.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            w.setLayout(Math.min(a.getResources().getDisplayMetrics().widthPixels - dp(a, 32), dp(a, 440)), ViewGroup.LayoutParams.WRAP_CONTENT);
            w.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            w.setDimAmount(0.7f);
            if (input != null) w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        }
        d.show();
        return d;
    }

    private static TextView button(Activity a, String label, boolean primary, int color) {
        TextView b = new TextView(a);
        b.setText(label.toUpperCase(java.util.Locale.GERMAN));
        b.setTextColor(color);
        b.setTypeface(Hud.mono(a));
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        b.setLetterSpacing(0.12f);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(a, 14), dp(a, 11), dp(a, 14), dp(a, 11));
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(a, 8));
        g.setColor(primary ? Color.argb(36, Color.red(color), Color.green(color), Color.blue(color)) : Color.argb(8, 255, 255, 255));
        g.setStroke(dp(a, 1), primary ? color : Color.argb(102, 34, 211, 238));
        b.setBackground(g);
        b.setClickable(true);
        return b;
    }

    private static LinearLayout.LayoutParams weight(Activity a, boolean last) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
        if (!last) p.rightMargin = dp(a, 10);
        return p;
    }

    private static int dp(Activity a, float v) { return Math.round(Hud.dp(a, v)); }
}
