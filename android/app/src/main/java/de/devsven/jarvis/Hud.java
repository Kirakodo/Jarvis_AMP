package de.devsven.jarvis;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.util.TypedValue;
import android.view.View;

/** Zeichen-Bausteine im Jarvis-HUD-Look (Rahmen mit Eckwinkeln, Linien-Symbole, Schriften). */
final class Hud {
    static final int CYAN = Color.parseColor("#22D3EE");
    static final int GLOW = Color.parseColor("#7DF9FF");
    static final int TEXT = Color.parseColor("#E6FDFF");
    static final int MUTED = Color.parseColor("#7FA9C0");
    static final int BAD = Color.parseColor("#F87171");

    private static Typeface display, sans, mono;

    private Hud() {}

    static float dp(Context c, float v) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, c.getResources().getDisplayMetrics());
    }

    private static Typeface font(Context c, String file, Typeface fallback) {
        try { return Typeface.createFromAsset(c.getAssets(), "fonts/" + file); } catch (Exception e) { return fallback; }
    }

    static Typeface display(Context c) { if (display == null) display = font(c, "orbitron.ttf", Typeface.DEFAULT_BOLD); return display; }
    static Typeface sans(Context c) { if (sans == null) sans = font(c, "rajdhani-600.ttf", Typeface.DEFAULT_BOLD); return sans; }
    static Typeface mono(Context c) { if (mono == null) mono = font(c, "jetbrains-mono.ttf", Typeface.MONOSPACE); return mono; }

    /** Dunkles Panel mit feinem Rand, leuchtenden Eckwinkeln und Lichtkante oben. */
    static final class Frame extends Drawable {
        private final float d;
        private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG), line = new Paint(Paint.ANTI_ALIAS_FLAG),
                corner = new Paint(Paint.ANTI_ALIAS_FLAG), top = new Paint(Paint.ANTI_ALIAS_FLAG);

        Frame(Context c) {
            d = dp(c, 1);
            line.setStyle(Paint.Style.STROKE); line.setStrokeWidth(d); line.setColor(Color.argb(90, 34, 211, 238));
            corner.setStyle(Paint.Style.STROKE); corner.setStrokeWidth(2 * d); corner.setColor(CYAN);
            corner.setStrokeCap(Paint.Cap.SQUARE); corner.setShadowLayer(6 * d, 0, 0, CYAN);
            top.setStrokeWidth(d);
        }

        @Override public void draw(Canvas cv) {
            Rect b = getBounds();
            float r = 10 * d, in = d, L = 16 * d;
            RectF f = new RectF(b.left + in, b.top + in, b.right - in, b.bottom - in);
            fill.setShader(new LinearGradient(0, b.top, 0, b.bottom, Color.parseColor("#F50B2238"), Color.parseColor("#F5050B14"), Shader.TileMode.CLAMP));
            cv.drawRoundRect(f, r, r, fill);
            cv.drawRoundRect(f, r, r, line);
            top.setShader(new LinearGradient(f.left, 0, f.right, 0,
                    new int[]{Color.TRANSPARENT, GLOW, Color.TRANSPARENT}, null, Shader.TileMode.CLAMP));
            cv.drawLine(f.left + r, f.top, f.right - r, f.top, top);
            Path p = new Path();
            p.moveTo(f.left, f.top + L); p.lineTo(f.left, f.top + r * .4f); p.quadTo(f.left, f.top, f.left + r * .4f, f.top); p.lineTo(f.left + L, f.top);
            p.moveTo(f.right - L, f.top); p.lineTo(f.right - r * .4f, f.top); p.quadTo(f.right, f.top, f.right, f.top + r * .4f); p.lineTo(f.right, f.top + L);
            p.moveTo(f.left, f.bottom - L); p.lineTo(f.left, f.bottom - r * .4f); p.quadTo(f.left, f.bottom, f.left + r * .4f, f.bottom); p.lineTo(f.left + L, f.bottom);
            p.moveTo(f.right - L, f.bottom); p.lineTo(f.right - r * .4f, f.bottom); p.quadTo(f.right, f.bottom, f.right, f.bottom - r * .4f); p.lineTo(f.right, f.bottom - L);
            cv.drawPath(p, corner);
        }

        @Override public void setAlpha(int a) {}
        @Override public void setColorFilter(ColorFilter cf) {}
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    }

    static final int MIC = 0, SCREEN = 1, OPEN = 2, CLOSE = 3;

    /** Linien-Symbol in einem Ring, wie die Symbole im HUD. */
    static final class Icon extends View {
        private final int kind, color;
        private final Paint ring = new Paint(Paint.ANTI_ALIAS_FLAG), stroke = new Paint(Paint.ANTI_ALIAS_FLAG), bg = new Paint(Paint.ANTI_ALIAS_FLAG);

        Icon(Context c, int kind, int color) {
            super(c);
            this.kind = kind; this.color = color;
            float d = dp(c, 1);
            setLayerType(LAYER_TYPE_SOFTWARE, null);
            bg.setColor(Color.argb(36, Color.red(color), Color.green(color), Color.blue(color)));
            ring.setStyle(Paint.Style.STROKE); ring.setStrokeWidth(d); ring.setColor(Color.argb(140, Color.red(color), Color.green(color), Color.blue(color)));
            stroke.setStyle(Paint.Style.STROKE); stroke.setStrokeWidth(1.8f * d); stroke.setColor(color);
            stroke.setStrokeCap(Paint.Cap.ROUND); stroke.setStrokeJoin(Paint.Join.ROUND); stroke.setShadowLayer(4 * d, 0, 0, color);
        }

        @Override protected void onDraw(Canvas cv) {
            float w = getWidth(), h = getHeight(), cx = w / 2, cy = h / 2, R = Math.min(w, h) / 2 - 2, s = R * .5f;
            cv.drawCircle(cx, cy, R, bg);
            cv.drawCircle(cx, cy, R, ring);
            switch (kind) {
                case MIC:
                    cv.drawRoundRect(new RectF(cx - s * .38f, cy - s, cx + s * .38f, cy + s * .2f), s * .38f, s * .38f, stroke);
                    cv.drawArc(new RectF(cx - s * .7f, cy - s * .55f, cx + s * .7f, cy + s * .55f), 0, 180, false, stroke);
                    cv.drawLine(cx, cy + s * .55f, cx, cy + s * .95f, stroke);
                    cv.drawLine(cx - s * .4f, cy + s * .95f, cx + s * .4f, cy + s * .95f, stroke);
                    break;
                case SCREEN:
                    cv.drawRoundRect(new RectF(cx - s, cy - s * .7f, cx + s, cy + s * .45f), s * .12f, s * .12f, stroke);
                    cv.drawLine(cx, cy + s * .45f, cx, cy + s * .85f, stroke);
                    cv.drawLine(cx - s * .45f, cy + s * .85f, cx + s * .45f, cy + s * .85f, stroke);
                    break;
                case OPEN:
                    cv.drawCircle(cx, cy, s * .85f, stroke);
                    cv.drawCircle(cx, cy, s * .3f, stroke);
                    break;
                default:
                    cv.drawLine(cx - s * .55f, cy - s * .55f, cx + s * .55f, cy + s * .55f, stroke);
                    cv.drawLine(cx + s * .55f, cy - s * .55f, cx - s * .55f, cy + s * .55f, stroke);
            }
        }
    }
}
