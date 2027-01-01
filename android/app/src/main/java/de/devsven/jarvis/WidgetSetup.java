package de.devsven.jarvis;

import android.app.Activity;
import android.appwidget.AppWidgetManager;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Einstellungen eines Widgets im Jarvis-Look. Öffnet sich beim Hinzufügen und später über „Widget bearbeiten“
 * (lange drücken). Ohne Widget (App-Kurzbefehl „Widgets“): nur die gemeinsamen Einstellungen.
 */
public class WidgetSetup extends Activity {
    private int id = AppWidgetManager.INVALID_APPWIDGET_ID;
    private String kind = "";
    private SharedPreferences p;
    private LinearLayout col;
    private int alpha, color, count, slot;
    private boolean colorSet;
    private String theme = "hud";
    private boolean title, border;
    private String tap;
    private final List<String> slots = new ArrayList<>();
    private final List<TextView> slotViews = new ArrayList<>();
    private LinearLayout slotGrid;
    private final EditText[] cmdText = new EditText[Widgets.CMDS], cmdName = new EditText[Widgets.CMDS];
    private int interval;
    // Minecraft-Widget
    private boolean mcBtns, mcProxy, mcPlayers, mcConfirm, mcOff;
    private int mcAdr, mcTap, mcRow;
    private String mcNetz = "";
    // Challenge-Widget
    private String chId = "";
    private int chBtns, chMenge, chMehr, chRow, chTap;
    private boolean chSerie;

