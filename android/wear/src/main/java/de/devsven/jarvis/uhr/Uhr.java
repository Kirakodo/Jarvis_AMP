package de.devsven.jarvis.uhr;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;

import androidx.wear.tiles.TileService;

import com.google.android.gms.tasks.Tasks;
import com.google.android.gms.wearable.CapabilityClient;
import com.google.android.gms.wearable.CapabilityInfo;
import com.google.android.gms.wearable.Node;
import com.google.android.gms.wearable.Wearable;

import java.nio.charset.StandardCharsets;
import java.util.concurrent.TimeUnit;

/** Gemeinsames für Uhr-App, Kachel und Komplikation: Nachrichten ans Handy, letzter Stand. */
final class Uhr {
    private Uhr() {}

    static final int CYAN = 0xFF22D3EE, RED = 0xFFF87171, AMBER = 0xFFFBBF24, MUTED = 0xFF7FA9C0, TEXT = 0xFFE6FDFF;

    /** Bekommt Antworten, solange die Uhr-App offen ist. */
    interface Listener {
        void answer(String show, String say, boolean ok);
        void status(int state);
    }

    static volatile Listener listener;
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("uhr", Context.MODE_PRIVATE);
    }

    /** 0 verbunden, 1 Server nicht erreichbar, 2 Anmeldung fehlt, 3 nicht eingerichtet, 4 Handy nicht erreichbar, -1 unbekannt */
    static int state(Context c) { return prefs(c).getInt("state", -1); }

    static int color(int st) {
        return st == 0 ? CYAN : st == 1 || st == 4 ? RED : st == 2 || st == 3 ? AMBER : MUTED;
    }

    static String label(int st) {
        switch (st) {
            case 0: return "Verbunden";
            case 1: return "Server nicht erreichbar";
            case 2: return "Am Handy anmelden";
            case 3: return "Handy-App einrichten";
            case 4: return "Handy nicht verbunden";
            default: return "Tippen zum Sprechen";
        }
    }

    static void setState(Context c, int st) {
        prefs(c).edit().putInt("state", st).putLong("ping", System.currentTimeMillis()).apply();
        update(c);
        Listener l = listener;
        if (l != null) MAIN.post(() -> l.status(st));
    }

    static void setAnswer(Context c, String text, boolean ok) { setAnswer(c, text, text, ok); }

    static void setAnswer(Context c, String show, String say, boolean ok) {
        prefs(c).edit().putString("answer", show).putLong("answer_t", System.currentTimeMillis()).apply();
        update(c);
        Listener l = listener;
        if (l != null) MAIN.post(() -> l.answer(show, say, ok));
    }

    /** Kachel neu zeichnen lassen. */
    static void update(Context c) {
        try { TileService.getUpdater(c).requestUpdate(JarvisKachel.class); } catch (Exception ignored) {}
    }

    /** Frage ans Handy schicken. Fehler kommen als Antwort zurück. */
    static void ask(Context c, String text) {
        Context app = c.getApplicationContext();
        new Thread(() -> {
            if (!send(app, "/jarvis/ask", text)) {
                setState(app, 4);
                setAnswer(app, "Das Handy ist nicht erreichbar. Ist Jarvis dort installiert und Bluetooth an?", false);
            }
        }).start();
    }

    /** Zustand beim Handy erfragen, höchstens alle 2 Minuten. */
    static void ping(Context c, boolean force) {
        if (!force && System.currentTimeMillis() - prefs(c).getLong("ping", 0) < 120_000) return;
        prefs(c).edit().putLong("ping", System.currentTimeMillis()).apply();
        Context app = c.getApplicationContext();
        new Thread(() -> { if (!send(app, "/jarvis/ping", "")) setState(app, 4); }).start();
    }

    private static boolean send(Context c, String path, String text) {
        try {
            CapabilityInfo info = Tasks.await(Wearable.getCapabilityClient(c)
                    .getCapability("jarvis_handy", CapabilityClient.FILTER_REACHABLE), 10, TimeUnit.SECONDS);
            Node best = null;
            for (Node n : info.getNodes()) if (best == null || n.isNearby()) best = n;
            if (best == null) return false;
            Tasks.await(Wearable.getMessageClient(c).sendMessage(best.getId(), path, text.getBytes(StandardCharsets.UTF_8)),
                    10, TimeUnit.SECONDS);
            return true;
        } catch (Exception e) {
            return false;
        }
    }
}
