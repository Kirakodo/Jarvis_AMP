package de.devsven.jarvis;

import android.Manifest;
import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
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
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.DisplayMetrics;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Jarvis im Hintergrund:
 * - meldet die Werte dieses Handys (RAM, Speicher, Akku, Netz) an den Server: jede Minute, bei ausgeschaltetem Display alle 15 Minuten,
 * - zeigt den schwebenden Kreis über anderen Apps (wenn eingeschaltet),
 * - hört auf das Wachwort (wenn eingeschaltet),
 * - schreibt im Zuhör-Modus weiter mit, wenn die App zu oder das Display aus ist,
 * - macht auf Wunsch ein Bildschirmfoto und schickt es an Jarvis.
 * Android verlangt dafür eine dauerhafte Benachrichtigung. "Beenden" darin (oder im HUD Mehr → Beenden, oder im Kreis-Menü)
 * schließt Jarvis komplett: Fenster, Kreis, Wachwort, Werte-Meldung. Auch nach einem Neustart des Handys bleibt Jarvis aus,
 * bis die App wieder geöffnet wird.
 */
public class BackgroundService extends Service {
    static final String STOP = "de.devsven.jarvis.STOP", REFRESH = "de.devsven.jarvis.REFRESH", SHOT = "de.devsven.jarvis.SHOT",
            LISTEN_STOP = "de.devsven.jarvis.LISTEN_STOP";
    private static final long EVERY_MS = 60_000, STANDBY_MS = 15 * 60_000;
    /** Laufender Dienst (für den Kreis direkt aus der App, ohne neuen Dienst-Start). */
    private static volatile BackgroundService self;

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
            ex.execute(BackgroundService.this::checkListen);
            ex.execute(() -> Widgets.tick(BackgroundService.this));
            bubble();  // Kreis selbst heilen (z. B. wenn Android ihn entfernt hat)
            tickT = SystemClock.elapsedRealtime();
            // Display aus: niemand sieht die Werte. Nur im Zuhör-Modus weiter jede Minute (merkt, wenn er am PC beendet wurde).
            boolean wach = getSystemService(PowerManager.class).isInteractive() || Pin.prefs(BackgroundService.this).getBoolean("listenOn", false);
            h.postDelayed(this, wach ? EVERY_MS : STANDBY_MS);
        }
    };
    private long tickT;
    /** Display an/aus: Werte und Widgets sofort nachholen, danach wieder im Minutentakt. */
    private final BroadcastReceiver display = new BroadcastReceiver() {
        @Override
        public void onReceive(Context c, Intent i) {
            h.removeCallbacks(tick);
            boolean an = Intent.ACTION_SCREEN_ON.equals(i.getAction());
            long rest = (an ? EVERY_MS : STANDBY_MS) - (SystemClock.elapsedRealtime() - tickT);
            h.postDelayed(tick, Pin.prefs(c).getBoolean("listenOn", false) ? Math.min(rest, EVERY_MS) : Math.max(0, rest));
            if (an) { bubble(); hoeren(); }
        }
    };

    /** Jarvis komplett beenden: Dienst stoppen, App-Fenster schließen (auch aus "Zuletzt verwendet"), Prozess beenden. */
    static void quitAll(Context c) {
        Context app = c.getApplicationContext();
        Pin.prefs(app).edit().putBoolean("quit", true).commit();
        MainActivity.quitting = true;
        HandyKi.beenden();
        MainActivity.closeAll();
        try { app.stopService(new Intent(app, BackgroundService.class)); } catch (Exception ignored) {}
        android.webkit.CookieManager.getInstance().flush();
        // Kurz warten, damit Fenster und Dienst sauber zu sind, dann den ganzen Prozess beenden
        new Handler(Looper.getMainLooper()).postDelayed(() -> android.os.Process.killProcess(android.os.Process.myPid()), 600);
    }

    /** Schalter „Im Hintergrund“ (HUD Mehr): aus = kein Dienst, kein Kreis, kein Wachwort, nichts läuft, wenn die App zu ist. */
    static boolean off(Context c) { return Pin.prefs(c).getBoolean("bgOff", false); }

    static void stop(Context c) {
        try { c.stopService(new Intent(c, BackgroundService.class)); } catch (Exception ignored) {}
    }

    static void start(Context c) {
        if (Pin.prefs(c).getBoolean("quit", false)) return;
        if (off(c)) return;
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
        if (off(c)) { stop(c); return; }
        try {
            c.startForegroundService(new Intent(c, BackgroundService.class).setAction(REFRESH).putExtra("fromApp", fromApp));
        } catch (Exception ignored) {}
    }

    private Notification note() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        // Nur verbunden = keine sichtbare Meldung (Kanal ab Werk stumm/aus, Dienst läuft trotzdem).
        // Wachwort/Zuhören = sichtbare, leise Meldung mit „Zuhören beenden“.
        try { nm.deleteNotificationChannel("jarvis_bg"); } catch (Exception ignored) {}
        NotificationChannel still = new NotificationChannel("jarvis_still", "Jarvis verbunden (ausgeblendet)", NotificationManager.IMPORTANCE_NONE);
        still.setShowBadge(false);
        nm.createNotificationChannel(still);
        nm.createNotificationChannel(new NotificationChannel("jarvis_aktiv", "Jarvis hört zu", NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 1,
                new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 2,
                new Intent(this, BackgroundService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        boolean listening = wake != null && wake.running();
        boolean notes = listening && wake.listening();
        Notification.Builder b = new Notification.Builder(this, listening ? "jarvis_aktiv" : "jarvis_still")
                .setSmallIcon(R.drawable.ic_stat_jarvis)
                .setContentTitle(notes ? "Jarvis hört zu und schreibt mit" : listening ? "Jarvis hört auf das Wachwort" : "Jarvis ist verbunden")
                .setContentText(notes ? "Display darf aus sein. Beenden: „Zuhören beenden“ sagen oder hier tippen"
                        : listening ? "Sag „Jarvis …“, auch wenn die App zu ist" : "Meldet die Werte dieses Handys an deinen Jarvis-Server")
                .setOngoing(true)
                .setContentIntent(open);
        if (notes) {
            PendingIntent end = PendingIntent.getService(this, 3,
                    new Intent(this, BackgroundService.class).setAction(LISTEN_STOP), PendingIntent.FLAG_IMMUTABLE);
            b.addAction(new Notification.Action.Builder(null, "Zuhören beenden", end).build());
        }
        return b.addAction(new Notification.Action.Builder(null, "Beenden", stop).build()).build();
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
        Absturz.installieren(this);
        bubble = new Bubble(this);
        self = this;
        wake = new WakeListener(this, () -> h.post(() -> apply(false)));
        IntentFilter f = new IntentFilter(Intent.ACTION_SCREEN_ON);
        f.addAction(Intent.ACTION_SCREEN_OFF);
        registerReceiver(display, f);  // nur vom System, keine anderen Apps
        foreground(false, false);
        WlanWaechter.start(this);  // Echo/R1: verlorenes WLAN selbst neu verbinden
        Push.start(this);  // Benachrichtigungen vom eigenen Server (Long-Poll)
        DiagHost.start(this);  // Diagnose aus der Ferne (vom PC/Handy/HUD)
        PushJob.schedule(this);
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
        if (LISTEN_STOP.equals(a)) {
            ex.execute(this::stopListen);
            return START_STICKY;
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

    /** Kreis zeigen/verstecken: eingeschaltet, Freigabe da, App nicht im Vordergrund. */
    private void bubble() {
        bubble.update(Pin.prefs(this).getBoolean("bubble", false));
    }

    /** App geht in den Hintergrund oder kommt zurück: Kreis sofort umschalten, auch wenn Android
     *  gerade keinen neuen Dienst-Start erlaubt. true = der Dienst lief und hat es erledigt. */
    static boolean bubbleNow() {
        BackgroundService s = self;
        if (s == null) return false;
        s.h.post(s::bubble);
        s.h.postDelayed(s::bubble, 700);  // nochmal, falls die App noch nicht ganz weg war
        return true;
    }

    private void apply(boolean fromApp) {
        SharedPreferences p = Pin.prefs(this);
        bubble();
        boolean mic = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        boolean wantListen = mic && p.getBoolean("listenOn", false);
        boolean wantMic = wantListen || (mic && p.getBoolean("wakeBg", false));
        if (wantMic && !micType && fromApp) foreground(true, false);
        wake.setListen(wantListen, this::listenEnded);
        // Solange die App offen ist, hört das HUD selbst zu (Mikro nicht doppelt belegen). Am Echo/R1 hört immer das HUD:
        // zwei Aufnahmen gleichzeitig schaltet Android 11 eine davon stumm (Sven 20.12.: „hört mich nicht“).
        hoeren();
        if (!wantMic && micType) foreground(false, false);
        else getSystemService(NotificationManager.class).notify(1, note());
    }

    /** Mikrofon an oder aus, je nach Schaltern, App-Fenster und Ruhezeit. */
    private void hoeren() {
        SharedPreferences p = Pin.prefs(this);
        boolean listen = p.getBoolean("listenOn", false);
        boolean want = micType && (listen || p.getBoolean("wakeBg", false)) && !MainActivity.visible && !Diagnose.jarvisGeraet(this);
        // In der Ruhezeit wurde das Gehörte früher nur weggeworfen: Mikrofon und Prozessor blieben die ganze Nacht an.
        int ruhe = want && !listen ? wake.ruhe() : 0;
        AlarmManager am = getSystemService(AlarmManager.class);
        PendingIntent weiter = PendingIntent.getForegroundService(this, 5, new Intent(this, BackgroundService.class).setAction(REFRESH), PendingIntent.FLAG_IMMUTABLE);
        if (ruhe > 0) am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + ruhe * 60_000L, weiter);
        else am.cancel(weiter);
        if (want && ruhe == 0) {
            if (!wake.running()) wake.start();
        } else if (wake.running()) wake.stop();
    }

    @Override
    public void onDestroy() {
        if (self == this) self = null;
        Push.stop(this);
        DiagHost.stop();
        try { unregisterReceiver(display); } catch (Exception ignored) {}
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

    // ---------- Zuhör-Modus ----------

    /** Knopf „Zuhören beenden“ in der Benachrichtigung: auswerten lassen wie im HUD. */
    private void stopListen() {
        String say;
        try {
            JSONObject b = new JSONObject().put("tz", java.util.TimeZone.getDefault().getID());
            Net.Result r = Net.json(this, "/j/listen/stop", b.toString(), 180000);
            JSONObject j = r.body.isEmpty() ? new JSONObject() : new JSONObject(r.body);
            say = r.code == 200 ? j.optString("say", "Zuhör-Modus beendet.") : "Auswertung fehlgeschlagen: " + j.optString("detail", "Fehler " + r.code);
        } catch (Exception e) {
            h.post(() -> tell("Zuhören", "Jarvis nicht erreichbar. Bitte später nochmal beenden."));
            return;
        }
        listenEnded(say);
    }

    /** Zuhör-Modus zu Ende (gesagt, per Knopf oder anderswo beendet): Mikro zurück auf Wachwort/aus, Ergebnis zeigen. */
    private void listenEnded(String say) {
        Pin.prefs(this).edit().putBoolean("listenOn", false).apply();
        h.post(() -> {
            apply(false);
            if (say != null && !say.isEmpty()) tell("Zuhör-Modus beendet", say + " Details in Notizen/Aufgaben.");
        });
    }

    /** Läuft der Zuhör-Modus auf dem Server noch? (z. B. am PC beendet) */
    private void checkListen() {
        if (!Pin.prefs(this).getBoolean("listenOn", false)) return;
        try {
            Net.Result r = Net.get(this, "/j/listen");
            if (r.code == 200 && !new JSONObject(r.body).optBoolean("active", false)) listenEnded(null);
        } catch (Exception ignored) {}
    }

    private void tell(String title, String text) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("jarvis", "Jarvis", NotificationManager.IMPORTANCE_HIGH));
        PendingIntent open = PendingIntent.getActivity(this, 4,
                new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE);
        nm.notify((int) (System.currentTimeMillis() & 0x7fffffff), new Notification.Builder(this, "jarvis")
                .setSmallIcon(R.drawable.ic_stat_jarvis)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setAutoCancel(true)
                .setContentIntent(open)
                .build());
    }

    /** POST /j/device-stats, genau wie das HUD, mit gespeicherter Geräte-Kennung und Anmeldung. */
    private void sendStats() {
        if (Pin.prefs(this).getString("device", "").isEmpty()) return;
        try {
            JSONObject o = new JSONObject(DeviceInfo.get(this));
            o.put("background", true);
            Widgets.report(this, Widgets.stateOf(Net.json(this, "/j/device-stats", o.toString())));
        } catch (Exception ignored) {
            // Server kurz weg: beim nächsten Mal wieder
            Widgets.report(this, 1);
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
