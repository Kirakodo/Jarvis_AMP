package de.devsven.jarvis;

import com.google.android.gms.wearable.MessageEvent;
import com.google.android.gms.wearable.Wearable;
import com.google.android.gms.wearable.WearableListenerService;

import org.json.JSONArray;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/**
 * Nimmt Nachrichten der Jarvis-Uhr-App an (über Bluetooth/WLAN vom Handy, Google-Verbindung der Uhr).
 * Das Handy fragt den eigenen Jarvis-Server (mit Pinning und Anmeldung) und schickt die Antwort zurück.
 *   /jarvis/ask    Text   -> /jarvis/answer  {"text": …, "ok": true|false}
 *   /jarvis/ping          -> /jarvis/status  {"state": 0 verbunden, 1 keine Verbindung, 2 Anmeldung fehlt, 3 nicht eingerichtet}
 */
public class UhrDienst extends WearableListenerService {
    /** Kurzes Gedächtnis für Rückfragen von der Uhr ("und morgen?"). Nach 10 Minuten Ruhe neu. */
    private static final List<JSONObject> HIST = new ArrayList<>();
    private static long last;

    @Override
    public void onMessageReceived(MessageEvent e) {
        String path = e.getPath(), node = e.getSourceNodeId();
        String text = new String(e.getData() == null ? new byte[0] : e.getData(), StandardCharsets.UTF_8).trim();
        Pin.prefs(this).edit().putLong("uhr_ping", System.currentTimeMillis()).apply();   // für die Gerätediagnose (Punkt „Uhr“)
        new Thread(() -> {
            if ("/jarvis/ask".equals(path)) reply(node, "/jarvis/answer", ask(text));
            else if ("/jarvis/ping".equals(path)) reply(node, "/jarvis/status", status());
        }).start();
    }

    private void reply(String node, String path, JSONObject o) {
        try {
            Wearable.getMessageClient(this).sendMessage(node, path, o.toString().getBytes(StandardCharsets.UTF_8));
        } catch (Exception ignored) {
            // Uhr nicht mehr verbunden
        }
    }

    private JSONObject status() {
        JSONObject o = new JSONObject();
        int st;
        if (Pin.base(this).isEmpty()) st = 3;
        else try { st = Widgets.stateOf(Net.get(this, "/j/status")); } catch (Exception ex) { st = 1; }
        try { o.put("state", st); } catch (Exception ignored) {}
        return o;
    }

    private synchronized JSONObject ask(String text) {
        JSONObject out = new JSONObject();
        try {
            if (text.isEmpty()) return out.put("ok", false).put("text", "Ich habe nichts verstanden.");
            if (Pin.base(this).isEmpty()) return out.put("ok", false).put("text", "Die Jarvis-App am Handy ist noch nicht eingerichtet.");
            long now = System.currentTimeMillis();
            if (now - last > 10 * 60_000) HIST.clear();
            last = now;
            HIST.add(new JSONObject().put("role", "user").put("content", text));
            while (HIST.size() > 10) HIST.remove(0);
            JSONArray msgs = new JSONArray();
            for (JSONObject m : HIST) msgs.put(m);
            Net.Result r = Net.json(this, "/j/chat", new JSONObject().put("messages", msgs).toString(), 90000);
            int st = Widgets.stateOf(r);
            Widgets.report(this, st);
            if (st == 2) { HIST.remove(HIST.size() - 1); return out.put("ok", false).put("text", "Bitte in der Jarvis-App am Handy anmelden."); }
            if (st != 0) { HIST.remove(HIST.size() - 1); return out.put("ok", false).put("text", "Jarvis antwortet gerade nicht (Fehler " + r.code + ")."); }
            JSONObject j = new JSONObject(r.body);
            String ans = j.optString("text", "");
            if (ans.isEmpty()) {
                HIST.remove(HIST.size() - 1);
                return out.put("ok", false).put("text", "Gerade ist keine KI erreichbar. Frag mich bitte am Handy.");
            }
            String show = j.optString("display", "");
            HIST.add(new JSONObject().put("role", "assistant").put("content", ans));
            return out.put("ok", true).put("text", ans).put("display", show.isEmpty() ? ans : show);
        } catch (Exception ex) {
            Widgets.report(this, 1);
            if (!HIST.isEmpty()) HIST.remove(HIST.size() - 1);
            try { return out.put("ok", false).put("text", "Keine Verbindung zum Jarvis-Server."); } catch (Exception ignored) { return out; }
        }
    }
}