    private int dp(float v) { return (int) Hud.dp(this, v); }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setResult(RESULT_CANCELED);
        Intent in = getIntent();
        if (in != null) id = in.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID);
        p = Widgets.prefs(this);
        boolean has = id != AppWidgetManager.INVALID_APPWIDGET_ID;
        if (has) {
            kind = Widgets.kindOf(this, id);
            alpha = Widgets.alpha(this, id);
            color = Widgets.accent(this, id);
            colorSet = p.contains("w" + id + "_color");
            theme = Widgets.themeSetting(this, id);
            title = Widgets.showTitle(this, id);
            border = Widgets.showBorder(this, id);
            count = Widgets.count(this, id);
            tap = Widgets.tap(this, id);
            slots.addAll(Arrays.asList(Widgets.buttons(this, id, kind)));
            mcBtns = Widgets.mcButtons(this, id); mcProxy = Widgets.mcProxy(this, id); mcPlayers = Widgets.mcPlayers(this, id);
            mcConfirm = Widgets.mcConfirm(this, id); mcOff = Widgets.mcOnlyOff(this, id); mcAdr = Widgets.mcAdr(this, id);
            chId = Widgets.chWahl(this, id); chBtns = Widgets.chBtns(this, id); chMenge = Widgets.chMenge(this, id); chMehr = Widgets.chMehr(this, id);
            chRow = Widgets.chRow(this, id); chTap = Widgets.chTap(this, id); chSerie = Widgets.chSerie(this, id);
            mcTap = Widgets.mcTap(this, id); mcRow = Widgets.mcRow(this, id); mcNetz = Widgets.mcNetz(this, id);
        }
        interval = Widgets.interval(this);

        ScrollView sv = new ScrollView(this);
        sv.setBackgroundColor(Color.parseColor("#050B14"));
        sv.setFillViewport(true);
        col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(18), dp(28), dp(18), dp(28));
        sv.addView(col);
        setContentView(sv);

        TextView h = new TextView(this);
        h.setText(has ? "WIDGET · " + name(kind).toUpperCase() : "WIDGETS");
        h.setTypeface(Hud.display(this));
        h.setTextColor(Hud.CYAN);
        h.setTextSize(18);
        h.setLetterSpacing(0.12f);
        col.addView(h);
        TextView sub = text(has ? "So sieht dieses Widget aus und das tut es." : "Gilt für alle Jarvis-Widgets.", 14, Hud.MUTED);
        col.addView(sub);

        if (has) {
            section("Hintergrund");
            chips(Widgets.ALPHA_NAMES, indexOf(Widgets.ALPHAS, alpha, 1), i -> alpha = Widgets.ALPHAS[i]);
            section("Farbthema");
            themes();
            section("Farbe");
            colors();
            section(kind.equals(Widgets.BEFEHLE) ? "Beschriftung" : kind.equals(Widgets.KLEIN) || kind.equals(Widgets.LEISTE) ? "Name „JARVIS“" : "Titelzeile");
            chips(new String[]{"An", "Aus"}, title ? 0 : 1, i -> title = i == 0);
            section("Rand");
            chips(new String[]{"An", "Aus"}, border ? 0 : 1, i -> border = i == 0);
            if (kind.equals(Widgets.TERMINE) || kind.equals(Widgets.AUFGABEN) || kind.equals(Widgets.AMP) || kind.equals(Widgets.ROOTSRV) || kind.equals(Widgets.MC)) {
                section(kind.equals(Widgets.MC) ? "Server-Zeilen" : "Einträge");
                String[] n = {"2", "3", "4", "5"};
                chips(n, Math.max(0, Math.min(3, count - 2)), i -> count = i + 2);
            }
            if (kind.equals(Widgets.MC)) mcSettings();
            if (kind.equals(Widgets.CHALLENGE)) chSettings();
            if (kind.equals(Widgets.KLEIN) || kind.equals(Widgets.BEFEHLE)) {
                section(kind.equals(Widgets.BEFEHLE) ? "Jarvis-Kern antippen" : "Beim Tippen");
                String[] ids = new String[Widgets.ACTS.length];
                for (int i = 0; i < ids.length; i++) ids[i] = Widgets.ACTS[i].id;
                String[] names = new String[ids.length];
                int sel = 0;
                for (int i = 0; i < ids.length; i++) { names[i] = Widgets.actName(this, ids[i]); if (ids[i].equals(tap)) sel = i; }
                chips(names, sel, i -> tap = ids[i]);
            }
            if (kind.equals(Widgets.LEISTE) || kind.equals(Widgets.BEFEHLE)) {
                int max = kind.equals(Widgets.LEISTE) ? 4 : Widgets.MAX_BEFEHLE;
                while (slots.size() < max) slots.add("none");
                while (slots.size() > max) slots.remove(slots.size() - 1);
                section("Knöpfe");
                col.addView(text(kind.equals(Widgets.BEFEHLE)
                        ? "Feld antippen, dann unten die Funktion wählen. Bis zu " + Widgets.MAX_BEFEHLE + " Knöpfe: Es erscheinen so viele, wie ins Widget passen. Widget größer ziehen = mehr Knöpfe."
                        : "Feld antippen, dann unten die Funktion wählen.", 13, Hud.MUTED));
                slotRow();
                slotGrid = new LinearLayout(this);
                slotGrid.setOrientation(LinearLayout.VERTICAL);
                col.addView(slotGrid);
                renderGrid();
            }
        }
        if (!has || kind.equals(Widgets.BEFEHLE) || kind.equals(Widgets.KLEIN) || kind.equals(Widgets.LEISTE)) {
            section("Eigene Befehle");
            col.addView(text("Ein Satz, den Jarvis im Hintergrund ausführt, z. B. „Licht im Wohnzimmer aus“. Die Antwort kommt als Mitteilung.", 13, Hud.MUTED));
            for (int i = 0; i < Widgets.CMDS; i++) {
                String k = "cmd" + (i + 1);
                cmdName[i] = field("Name " + (i + 1) + " (kurz, optional)", p.getString(k + "_name", ""), false);
                cmdText[i] = field("Befehl " + (i + 1), p.getString(k + "_text", ""), true);
            }
        }
        if (!has || isData(kind)) {
            section("Aktualisieren");
            int[] mins = {5, 15, 30, 60};
            int sel = 1;
            for (int i = 0; i < mins.length; i++) if (mins[i] == interval) sel = i;
            chips(new String[]{"5 Min", "15 Min", "30 Min", "60 Min"}, sel, i -> interval = mins[i]);
            col.addView(text("Häufiger nur mit „Im Hintergrund“ in der App. Sonst aktualisiert Android etwa alle 30 Minuten und beim Öffnen von Jarvis.", 12, Hud.MUTED));
        }

        LinearLayout btns = new LinearLayout(this);
        btns.setGravity(Gravity.END);
        LinearLayout.LayoutParams bl = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        bl.topMargin = dp(26);
        col.addView(btns, bl);
        TextView cancel = button("Abbrechen", false);
        cancel.setOnClickListener(v -> finish());
        btns.addView(cancel);
        TextView ok = button("Übernehmen", true);
        LinearLayout.LayoutParams ol = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        ol.leftMargin = dp(12);
        btns.addView(ok, ol);
        ok.setOnClickListener(v -> save());
    }

    private static boolean isData(String k) {
        return k.equals(Widgets.WETTER) || k.equals(Widgets.TERMINE) || k.equals(Widgets.AUFGABEN) || k.equals(Widgets.SERVER) || k.equals(Widgets.ANTWORT)
                || k.equals(Widgets.AMP) || k.equals(Widgets.ROOTSRV) || k.equals(Widgets.MC) || k.equals(Widgets.CHALLENGE);
    }

    private static String name(String k) {
        switch (k) {
            case Widgets.KLEIN: return "Jarvis";
            case Widgets.LEISTE: return "Leiste";
            case Widgets.BEFEHLE: return "Kurzbefehle";
            case Widgets.WETTER: return "Wetter";
            case Widgets.TERMINE: return "Termine";
            case Widgets.AUFGABEN: return "Aufgaben";
            case Widgets.SERVER: return "Server";
            case Widgets.ANTWORT: return "Antwort";
            case Widgets.AMP: return "AMP-Instanzen";
            case Widgets.ROOTSRV: return "Root-Server";
            case Widgets.MC: return "Minecraft-Netzwerk";
            case Widgets.CHALLENGE: return "Challenge";
            default: return k;
        }
    }

    private void save() {
        SharedPreferences.Editor e = p.edit();
        if (id != AppWidgetManager.INVALID_APPWIDGET_ID) {
            String w = "w" + id + "_";
            e.putInt(w + "alpha", alpha).putString(w + "theme", theme).putBoolean(w + "title", title).putBoolean(w + "border", border)
                    .putInt(w + "count", count).putString(w + "tap", tap == null ? "mic" : tap);
            if (colorSet) e.putInt(w + "color", color); else e.remove(w + "color");
            if (!slots.isEmpty()) e.putString(w + "buttons", String.join(",", slots));
            if (kind.equals(Widgets.CHALLENGE))
                e.putString(w + "ch_id", chId).putInt(w + "ch_btns", chBtns).putInt(w + "ch_menge", chMenge).putInt(w + "ch_mehr", chMehr)
                        .putInt(w + "ch_row", chRow).putInt(w + "ch_tap", chTap).putBoolean(w + "ch_serie", chSerie);
            if (kind.equals(Widgets.MC))
                e.putBoolean(w + "mc_btns", mcBtns).putBoolean(w + "mc_proxy", mcProxy).putBoolean(w + "mc_players", mcPlayers)
                        .putBoolean(w + "mc_confirm", mcConfirm).putBoolean(w + "mc_off", mcOff).putInt(w + "mc_adr", mcAdr)
                        .putInt(w + "mc_tap", mcTap).putInt(w + "mc_row", mcRow).putString(w + "mc_netz", mcNetz);
        }
        for (int i = 0; i < Widgets.CMDS; i++) {
            if (cmdText[i] == null) continue;
            String k = "cmd" + (i + 1);
            e.putString(k + "_text", cmdText[i].getText().toString().trim()).putString(k + "_name", cmdName[i].getText().toString().trim());
        }
        e.putInt("interval", interval);
        e.apply();
        Widgets.draw(this);
        Widgets.refresh(this);
        if (id != AppWidgetManager.INVALID_APPWIDGET_ID)
            setResult(RESULT_OK, new Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id));
        finish();
    }

    /** Eigene Einstellungen des Challenge-Widgets. Die Liste kommt aus den letzten Daten, beim ersten Widget wird sie nachgeladen. */
    private void chSettings() {
        section("Welche Challenge");
        LinearLayout ganz = col, platz = new LinearLayout(this);
        platz.setOrientation(LinearLayout.VERTICAL);
        ganz.addView(platz);
        chAuswahl(platz);
        if (Widgets.chListe(Widgets.data(this)).isEmpty())
            new Thread(() -> {
                Widgets.laden(getApplicationContext());
                runOnUiThread(() -> { if (!isFinishing() && !isDestroyed()) chAuswahl(platz); });
            }).start();
        section("Knöpfe");
        chips(new String[]{"Schnell und Geschafft", "Nur Geschafft", "Nur Schnell", "Keine"}, chBtns, i -> chBtns = i);
        section("Schnell-Knöpfe");
        chips(new String[]{"Wie in der Challenge", "+1 +5 +10", "+5 +10 +20", "+10 +25 +50"}, chMenge, i -> chMenge = i);
        section("Weitere Challenges darunter");
        chips(new String[]{"Keine", "1", "2", "3", "4"}, chMehr, i -> chMehr = i);
        section("Weitere antippen");
        chips(new String[]{"Öffnen", "Geschafft eintragen"}, chRow, i -> chRow = i);
        section("Serie zeigen");
        chips(new String[]{"An", "Aus"}, chSerie ? 0 : 1, i -> chSerie = i == 0);
        section("Widget antippen");
        chips(new String[]{"Challenges-Fenster", "Kachel groß", "Neu laden"}, chTap, i -> chTap = i);
    }

    private void chAuswahl(LinearLayout platz) {
        List<org.json.JSONObject> l = Widgets.chListe(Widgets.data(this));
        String[] n = new String[l.size() + 1];
        n[0] = "Die nächste offene";
        int sel = 0;
        for (int i = 0; i < l.size(); i++) {
            n[i + 1] = l.get(i).optString("symbol") + " " + l.get(i).optString("name");
            if (l.get(i).optString("id").equals(chId)) sel = i + 1;
        }
        LinearLayout ganz = col;
        platz.removeAllViews();
        col = platz;   // chips() hängt an col an
        chips(n, sel, i -> chId = i == 0 ? "" : l.get(i - 1).optString("id"));
        col = ganz;
    }

    /** Eigene Einstellungen des Minecraft-Widgets. */
    private void mcSettings() {
        List<String> nets = Widgets.mcNetze(this);
        if (nets.size() > 1) {
            section("Netzwerk");
            String[] n = new String[nets.size() + 1];
            n[0] = "Das erste";
            int sel = 0;
            for (int i = 0; i < nets.size(); i++) { n[i + 1] = nets.get(i); if (nets.get(i).equals(mcNetz)) sel = i + 1; }
            chips(n, sel, i -> mcNetz = i == 0 ? "" : nets.get(i - 1));
        }
        section("Knöpfe Start · Stopp · Neustart · Öffnen");
        chips(new String[]{"An", "Aus"}, mcBtns ? 0 : 1, i -> mcBtns = i == 0);
        section("Stopp und Neustart");
        chips(new String[]{"Zweimal tippen", "Sofort"}, mcConfirm ? 0 : 1, i -> mcConfirm = i == 0);
        col.addView(text("„Zweimal tippen“ schützt vor versehentlichem Stoppen: Der erste Tipp fragt nur nach.", 12, Hud.MUTED));
        section("Adresse");
        chips(new String[]{"Java", "Bedrock", "Beide", "Aus"}, mcAdr, i -> mcAdr = i);
        section("Proxy in der Liste");
        chips(new String[]{"An", "Aus"}, mcProxy ? 0 : 1, i -> mcProxy = i == 0);
        section("Spieler zeigen");
        chips(new String[]{"An", "Aus"}, mcPlayers ? 0 : 1, i -> mcPlayers = i == 0);
        section("Welche Server");
        chips(new String[]{"Alle", "Nur ausgeschaltete"}, mcOff ? 1 : 0, i -> mcOff = i == 1);
        section("Widget antippen");
        chips(new String[]{"Netzwerk-Fenster", "Kachel groß", "Neu laden"}, mcTap, i -> mcTap = i);
        section("Server-Zeile antippen");
        chips(new String[]{"Wie Widget", "Server starten/stoppen"}, mcRow, i -> mcRow = i);
    }

    // ---------- Bausteine ----------
    interface Pick { void on(int i); }

    private static int indexOf(int[] a, int v, int def) {
        for (int i = 0; i < a.length; i++) if (a[i] == v) return i;
        return def;
    }

    private TextView text(String s, float sp, int color) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        t.setTypeface(Hud.sans(this));
        return t;
    }

    private void section(String s) {
        TextView t = text(s.toUpperCase(), 12, Hud.CYAN);
        t.setTypeface(Hud.mono(this));
        t.setLetterSpacing(0.15f);
        LinearLayout.LayoutParams l = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        l.topMargin = dp(22);
        l.bottomMargin = dp(6);
        col.addView(t, l);
    }

    private GradientDrawable pill(boolean on, int c) {
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(18));
        g.setColor(on ? Color.argb(60, Color.red(c), Color.green(c), Color.blue(c)) : Color.argb(20, 255, 255, 255));
        g.setStroke(dp(1), on ? c : Color.argb(60, 255, 255, 255));
        return g;
    }

    private TextView chip(String s, boolean on) {
        TextView t = text(s, 15, on ? Hud.TEXT : Hud.MUTED);
        t.setBackground(pill(on, Hud.CYAN));
        t.setPadding(dp(14), dp(7), dp(14), dp(7));
        t.setMaxLines(1);
        return t;
    }

    /** Zeile(n) mit Auswahl-Knöpfen, eine Auswahl aktiv. */
    private void chips(String[] names, int sel, Pick pick) {
        Flow f = new Flow(this, dp(8));
        List<TextView> all = new ArrayList<>();
        for (int i = 0; i < names.length; i++) {
            TextView t = chip(names[i], i == sel);
            final int n = i;
            t.setOnClickListener(v -> {
                pick.on(n);
                for (int k = 0; k < all.size(); k++) {
                    all.get(k).setBackground(pill(k == n, Hud.CYAN));
                    all.get(k).setTextColor(k == n ? Hud.TEXT : Hud.MUTED);
                }
            });
            all.add(t);
            f.addView(t);
        }
        col.addView(f);
    }

    /** Farbthemen wie im HUD: dunkler Verlauf als Kreis, Rand in der Themenfarbe. "Wie HUD" folgt dem HUD-Designer. */
    private void themes() {
        Flow f = new Flow(this, dp(10));
        List<View> all = new ArrayList<>();
        String[] ids = new String[Widgets.THEMES.length + 1];
        ids[0] = "hud";
        System.arraycopy(Widgets.THEMES, 0, ids, 1, Widgets.THEMES.length);
        TextView label = text("", 13, Hud.MUTED);
        for (String t : ids) {
            View v = new View(this);
            v.setLayoutParams(new ViewGroup.LayoutParams(dp(40), dp(40)));
            v.setTag(t);
            v.setContentDescription(themeName(t));
            themeDot(v, t, t.equals(theme));
            v.setOnClickListener(x -> {
                theme = t; colorSet = false;
                for (View o : all) themeDot(o, (String) o.getTag(), o.getTag().equals(t));
                label.setText(themeName(t));
                if (colorViews != null) for (View o : colorViews) dot(o, (Integer) o.getTag(), false);
            });
            all.add(v);
            f.addView(v);
        }
        col.addView(f);
        label.setText(themeName(theme));
        label.setPadding(0, dp(6), 0, 0);
        col.addView(label);
    }

    private String themeName(String t) {
        if ("hud".equals(t)) return "Wie im HUD (" + Widgets.THEME_NAMES[themeIndex(Widgets.hudTheme(this))] + ")";
        return Widgets.THEME_NAMES[themeIndex(t)];
    }

    private static int themeIndex(String t) {
        for (int i = 0; i < Widgets.THEMES.length; i++) if (Widgets.THEMES[i].equals(t)) return i;
        return 0;
    }

    private void themeDot(View v, String t, boolean on) {
        int i = themeIndex("hud".equals(t) ? Widgets.hudTheme(this) : t);
        GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, Widgets.THEME_BG[i]);
        g.setShape(GradientDrawable.OVAL);
        int acc = Widgets.THEME_ACCENTS[i];
        g.setStroke(dp(on ? 3 : 2), on ? Color.WHITE : acc);
        v.setBackground(g);
        v.setAlpha("hud".equals(t) && !on ? 0.85f : 1f);
    }

    private List<View> colorViews;

    private void colors() {
        Flow f = new Flow(this, dp(10));
        List<View> all = new ArrayList<>();
        for (int i = 0; i < Widgets.COLORS.length; i++) {
            final int c = Widgets.COLORS[i];
            View v = new View(this);
            v.setContentDescription(Widgets.COLOR_NAMES[i]);
            v.setLayoutParams(new ViewGroup.LayoutParams(dp(34), dp(34)));
            dot(v, c, colorSet && c == color);
            v.setOnClickListener(x -> {
                color = c; colorSet = true;
                for (View o : all) dot(o, (Integer) o.getTag(), (Integer) o.getTag() == c);
            });
            v.setTag(c);
            all.add(v);
            f.addView(v);
        }
        colorViews = all;
        col.addView(f);
    }

    private void dot(View v, int c, boolean on) {
        GradientDrawable g = new GradientDrawable();
        g.setShape(GradientDrawable.OVAL);
        g.setColor(c);
        g.setStroke(dp(on ? 3 : 1), on ? Color.WHITE : Color.argb(80, 255, 255, 255));
        v.setBackground(g);
    }

    private void slotRow() {
        // bis 5 Felder in einer Zeile, mehr (Kurzbefehle) umbrechen in gleich breiten Feldern
        boolean many = slots.size() > 5;
        Flow f = many ? new Flow(this, dp(6)) : null;
        LinearLayout row = many ? null : new LinearLayout(this);
        int cw = (getResources().getDisplayMetrics().widthPixels - dp(36) - dp(6) * 3) / 4;
        for (int i = 0; i < slots.size(); i++) {
            TextView t = chip("", false);
            t.setTextSize(13);
            t.setGravity(Gravity.CENTER);
            t.setEllipsize(android.text.TextUtils.TruncateAt.END);
            final int n = i;
            t.setOnClickListener(v -> { slot = n; paintSlots(); renderGrid(); });
            if (many) {
                f.addView(t, new ViewGroup.LayoutParams(cw, ViewGroup.LayoutParams.WRAP_CONTENT));
            } else {
                LinearLayout.LayoutParams l = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
                l.rightMargin = dp(6);
                row.addView(t, l);
            }
            slotViews.add(t);
        }
        col.addView(many ? f : row);
        paintSlots();
    }

    private void paintSlots() {
        for (int i = 0; i < slotViews.size(); i++) {
            String a = slots.get(i);
            TextView t = slotViews.get(i);
            t.setText((i + 1) + " " + ("none".equals(a) ? "–" : Widgets.actName(this, a)));
            t.setBackground(pill(i == slot, Hud.CYAN));
            t.setTextColor(i == slot ? Hud.TEXT : Hud.MUTED);
        }
    }

    private void renderGrid() {
        slotGrid.removeAllViews();
        TextView t = text("Feld " + (slot + 1) + ":", 13, Hud.MUTED);
        t.setPadding(0, dp(10), 0, dp(4));
        slotGrid.addView(t);
        // nach Gruppen (Jarvis, Fenster, Werkzeuge …), am Ende "Leer"
        for (String g : Widgets.GROUPS) {
            TextView gh = text(g.toUpperCase(), 11, Hud.CYAN);
            gh.setLetterSpacing(0.12f);
            gh.setPadding(0, dp(10), 0, dp(4));
            slotGrid.addView(gh);
            Flow f = new Flow(this, dp(8));
            for (Widgets.Act a : Widgets.ACTS) if (a.group.equals(g)) f.addView(slotChip(a.id));
            slotGrid.addView(f);
        }
        Flow f = new Flow(this, dp(8));
        f.setPadding(0, dp(10), 0, 0);
        f.addView(slotChip("none"));
        slotGrid.addView(f);
    }

    private TextView slotChip(String a) {
        TextView c = chip("none".equals(a) ? "Leer" : Widgets.actName(this, a), a.equals(slots.get(slot)));
        c.setTextSize(13);
        c.setOnClickListener(v -> {
            slots.set(slot, a);
            if (slot < slots.size() - 1) slot++;
            paintSlots();
            renderGrid();
        });
        return c;
    }

    private EditText field(String hint, String val, boolean big) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setText(val);
        e.setTextColor(Hud.TEXT);
        e.setHintTextColor(Color.argb(110, 127, 169, 192));
        e.setTextSize(big ? 15 : 13);
        e.setTypeface(Hud.sans(this));
        e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(8));
        g.setColor(Color.argb(24, 34, 211, 238));
        g.setStroke(dp(1), Color.argb(70, 34, 211, 238));
        e.setBackground(g);
        e.setPadding(dp(12), dp(9), dp(12), dp(9));
        LinearLayout.LayoutParams l = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        l.topMargin = dp(big ? 4 : 12);
        col.addView(e, l);
        return e;
    }

    private TextView button(String s, boolean main) {
        TextView t = text(s, 16, main ? Hud.TEXT : Hud.MUTED);
        t.setBackground(pill(main, Hud.CYAN));
        t.setPadding(dp(20), dp(10), dp(20), dp(10));
        return t;
    }

    /** Einfache Zeilen mit Umbruch (Chips nebeneinander, bei Platzmangel nächste Zeile). */
    static final class Flow extends FrameLayout {
        private final int gap;

        Flow(android.content.Context c, int gap) {
            super(c);
            this.gap = gap;
        }

        @Override
        protected void onMeasure(int ws, int hs) {
            int w = MeasureSpec.getSize(ws), x = 0, y = 0, rowH = 0;
            for (int i = 0; i < getChildCount(); i++) {
                View v = getChildAt(i);
                ViewGroup.LayoutParams lp = v.getLayoutParams();
                v.measure(lp != null && lp.width > 0 ? MeasureSpec.makeMeasureSpec(lp.width, MeasureSpec.EXACTLY) : MeasureSpec.makeMeasureSpec(w, MeasureSpec.AT_MOST),
                        lp != null && lp.height > 0 ? MeasureSpec.makeMeasureSpec(lp.height, MeasureSpec.EXACTLY) : MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
                if (x > 0 && x + v.getMeasuredWidth() > w) { x = 0; y += rowH + gap; rowH = 0; }
                x += v.getMeasuredWidth() + gap;
                rowH = Math.max(rowH, v.getMeasuredHeight());
            }
            setMeasuredDimension(w, y + rowH);
        }

        @Override
        protected void onLayout(boolean changed, int l, int t, int r, int b) {
            int w = r - l, x = 0, y = 0, rowH = 0;
            for (int i = 0; i < getChildCount(); i++) {
                View v = getChildAt(i);
                int cw = v.getMeasuredWidth(), ch = v.getMeasuredHeight();
                if (x > 0 && x + cw > w) { x = 0; y += rowH + gap; rowH = 0; }
                v.layout(x, y, x + cw, y + ch);
                x += cw + gap;
                rowH = Math.max(rowH, ch);
            }
        }
    }
}
