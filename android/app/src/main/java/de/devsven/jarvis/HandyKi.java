package de.devsven.jarvis;

import android.app.ActivityManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileReader;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * KI direkt auf diesem Handy (Sven 31.12.2026: „Gerade auf dem Handy in der App erwarte ich um einiges bessere Leistung“).
 * Kümmert sich um Modell, Speicher, Tempo und Strom. Was gefragt wird und wann, entscheidet das HUD (Modul HKI).
 * Das Programm läuft nur, während die App offen ist und gefragt wird: nach 5 Minuten Ruhe, 1 Minute im Hintergrund
 * oder bei knappem Arbeitsspeicher endet es. Nur in jarvis.apk (Handy), Echo und R1 haben das Programm nicht.
 */
final class HandyKi {
    interface Raus {
        void teil(String text);
        void ende(String json);
    }

    static final String NAME = "Gemma 4 E2B";
    // Fester Stand + Prüfsumme (neuer Stand = beides neu eintragen). Apache-2.0. Gemessen 31.12.2026: 12 von 13 Jarvis-Aufgaben richtig.
    private String url = "https://huggingface.co/unsloth/gemma-4-E2B-it-qat-GGUF/resolve/66a399f68ddd113b06dff02fca9523e55465d11d/gemma-4-E2B-it-qat-UD-Q4_K_XL.gguf";
    private long bytes = 2_620_370_976L;
    private String sha = "e531007218dfab990486a5de7676a6932d6ea8dea233d1f698d7c21cf8a16889";
    private static final int CTX = 4096, RAM_NORMAL = 3000, RAM_SPARSAM = 1800;
    private int ramGesamt = 6900;
    private static final long RUHE_MS = 5 * 60_000, HINTERGRUND_MS = 60_000;

    private static HandyKi eins;

    static synchronized HandyKi von(Context c) {
        if (eins == null) eins = new HandyKi(c.getApplicationContext());
        return eins;
    }

    /** Läuft hier schon etwas? Dann beenden (App wird geschlossen, Speicher knapp). Legt nichts neu an. */
    static void beenden() {
        HandyKi h = eins;
        if (h != null) h.ende();
    }

    private final Context app;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService arbeit = Executors.newSingleThreadExecutor(r -> new Thread(r, "jarvis-ki"));
    private final Runnable ruhe = this::ende;
    private final File programm, modell;
    private final KiLokal ki;
    private volatile Thread lader;
    private volatile long geladen;
    private volatile boolean halt, mobil;
    private volatile String fehler = "", aktuell = "";
    private final AtomicInteger wartend = new AtomicInteger();
    private long letzterVersuch;

    private HandyKi(Context app) {
        this.app = app;
        programm = programm(new File(app.getApplicationInfo().nativeLibraryDir));
        modell = new File(new File(app.getNoBackupFilesDir(), "ki"), "gemma-4-e2b-qat-q4.gguf");
        test();
        ki = programm == null ? null : new KiLokal(Collections.singletonList(programm.getPath()));
        aufraeumen();
    }

    /** Nur in Testbauten (debuggable): winziges Modell statt des echten, für den Emulator-Test tests/app_ki_emulator_test.py. */
    private void test() {
        if ((app.getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) == 0) return;
        try (BufferedReader r = new BufferedReader(new FileReader(new File(app.getFilesDir(), "ki_test.json")))) {
            JSONObject t = new JSONObject(r.readLine());
            url = t.getString("url");
            bytes = t.getLong("bytes");
            sha = t.getString("sha");
            ramGesamt = t.getInt("ram");
        } catch (Exception ignored) { }
    }

    private SharedPreferences pref() { return app.getSharedPreferences("jarvis_ki", Context.MODE_PRIVATE); }

