package de.devsven.jarvis;

import android.content.Context;
import android.location.Criteria;
import android.location.Location;
import android.location.LocationManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Standort simulieren, systemweit: setzt den simulierten Standort (Ort oder Route mit Tempo) als Android-Standort,
 * damit auch andere Apps ihn sehen. Geht nur, wenn Jarvis in den Entwickleroptionen als
 * "App für simulierte Standorte" gewählt ist. Die Position wird wie im HUD aus Startzeit + Tempo berechnet
 * (gleiche Formel wie _gs_pos am Server) und jede Sekunde neu gesetzt, auch wenn die App im Hintergrund ist.
 */
final class MockGps {
    private static final String[] PROVIDERS = Build.VERSION.SDK_INT >= 31
            ? new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER, LocationManager.FUSED_PROVIDER}
            : new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER};
    private static HandlerThread thread;
    private static Handler handler;
    private static JSONObject cfg;
    private static double[][] pts = new double[0][];
    private static double off;
    private static String state = "";

    private MockGps() {}

    /** json leer = aus. Antwort: "ok", "aus", "nicht_freigegeben" oder "fehler: …". */
    static synchronized String set(Context ctx, String json) {
        Context app = ctx.getApplicationContext();
        LocationManager lm = (LocationManager) app.getSystemService(Context.LOCATION_SERVICE);
        if (json == null || json.isEmpty()) { stop(lm); state = "aus"; return state; }
        try {
            JSONObject c = new JSONObject(json);
            JSONArray a = c.optJSONArray("pts");
            double[][] p = new double[a == null ? 0 : a.length()][];
            for (int i = 0; i < p.length; i++) { JSONArray q = a.getJSONArray(i); p[i] = new double[]{q.getDouble(0), q.getDouble(1)}; }
            if ("runde".equals(c.optString("modus")) && p.length > 2 && dist(p[0], p[p.length - 1]) > 20) {
                double[][] r = new double[p.length + 1][]; System.arraycopy(p, 0, r, 0, p.length); r[p.length] = p[0]; p = r;
            }
            // Jeder Anbieter einzeln: manche Handys lehnen "fused"/"network" ab, GPS reicht dann
            int okN = 0; SecurityException sec = null; String err = null;
            for (String pr : PROVIDERS) {
                try {
                    try { lm.removeTestProvider(pr); } catch (Exception ignored) { }
                    lm.addTestProvider(pr, false, false, false, false, true, true, true, Criteria.POWER_LOW, Criteria.ACCURACY_FINE);
                    lm.setTestProviderEnabled(pr, true);
                    okN++;
                } catch (SecurityException e) { sec = e; } catch (Exception e) { err = pr + ": " + e.getMessage(); }
            }
            if (okN == 0) { if (sec != null) throw sec; throw new IllegalStateException(err == null ? "kein Standort-Anbieter" : err); }
            cfg = c; pts = p; off = c.optDouble("off", 0);
            if (thread == null) { thread = new HandlerThread("jarvis-mockgps"); thread.start(); handler = new Handler(thread.getLooper()); }
            handler.removeCallbacksAndMessages(null);
            handler.post(new Runnable() { @Override public void run() { push(lm); if (cfg != null) handler.postDelayed(this, 1000); } });
            state = "ok";
        } catch (SecurityException e) {
            state = "nicht_freigegeben";
        } catch (Exception e) {
            state = "fehler: " + e.getMessage();
        }
        return state;
    }

    static String state() { return state; }

    private static void stop(LocationManager lm) {
        cfg = null;
        if (handler != null) handler.removeCallbacksAndMessages(null);
        for (String pr : PROVIDERS) { try { lm.removeTestProvider(pr); } catch (Exception ignored) { } }
    }

    private static synchronized void push(LocationManager lm) {
        JSONObject c = cfg;
        if (c == null) return;
        double[] p = pos(c, System.currentTimeMillis() / 1000.0 + off);
        if (p == null) return;
        for (String pr : PROVIDERS) {
            try {
                Location l = new Location(pr);
                l.setLatitude(p[0]); l.setLongitude(p[1]); l.setAccuracy(5f); l.setAltitude(40);
                l.setSpeed((float) p[3]); l.setBearing((float) p[2]);
                l.setTime(System.currentTimeMillis()); l.setElapsedRealtimeNanos(SystemClock.elapsedRealtimeNanos());
                if (Build.VERSION.SDK_INT >= 26) { l.setBearingAccuracyDegrees(5f); l.setSpeedAccuracyMetersPerSecond(0.5f); l.setVerticalAccuracyMeters(5f); }
                lm.setTestProviderLocation(pr, l);
            } catch (SecurityException e) {
                state = "nicht_freigegeben";
            } catch (Exception ignored) { }
        }
    }

    /** {lat, lon, Richtung, m/s} */
    private static double[] pos(JSONObject c, double now) {
        if (!"route".equals(c.optString("art"))) return new double[]{c.optDouble("lat"), c.optDouble("lon"), 0, 0};
        if (pts.length == 0) return null;
        double tot = 0; for (int i = 0; i < pts.length - 1; i++) tot += dist(pts[i], pts[i + 1]);
        double pause = c.optDouble("pause_t", 0), kmh = Math.max(0, c.optDouble("kmh", 5));
        double t = pause > 0 ? pause : now;
        double d = c.optDouble("start_m", 0) + kmh / 3.6 * Math.max(0, t - c.optDouble("t0", t));
        String m = c.optString("modus", "einmal");
        boolean fertig = false, back = false;
        if (tot <= 0) d = 0;
        else if ("runde".equals(m)) d = d % tot;
        else if ("hin_zurueck".equals(m)) { double q = d % (2 * tot); back = q > tot; d = back ? 2 * tot - q : q; }
        else if (d >= tot) { d = tot; fertig = true; }
        double[] r = at(d);
        double head = back ? (r[2] + 180) % 360 : r[2];
        return new double[]{r[0], r[1], head, fertig || pause > 0 ? 0 : kmh / 3.6};
    }

    private static double[] at(double d) {
        if (pts.length == 1) return new double[]{pts[0][0], pts[0][1], 0};
        for (int i = 0; i < pts.length - 1; i++) {
            double[] a = pts[i], b = pts[i + 1];
            double s = dist(a, b);
            if (d <= s || i == pts.length - 2) {
                double f = s <= 0 ? 0 : Math.max(0, Math.min(1, d / s));
                double y = Math.sin(Math.toRadians(b[1] - a[1])) * Math.cos(Math.toRadians(b[0]));
                double x = Math.cos(Math.toRadians(a[0])) * Math.sin(Math.toRadians(b[0])) - Math.sin(Math.toRadians(a[0])) * Math.cos(Math.toRadians(b[0])) * Math.cos(Math.toRadians(b[1] - a[1]));
                return new double[]{a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, (Math.toDegrees(Math.atan2(y, x)) + 360) % 360};
            }
            d -= s;
        }
        double[] z = pts[pts.length - 1];
        return new double[]{z[0], z[1], 0};
    }

    private static double dist(double[] a, double[] b) {
        double la1 = Math.toRadians(a[0]), la2 = Math.toRadians(b[0]);
        double h = Math.pow(Math.sin((la2 - la1) / 2), 2) + Math.cos(la1) * Math.cos(la2) * Math.pow(Math.sin(Math.toRadians(b[1] - a[1]) / 2), 2);
        return 2 * 6371000.0 * Math.asin(Math.min(1, Math.sqrt(h)));
    }
}
