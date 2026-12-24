package de.devsven.jarvis;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.ComponentName;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.ColorSpace;
import android.graphics.Path;
import android.hardware.HardwareBuffer;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.Display;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.net.URLEncoder;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Fernsteuerung (wie TeamViewer): Dieses Handy lässt sich von jedem Gerät im Jarvis-Netz steuern.
 * Bedienungshilfe "Jarvis Fernsteuerung" (einmal in Android einschalten). Sie wartet per Long-Poll am Jarvis-Server,
 * schickt dann Bildschirmfotos (takeScreenshot, ab Android 11, ohne Freigabe-Dialog pro Sitzung) und führt
 * Tippen/Wischen/Zurück/Home und Texteingaben aus. Zugang nur über den eigenen Jarvis-Server mit der App-Anmeldung.
 */
public class FernService extends AccessibilityService {
    private static volatile FernService self;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private volatile boolean alive;
    private volatile String sid = "";
    private volatile int wantW = 1080, quality = 60;
    private Thread loop;
    private static final Object WARTEN = new Object();
    private static boolean gerufen;

    /** Bedienungshilfe läuft: die Push-Verbindung meldet dieses Handy dann als steuerbar. */
    static boolean da() { return self != null; }

    /** Push-Verbindung: jemand will steuern (true) oder die Art der Verbindung hat sich geändert (false). */
    static void wecken(boolean neu) {
        synchronized (WARTEN) { if (neu) gerufen = true; WARTEN.notifyAll(); }
    }

