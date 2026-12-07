package de.devsven.jarvis;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.DisplayMetrics;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Jarvis im Hintergrund:
 * - meldet jede Minute die Werte dieses Handys (RAM, Speicher, Akku, Netz) an den Server,
 * - zeigt den schwebenden Kreis über anderen Apps (wenn eingeschaltet),
 * - hört auf das Wachwort (wenn eingeschaltet),
 * - macht auf Wunsch ein Bildschirmfoto und schickt es an Jarvis.
 * Android verlangt dafür eine dauerhafte Benachrichtigung. "Beenden" darin (oder im HUD Mehr → Beenden, oder im Kreis-Menü)
 * schließt Jarvis komplett: Fenster, Kreis, Wachwort, Werte-Meldung. Auch nach einem Neustart des Handys bleibt Jarvis aus,
 * bis die App wieder geöffnet wird.
 */
public class BackgroundService extends Service {
    static final String STOP = "de.devsven.jarvis.STOP", REFRESH = "de.devsven.jarvis.REFRESH", SHOT = "de.devsven.jarvis.SHOT";
    private static final long EVERY_MS = 60_000;

    private final Handler h = new Handler(Looper.getMainLooper());
    private final ExecutorService ex = Executors.newSingleThreadExecutor();
    private Bubble bubble;
    private WakeListener wake;
    private int types = -1;
    private boolean micType;
    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            ex.execute(BackgroundService.this::sendStats);
            h.postDelayed(this, EVERY_MS);
        }
    };

    /** Jarvis komplett beenden: Dienst stoppen, App-Fenster schließen (auch aus "Zuletzt verwendet"), Prozess beenden. */
    static void quitAll(Context c) {
        Context app = c.getApplicationContext();
        Pin.prefs(app).edit().putBoolean("quit", true).commit();
        MainActivity.quitting = true;
        MainActivity.closeAll();
        try { app.stopService(new Intent(app, BackgroundService.class)); } catch (Exception ignored) {}
        android.webkit.CookieManager.getInstance().flush();
        // Kurz warten, damit Fenster und Dienst sauber zu sind, dann den ganzen Prozess beenden
        new Handler(Looper.getMainLooper()).postDelayed(() -> android.os.Process.killProcess(android.os.Process.myPid()), 600);
    }

    static void start(Context c) {
        if (Pin.prefs(c).getBoolean("quit", false)) return;
        if (Pin.base(c).isEmpty() || Pin.prefs(c).getString("device", "").isEmpty()) return;
        try {
            c.startForegroundService(new Intent(c, BackgroundService.class));
        } catch (Exception ignored) {
            // z. B. wenn Android den Start gerade nicht erlaubt; beim nächsten Öffnen erneut
        }
    }

    /** Einstellungen neu anwenden (Kreis, Wachwort). fromApp = die App ist gerade sichtbar (nur dann darf das Mikro starten). */
    static void refresh(Context c, boolean fromApp) {
        if (Pin.base(c).isEmpty() || MainActivity.quitting || Pin.prefs(c).getBoolean("quit", false)) return;
        try {
            c.startForegroundService(new Intent(c, BackgroundService.class).setAction(REFRESH).putExtra("fromApp", fromApp));
        } catch (Exception ignored) {}
    }

    private Notification note() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("jarvis_bg", "Jarvis im Hintergrund", NotificationManager.IMPORTANCE_MIN));
        PendingIntent open = PendingIntent.getActivity(this, 1,
                new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 2,
                new Intent(this, BackgroundService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        boolean listening = wake != null && wake.running();
        return new Notification.Builder(this, "jarvis_bg")
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle(listening ? "Jarvis hört auf das Wachwort" : "Jarvis ist verbunden")
                .setContentText(listening ? "Sag „Jarvis …“, auch wenn die App zu ist" : "Meldet die Werte dieses Handys an deinen Jarvis-Server")
                .setOngoing(true)
                .setContentIntent(open)
                .addAction(new Notification.Action.Builder(null, "Beenden", stop).build())
                .build();
    }

    /** Vordergrund mit den gerade nötigen Arten (Android 14 verlangt die Art passend zur Nutzung). */
    private void foreground(boolean mic, boolean projection) {
        if (Build.VERSION.SDK_INT < 29) { startForeground(1, note()); return; }
        int t = Build.VERSION.SDK_INT >= 34 ? ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE : 0;
        if (mic) t |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
        if (projection) t |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION;
        try {
            startForeground(1, note(), t);
            types = t;
            micType = mic;
        } catch (Exception e) {
            // Mikro darf aus dem Hintergrund nicht starten: ohne Mikro weiter
            int base = Build.VERSION.SDK_INT >= 34 ? ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE : 0;
            try { startForeground(1, note(), base); } catch (Exception ignored) {}
            types = base;
            micType = false;
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        bubble = new Bubble(this);
        wake = new WakeListener(this);
        foreground(false, false);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String a = intent == null ? null : intent.getAction();
        if (STOP.equals(a)) {
            h.removeCallbacksAndMessages(null);
            wake.stop();
            bubble.hide();
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
            quitAll(this);
            return START_NOT_STICKY;
        }
        if (SHOT.equals(a)) {
            shot(intent.getIntExtra("code", 0), intent.getParcelableExtra("data"));
            return START_STICKY;
        }
        apply(intent != null && intent.getBooleanExtra("fromApp", false));
        h.removeCallbacks(tick);
        h.post(tick);
        return START_STICKY;
    }

    private void apply(boolean fromApp) {
        SharedPreferences p = Pin.prefs(this);
        bubble.update(p.getBoolean("bubble", false));
        boolean wantWake = p.getBoolean("wakeBg", false)
                && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        if (wantWake && !micType && fromApp) foreground(true, false);
        // Solange die App offen ist, hört das HUD selbst zu (Mikro nicht doppelt belegen)
        if (wantWake && micType && !MainActivity.visible) {
            if (!wake.running()) wake.start();
        } else if (wake.running()) {
            wake.stop();
        }
        if (!wantWake && micType) foreground(false, false);
        else getSystemService(NotificationManager.class).notify(1, note());
    }

    @Override
    public void onDestroy() {
        h.removeCallbacksAndMessages(null);
        wake.stop();
        bubble.hide();
        ex.shutdown();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    /** POST /j/device-stats, genau wie das HUD, mit gespeicherter Geräte-Kennung und Anmeldung. */
    private void sendStats() {
        if (Pin.prefs(this).getString("device", "").isEmpty()) return;
        try {
            JSONObject o = new JSONObject(DeviceInfo.get(this));
            o.put("background", true);
            Net.json(this, "/j/device-stats", o.toString());
        } catch (Exception ignored) {
            // Server kurz weg: beim nächsten Mal wieder
        }
    }

    // ---------- Bildschirm zeigen ----------

    private void shot(int code, Intent data) {
        if (data == null) return;
        foreground(micType, true);
        MediaProjection mp;
        try {
            mp = getSystemService(MediaProjectionManager.class).getMediaProjection(code, data);
        } catch (Exception e) {
            foreground(micType, false);
            return;
        }
        if (mp == null) { foreground(micType, false); return; }
        bubble.setInvisible(true);
        DisplayMetrics dm = getResources().getDisplayMetrics();
        int w = dm.widthPixels, hgt = dm.heightPixels;
        // Nicht größer als nötig: lange Seite max. 1600 px
        float scale = Math.min(1f, 1600f / Math.max(w, hgt));
        int sw = Math.round(w * scale), sh = Math.round(hgt * scale);
        ImageReader ir = ImageReader.newInstance(sw, sh, PixelFormat.RGBA_8888, 2);
        mp.registerCallback(new MediaProjection.Callback() {}, h);
        VirtualDisplay vd = mp.createVirtualDisplay("jarvis-shot", sw, sh, dm.densityDpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, ir.getSurface(), null, h);
        // Kurz warten, bis der Freigabe-Dialog weg ist
        h.postDelayed(() -> {
            Bitmap bmp = null;
            try (Image img = ir.acquireLatestImage()) {
                if (img != null) {
                    Image.Plane pl = img.getPlanes()[0];
                    ByteBuffer buf = pl.getBuffer();
                    int rowPad = pl.getRowStride() - pl.getPixelStride() * sw;
                    Bitmap full = Bitmap.createBitmap(sw + rowPad / pl.getPixelStride(), sh, Bitmap.Config.ARGB_8888);
                    full.copyPixelsFromBuffer(buf);
                    bmp = Bitmap.createBitmap(full, 0, 0, sw, sh);
                }
            } catch (Exception ignored) {}
            try { vd.release(); } catch (Exception ignored) {}
            try { mp.stop(); } catch (Exception ignored) {}
            ir.close();
            bubble.setInvisible(false);
            foreground(micType, false);
            if (bmp == null) {
                Toast.makeText(this, "Bildschirmfoto ging nicht", Toast.LENGTH_SHORT).show();
                return;
            }
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            bmp.compress(Bitmap.CompressFormat.JPEG, 85, o);
            byte[] jpg = o.toByteArray();
            Toast.makeText(this, "Bildschirm geht an Jarvis …", Toast.LENGTH_SHORT).show();
            ex.execute(() -> {
                try {
                    Net.Result r = Net.multipart(this, "/share", new String[]{"text", "Was siehst du auf meinem Bildschirm?"},
                            "file", "bildschirm.jpg", "image/jpeg", jpg);
                    String loc = r.location != null ? r.location : "/?app=1";
                    h.post(() -> startActivity(new Intent(this, MainActivity.class)
                            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP)
                            .putExtra("path", loc.startsWith("http") ? loc.replaceFirst("^https?://[^/]+", "") : loc)));
                } catch (Exception e) {
                    h.post(() -> Toast.makeText(this, "Jarvis nicht erreichbar", Toast.LENGTH_SHORT).show());
                }
            });
        }, 700);
    }
}
