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
 * Ziehen = verschieben, Tippen = kleines Menü: Sprechen, Bildschirm zeigen, Öffnen, Ausblenden.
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
            ball = null;
        }
    }

    private void toggleMenu() {
        if (menu != null) { closeMenu(); return; }
        menu = new LinearLayout(ctx);
        menu.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(12));
        bg.setColor(Color.parseColor("#F00B2238"));
        bg.setStroke(dp(1), Color.parseColor("#8022D3EE"));
        menu.setBackground(bg);
        menu.setPadding(dp(6), dp(6), dp(6), dp(6));
        menu.setElevation(dp(10));
        item("🎤  Sprechen", () -> open(new Intent(ctx, MainActivity.class).setAction(Intent.ACTION_ASSIST)));
        item("🖥  Bildschirm zeigen", () -> ctx.startActivity(new Intent(ctx, ProjectionActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION)));
        item("◎  Jarvis öffnen", () -> open(new Intent(ctx, MainActivity.class)));
        item("✕  Kreis ausblenden", () -> { hiddenUntilOpen = true; hide(); });

        WindowManager.LayoutParams m = new WindowManager.LayoutParams(WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH,
                PixelFormat.TRANSLUCENT);
        m.gravity = Gravity.TOP | Gravity.START;
        int screenW = ctx.getResources().getDisplayMetrics().widthPixels;
        boolean left = lp.x < screenW / 2;
        m.x = left ? lp.x + dp(64) : Math.max(0, lp.x - dp(210));
        m.y = lp.y;
        menu.setOnTouchListener((v, e) -> {
            if (e.getActionMasked() == MotionEvent.ACTION_OUTSIDE) closeMenu();
            return false;
        });
        try { wm.addView(menu, m); } catch (Exception e) { menu = null; }
    }

    private void item(String label, Runnable r) {
        TextView t = new TextView(ctx);
        t.setText(label);
        t.setTextColor(Color.parseColor("#E6FDFF"));
        t.setTextSize(16);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(dp(14), dp(10), dp(18), dp(10));
        t.setOnClickListener(v -> { closeMenu(); r.run(); });
        menu.addView(t);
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
