package de.devsven.jarvis.uhr;

import com.google.android.gms.wearable.MessageEvent;
import com.google.android.gms.wearable.WearableListenerService;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;

/** Antworten vom Handy: /jarvis/answer (Text) und /jarvis/status (Verbindung). */
public class AntwortDienst extends WearableListenerService {
    @Override
    public void onMessageReceived(MessageEvent e) {
        try {
            JSONObject o = new JSONObject(new String(e.getData(), StandardCharsets.UTF_8));
            if ("/jarvis/answer".equals(e.getPath())) {
                boolean ok = o.optBoolean("ok", false);
                if (ok) Uhr.setState(this, 0);
                String say = o.optString("text", "");
                Uhr.setAnswer(this, o.optString("display", say), say, ok);
            } else if ("/jarvis/status".equals(e.getPath())) {
                Uhr.setState(this, o.optInt("state", -1));
            }
        } catch (Exception ignored) {
            // kaputte Nachricht: ignorieren
        }
    }
}
