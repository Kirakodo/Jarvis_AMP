package de.devsven.jarvis.helfer;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.IBinder;
import android.provider.Settings;

import java.io.File;
import java.io.FileDescriptor;
import java.io.PrintWriter;
import java.util.concurrent.atomic.AtomicBoolean;

/** Läuft dauerhaft im Hintergrund und hält den Helfer am Leben, auch wenn der Bildschirm aus ist. */
public final class Dienst extends Service {
    static final Protokoll LOG = new Protokoll();
    static volatile Kern kern;
    static volatile Handy handy;

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("helfer", MODE_PRIVATE);
    }

    static void start(Context c) {
        Intent i = new Intent(c, Dienst.class);
        if (Build.VERSION.SDK_INT >= 26) c.startForegroundService(i);
        else c.startService(i);
    }

    @Override
    public void onCreate() {
        super.onCreate();
        vorne();
        if (kern != null) return;
        final SharedPreferences p = prefs(this);
        final Whisper whisper = new Whisper(getApplicationInfo().nativeLibraryDir);
        final Ocr ocr = new Ocr();
        Handy h = new Handy(this);
        LOG.zeile("Jarvis-Helfer " + Handy.version(this) + " auf " + Build.MANUFACTURER + " " + Build.MODEL + ", Android " + Build.VERSION.RELEASE + ", "
                + h.kerne() + " Kerne, " + Build.SUPPORTED_ABIS[0]);
        if (!whisper.da()) LOG.zeile("Spracherkennung läuft auf diesem Prozessor nicht, Texterkennung schon");
        handy = h;
        final Ki ki = new Ki(kiProgramm(), LOG);
        h.ki = ki;
        kern = new Kern(LOG, h, new Kern.Speicher() {
            @Override
            public String lies(String k, String sonst) {
                return p.getString("k." + k, sonst);
            }

            @Override
            public void merke(String k, String v) {
                p.edit().putString("k." + k, v).apply();
            }
        }, new Kern.Rechner() {
            @Override
            public boolean kannOcr() {
                return true;
            }

            @Override
            public boolean kannWhisper() {
                return whisper.da();
            }

            @Override
            public String ocr(byte[] bild, AtomicBoolean stopp) throws Exception {
                return ocr.text(bild);
            }

            @Override
            public String abschrift(File modell, byte[] pcm, String sprache, int threads, boolean probe, AtomicBoolean stopp) throws Exception {
                return whisper.text(modell, pcm, sprache, threads, probe, stopp);
            }

            @Override
            public void frei() {
                whisper.frei();
                ocr.frei();
            }
        }, ki, new File(getFilesDir(), "whisper"), name());
        kern.start();
    }

    /**
     * Das KI-Programm (llama-server aus llama.cpp) liegt bei den Bibliotheken der App, nur von dort darf Android es starten.
     * Für neuere Prozessoren gibt es eine schnellere Fassung. Leer = dieses Handy hat keins oder es startet hier nicht.
     */
    private java.util.List<String> kiProgramm() {
        java.util.List<String> aus = new java.util.ArrayList<>();
        String merkmale = "";
        try (java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader("/proc/cpuinfo"))) {
            String z;
            while ((z = r.readLine()) != null) if (z.startsWith("Features")) merkmale = " " + z + " ";
        } catch (Exception e) {
            // dann die Fassung für alle
        }
        boolean neu = merkmale.contains(" asimddp ") && merkmale.contains(" fphp ");
        File dir = new File(getApplicationInfo().nativeLibraryDir), f = new File(dir, "libjarvis_ki_alt.so");
        if (neu || !f.isFile()) f = new File(dir, "libjarvis_ki.so");
        if (!f.isFile()) return aus;
        try {
            Process p = new ProcessBuilder(f.getPath(), "--version").redirectErrorStream(true).start();
            p.getOutputStream().close();
            java.io.InputStream i = p.getInputStream();
            byte[] weg = new byte[4096];
            long ende = System.currentTimeMillis() + 15_000;
            while (System.currentTimeMillis() < ende) {
                if (i.available() > 0 && i.read(weg) < 0) break;
                try {
                    if (p.exitValue() >= 0) break;
                } catch (IllegalThreadStateException e) {
                    Thread.sleep(50);
                }
            }
            int code;
            try {
                code = p.exitValue();
            } catch (IllegalThreadStateException e) {
                // Direkt nach einem Update ist das Handy oft so beschäftigt, dass die Antwort ausbleibt (Galaxy S6, 31.12.2026).
                // Das heißt nicht, dass das Programm nicht läuft: Ob es das Modell lädt, zeigt sich beim Messen.
                p.destroy();
                code = 0;
                LOG.zeile("KI-Programm hat beim Start-Test nicht rechtzeitig geantwortet, es wird beim Laden des Modells geprüft");
            }
            if (code != 0) throw new java.io.IOException("Ende mit " + code);
            aus.add(f.getPath());
            LOG.zeile("KI-Programm ist da (llama.cpp" + (neu ? ", schnelle Fassung" : "") + ")");
        } catch (Exception e) {
            LOG.zeile("KI-Programm startet auf diesem Handy nicht (" + Kern.kurz(e) + "), Texterkennung und Aufnahmen gehen trotzdem");
        }
        return aus;
    }

    private String name() {
        String n = Build.VERSION.SDK_INT >= 25 ? Settings.Global.getString(getContentResolver(), Settings.Global.DEVICE_NAME) : null;
        return n == null || n.trim().isEmpty() ? Build.MODEL : n.trim();
    }

    private void vorne() {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        Notification.Builder b;
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(new NotificationChannel("helfer", "Cluster-Helfer", NotificationManager.IMPORTANCE_MIN));
            b = new Notification.Builder(this, "helfer");
        } else {
            b = new Notification.Builder(this);
        }
        startForeground(1, b.setSmallIcon(R.drawable.symbol).setContentTitle("Jarvis-Helfer").setContentText("Dieses Handy rechnet für Jarvis mit")
                .setOngoing(true).setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, Konsole.class),
                        Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0)).build());
    }

    @Override
    public int onStartCommand(Intent i, int flags, int id) {
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        Kern k = kern;
        kern = null;
        if (k != null) k.ende();
        if (handy != null) handy.loslassen();
        super.onDestroy();
    }

    /** „dumpsys activity service …“: So liest Jarvis am USB-Kabel mit, ob das Handy wirklich verbunden ist. */
    @Override
    protected void dump(FileDescriptor fd, PrintWriter w, String[] args) {
        Kern k = kern;
        w.println("jarvis.verbunden=" + (k != null && k.steht() ? 1 : 0));
        w.println("jarvis.verbindung=" + (k == null ? "startet" : k.verbindung()));
        w.println("jarvis.schluessel=" + (k == null ? "" : k.kennung()));
        w.println("jarvis.wlan=" + Wlan.stand(this));
        w.println("jarvis.besitzer=" + (Besitzer.aktiv(this) ? 1 : 0));
        w.println("jarvis.gesperrt=" + (Besitzer.gesperrt(this) ? 1 : 0));
        for (String z : LOG.letzte(12)) w.println("jarvis.zeile=" + z);
    }

    @Override
    public IBinder onBind(Intent i) {
        return null;
    }
}