    /** Ist die Bedienungshilfe in Android eingeschaltet? */
    static boolean enabled(Context c) {
        String on = Settings.Secure.getString(c.getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
        String me = new ComponentName(c, FernService.class).flattenToString();
        return on != null && (on.contains(me) || on.contains(c.getPackageName() + "/.FernService"));
    }

    static String status(Context c) {
        try {
            return new JSONObject().put("an", enabled(c)).put("laeuft", self != null).put("sdk", Build.VERSION.SDK_INT)
                    .put("aktiv", self != null && !self.sid.isEmpty()).toString();
        } catch (Exception e) {
            return "{}";
        }
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        self = this;
        alive = true;
        loop = new Thread(this::run, "jarvis-fern");
        loop.start();
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) { }

    @Override
    public void onInterrupt() { }

    @Override
    public void onDestroy() {
        alive = false;
        self = null;
        if (loop != null) loop.interrupt();
        super.onDestroy();
    }

    private String hostId() {
        return "and-" + Pin.prefs(this).getString("device", "x").replaceAll("[^A-Za-z0-9_-]", "");
    }

    private JSONArray mons() throws Exception {
        DisplayMetrics dm = getResources().getDisplayMetrics();
        android.view.WindowManager wm = getSystemService(android.view.WindowManager.class);
        int w = dm.widthPixels, h = dm.heightPixels;
        if (Build.VERSION.SDK_INT >= 30 && wm != null) {
            android.graphics.Rect b = wm.getMaximumWindowMetrics().getBounds();
            w = b.width();
            h = b.height();
        }
        return new JSONArray().put(new JSONObject().put("i", 0).put("w", w).put("h", h).put("x", 0).put("y", 0).put("primary", true));
    }

    private void run() {
        while (alive) {
            try {
                if (Pin.base(this).isEmpty() || Pin.prefs(this).getString("device", "").isEmpty()) {
                    Thread.sleep(30000);
                    continue;
                }
                // Läuft Push, reicht deren Verbindung (Strom im Standby). Sonst wie früher selbst fragen.
                synchronized (WARTEN) {
                    while (alive && !gerufen && Push.fernGebuendelt()) WARTEN.wait();
                    gerufen = false;
                }
                String name = Pin.prefs(this).getString("fernName", "");
                if (name.isEmpty()) name = (Build.MANUFACTURER.substring(0, 1).toUpperCase() + Build.MANUFACTURER.substring(1) + " " + Build.MODEL).trim();
                JSONObject o = new JSONObject().put("id", hostId()).put("name", name).put("art", "android")
                        .put("os", "Android " + Build.VERSION.RELEASE).put("mons", mons()).put("ver", "1")
                        .put("hinweis", Build.VERSION.SDK_INT < 30 ? "Bild braucht Android 11+" : "");
                Net.Result r = Net.json(this, "/j/fern/host/hello", o.toString(), 40000);
                if (r.code == 404 || r.code == 405) { Thread.sleep(300000); continue; }
                if (r.code != 200) { Thread.sleep(10000); continue; }
                JSONObject d = new JSONObject(r.body);
                String s = d.optString("sid", "");
                if (!s.isEmpty() && Build.VERSION.SDK_INT >= 30) {
                    sid = s;
                    wantW = d.optInt("w", 1080);
                    quality = d.optInt("q", 60);
                    String von = d.optString("von", "");
                    ui.post(() -> Toast.makeText(this, "Jarvis: Fernsteuerung aktiv" + (von.isEmpty() ? "" : " (" + von + ")"), Toast.LENGTH_LONG).show());
                    try {
                        session(s);
                    } finally {
                        sid = "";
                        ui.post(() -> Toast.makeText(this, "Jarvis: Fernsteuerung beendet", Toast.LENGTH_SHORT).show());
                    }
                }
            } catch (InterruptedException e) {
                return;
            } catch (Exception e) {
                try { Thread.sleep(10000); } catch (InterruptedException ie) { return; }
            }
        }
    }

    private void session(String s) throws Exception {
        final boolean[] stop = {false};
        Thread in = new Thread(() -> {
            int fails = 0;
            while (alive && !stop[0]) {
                try {
                    Net.Result r = Net.get(this, "/j/fern/host/input?sid=" + URLEncoder.encode(s, "UTF-8"), 30000);
                    JSONObject d = new JSONObject(r.body);
                    fails = 0;
                    JSONArray ev = d.optJSONArray("ev");
                    if (ev != null) for (int i = 0; i < ev.length(); i++) {
                        try { input(ev.getJSONObject(i)); } catch (Exception ignored) {}
                    }
                    if (d.optBoolean("stop")) stop[0] = true;
                } catch (Exception e) {
                    if (++fails > 5) stop[0] = true;
                    try { Thread.sleep(1000); } catch (InterruptedException ie) { return; }
                }
            }
        }, "jarvis-fern-in");
        in.start();
        int fails = 0;
        String sentMons = "";
        long lastShot = 0;
        try {
            while (alive && !stop[0]) {
                long wait = 340 - (System.currentTimeMillis() - lastShot);   // Android erlaubt höchstens ~3 Bildschirmfotos pro Sekunde
                if (wait > 0) Thread.sleep(wait);
                lastShot = System.currentTimeMillis();
                Bitmap bmp = shot();
                byte[] jpg = new byte[0];
                int w = 0, h = 0;
                if (bmp != null) {
                    w = bmp.getWidth();
                    h = bmp.getHeight();
                    Bitmap sc = bmp;
                    if (w > wantW) sc = Bitmap.createScaledBitmap(bmp, wantW, Math.max(1, Math.round(h * (float) wantW / w)), true);
                    ByteArrayOutputStream o = new ByteArrayOutputStream();
                    sc.compress(Bitmap.CompressFormat.JPEG, quality, o);
                    jpg = o.toByteArray();
                    if (sc != bmp) sc.recycle();
                    bmp.recycle();
                }
                String m = mons().toString();
                StringBuilder q = new StringBuilder("/j/fern/host/frame?sid=").append(URLEncoder.encode(s, "UTF-8"))
                        .append("&w=").append(w).append("&h=").append(h).append("&mon=0&same=").append(jpg.length == 0 ? 1 : 0);
                if (!m.equals(sentMons)) { q.append("&mons=").append(URLEncoder.encode(m, "UTF-8")); sentMons = m; }
                try {
                    Net.Result r = Net.bytes(this, q.toString(), "image/jpeg", jpg, 30000);
                    JSONObject d = new JSONObject(r.body);
                    fails = 0;
                    if (d.optBoolean("stop")) break;
                    wantW = d.optInt("w", wantW);
                    quality = d.optInt("q", quality);
                } catch (Exception e) {
                    if (++fails > 5) break;
                    Thread.sleep(1000);
                }
            }
        } finally {
            stop[0] = true;
            in.interrupt();
        }
    }

    /** Bildschirmfoto über die Bedienungshilfe (Android 11+). */
    private Bitmap shot() throws InterruptedException {
        if (Build.VERSION.SDK_INT < 30) return null;
        CountDownLatch done = new CountDownLatch(1);
        AtomicReference<Bitmap> out = new AtomicReference<>();
        Executor ex = Runnable::run;
        try {
            takeScreenshot(Display.DEFAULT_DISPLAY, ex, new TakeScreenshotCallback() {
                @Override
                public void onSuccess(ScreenshotResult res) {
                    try (HardwareBuffer hb = res.getHardwareBuffer()) {
                        ColorSpace cs = res.getColorSpace();
                        Bitmap hw = Bitmap.wrapHardwareBuffer(hb, cs);
                        if (hw != null) {
                            out.set(hw.copy(Bitmap.Config.ARGB_8888, false));
                            hw.recycle();
                        }
                    } catch (Exception ignored) {}
                    done.countDown();
                }

                @Override
                public void onFailure(int code) { done.countDown(); }
            });
        } catch (Exception e) {
            return null;
        }
        done.await(3, TimeUnit.SECONDS);
        return out.get();
    }

    private void gesture(Path p, long ms) {
        GestureDescription g = new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(p, 0, Math.max(1, ms))).build();
        ui.post(() -> dispatchGesture(g, null, null));
    }