    /** Die schnellste Fassung, die dieser Prozessor kann. null = keine. */
    private static File programm(File dir) {
        String m = "";
        try (BufferedReader r = new BufferedReader(new FileReader("/proc/cpuinfo"))) {
            String s;
            while ((s = r.readLine()) != null) if (s.startsWith("Features") || s.startsWith("flags")) { m = s + " "; break; }
        } catch (Exception ignored) { }
        File neu = new File(dir, "libjarvis_ki_neu.so"), ki = new File(dir, "libjarvis_ki.so");
        boolean arm = Build.SUPPORTED_ABIS.length > 0 && Build.SUPPORTED_ABIS[0].startsWith("arm64");
        if (arm && !(m.contains(" asimddp ") && m.contains(" fphp "))) return null;   // vor 2018: zu langsam zum Antworten
        if (arm && m.contains(" i8mm ") && neu.isFile()) return neu;
        return ki.isFile() ? ki : null;
    }

    /** Ein Programm von einem früheren, abgestürzten App-Lauf würde weiter Arbeitsspeicher belegen. */
    private void aufraeumen() {
        int pid = pref().getInt("pid", 0);
        if (pid <= 0 || pid == android.os.Process.myPid()) return;
        try (FileInputStream i = new FileInputStream("/proc/" + pid + "/cmdline")) {
            byte[] b = new byte[400];
            int n = i.read(b);
            if (n > 0 && new String(b, 0, n).contains("libjarvis_ki")) android.os.Process.killProcess(pid);
        } catch (Exception ignored) { }
        pref().edit().remove("pid").apply();
    }

    private ActivityManager.MemoryInfo speicher() {
        ActivityManager.MemoryInfo m = new ActivityManager.MemoryInfo();
        ((ActivityManager) app.getSystemService(Context.ACTIVITY_SERVICE)).getMemoryInfo(m);
        return m;
    }

    private long freiMb() {
        ActivityManager.MemoryInfo m = speicher();
        return Math.max(0, m.availMem - m.threshold) >> 20;
    }

    private boolean modellDa() { return modell.length() == bytes; }

    /** Warum dieses Handy das grundsätzlich nicht kann ("" = es kann). */
    private String geht() {
        if (ki == null) return "Der Prozessor dieses Geräts ist dafür zu alt";
        if (speicher().totalMem >> 20 < ramGesamt) return "Dieses Handy hat zu wenig Arbeitsspeicher (8 GB nötig)";
        return "";
    }

    /** Warum es jetzt gerade nicht geht ("" = es geht). */
    private String jetzt() {
        PowerManager pm = (PowerManager) app.getSystemService(Context.POWER_SERVICE);
        if (Build.VERSION.SDK_INT >= 29 && pm.getCurrentThermalStatus() >= PowerManager.THERMAL_STATUS_SEVERE) return "Das Handy ist gerade zu warm";
        if (!ki.laeuft() && freiMb() < RAM_SPARSAM) return "Gerade ist zu wenig Arbeitsspeicher frei";
        return "";
    }

