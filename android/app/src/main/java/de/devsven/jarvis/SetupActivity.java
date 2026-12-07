package de.devsven.jarvis;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.concurrent.Executors;

/**
 * Verbindung einrichten: Adresse eintippen, App liest das Zertifikat vom Server,
 * du vergleichst den Fingerabdruck mit der AMP-Konsole und speicherst.
 */
public class SetupActivity extends Activity {
    private static final int BG = Color.parseColor("#050B14"), FG = Color.parseColor("#D8EEF7"),
            ACCENT = Color.parseColor("#3FD4FF"), MUTED = Color.parseColor("#7F98A8"),
            OK = Color.parseColor("#5BE39A"), BAD = Color.parseColor("#FF6B6B");

    private EditText url, fpIn;
    private TextView status;
    private Button check, save;
    private String foundUrl = "", foundFp = "";
    private boolean foundOfficial;
    private final Handler ui = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle s) {
        super.onCreate(s);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(20);
        box.setPadding(pad, pad, pad, pad);
        box.setBackgroundColor(BG);

        TextView title = text("J.A.R.V.I.S verbinden", 22, ACCENT);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        box.addView(title);
        box.addView(text("Die App verbindet sich direkt mit deinem Jarvis-Server auf AMP. "
                + "Kein fremder Dienst. Die Adresse und den Fingerabdruck zeigt die AMP-Konsole der Jarvis-Instanz.", 14, MUTED));

        box.addView(label("1. Adresse (z. B. 203.0.113.5:8765)"));
        url = field(Pin.base(this).replace("https://", ""), InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        url.setHint("IP:Port aus der AMP-Konsole");
        box.addView(url);

        box.addView(label("2. Fingerabdruck SHA-256 (optional, zum Einfügen)"));
        fpIn = field("", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        fpIn.setHint("AB:CD:… aus der Zeile \"Zertifikat-Fingerabdruck SHA-256\"");
        fpIn.setMinLines(2);
        box.addView(fpIn);

        check = button("Prüfen");
        check.setOnClickListener(v -> probe());
        box.addView(check);

        status = text("", 15, FG);
        status.setTextIsSelectable(true);
        status.setPadding(0, dp(16), 0, dp(8));
        box.addView(status);

        save = button("Stimmt überein, speichern");
        save.setVisibility(View.GONE);
        save.setOnClickListener(v -> store());
        box.addView(save);

        ScrollView sv = new ScrollView(this);
        sv.setBackgroundColor(BG);
        sv.setFillViewport(true);
        sv.addView(box);
        setContentView(sv);
    }

    private void probe() {
        String u = Pin.normalizeUrl(url.getText().toString());
        if (u.isEmpty()) { say("Bitte die Adresse eintippen, z. B. 203.0.113.5:8765", BAD); return; }
        save.setVisibility(View.GONE);
        check.setEnabled(false);
        say("Verbinde mit " + u + " …", FG);
        Executors.newSingleThreadExecutor().execute(() -> {
            try {
                Pin.Probe p = Pin.probe(u);
                ui.post(() -> shown(u, p));
            } catch (Exception e) {
                ui.post(() -> {
                    check.setEnabled(true);
                    say("Keine Verbindung zu " + u + "\n" + e.getMessage()
                            + "\n\nStimmt der Port? Läuft die Jarvis-Instanz in AMP?", BAD);
                });
            }
        });
    }

    private void shown(String u, Pin.Probe p) {
        check.setEnabled(true);
        foundUrl = u;
        foundFp = p.fingerprint;
        foundOfficial = p.official;
        String want = Pin.cleanFp(fpIn.getText().toString());
        if (p.official) {
            say("Zertifikat ist offiziell gültig. Kein Fingerabdruck nötig.", OK);
            save.setText("Speichern und öffnen");
            save.setVisibility(View.VISIBLE);
            return;
        }
        if (!want.isEmpty()) {
            if (want.equals(p.fingerprint)) {
                say("Fingerabdruck passt.\n\n" + Pin.pretty(p.fingerprint), OK);
                store();
            } else {
                say("Fingerabdruck passt NICHT. Nicht speichern.\n\nServer: " + Pin.pretty(p.fingerprint)
                        + "\n\nEingetippt: " + Pin.pretty(want), BAD);
            }
            return;
        }
        say("Fingerabdruck vom Server:\n\n" + Pin.pretty(p.fingerprint)
                + "\n\nVergleiche ihn mit der AMP-Konsole (Zeile \"Zertifikat-Fingerabdruck SHA-256\"). "
                + "Nur speichern, wenn er genau gleich ist.", FG);
        save.setText("Stimmt überein, speichern");
        save.setVisibility(View.VISIBLE);
    }

    private void store() {
        if (foundUrl.isEmpty()) return;
        Pin.save(this, foundUrl, foundOfficial ? "" : foundFp);
        startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP));
        finish();
    }

    private void say(String t, int color) {
        status.setText(t);
        status.setTextColor(color);
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    private TextView text(String t, int sp, int color) {
        TextView v = new TextView(this);
        v.setText(t);
        v.setTextSize(sp);
        v.setTextColor(color);
        v.setPadding(0, dp(6), 0, dp(6));
        return v;
    }

    private TextView label(String t) {
        TextView v = text(t, 14, FG);
        v.setPadding(0, dp(18), 0, dp(4));
        return v;
    }

    private EditText field(String value, int type) {
        EditText e = new EditText(this);
        e.setText(value);
        e.setInputType(type);
        e.setTextColor(FG);
        e.setHintTextColor(MUTED);
        e.setTextSize(16);
        return e;
    }

    private Button button(String t) {
        Button b = new Button(this);
        b.setText(t);
        b.setAllCaps(false);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(14);
        lp.gravity = Gravity.CENTER_HORIZONTAL;
        b.setLayoutParams(lp);
        return b;
    }
}