    private void input(JSONObject e) {
        String t = e.optString("t");
        float x = (float) e.optDouble("x", 0), y = (float) e.optDouble("y", 0);
        switch (t) {
            case "tap": {
                Path p = new Path(); p.moveTo(x, y);
                gesture(p, 40);
                break;
            }
            case "long": {
                Path p = new Path(); p.moveTo(x, y);
                gesture(p, 800);
                break;
            }
            case "swipe": {
                Path p = new Path(); p.moveTo(x, y);
                p.lineTo((float) e.optDouble("x2", x), (float) e.optDouble("y2", y));
                gesture(p, Math.min(5000, Math.max(50, e.optLong("ms", 300))));
                break;
            }
            case "nav": {
                String a = e.optString("a");
                int g = "back".equals(a) ? GLOBAL_ACTION_BACK : "home".equals(a) ? GLOBAL_ACTION_HOME : "recents".equals(a) ? GLOBAL_ACTION_RECENTS
                        : "notifications".equals(a) ? GLOBAL_ACTION_NOTIFICATIONS : "quick".equals(a) ? GLOBAL_ACTION_QUICK_SETTINGS
                        : "power".equals(a) ? GLOBAL_ACTION_POWER_DIALOG : "lock".equals(a) && Build.VERSION.SDK_INT >= 28 ? GLOBAL_ACTION_LOCK_SCREEN : 0;
                if (g != 0) ui.post(() -> performGlobalAction(g));
                break;
            }
            case "text":
                type(e.optString("s"), false);
                break;
            case "key": {
                String k = e.optString("key");
                if ("Backspace".equals(k)) type("", true);
                else if ("Enter".equals(k)) enter();
                else if ("Escape".equals(k)) ui.post(() -> performGlobalAction(GLOBAL_ACTION_BACK));
                else if (k.length() == 1) type(k, false);
                break;
            }
            default:
                break;
        }
    }

    private AccessibilityNodeInfo focused() {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return null;
        AccessibilityNodeInfo f = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        return f != null && f.isEditable() ? f : null;
    }

    /** Text an der Cursor-Stelle einfügen (oder ein Zeichen löschen) im gerade aktiven Eingabefeld. */
    private void type(String add, boolean back) {
        ui.post(() -> {
            AccessibilityNodeInfo f = focused();
            if (f == null) return;
            CharSequence cur = f.getText();
            String txt = cur == null || f.isShowingHintText() ? "" : cur.toString();
            int s = f.getTextSelectionStart(), en = f.getTextSelectionEnd();
            if (s < 0 || s > txt.length()) s = txt.length();
            if (en < s || en > txt.length()) en = s;
            String nt;
            int pos;
            if (back) {
                if (s == en && s > 0) s--;
                nt = txt.substring(0, s) + txt.substring(en);
                pos = s;
            } else {
                nt = txt.substring(0, s) + add + txt.substring(en);
                pos = s + add.length();
            }
            Bundle b = new Bundle();
            b.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, nt);
            f.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, b);
            Bundle sel = new Bundle();
            sel.putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, pos);
            sel.putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, pos);
            f.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, sel);
        });
    }

    private void enter() {
        ui.post(() -> {
            AccessibilityNodeInfo f = focused();
            if (f == null) return;
            if (Build.VERSION.SDK_INT >= 30) {
                f.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.getId());
            }
        });
    }
}
