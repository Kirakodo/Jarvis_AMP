package de.devsven.jarvis.helfer;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.Locale;

/** Der einzige Bildschirm: oben der Zustand, darunter die Konsole zur Fehlersuche. Kein Chat, keine Kacheln. */
public final class Konsole extends Activity {
    private static final int GRUND = Color.rgb(5, 11, 20), AKZENT = Color.rgb(34, 211, 238), TEXT = Color.rgb(219, 231, 243), LEISE = Color.rgb(138, 160, 181);
    private final Handler takt = new Handler(Looper.getMainLooper());
    private TextView zustand, werte, zeilen;
    private ScrollView rolle;
    private Button pause, licht;
    private boolean hell;
    private long gezeigt = -1;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Dienst.start(this);
        int r = dp(12);
        LinearLayout v = new LinearLayout(this);
        v.setOrientation(LinearLayout.VERTICAL);
        v.setBackgroundColor(GRUND);
        v.setPadding(r, r, r, r);
        v.setFitsSystemWindows(true);
        TextView kopf = text(18, AKZENT);
        kopf.setText("JARVIS · CLUSTER-HELFER");
        kopf.setTypeface(Typeface.DEFAULT_BOLD);
        v.addView(kopf);
        zustand = text(16, TEXT);
        v.addView(zustand);
        werte = text(13, LEISE);
        v.addView(werte);
        LinearLayout k = new LinearLayout(this);
        pause = knopf("Pause", x -> {
            Kern n = Dienst.kern;
            if (n != null) n.setzen(!n.an(), n.anteil(), System.currentTimeMillis() / 1000);
            zeigen();
        });
        licht = knopf("Display anlassen", x -> {
            hell = !hell;
            if (hell) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            zeigen();
        });
        k.addView(pause);
        k.addView(licht);
        k.addView(knopf("Android", x -> startActivity(new Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))));
        v.addView(k);
        zeilen = text(12, TEXT);
        zeilen.setTypeface(Typeface.MONOSPACE);
        zeilen.setTextIsSelectable(true);
        rolle = new ScrollView(this);
        rolle.addView(zeilen);
        v.addView(rolle, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(v);
        uebernehmen(getIntent());
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        uebernehmen(i);
    }

    /** Server-Daten vom Einrichten per USB. Nur solange noch keine da sind: Sonst könnte jede App das Handy umlenken. */
    private void uebernehmen(final Intent i) {
        final String url = i == null ? null : i.getStringExtra("url"), id = i == null ? null : i.getStringExtra("id"), token = i == null ? null : i.getStringExtra("token");
        if (url == null || id == null || token == null || !url.startsWith("https://")) return;
        takt.post(new Runnable() {
            private int mal;

            @Override
            public void run() {
                Kern n = Dienst.kern;
                if (n != null && !n.eingerichtet()) {
                    n.einrichten(url, i.getStringExtra("fp"), id, token);
                    rest(i);
                } else if (n == null && mal++ < 100) takt.postDelayed(this, 200);   // Dienst startet gerade
            }
        });
    }

    /** Nur zusammen mit neuen Server-Daten: WLAN eintragen und nach dem Löschen alles andere ausblenden. */
    private void rest(Intent i) {
        final String ssid = i.getStringExtra("ssid"), passwort = i.getStringExtra("passwort");
        final boolean nur = i.getBooleanExtra("nur_konsole", false);
        final Context c = getApplicationContext();
        i.removeExtra("passwort");
        new Thread(() -> {
            if (nur) Dienst.LOG.zeile(Besitzer.ausblenden(c) + " andere Apps ausgeblendet, dieses Handy zeigt nur noch die Konsole");
            if (ssid != null && !ssid.isEmpty()) Wlan.eintragen(c, ssid, passwort);
        }, "helfer-einrichten").start();
    }

    private final Runnable jedeSekunde = new Runnable() {
        @Override
        public void run() {
            zeigen();
            takt.postDelayed(this, 1000);
        }
    };

    @Override
    protected void onResume() {
        super.onResume();
        Besitzer.sperren(this);
        takt.post(jedeSekunde);
    }

    @Override
    protected void onPause() {
        takt.removeCallbacks(jedeSekunde);
        super.onPause();
    }

    private void zeigen() {
        Kern n = Dienst.kern;
        Handy h = Dienst.handy;
        if (n == null || h == null) {
            zustand.setText("Startet …");
            return;
        }
        zustand.setText(n.zustandText());
        werte.setText(String.format(Locale.GERMANY, "Server: %s\nAkku %d %%, %.0f °C%s · %d von %d Kernen · %d Aufgaben erledigt", n.verbindung(), h.voll, h.akku,
                h.strom ? ", am Strom" : "", n.threads(), h.kerne(), n.erledigt()));
        pause.setText(n.an() ? "Pause" : "Weiter");
        licht.setText(hell ? "Display normal" : "Display anlassen");
        long nr = Dienst.LOG.nummer();
        if (nr == gezeigt || zeilen.hasSelection()) return;
        gezeigt = nr;
        View inhalt = rolle.getChildAt(0);
        boolean unten = inhalt.getHeight() - rolle.getHeight() - rolle.getScrollY() < dp(60);
        zeilen.setText(TextUtils.join("\n", Dienst.LOG.letzte(Protokoll.MAX)));
        if (unten) rolle.post(() -> rolle.scrollTo(0, zeilen.getHeight()));   // wer hochgescrollt hat, liest in Ruhe weiter
    }

    /** Ist die App der Startbildschirm, gibt es kein Zurück. */
    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (!Besitzer.aktiv(this)) moveTaskToBack(true);
    }

    private TextView text(int sp, int farbe) {
        TextView t = new TextView(this);
        t.setTextSize(sp);
        t.setTextColor(farbe);
        t.setPadding(0, dp(2), 0, dp(4));
        return t;
    }

    private Button knopf(String s, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(s);
        b.setAllCaps(false);
        b.setSingleLine(true);
        b.setOnClickListener(l);
        b.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        return b;
    }

    private int dp(int x) {
        return Math.round(x * getResources().getDisplayMetrics().density);
    }
}