    private boolean wlan() {
        try {
            ConnectivityManager cm = (ConnectivityManager) app.getSystemService(Context.CONNECTIVITY_SERVICE);
            NetworkCapabilities n = cm.getNetworkCapabilities(cm.getActiveNetwork());
            return n != null && n.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED);
        } catch (Exception e) { return false; }
    }

    /** Stand fürs HUD. */
    String stand() {
        JSONObject o = new JSONObject();
        try {
            SharedPreferences p = pref();
            String g = geht();
            o.put("name", NAME).put("geht", g.isEmpty()).put("grund", g.isEmpty() ? jetzt() : g).put("da", modellDa()).put("bytes", bytes)
                    .put("laedt", lader != null).put("geladen", lader != null ? geladen : new File(modell.getPath() + ".teil").length())
                    .put("laeuft", ki != null && ki.laeuft()).put("fehler", fehler).put("tempo", p.getFloat("tempo", 0)).put("lesen", p.getFloat("lesen", 0))
                    .put("kerne", p.getInt("kerne", 0)).put("wlan", wlan()).put("auto", p.getBoolean("auto", true)).put("frei", freiMb())
                    .put("sparen", ((PowerManager) app.getSystemService(Context.POWER_SERVICE)).isPowerSaveMode());
        } catch (Exception ignored) { }
        return o.toString();
    }

    /** App ist offen. Fehlt das Modell, kommt es von selbst, aber nur im WLAN und nur, solange der Nutzer es nicht gelöscht oder abgeschaltet hat. */
    void sichtbar() {
        ui.removeCallbacks(ruhe);
        ui.postDelayed(ruhe, RUHE_MS);
        long t = System.currentTimeMillis();
        if (lader != null || modellDa() || t - letzterVersuch < 60_000 || !pref().getBoolean("auto", true) || !pref().getBoolean("erlaubt", false)) return;
        if (!geht().isEmpty() || !wlan()) return;
        letzterVersuch = t;
        laden(false);
    }

    void hintergrund() {
        ui.removeCallbacks(ruhe);
        ui.postDelayed(ruhe, HINTERGRUND_MS);
    }

    /** Das HUD kennt die Handy-KI und sie ist nicht ausgeschaltet: erst dann lädt die App von selbst. */
    void erlaubt(boolean an) {
        pref().edit().putBoolean("erlaubt", an).apply();
        if (an) ui.postDelayed(() -> { if (MainActivity.visible) sichtbar(); }, 20_000);
        else { halt = true; ende(); }
    }

    synchronized String laden(boolean auchMobil) {
        String g = geht();
        if (!g.isEmpty()) return g;
        if (modellDa()) return "";
        mobil = auchMobil;
        halt = false;
        if (lader != null) return "";
        if (!wlan() && !auchMobil) return "Kein WLAN";
        File dir = modell.getParentFile();
        if (!dir.isDirectory() && !dir.mkdirs()) return "Ordner für das Modell fehlt";
        long fehlt = bytes - new File(modell.getPath() + ".teil").length() + 2_000_000_000L;   // 2 GB Luft, damit das Handy nicht vollläuft
        if (dir.getUsableSpace() < fehlt) return fehler = "Zu wenig Speicherplatz, es fehlen " + ((fehlt - dir.getUsableSpace()) / 1_000_000) + " MB";
        fehler = "";
        pref().edit().putBoolean("auto", true).apply();
        Thread t = new Thread(() -> {
            PowerManager.WakeLock w = ((PowerManager) app.getSystemService(Context.POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "jarvis:ki");
            w.acquire(60 * 60_000L);
            try {
                long[] geprueft = {0};
                KiLokal.laden(url, modell, bytes, sha, n -> geladen = n, () -> {
                    if (halt) return false;
                    long j = System.currentTimeMillis();
                    if (mobil || j - geprueft[0] < 2000) return true;
                    geprueft[0] = j;
                    return wlan();   // WLAN weg: nie über Mobilfunk weiterladen
                });
                messen();
            } catch (Exception e) {
                fehler = halt || "angehalten".equals(e.getMessage()) ? "" : "Laden unterbrochen, geht von selbst weiter (" + kurz(e) + ")";
            } finally {
                if (w.isHeld()) w.release();
                lader = null;
            }
        }, "jarvis-ki-laden");
        lader = t;
        t.start();
        return "";
    }

    void anhalten() { halt = true; }

    synchronized void loeschen() {
        halt = true;
        ende();
        pref().edit().putBoolean("auto", false).remove("tempo").remove("lesen").remove("kerne").apply();
        arbeit.execute(() -> {
            for (int i = 0; i < 50 && lader != null; i++) try { Thread.sleep(100); } catch (InterruptedException e) { return; }
            modell.delete();
            new File(modell.getPath() + ".teil").delete();
            geladen = 0;
            fehler = "";
        });
    }

    void ende() {
        ui.removeCallbacks(ruhe);
        if (ki != null) ki.ende();
        pref().edit().remove("pid").apply();
    }

    private static String kurz(Exception e) {
        String m = e.getMessage();
        return m == null || m.isEmpty() ? e.getClass().getSimpleName() : m.length() > 160 ? m.substring(0, 160) : m;
    }

    private long[] takte() {
        long[] f = new long[Runtime.getRuntime().availableProcessors()];
        for (int i = 0; i < f.length; i++) try (BufferedReader r = new BufferedReader(new FileReader("/sys/devices/system/cpu/cpu" + i + "/cpufreq/cpuinfo_max_freq"))) {
            f[i] = Long.parseLong(r.readLine().trim());
        } catch (Exception ignored) { }
        return f;
    }

    private void starten(int kerne) throws Exception {
        if (!modellDa()) throw new Exception("Das Modell ist noch nicht geladen");
        String g = geht();
        if (g.isEmpty()) g = jetzt();
        if (!g.isEmpty()) throw new Exception(g);
        boolean lief = ki.laeuft();
        ki.start(modell, kerne, CTX, freiMb() < RAM_NORMAL);
        if (!lief) pref().edit().putInt("pid", ki.pid()).apply();
    }

    private int kerne() {
        int k = pref().getInt("kerne", 0);
        return k > 0 ? k : KiLokal.kerne(takte());
    }

    /** Nach dem Laden einmal messen, mit wie vielen Kernen dieses Handy am schnellsten schreibt (zu viele bremsen). */
    private void messen() {
        arbeit.execute(() -> {
            int n = KiLokal.kerne(takte()), best = 0;
            double top = 0;
            LinkedHashSet<Integer> wahl = new LinkedHashSet<>();
            wahl.add(n);
            wahl.add(n > 4 ? 4 : Math.max(2, n - 1));
            for (int k : wahl) try {
                starten(k);
                JSONObject q = new JSONObject().put("max_tokens", 60).put("messages", new JSONArray().put(new JSONObject().put("role", "user")
                        .put("content", "Erkläre in fünf Sätzen, warum der Himmel blau ist und warum er am Abend rot wird.")));
                JSONObject r = ki.frage(q, null);
                if (r.optDouble("tempo") > top) { top = r.optDouble("tempo"); best = k; merken(r, true); }
            } catch (Exception e) { fehler = kurz(e); }
            if (best > 0) { pref().edit().putInt("kerne", best).apply(); fehler = ""; }
            ende();
        });
    }

    private void merken(JSONObject r, boolean neu) {
        SharedPreferences p = pref();
        SharedPreferences.Editor e = p.edit();
        float t = (float) r.optDouble("tempo"), l = (float) r.optDouble("lesen"), ta = p.getFloat("tempo", 0), la = p.getFloat("lesen", 0);
        if (r.optInt("n") >= 15 && t > 0) e.putFloat("tempo", neu || ta == 0 ? t : ta * 0.7f + t * 0.3f);
        if (r.optInt("neu") >= 15 && l > 0) e.putFloat("lesen", neu || la == 0 ? l : la * 0.7f + l * 0.3f);
        e.apply();
    }

    /** Modell in den Speicher holen und die festen Regeln (json) schon einlesen, damit die erste Antwort sofort kommt. */
    void warm(String json) {
        if (ki == null || !modellDa() || wartend.get() > 0 || ki.laeuft()) return;
        wartend.incrementAndGet();
        arbeit.execute(() -> {
            try {
                starten(kerne());
                ki.frage(new JSONObject(json).put("max_tokens", 1), null);
                fehler = "";
            } catch (Exception e) {
                if (!"abgebrochen".equals(e.getMessage())) fehler = kurz(e);
            } finally { wartend.decrementAndGet(); ui.post(this::ruheNeu); }
        });
    }

    void frage(String id, String json, Raus raus) {
        if (ki == null) { raus.ende("{\"fehler\":\"Dieses Gerät kann das nicht\"}"); return; }
        wartend.incrementAndGet();
        aktuell = id;
        arbeit.execute(() -> {
            JSONObject o;
            try {
                if (!id.equals(aktuell)) throw new Exception("abgebrochen");
                starten(kerne());
                if (!id.equals(aktuell)) throw new Exception("abgebrochen");
                o = ki.frage(new JSONObject(json), raus::teil);
                merken(o, false);
                fehler = "";
            } catch (Exception e) {
                o = new JSONObject();
                try { o.put("fehler", kurz(e)); } catch (Exception ignored) { }
                if (!"abgebrochen".equals(e.getMessage())) fehler = kurz(e);
            } finally { wartend.decrementAndGet(); ui.post(this::ruheNeu); }
            raus.ende(o.toString());
        });
    }

    void stopp(String id) {
        if (!id.equals(aktuell)) return;
        aktuell = "";
        if (ki != null) ki.stopp();
    }

    private void ruheNeu() {
        if (!MainActivity.visible) { hintergrund(); return; }
        ui.removeCallbacks(ruhe);
        ui.postDelayed(ruhe, RUHE_MS);
    }
}
