package de.devsven.jarvis;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Knopf einer Jarvis-Benachrichtigung (Handy oder Uhr), z. B. „Mergen“ oder „Zusammenfassen“:
 * POST /j/push/act führt ihn auf dem Server aus. Ist es eine Frage an Jarvis, geht sie an /j/chat.
 * Das Ergebnis erscheint in derselben Benachrichtigung.
 */
public class PushAction extends BroadcastReceiver {
    @Override
    public void onReceive(Context ctx, Intent intent) {
        Context c = ctx.getApplicationContext();
        int nid = intent.getIntExtra("nid", 0), i = intent.getIntExtra("i", 0);
        long id = intent.getLongExtra("id", 0);
        String title = intent.getStringExtra("title"), label = intent.getStringExtra("label");
        String t = title == null ? "Jarvis" : title, you = label == null ? "Aktion" : label;
        Push.answered(c, nid, t, you, "Moment …", true);
        PendingResult pr = goAsync();
        new Thread(() -> {
            String ans;
            boolean ok = false;
            try {
                Net.Result r = Net.json(c, "/j/push/act", new JSONObject().put("id", id).put("i", i).toString(), 130000);
                JSONObject j = r.code == 200 ? new JSONObject(r.body) : new JSONObject();
                if (!j.optString("ask").isEmpty()) {
                    JSONArray msgs = new JSONArray().put(new JSONObject().put("role", "user").put("content", j.optString("ask")));
                    Net.Result q = Net.json(c, "/j/chat", new JSONObject().put("messages", msgs).toString(), 90000);
                    ans = q.code == 200 ? new JSONObject(q.body).optString("text", "") : "";
                    ok = !ans.isEmpty();
                    if (!ok) ans = "Jarvis antwortet gerade nicht.";
                } else if (r.code == 200) {
                    ok = j.optBoolean("ok", false);
                    ans = j.optString("text", ok ? "Erledigt." : "Ging nicht.");
                } else {
                    ans = "Jarvis antwortet gerade nicht (Fehler " + r.code + ").";
                }
            } catch (Exception e) {
                ans = "Keine Verbindung zum Jarvis-Server.";
            }
            Push.answered(c, nid, t, you, ans, ok);
            pr.finish();
        }, "jarvis-push-action").start();
    }
}
