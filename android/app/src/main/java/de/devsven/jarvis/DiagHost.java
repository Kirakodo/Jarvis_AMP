package de.devsven.jarvis;

import android.content.Context;
import android.os.Build;

import org.json.JSONObject;

import java.net.URLEncoder;

/**
 * Diagnose aus der Ferne (Sven 19.12.): Jedes Gerät mit der Jarvis-App (Handy, Echo Spot, Rabbit R1 …) meldet sich beim Server als
 * Diagnose-Gerät und holt Aufträge ab, wie fern_host.py am Pi (/j/diag/host/poll + /j/diag/host/result). So lässt es sich vom PC,
 * vom Handy oder vom HUD aus prüfen und beheben. Ausgeführt wird dieselbe Prüfung wie im Diagnose-Fenster der App (Diagnose.handle).
 */
final class DiagHost {
    private DiagHost() {}

    private static volatile Thread th;

    static synchronized void start(Context c) {
        if (th != null && th.isAlive()) return;
        Context ctx = c.getApplicationContext();
        th = new Thread(() -> loop(ctx), "jarvis-diag-host");
        th.setDaemon(true);
        th.start();
    }

    static String hostId(Context ctx) {
        return "and-" + Pin.prefs(ctx).getString("device", "x").replaceAll("[^A-Za-z0-9_-]", "");
    }

    static String name(Context ctx) {
        String n = Pin.prefs(ctx).getString("fernName", "");
        if (!n.isEmpty()) return n;
        String m = Build.MANUFACTURER == null ? "" : Build.MANUFACTURER;
        return ((m.isEmpty() ? "" : m.substring(0, 1).toUpperCase() + m.substring(1) + " ") + Build.MODEL).trim();
    }

    private static void loop(Context ctx) {
        while (true) {
            try {
                if (Pin.base(ctx).isEmpty() || Pin.prefs(ctx).getString("device", "").isEmpty()) {
                    Thread.sleep(30000);
                    continue;
                }
                String q = "/j/diag/host/poll?id=" + URLEncoder.encode(hostId(ctx), "UTF-8") + "&name=" + URLEncoder.encode(name(ctx), "UTF-8")
                        + "&art=android&os=" + URLEncoder.encode("Android " + Build.VERSION.RELEASE + " · " + Build.MODEL, "UTF-8");
                Net.Result r = Net.get(ctx, q, 40000);
                if (r.code == 404 || r.code == 405) { Thread.sleep(300000); continue; }
                if (r.code != 200) { Thread.sleep(10000); continue; }
                JSONObject job = new JSONObject(r.body.isEmpty() ? "{}" : r.body);
                String jid = job.optString("jid", "");
                if (jid.isEmpty()) continue;
                JSONObject args = job.optJSONObject("args");
                String res = Diagnose.handle(ctx, args == null ? "{}" : args.toString());
                JSONObject out = new JSONObject().put("jid", jid).put("result", new JSONObject(res));
                Net.json(ctx, "/j/diag/host/result", out.toString(), 30000);
            } catch (InterruptedException e) {
                return;
            } catch (Exception e) {
                try { Thread.sleep(10000); } catch (InterruptedException ie) { return; }
            }
        }
    }
}
