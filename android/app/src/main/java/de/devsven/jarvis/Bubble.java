package de.devsven.jarvis;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.provider.Settings;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Schwebender Jarvis-Kreis über anderen Apps (wie der Mini-Modus am PC).
 * Ziehen = verschieben, Tippen = kleines Menü: Sprechen, Bildschirm zeigen, Öffnen, Ausblenden, Beenden.
 */
final class Bubble {
    private final Context ctx;
    private final WindowManager wm;
    private FrameLayout ball;
    private LinearLayout menu;
    private WindowManager.LayoutParams lp;
    private boolean hiddenUntilOpen;

    Bubble(Context c) {
        ctx = c;
        wm = c.getSystemService(WindowManager.class);
    }

    static boolean allowed(Context c) {
        return Settings.canDrawOverlays(c);
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, ctx.getResources().getDisplayMetrics());
    }

    /** Anzeigen, wenn eingeschaltet, erlaubt und die App nicht offen ist. */
    void update(boolean want) {
        if (MainActivity.visible) hiddenUntilOpen = false;
        boolean show = want && allowed(ctx) && !MainActivity.visible && !hiddenUntilOpen;
        if (show && ball != null && !ball.isAttachedToWindow()) ball = null;  // von Android entfernt: neu anlegen
        if (show && ball == null) show();
        else if (!show && ball != null) hide();
    }

    void hide() {
        closeMenu();
        if (ball != null) {
            try { wm.removeView(ball); } catch (Exception ignored) {}
            ball = null;
        }
    }

    /** Kurz unsichtbar machen (für das Bildschirmfoto). */
    void setInvisible(boolean inv) {
        closeMenu();
        if (ball != null) ball.setVisibility(inv ? View.INVISIBLE : View.VISIBLE);
    }

    @SuppressLint("ClickableViewAccessibility")
    private void show() {
        int size = dp(58);
        ball = new FrameLayout(ctx);
        GradientDrawable bg = new GradientDrawable();
        bg.setShape(GradientDrawable.OVAL);
        bg.setColor(Color.parseColor("#E6050B14"));
        bg.setStroke(dp(2), Color.parseColor("#22D3EE"));
        ball.setBackground(bg);
        ball.setElevation(dp(8));
        ImageView icon = new ImageView(ctx);
        icon.setImageResource(R.mipmap.ic_launcher);
        int pad = dp(6);
        icon.setPadding(pad, pad, pad, pad);
        ball.addView(icon, new FrameLayout.LayoutParams(size, size));

        lp = new WindowManager.LayoutParams(size, size, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.TOP | Gravity.START;
        lp.x = Pin.prefs(ctx).getInt("bubbleX", dp(8));
        lp.y = Pin.prefs(ctx).getInt("bubbleY", dp(220));

        final float[] start = new float[4];
        final boolean[] moved = {false};
        ball.setOnTouchListener((v, e) -> {
            switch (e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    start[0] = e.getRawX(); start[1] = e.getRawY(); start[2] = lp.x; start[3] = lp.y;
                    moved[0] = false;
                    return true;
                case MotionEvent.ACTION_MOVE:
                    float dx = e.getRawX() - start[0], dy = e.getRawY() - start[1];
                    if (Math.abs(dx) > dp(6) || Math.abs(dy) > dp(6)) moved[0] = true;
                    if (moved[0]) {
                        closeMenu();
                        lp.x = (int) (start[2] + dx);
                        lp.y = (int) (start[3] + dy);
                        try { wm.updateViewLayout(ball, lp); } catch (Exception ignored) {}
                    }
                    return true;
                case MotionEvent.ACTION_UP:
                    if (moved[0]) Pin.prefs(ctx).edit().putInt("bubbleX", lp.x).putInt("bubbleY", lp.y).apply();
                    else toggleMenu();
                    return true;
                default:
                    return false;
            }
        });
        try {
            wm.addView(ball, lp);
        } catch (Exception e) {
            ball = null;  // nächster Versuch beim nächsten Umschalten bzw. spätestens nach einer Minute
            android.util.Log.w("JarvisKreis", "Kreis nicht angezeigt", e);
        }
    }

    private void toggleMenu() {
        if (menu != null) { closeMenu(); return; }
        menu = new LinearLayout(ctx);
        menu.setOrientation(LinearLayout.VERTICAL);
        menu.setBackground(new Hud.Frame(ctx));
        menu.setPadding(dp(8), dp(10), dp(8), dp(8));
        menu.setElevation(dp(12));
        menu.setMinimumWidth(dp(236));

        LinearLayout head = new LinearLayout(ctx);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.CENTER_VERTICAL);
        head.setPadding(dp(10), dp(2), dp(10), dp(8));
        TextView title = new TextView(ctx);
        title.setText("J.A.R.V.I.S");
        title.setTypeface(Hud.display(ctx), Typeface.BOLD);
        title.setTextSize(13);
        title.setLetterSpacing(0.18f);
        title.setTextColor(Hud.CYAN);
        title.setShadowLayer(dp(6), 0, 0, Hud.CYAN);
        head.addView(title, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        TextView state = new TextView(ctx);
        state.setText("● BEREIT");
        state.setTypeface(Hud.mono(ctx));
        state.setTextSize(10);
        state.setLetterSpacing(0.08f);
        state.setTextColor(Color.parseColor("#34D399"));
        head.addView(state);
        menu.addView(head);

        View rule = new View(ctx);
        GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,
                new int[]{Color.TRANSPARENT, Color.argb(160, 34, 211, 238), Color.TRANSPARENT});
        rule.setBackground(g);
        LinearLayout.LayoutParams rl = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(1));
        rl.setMargins(dp(6), 0, dp(6), dp(6));
        menu.addView(rule, rl);

        item(Hud.MIC, "Sprechen", "MIKRO", Hud.CYAN, () -> open(new Intent(ctx, MainActivity.class).setAction(Intent.ACTION_ASSIST)));
        item(Hud.SCREEN, "Bildschirm zeigen", "SCAN", Hud.CYAN, () -> ctx.startActivity(new Intent(ctx, ProjectionActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION)));
        item(Hud.OPEN, "Jarvis öffnen", "HUD", Hud.CYAN, () -> open(new Intent(ctx, MainActivity.class)));
        item(Hud.CLOSE, "Kreis ausblenden", "AUS", Hud.BAD, () -> { hiddenUntilOpen = true; hide(); });
        item(Hud.CLOSE, "Jarvis beenden", "ENDE", Hud.BAD, () -> BackgroundService.quitAll(ctx));

        WindowManager.LayoutParams m = new WindowManager.LayoutParams(WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH,
                PixelFormat.TRANSLUCENT);
        m.gravity = Gravity.TOP | Gravity.START;
        int screenW = ctx.getResources().getDisplayMetrics().widthPixels;
        boolean left = lp.x < screenW / 2;
        m.x = left ? lp.x + dp(66) : Math.max(0, lp.x - dp(246));
        m.y = lp.y;
        menu.setOnTouchListener((v, e) -> {
            if (e.getActionMasked() == MotionEvent.ACTION_OUTSIDE) closeMenu();
            return false;
        });
        menu.setAlpha(0f);
        menu.setScaleX(0.92f); menu.setScaleY(0.92f);
        menu.setPivotX(left ? 0 : dp(236)); menu.setPivotY(0);
        try {
            wm.addView(menu, m);
            menu.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(160).start();
        } catch (Exception e) { menu = null; }
    }

    private void item(int icon, String label, String tag, int color, Runnable r) {
        LinearLayout row = new LinearLayout(ctx);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(8), dp(7), dp(10), dp(7));
        GradientDrawable pressed = new GradientDrawable();
        pressed.setCornerRadius(dp(8));
        pressed.setColor(Color.argb(46, 34, 211, 238));
        pressed.setStroke(dp(1), Color.argb(120, 34, 211, 238));
        android.graphics.drawable.StateListDrawable st = new android.graphics.drawable.StateListDrawable();
        st.addState(new int[]{android.R.attr.state_pressed}, pressed);
        st.addState(new int[]{}, new android.graphics.drawable.ColorDrawable(Color.TRANSPARENT));
        row.setBackground(st);
        row.setClickable(true);

        row.addView(new Hud.Icon(ctx, icon, color), new LinearLayout.LayoutParams(dp(34), dp(34)));
        TextView t = new TextView(ctx);
        t.setText(label);
        t.setTextColor(color == Hud.BAD ? Color.parseColor("#FCA5A5") : Hud.TEXT);
        t.setTextSize(18);
        t.setTypeface(Hud.sans(ctx));
        t.setPadding(dp(12), 0, dp(12), 0);
        row.addView(t, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        TextView k = new TextView(ctx);
        k.setText(tag);
        k.setTypeface(Hud.mono(ctx));
        k.setTextSize(9);
        k.setLetterSpacing(0.1f);
        k.setTextColor(Hud.MUTED);
        row.addView(k);
        row.setOnClickListener(v -> { closeMenu(); r.run(); });
        menu.addView(row, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));
    }

    private void open(Intent i) {
        ctx.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP));
    }

    private void closeMenu() {
        if (menu != null) {
            try { wm.removeView(menu); } catch (Exception ignored) {}
            menu = null;
        }
    }
}
