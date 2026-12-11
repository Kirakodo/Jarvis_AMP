package de.devsven.jarvis;

import android.app.RemoteInput;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;

import org.json.JSONArray;
import org.json.JSONObject;

/** „Antworten“ in einer Jarvis-Benachrichtigung (am Handy oder auf der Uhr): geht mit dem Inhalt der Meldung an /j/chat. */
public class PushReply extends BroadcastReceiver {
    @Override
    public void onReceive(Context ctx, Intent intent) {
        Bundle in = RemoteInput.getResultsFromIntent(intent);
        CharSequence said = in == null ? null : in.getCharSequence(Push.KEY_REPLY);
        if (said == null || said.toString().trim().isEmpty()) return;
        String you = said.toString().trim();
        int nid = intent.getIntExtra("nid", 0);
        String title = intent.getStringExtra("title"), text = intent.getStringExtra("text");
        Context c = ctx.getApplicationContext();
        Push.answered(c, nid, title == null ? "Jarvis" : title, you, "Moment …", true);
        PendingResult pr = goAsync();
        new Thread(() -> {
            String ans;
            boolean ok = false;
            try {
                String q = "Zu deiner Benachrichtigung „" + title + ": " + text + "“ sage ich: " + you;
                JSONArray msgs = new JSONArray().put(new JSONObject().put("role", "user").put("content", q));
                Net.Result r = Net.json(c, "/j/chat", new JSONObject().put("messages", msgs).toString(), 60000);
                if (r.code == 200) {
                    ans = new JSONObject(r.body).optString("text", "");
                    ok = !ans.isEmpty();
                    if (!ok) ans = "Gerade ist keine KI erreichbar.";
                } else {
                    ans = "Jarvis antwortet gerade nicht (Fehler " + r.code + ").";
                }
            } catch (Exception e) {
                ans = "Keine Verbindung zum Jarvis-Server.";
            }
            Push.answered(c, nid, title == null ? "Jarvis" : title, you, ans, ok);
            pr.finish();
        }, "jarvis-push-reply").start();
    }
}
