package de.devsven.jarvis;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;

import org.json.JSONObject;

import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import javax.net.ssl.HttpsURLConnection;

/**
 * Hält Jarvis im Hintergrund am Laufen und meldet regelmäßig die Werte dieses Handys
 * (RAM, Speicher, Akku, Netz …) an den Server, auch wenn die App zu ist.
 * Android verlangt dafür eine dauerhafte Benachrichtigung. "Beenden" darin stoppt den Dienst
 * bis zum nächsten Öffnen der App.
 */
public class BackgroundService extends Service {
    static final String STOP = "de.devsven.jarvis.STOP";
    private static final long EVERY_MS = 60_000;

    private final Handler h = new Handler(Looper.getMainLooper());
    private final ExecutorService ex = Executors.newSingleThreadExecutor();
    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            ex.execute(BackgroundService.this::send);
            h.postDelayed(this, EVERY_MS);
        }
    };

    static void start(Context c) {
        if (Pin.base(c).isEmpty() || Pin.prefs(c).getString("device", "").isEmpty()) return;
        try {
            c.startForegroundService(new Intent(c, BackgroundService.class));
        } catch (Exception ignored) {
            // z. B. wenn Android den Start gerade nicht erlaubt; beim nächsten Öffnen erneut
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("jarvis_bg", "Jarvis im Hintergrund", NotificationManager.IMPORTANCE_MIN));
        PendingIntent open = PendingIntent.getActivity(this, 1,
                new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 2,
                new Intent(this, BackgroundService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        Notification n = new Notification.Builder(this, "jarvis_bg")
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle("Jarvis ist verbunden")
                .setContentText("Meldet die Werte dieses Handys an deinen Jarvis-Server")
                .setOngoing(true)
                .setContentIntent(open)
                .addAction(new Notification.Action.Builder(null, "Beenden", stop).build())
                .build();
        if (Build.VERSION.SDK_INT >= 34) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        else startForeground(1, n);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && STOP.equals(intent.getAction())) {
            h.removeCallbacks(tick);
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
            return START_NOT_STICKY;
        }
        h.removeCallbacks(tick);
        h.post(tick);
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        h.removeCallbacks(tick);
        ex.shutdown();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    /** POST /j/device-stats, genau wie das HUD, mit gespeicherter Geräte-Kennung und Anmeldung. */
    private void send() {
        SharedPreferences p = Pin.prefs(this);
        String base = Pin.base(this), dev = p.getString("device", ""), cookie = p.getString("cookie", "");
        if (base.isEmpty() || dev.isEmpty()) return;
        try {
            JSONObject o = new JSONObject(DeviceInfo.get(this));
            o.put("background", true);
            byte[] body = o.toString().getBytes(StandardCharsets.UTF_8);
            HttpsURLConnection c = Pin.open(this, base + "/j/device-stats");
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setConnectTimeout(15000);
            c.setReadTimeout(15000);
            c.setRequestProperty("Content-Type", "application/json");
            c.setRequestProperty("X-Jarvis-Device", dev);
            if (!cookie.isEmpty()) c.setRequestProperty("Cookie", cookie);
            try (OutputStream os = c.getOutputStream()) {
                os.write(body);
            }
            c.getResponseCode();
            c.disconnect();
        } catch (Exception ignored) {
            // Server kurz weg: beim nächsten Mal wieder
        }
    }
}
