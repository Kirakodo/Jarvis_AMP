package de.devsven.jarvis;

import android.Manifest;
import android.app.Activity;
import android.app.ActivityManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.media.AudioManager;
import android.database.Cursor;
import android.graphics.Color;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.view.KeyEvent;
import android.view.View;
import android.os.BatteryManager;
import android.os.Bundle;
import android.os.Environment;
import android.os.StatFs;
import android.os.SystemClock;
import android.os.Handler;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.FileReader;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Executors;

import javax.net.ssl.HttpsURLConnection;

import org.json.JSONObject;

/**
 * Jarvis-App: ein schlankes Fenster für das HUD vom eigenen Jarvis-Server.
 * Absichtlich "dünn": Alles, was Jarvis kann, kommt vom Server. Neue Funktionen im HUD
 * brauchen deshalb kein App-Update. Die App selbst macht nur das, was eine Webseite nicht kann:
 * eigenes Zertifikat prüfen (Fingerabdruck), Teilen, Kurzbefehle, Mikrofon/Kamera/Standort-Freigaben,
 * Benachrichtigungen und Vibration (über window.JarvisApp).
 */
public class MainActivity extends Activity {
    private static final int REQ_PERMS = 1, REQ_FILES = 2, REQ_NOTIFY = 3, REQ_CAM = 4, REQ_LOCK = 5, REQ_YT = 6;

    private WebView web;
    /** api 18: Echo Spot – Lauter/Leiser/Mute gehen ans HUD (kurz/lang/doppelt dort ausgewertet) statt an Android. */
    private volatile boolean keysToHud = false;
    private String base = "";
    private String pin = "";
    private PermissionRequest pendingWebPerm;
    private GeolocationPermissions.Callback pendingGeo;
    private String pendingGeoOrigin;
    private ValueCallback<Uri[]> fileCb;
    /** Foto-Aufnahme: Ziel-Datei (eigener Provider) und Aufnahme, die auf die Kamera-Freigabe wartet */
    private Uri photoOut;
    private Intent pendingCapture;
    private boolean errorShown;
    private boolean askedNotify;
    private String pendingHeard, pendingMeta;
    /** App gerade sichtbar? (Kreis und Hintergrund-Wachwort pausieren dann) */
    static volatile boolean visible;
    /** Gerade beim kompletten Beenden: nichts mehr neu starten. */
    static volatile boolean quitting;
    // auch für Android-Abfragen wie „Aktualisieren?“ (aus einem Empfänger blockiert Android das Öffnen still)
    static volatile java.lang.ref.WeakReference<MainActivity> current = new java.lang.ref.WeakReference<>(null);

    /** Offenes App-Fenster schließen und aus "Zuletzt verwendet" entfernen. */
    static void closeAll() {
        MainActivity a = current.get();
        if (a != null) a.runOnUiThread(() -> {
            visible = false;
            a.finishAndRemoveTask();
        });
    }
    private final Handler ui = new Handler(Looper.getMainLooper());

    // ---------- Schlafen, wenn die App zu ist (Sven 24.12.: Strom im Standby) ----------
    /** Andere Fenster der App mit eigener WebView (Einrichten, YouTube-Anmeldung). pauseTimers gilt für alle WebViews zugleich. */
    static volatile int andereWeb;
    private static final long SCHLAF_NACH = 60_000;
    private boolean schlaeft, nachladen;
    private final Runnable einschlafen = this::einschlafen;

    /** Ist ein HUD geladen (sichtbar oder schlafend)? Dann kann der Server es wecken. */
    static boolean hudDa() {
        MainActivity a = current.get();
        return a != null && a.web != null && !a.isDestroyed() && !a.nachladen;
    }

    /**
     * Android hält JavaScript in einer verdeckten App nicht an: Das HUD fragte auch bei ausgeschaltetem Display alle 2,5 s den Server.
     * Nach einer Minute im Hintergrund fragt die App das HUD, ob noch etwas läuft (Vorlesen, Aufnahme, Musik, Wecker …).
     * Wenn nicht, stehen alle Zeitgeber still, bis die App aufgeht oder der Server über die Push-Verbindung weckt.
     */
    private void einschlafen() {
        ui.removeCallbacks(einschlafen);
        if (visible || schlaeft || web == null || geraet() || isDestroyed()) return;
        // Ohne die Weck-Möglichkeit (alter Server) wach bleiben wie bisher. „Im Hintergrund“ aus = es soll ohnehin nichts laufen.
        if (andereWeb > 0 || !Push.gebuendelt() && !BackgroundService.off(this)) { ui.postDelayed(einschlafen, SCHLAF_NACH); return; }
        WebView w = web;
        w.evaluateJavascript("(function(){try{return window.jarvisSchlafen?jarvisSchlafen():-1}catch(e){return 0}})()", r -> {
            if (visible || w != web || isDestroyed()) return;
            if ("1".equals(r) && andereWeb == 0) { schlaeft = true; w.pauseTimers(); Push.hudMelden(); }
            else ui.postDelayed(einschlafen, "-1".equals(r) ? 10 * SCHLAF_NACH : SCHLAF_NACH);
        });
    }

    private void aufwachen() {
        ui.removeCallbacks(einschlafen);
        if (web == null) return;
        web.resumeTimers();
        if (!schlaeft) return;
        schlaeft = false;
        web.evaluateJavascript("window.jarvisWach&&jarvisWach()", null);
    }

    /** Vom Server über Push: Wecker, Ansage oder Befehl für dieses Handy. HUD kurz laufen lassen, es holt sich den Auftrag selbst. */
    static void hudWecken() {
        MainActivity a = current.get();
        if (a == null) return;
        a.ui.post(() -> {
            if (visible || a.web == null || a.isDestroyed()) return;
            a.aufwachen();
            a.ui.postDelayed(a.einschlafen, SCHLAF_NACH);
        });
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Absturz.installieren(this);  // jeder Absturz wird mit Grund gemerkt (Bericht am PC/HUD)
        Absturz.geraetStart(this);  // ganzer Echo neu gestartet? (Startzeit des Geräts verglichen, Sven 22.12.)
        // App wird (wieder) geöffnet: ein früheres "Beenden" ist damit aufgehoben
        quitting = false;
        Pin.prefs(this).edit().remove("quit").apply();
        current = new java.lang.ref.WeakReference<>(this);
        base = Pin.base(this);
        pin = Pin.pin(this);
        // Einrichtung vom PC aus (Sven 19.12.): Jarvis am PC startet die App per USB/adb mit Server-Adresse + Fingerabdruck.
        // Nur solange noch kein Server eingetragen ist, damit keine andere App eine bestehende Verbindung umbiegen kann.
        Intent in0 = getIntent();
        String eu = in0 == null ? null : in0.getStringExtra("einrichten_url");
        if (eu != null && base.isEmpty()) {
            String nu = Pin.normalizeUrl(eu);
            if (!nu.isEmpty()) {
                Pin.save(this, nu, Pin.cleanFp(in0.getStringExtra("einrichten_fp")));
                base = Pin.base(this);
                pin = Pin.pin(this);
            }
        }
        if (base.isEmpty()) {
            startActivity(new Intent(this, SetupActivity.class).putExtra("first", true));
            finish();
            return;
        }
        neuesWeb();
        if (geraet()) immersive(true);  // Spot/R1: nie Android-Leisten
        WlanWaechter.start(this);
        if (geraet()) { Besitzer.sperren(this); Besitzer.mikroFrei(this); Besitzer.raender(web); }  // kein Android am Rand, Mikro ohne Nachfrage
        if (state != null) web.restoreState(state);
        if (state == null || web.getUrl() == null) handle(getIntent(), true);
    }

    @Override
    protected void onResume() {
        super.onResume();
        // Nach "Verbindung ändern" neu laden
        String b = Pin.base(this), p = Pin.pin(this);
        if (web != null && (!b.equals(base) || !p.equals(pin))) {
            base = b;
            pin = p;
            web.clearSslPreferences();
            web.loadUrl(base + "/?app=1");
        }
        if (web != null) {
            web.onResume();
            aufwachen();
            if (nachladen) { nachladen = false; web.loadUrl(base + "/?app=1&leise=1"); }
        }
        if (geraet()) { immersive(true); Besitzer.sperren(this); Besitzer.mikroFrei(this); Besitzer.raender(web); }
        PushJob.schedule(this);  // unsichtbare Prüfung auf Benachrichtigungen/Updates, auch wenn die App zu ist
        // Widgets: Verbindung neu prüfen (z. B. nach Anmeldung), aber nicht bei jedem kurzen Wechsel zwischen Apps
        long jetzt = SystemClock.elapsedRealtime();
        if (Pin.prefs(this).getInt("w_state", -1) != 0 || widgetT == 0 || jetzt - widgetT > 5 * 60_000) { widgetT = jetzt; Widgets.refresh(this); }
        visible = true;
        if (!geraet()) HandyKi.von(this).sichtbar();
        BackgroundService.bubbleNow();
        BackgroundService.refresh(this, true);
        ui.postDelayed(this::askHideBgNote, 2500);
    }

    /**
     * Die Dauer-Meldung „Jarvis ist verbunden“ kann die App nicht selbst ausblenden: Android hebt einen vom
     * App-Code abgeschalteten Kanal eines Vordergrund-Dienstes wieder auf sichtbar. Nur der Nutzer kann ihn
     * dauerhaft ausschalten (der Dienst läuft trotzdem weiter). Deshalb einmal fragen und direkt zum Schalter führen.
     */
    private void askHideBgNote() {
        if (!visible || isFinishing() || Build.VERSION.SDK_INT < 26) return;
        if (Pin.prefs(this).getBoolean("bgNoteAsked", false) || BackgroundService.off(this)) return;
        android.app.NotificationChannel ch = getSystemService(android.app.NotificationManager.class).getNotificationChannel("jarvis_still");
        if (ch == null || ch.getImportance() == android.app.NotificationManager.IMPORTANCE_NONE) return;
        Pin.prefs(this).edit().putBoolean("bgNoteAsked", true).apply();
        HudDialog.show(this, "J.A.R.V.I.S · HINWEIS", "Meldung ausblenden?",
                "Die Meldung „Jarvis ist verbunden“ kann nur Android selbst ausschalten. "
                        + "Tippe gleich auf den Schalter, damit sie verschwindet. Jarvis läuft im Hintergrund trotzdem weiter.",
                null, "Zum Schalter", "Später", false, (ok, x) -> { if (ok) openBgNoteSettings(); });
    }

    private void openBgNoteSettings() {
        try {
            startActivity(new Intent(android.provider.Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                    .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, getPackageName())
                    .putExtra(android.provider.Settings.EXTRA_CHANNEL_ID, "jarvis_still"));
        } catch (Exception e) {
            openNotifySettings();
        }
    }

    @Override
    protected void onPause() {
        visible = false;
        if (!quitting) {
            BackgroundService.bubbleNow();  // Kreis direkt zeigen (ohne neuen Dienst-Start, den Android im Hintergrund verbieten kann)
            BackgroundService.refresh(this, false);
        }
        if (!geraet()) HandyKi.von(this).hintergrund();
        if (web != null) web.onPause();
        ui.removeCallbacks(einschlafen);
        ui.postDelayed(einschlafen, SCHLAF_NACH);
        CookieManager.getInstance().flush();
        super.onPause();
    }

    private static long widgetT;

    /** Fenster zu (z. B. aus „Zuletzt verwendet“ gewischt), der Hintergrund-Dienst läuft weiter: ohne destroy() fragte das alte HUD
     *  unsichtbar für immer weiter, und jedes neue Öffnen legte ein weiteres daneben. */
    @Override
    protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        HandyKi.beenden();
        synchronized (this) { if (sprecher != null) { sprecher.ende(); sprecher = null; } }
        WebView w = web;
        web = null;
        if (w != null) {
            try { ((android.view.ViewGroup) w.getParent()).removeView(w); } catch (Exception ignored) {}
            w.resumeTimers();
            w.destroy();
        }
        super.onDestroy();
        Push.hudMelden();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        if (web != null) web.saveState(out);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (web == null) return;
        aufwachen();
        boolean neu = nachladen;
        nachladen = false;
        handle(intent, neu);
    }

    private View fullView;
    private WebChromeClient.CustomViewCallback fullCb;
    private volatile boolean fullscreen;

    private void leaveFullscreen() {
        if (fullView != null) {
            ((android.view.ViewGroup) getWindow().getDecorView()).removeView(fullView);
            fullView = null;
            if (fullCb != null) { WebChromeClient.CustomViewCallback c = fullCb; fullCb = null; c.onCustomViewHidden(); }
        }
        immersive(geraet());
    }

    /**
     * Jarvis-Gerät (Echo Spot, Rabbit R1, runder Bildschirm): Jarvis ist das System, von Android ist nichts zu sehen
     * (keine Leisten, kein Lautstärke-Regler). Gemerkt, sobald die App mit ?rund=1 / ?r1=1 gestartet wurde.
     */
    boolean geraet() {
        if (Build.VERSION.SDK_INT >= 23 && getResources().getConfiguration().isScreenRound()) return true;
        return getSharedPreferences("jarvis_geraet", MODE_PRIVATE).getBoolean("an", false);
    }

    /** Sven (20.12., Foto): Beim Zuhören klappte am Echo die Android-Tastatur auf. Am Jarvis-Gerät (Echo/R1) wird nie getippt:
     *  das Fenster spricht nicht mit der Tastatur (FLAG_ALT_FOCUSABLE_IM), eine offene wird sofort geschlossen. */
    void keineTastatur(boolean an) {
        try {
            if (an) getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM);
            else getWindow().clearFlags(android.view.WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM);
            if (an) {
                getWindow().setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
                android.view.inputmethod.InputMethodManager im = (android.view.inputmethod.InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
                if (im != null && web != null) im.hideSoftInputFromWindow(web.getWindowToken(), 0);
            }
        } catch (Exception ignored) {}
    }

    /** Lautstärke ohne Android-Regler ändern, das HUD zeigt seine eigene Anzeige (window.jarvisVol). */
    void volumeStill(int adj) {
        AudioManager am = (AudioManager) getSystemService(AUDIO_SERVICE);
        if (am == null) return;
        try { am.adjustStreamVolume(AudioManager.STREAM_MUSIC, adj, 0); } catch (Exception ignored) { }
        int max = Math.max(1, am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)), v = am.getStreamVolume(AudioManager.STREAM_MUSIC);
        boolean stumm = Build.VERSION.SDK_INT >= 23 && am.isStreamMute(AudioManager.STREAM_MUSIC);
        if (web != null) web.evaluateJavascript("window.jarvisVol&&jarvisVol(" + (v * 100 / max) + "," + stumm + ")", null);
    }

    /** System-Leisten aus/an (Wischen vom Rand holt sie kurz zurück). */
    @SuppressWarnings("deprecation")
    private void immersive(boolean on) {
        fullscreen = on;
        keineTastatur(geraet());
        View d = getWindow().getDecorView();
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(!on);
            android.view.WindowInsetsController c = d.getWindowInsetsController();
            if (c != null) {
                if (on) {
                    c.setSystemBarsBehavior(android.view.WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                    c.hide(android.view.WindowInsets.Type.systemBars());
                } else c.show(android.view.WindowInsets.Type.systemBars());
            }
        } else {
            d.setSystemUiVisibility(on ? View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION : 0);
        }
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus && (fullscreen || geraet())) immersive(true);
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        int k = e.getKeyCode();
        String name = k == KeyEvent.KEYCODE_VOLUME_UP ? "laut" : k == KeyEvent.KEYCODE_VOLUME_DOWN ? "leise"
                : (k == KeyEvent.KEYCODE_VOLUME_MUTE || k == KeyEvent.KEYCODE_MUTE) ? "mute" : null;
        // Echo Spot hat nur drei Tasten (lauter, leiser, Mute). Meldet das LineageOS-Image Mute unter einem anderen Code
        // (z. B. F-Taste, Medien, Assistent), ist jede andere eingebaute Taste die Mute-Taste. Der Code geht mit, damit Jarvis ihn lernt.
        if (name == null && geraet() && "spot".equals(Geraet.art(this)) && e.getDevice() != null && !e.getDevice().isVirtual()
                && (Build.VERSION.SDK_INT < 29 || !e.getDevice().isExternal()) && k != KeyEvent.KEYCODE_BACK && k != KeyEvent.KEYCODE_POWER
                && k != KeyEvent.KEYCODE_HOME && !KeyEvent.isModifierKey(k) && (k < KeyEvent.KEYCODE_DPAD_UP || k > KeyEvent.KEYCODE_DPAD_CENTER)
                && k != KeyEvent.KEYCODE_ENTER) {
            name = "mute";
            if (e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0 && web != null)
                web.evaluateJavascript("window.jarvisKeyCode&&jarvisKeyCode(" + k + "," + JSONObject.quote(KeyEvent.keyCodeToString(k)) + ")", null);
        }
        if (keysToHud && name != null && web != null) {
            int a = e.getAction();
            if (a == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0 || a == KeyEvent.ACTION_UP) {
                String js = "(function(){try{return window.jarvisKey&&jarvisKey(" + JSONObject.quote(name) + "," + (a == KeyEvent.ACTION_DOWN ? "true" : "false") + ")?1:0}catch(e){return 0}})()";
                final String n = name;
                // Sven (20.12.): „Die Echo-Tasten funktionieren nicht mit Jarvis.“ Nimmt das HUD die Taste nicht an (noch nicht geladen,
                // keine Verbindung), regelt die App selbst: Lauter/Leiser still, Jarvis zeigt den Lautstärke-Ring.
                web.evaluateJavascript(js, r -> {
                    if (a == KeyEvent.ACTION_DOWN && !"1".equals(r) && !"mute".equals(n))
                        volumeStill(n.equals("laut") ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_LOWER);
                });
            }
            return true;
        }
        if (name != null && geraet()) {  // Jarvis-Gerät: Tasten nie an Android (kein Regler), Lautstärke still + HUD-Anzeige
            if (e.getAction() == KeyEvent.ACTION_DOWN)
                volumeStill(name.equals("laut") ? AudioManager.ADJUST_RAISE : name.equals("leise") ? AudioManager.ADJUST_LOWER : AudioManager.ADJUST_TOGGLE_MUTE);
            return true;
        }
        return super.dispatchKeyEvent(e);
    }

    @Override
    public void onBackPressed() {
        if (fullView != null || fullscreen && !geraet()) { leaveFullscreen(); web.evaluateJavascript("document.fullscreenElement&&document.exitFullscreen().catch(()=>{});window.dispatchEvent(new Event('jarvisfull'))", null); return; }
        if (web == null) { super.onBackPressed(); return; }
        // Erst fragt die App das HUD: offenes Fenster, Menü oder Rückfrage schließen, sonst zurück zum Chat
        web.evaluateJavascript("(function(){try{return !!(window.jarvisBack&&window.jarvisBack())}catch(e){return false}})()", r -> {
            if ("true".equals(r)) return;
            String u = web.getUrl(), path = u == null ? "" : Uri.parse(u).getPath();
            boolean home = path == null || path.isEmpty() || path.equals("/") || path.equals("/login");
            if (!home && web.canGoBack()) web.goBack();
            else moveTaskToBack(true); // Jarvis bleibt im Hintergrund, öffnet beim nächsten Mal sofort
        });
    }

    /**
     * Sven (22.12.): „Der Echo startet immer wieder neu.“ Android meldet knappen Speicher, bevor es die Anzeige beendet.
     * Dann gibt das HUD verborgene Seiten und alten Verlauf frei (jarvisWenigSpeicher), damit die Anzeige weiterleben kann.
     */
    private long trimZuletzt;
    @Override
    public void onTrimMemory(int level) {
        super.onTrimMemory(level);
        if (level == TRIM_MEMORY_RUNNING_CRITICAL || level >= TRIM_MEMORY_BACKGROUND) HandyKi.beenden();  // größter Brocken zuerst
        if (level < TRIM_MEMORY_RUNNING_LOW || web == null) return;
        long now = System.currentTimeMillis();
        if (now - trimZuletzt < 30000) return;
        trimZuletzt = now;
        if (level == TRIM_MEMORY_RUNNING_CRITICAL || level >= TRIM_MEMORY_COMPLETE) Absturz.merken(this, "speicher", "Android meldet: Speicher sehr knapp (Stufe " + level + ")");
        try { web.evaluateJavascript("(function(){try{return window.jarvisWenigSpeicher?jarvisWenigSpeicher(" + level + "):0}catch(e){return 0}})()", null); } catch (Exception ignored) { }
    }

    /** WebView anlegen (beim Start und nachdem ihr Zeichen-Prozess gestorben ist). */
    private void neuesWeb() {
        web = new WebView(this);
        web.resumeTimers();
        schlaeft = false;
        web.setBackgroundColor(Color.parseColor("#050B14"));
        web.setSoundEffectsEnabled(false);  // kein Android-Klickton beim Tippen (Sven 17.12.: nervt)
        // Kein Dehnen/Federn der ganzen Seite am Rand (Android 12+), Sven 21.12.: „scrollt nach oben, unten, links, rechts“
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setHorizontalScrollBarEnabled(false);
        setContentView(web);
        setup();
    }

    /**
     * Sven (20.12.): „Jarvis stürzt am Echo immer wieder ab (ist auch warm).“ Stirbt der Zeichen-Prozess der WebView
     * (Speichermangel auf dem 2-GB-Echo, Absturz in Chromium), beendet Android ohne diese Behandlung die ganze App.
     * Jetzt: alte WebView weg, neue anlegen, HUD neu laden. Gemerkt für den Absturz-Bericht (PC liest es per adb, HUD per api 24).
     */
    private void renderTot(WebView alt, boolean absturz, int prio) {
        String grund = absturz ? "Zeichen-Prozess abgestürzt" : "Zeichen-Prozess von Android beendet (Speicher, Priorität " + prio + ")";
        android.util.Log.e("JarvisAbsturz", "WebView: " + grund);
        Absturz.merken(this, "webview", grund);
        try { if (alt != null) { ((android.view.ViewGroup) alt.getParent()).removeView(alt); alt.destroy(); } } catch (Exception ignored) { }
        if (alt != web || isFinishing() || isDestroyed()) return;
        neuesWeb();  // sofort, damit nie eine tote WebView benutzt wird
        if (geraet()) { immersive(true); Besitzer.raender(web); }
        // Im Hintergrund nicht gleich wieder alles laden (Android brauchte den Speicher gerade): erst beim nächsten Öffnen
        if (!visible && !geraet()) { nachladen = true; Push.hudMelden(); return; }
        WebView neu = web;
        ui.postDelayed(() -> { if (neu == web) neu.loadUrl(base + "/?app=1&leise=1"); }, absturz ? 1500 : 300);  // leise: kein Startbild, keine Begrüßung (Sven 22.12.: sah wie ein Neustart aus)
    }

    private void setup() {
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);
        s.setSupportMultipleWindows(false);
        // Kein Zoomen (Sven 21.12.: „als ob die Seite ein paar Pixel reingezoomt ist“)
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);
        s.setUserAgentString(s.getUserAgentString() + " JarvisApp/" + BuildConfigLite.version(this));
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.addJavascriptInterface(new Bridge(), "JarvisApp");

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean onRenderProcessGone(WebView v, android.webkit.RenderProcessGoneDetail d) {
                renderTot(v, d != null && d.didCrash(), d == null ? -1 : d.rendererPriorityAtExit());
                return true;  // App lebt weiter
            }

            @Override
            public void onReceivedSslError(WebView v, SslErrorHandler h, SslError err) {
                X509Certificate c = Pin.fromWebView(err.getCertificate());
                String fp = "";
                try { if (c != null) fp = Pin.sha256(c); } catch (Exception ignored) {}
                if (!pin.isEmpty() && pin.equals(fp) && Pin.sameHost(err.getUrl(), base)) {
                    h.proceed();
                    return;
                }
                h.cancel();
                if (Pin.sameHost(err.getUrl(), base)) {
                    showError("Das Zertifikat vom Jarvis-Server passt nicht zum gespeicherten Fingerabdruck.\n\n"
                            + "Gefunden: " + (fp.isEmpty() ? "?" : Pin.pretty(fp)) + "\n\n"
                            + "Wenn der Server ein neues Zertifikat hat: \"Verbindung ändern\" und neu prüfen.");
                }
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if (Pin.sameHost(u.toString(), base)) return false;
                openExternal(u);
                return true;
            }

            /** Server beim Öffnen nicht da: die Oberfläche kommt aus der Kopie auf dem Handy, unter derselben Adresse (Einstellungen und Verlauf bleiben). */
            @Override
            public android.webkit.WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if (!r.isForMainFrame() || !"/".equals(u.getPath()) || !"1".equals(u.getQueryParameter("offline")) || !Pin.sameHost(u.toString(), base)) return null;
                InputStream i = Kopie.lesen(MainActivity.this);
                return i == null ? null : new android.webkit.WebResourceResponse("text/html", "utf-8", i);
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) {
                    if (!geraet() && !errorShown && e.getErrorCode() != ERROR_FAILED_SSL_HANDSHAKE && !"1".equals(r.getUrl().getQueryParameter("offline"))
                            && "/".equals(r.getUrl().getPath()) && Kopie.da(MainActivity.this)) {
                        ui.post(() -> { if (v == web) v.loadUrl(base + Kopie.FRAGE); });
                        return;
                    }
                    showError("Jarvis ist gerade nicht erreichbar.\n\n" + base + "\n" + e.getDescription()
                            + (geraet() ? "\n\nIch versuche es von selbst weiter." : "\n\nLäuft die Jarvis-Instanz in AMP?"));
                    if (geraet()) selbstWeiter();
                }
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                errorShown = false;
                if (url != null && Pin.sameHost(url, base) && url.contains("/login")) Kopie.weg(MainActivity.this);
                if (url == null || !Pin.sameHost(url, base) || url.contains("/login") || url.contains("offline=1")) return;
                // Für den Hintergrund-Dienst merken: Geräte-Kennung des HUD und Anmelde-Cookie
                String ck = CookieManager.getInstance().getCookie(base);
                if (ck != null) Pin.prefs(MainActivity.this).edit().putString("cookie", ck).apply();
                if (!geraet()) Kopie.auffrischen(MainActivity.this);
                v.evaluateJavascript("localStorage.getItem('jarvis.device')", id -> {
                    String d = id == null ? "" : id.replace("\"", "");
                    if (d.matches("[A-Za-z0-9_-]{3,40}") && !d.equals("null") && !d.equals("undefined")) Pin.prefs(MainActivity.this).edit().putString("device", d).apply();
                    if (Build.VERSION.SDK_INT >= 33 && !askedNotify && !has(Manifest.permission.POST_NOTIFICATIONS)) {
                        askedNotify = true;
                        requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFY);
                    }
                    BackgroundService.start(MainActivity.this);
                    if (pendingHeard != null) {
                        String t = pendingHeard, m = pendingMeta;
                        pendingHeard = null;
                        ui.postDelayed(() -> heard(t, m), 1500);
                    }
                });
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            // alert/confirm/prompt der Seite im Jarvis-Look statt "Auf der Seite … steht"
            @Override
            public boolean onJsAlert(WebView v, String url, String msg, android.webkit.JsResult r) {
                HudDialog.show(MainActivity.this, "J.A.R.V.I.S · HINWEIS", null, msg, null, "OK", null, false, (ok, x) -> r.confirm());
                return true;
            }

            @Override
            public boolean onJsConfirm(WebView v, String url, String msg, android.webkit.JsResult r) {
                HudDialog.show(MainActivity.this, null, null, msg, null, "Ja", "Abbrechen", false, (ok, x) -> { if (ok) r.confirm(); else r.cancel(); });
                return true;
            }

            @Override
            public boolean onJsPrompt(WebView v, String url, String msg, String def, android.webkit.JsPromptResult r) {
                HudDialog.show(MainActivity.this, "J.A.R.V.I.S · EINGABE", null, msg, def == null ? "" : def, "OK", "Abbrechen", false,
                        (ok, x) -> { if (ok) r.confirm(x); else r.cancel(); });
                return true;
            }

            // Vollbild aus dem HUD (requestFullscreen): Ansicht über alles legen und System-Leisten ausblenden
            @Override
            public void onShowCustomView(View view, CustomViewCallback cb) {
                if (fullView != null) { cb.onCustomViewHidden(); return; }
                fullView = view; fullCb = cb;
                ((android.view.ViewGroup) getWindow().getDecorView()).addView(view,
                        new android.widget.FrameLayout.LayoutParams(-1, -1));
                immersive(true);
            }

            @Override
            public void onHideCustomView() {
                leaveFullscreen();
            }

            @Override
            public void onPermissionRequest(PermissionRequest req) {
                ui.post(() -> webPermission(req));
            }

            @Override
            public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback cb) {
                if (has(Manifest.permission.ACCESS_FINE_LOCATION) || has(Manifest.permission.ACCESS_COARSE_LOCATION)) {
                    cb.invoke(origin, true, true);
                } else {
                    pendingGeo = cb;
                    pendingGeoOrigin = origin;
                    requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION,
                            Manifest.permission.ACCESS_COARSE_LOCATION}, REQ_PERMS);
                }
            }

            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (fileCb != null) fileCb.onReceiveValue(null);
                fileCb = cb;
                photoOut = null;
                Intent i = chooserIntent(p);
                if (i == null) { fileCb = null; return false; }
                boolean cam = MediaStore.ACTION_IMAGE_CAPTURE.equals(i.getAction()) || MediaStore.ACTION_VIDEO_CAPTURE.equals(i.getAction());
                if (cam && !has(Manifest.permission.CAMERA)) {   // Kamera-App starten geht nur mit Freigabe
                    pendingCapture = i;
                    requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_CAM);
                    return true;
                }
                return startPick(i);
            }
        });
    }

    /**
     * Passende Auswahl je nach Knopf im HUD (accept/capture des Datei-Felds), direkt ohne den langsamen
     * "Öffnen mit"-Dialog: Kamera (Foto/Video), Fotoauswahl, Videoauswahl oder System-Dateiauswahl.
     */
    private Intent chooserIntent(WebChromeClient.FileChooserParams p) {
        String acc = "";
        for (String a : p.getAcceptTypes()) if (a != null && !a.trim().isEmpty()) acc += a.trim().toLowerCase() + ",";
        boolean img = acc.contains("image/") && !acc.contains("video/"), vid = acc.contains("video/") && !acc.contains("image/");
        boolean multi = p.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE;
        if (p.isCaptureEnabled() && img) {
            photoOut = Aufnahme.newPhoto(this);
            return new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, photoOut)
                    .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        }
        if (p.isCaptureEnabled() && vid) return new Intent(MediaStore.ACTION_VIDEO_CAPTURE);
        if (img || vid) {
            String type = img ? "image/*" : "video/*";
            if (Build.VERSION.SDK_INT >= 33) {   // Android-Fotoauswahl: öffnet sofort
                Intent i = new Intent(MediaStore.ACTION_PICK_IMAGES).setType(type);
                if (multi) i.putExtra(MediaStore.EXTRA_PICK_IMAGES_MAX, 20);
                return i;
            }
            Intent i = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType(type);
            if (multi) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
            return i;
        }
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
        if (multi) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        return i;
    }

    private boolean startPick(Intent i) {
        try {
            startActivityForResult(i, REQ_FILES);
            return true;
        } catch (ActivityNotFoundException | SecurityException e) {
            try {   // Ersatz: allgemeine Auswahl
                startActivityForResult(new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), REQ_FILES);
                return true;
            } catch (ActivityNotFoundException e2) {
                if (fileCb != null) fileCb.onReceiveValue(null);
                fileCb = null;
                return false;
            }
        }
    }

    // ---------- Freigaben (Mikrofon, Kamera, Standort) ----------

    private boolean has(String perm) {
        return checkSelfPermission(perm) == PackageManager.PERMISSION_GRANTED;
    }

    private void webPermission(PermissionRequest req) {
        if (!Pin.sameHost(req.getOrigin().toString(), base)) { req.deny(); return; }
        List<String> need = new ArrayList<>();
        for (String r : req.getResources()) {
            if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r) && !has(Manifest.permission.RECORD_AUDIO))
                need.add(Manifest.permission.RECORD_AUDIO);
            if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r) && !has(Manifest.permission.CAMERA))
                need.add(Manifest.permission.CAMERA);
        }
        if (need.isEmpty()) { grantWeb(req); return; }
        if (pendingWebPerm != null) pendingWebPerm.deny();
        pendingWebPerm = req;
        requestPermissions(need.toArray(new String[0]), REQ_PERMS);
    }

    private void grantWeb(PermissionRequest req) {
        List<String> ok = new ArrayList<>();
        for (String r : req.getResources()) {
            if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r) && has(Manifest.permission.RECORD_AUDIO)) ok.add(r);
            else if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r) && has(Manifest.permission.CAMERA)) ok.add(r);
        }
        if (ok.isEmpty()) req.deny();
        else req.grant(ok.toArray(new String[0]));
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] res) {
        if (code == REQ_CAM) {
            Intent i = pendingCapture; pendingCapture = null;
            if (i != null && has(Manifest.permission.CAMERA)) startPick(i);
            else { if (fileCb != null) fileCb.onReceiveValue(null); fileCb = null; Toast.makeText(this, "Ohne Kamera-Freigabe geht keine Aufnahme", Toast.LENGTH_LONG).show(); }
            return;
        }
        if (code != REQ_PERMS) return;
        if (pendingWebPerm != null) { grantWeb(pendingWebPerm); pendingWebPerm = null; }
        if (pendingGeo != null) {
            boolean ok = has(Manifest.permission.ACCESS_FINE_LOCATION) || has(Manifest.permission.ACCESS_COARSE_LOCATION);
            pendingGeo.invoke(pendingGeoOrigin, ok, ok);
            pendingGeo = null;
        }
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code == REQ_LOCK) { lockResult(result == Activity.RESULT_OK ? "ok" : "nein"); return; }
        if (code == REQ_YT) {
            String t = result == RESULT_OK && data != null ? data.getStringExtra(YtLogin.EXTRA) : null;
            web.evaluateJavascript("window.jarvisYtCookies&&window.jarvisYtCookies(" + (t == null ? "null" : org.json.JSONObject.quote(t)) + ")", null);
            return;
        }
        if (code != REQ_FILES || fileCb == null) return;
        Uri[] out = null;
        if (result == RESULT_OK && data != null) {
            if (data.getClipData() != null) {
                ClipData cd = data.getClipData();
                out = new Uri[cd.getItemCount()];
                for (int i = 0; i < cd.getItemCount(); i++) out[i] = cd.getItemAt(i).getUri();
            } else if (data.getData() != null) {
                out = new Uri[]{data.getData()};
            }
        }
        if (out == null && result == RESULT_OK && photoOut != null) out = new Uri[]{photoOut};   // Foto liegt in der vorbereiteten Datei
        photoOut = null;
        fileCb.onReceiveValue(out);
        fileCb = null;
    }

    // ---------- Start, Kurzbefehle, Teilen ----------

    private void handle(Intent in, boolean fresh) {
        String action = in == null ? null : in.getAction();
        if (Intent.ACTION_ASSIST.equals(action) || Intent.ACTION_VOICE_COMMAND.equals(action)) {
            assist();
            return;
        }
        if (Intent.ACTION_SEND.equals(action) || Intent.ACTION_SEND_MULTIPLE.equals(action)) {
            share(in);
            return;
        }
        String said = in == null ? null : in.getStringExtra("heard");
        // Nur vom eigenen Hintergrund-Dienst (geheimer Schlüssel), damit fremde Apps keine Befehle schicken können
        if (said != null && !Pin.secret(this).equals(in.getStringExtra("key"))) said = null;
        if (said != null) {
            String meta = in.getStringExtra("meta");
            in.removeExtra("heard");
            String cur = web.getUrl();
            if (cur != null && Pin.sameHost(cur, base) && !cur.contains("/login") && !fresh) heard(said, meta);
            else { pendingHeard = said; pendingMeta = meta; web.loadUrl(base + "/?app=1"); }
            return;
        }
        String path = in == null ? null : in.getStringExtra("path");
        if (in != null && in.getBooleanExtra("geraet", false) || path != null && (path.contains("rund=1") || path.contains("r1=1"))) {
            getSharedPreferences("jarvis_geraet", MODE_PRIVATE).edit().putBoolean("an", true).apply();
            immersive(true);
        }
        // Notausgang vom PC: --ez android_frei true hebt die Sperre bis zum nächsten Einrichten auf (--ez geraet true sperrt wieder)
        // Android-Leisten nur vom PC zurückholbar (Fehlersuche): --ez android_leisten true, wieder weg mit false
        if (in != null && in.hasExtra("android_leisten"))
            getSharedPreferences("jarvis_geraet", MODE_PRIVATE).edit().putBoolean("leisten_an", in.getBooleanExtra("android_leisten", false)).apply();
        if (in != null && in.hasExtra("android_frei")) Besitzer.setFrei(this, in.getBooleanExtra("android_frei", false));
        else if (in != null && in.getBooleanExtra("geraet", false)) Besitzer.setFrei(this, false);
        if (geraet()) Besitzer.sperren(this);
        if (path != null && path.startsWith("/")) open(path, fresh);
        else if (fresh) web.loadUrl(base + "/?app=1");
        else if (Intent.ACTION_MAIN.equals(action)) open("/", false);  // App-Symbol: zurück in den normalen Jarvis-Modus
    }

    /** Widget/App-Symbol: läuft das HUD schon, ohne Neuladen umschalten (kein Zucken), sonst laden. */
    private void open(String path, boolean fresh) {
        String url = base + path + (path.contains("?") ? "&" : "?") + "app=1";
        String cur = web.getUrl();
        if (fresh || cur == null || !Pin.sameHost(cur, base) || cur.contains("/login")) {
            if (!"/".equals(path) || fresh || cur == null) web.loadUrl(url);
            return;
        }
        web.evaluateJavascript("(function(q){if(window.jarvisOpen){return jarvisOpen(q)}return 0})(" + JSONObject.quote(path) + ")", r -> {
            if (!"1".equals(r) && !"/".equals(path)) web.loadUrl(url);
        });
    }

    /** Assistent-Taste (z. B. Mute lang am Echo Spot): das HUD darf sie belegen, sonst wie immer zuhören. */
    private void assist() {
        String cur = web.getUrl();
        if (cur == null || !Pin.sameHost(cur, base) || cur.contains("/login")) { listen(); return; }
        web.evaluateJavascript("(function(){try{return window.jarvisAssistKey&&jarvisAssistKey()?1:0}catch(e){return 0}})()", r -> {
            if (!"1".equals(r)) listen();
        });
    }

    /** Als Sprachassistent aufgerufen: sofort zuhören. Läuft das HUD schon, ohne neu zu laden. */
    private void listen() {
        String cur = web.getUrl();
        if (cur != null && Pin.sameHost(cur, base) && !cur.contains("/login")) {
            web.evaluateJavascript("(function(){if(window.jarvisListen){jarvisListen();return 1}return 0})()", r -> {
                if (!"1".equals(r)) web.loadUrl(base + "/?act=mic&app=1");
            });
        } else {
            web.loadUrl(base + "/?act=mic&app=1");
        }
    }

    /** Hintergrund-Wachwort hat etwas gehört: das HUD übernimmt (Wachwort prüfen, Befehl ausführen). */
    private void heard(String text, String meta) {
        String js = "(function(t,m){if(window.jarvisHeard){jarvisHeard(t,m);return 1}return 0})("
                + JSONObject.quote(text) + ",JSON.parse(" + JSONObject.quote(meta == null || meta.isEmpty() ? "{}" : meta) + "))";
        web.evaluateJavascript(js, r -> {
            if (!"1".equals(r)) listen();
        });
    }

    /** Schalter für Kreis und Hintergrund-Wachwort, mit den nötigen Freigaben. */
    private void setFeature(String name, boolean on) {
        if (name.equals("bg")) {  // App im Hintergrund an/aus
            Pin.prefs(this).edit().putBoolean("bgOff", !on).apply();
            if (on) BackgroundService.start(this); else BackgroundService.stop(this);
            BackgroundService.refresh(this, true);
            return;
        }
        if (!name.equals("bubble") && !name.equals("wakeBg")) return;
        Pin.prefs(this).edit().putBoolean(name, on).apply();
        // Kreis und Hintergrund-Wachwort brauchen den Hintergrund-Dienst: "Im Hintergrund" mit einschalten
        if (on && BackgroundService.off(this)) {
            Pin.prefs(this).edit().putBoolean("bgOff", false).apply();
            BackgroundService.start(this);
        }
        if (on && name.equals("wakeBg") && !has(Manifest.permission.RECORD_AUDIO))
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_PERMS);
        if (on && !Bubble.allowed(this)) {
            Toast.makeText(this, "Bitte „Über anderen Apps einblenden“ für Jarvis erlauben", Toast.LENGTH_LONG).show();
            try {
                startActivity(new Intent(android.provider.Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:" + getPackageName())));
            } catch (Exception ignored) {}
        }
        BackgroundService.refresh(this, true);
    }

    String features() {
        try {
            return new JSONObject()
                    .put("bubble", Pin.prefs(this).getBoolean("bubble", false))
                    .put("wakeBg", Pin.prefs(this).getBoolean("wakeBg", false))
                    .put("bg", !Pin.prefs(this).getBoolean("bgOff", false))
                    .put("overlay", Bubble.allowed(this))
                    .put("mic", has(Manifest.permission.RECORD_AUDIO)).toString();
        } catch (Exception e) {
            return "{}";
        }
    }

    private void openNotifySettings() {
        Push.channels(this);
        if (Build.VERSION.SDK_INT >= 33 && !has(Manifest.permission.POST_NOTIFICATIONS)) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFY);
            return;
        }
        try {
            startActivity(new Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                    .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, getPackageName()));
        } catch (Exception e) {
            Toast.makeText(this, "Android-Einstellungen gingen nicht auf", Toast.LENGTH_SHORT).show();
        }
    }

    private void openAssistantSettings() {
        String[] actions = {android.provider.Settings.ACTION_VOICE_INPUT_SETTINGS,
                "android.settings.MANAGE_DEFAULT_APPS_SETTINGS", android.provider.Settings.ACTION_SETTINGS};
        for (String a : actions) {
            try {
                startActivity(new Intent(a).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                return;
            } catch (Exception ignored) {}
        }
    }

    private void share(Intent in) {
        List<Uri> files = new ArrayList<>();
        if (Intent.ACTION_SEND_MULTIPLE.equals(in.getAction())) {
            ArrayList<Uri> l = in.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (l != null) files.addAll(l);
        } else {
            Uri u = in.getParcelableExtra(Intent.EXTRA_STREAM);
            if (u != null) files.add(u);
        }
        String text = join(in.getStringExtra(Intent.EXTRA_SUBJECT), in.getStringExtra(Intent.EXTRA_TEXT));
        if (files.isEmpty()) {
            try {
                web.loadUrl(base + "/?app=1&tab=chat&text=" + URLEncoder.encode(text, "UTF-8"));
            } catch (Exception e) {
                web.loadUrl(base + "/?app=1");
            }
            return;
        }
        if (web.getUrl() == null) web.loadUrl(base + "/?app=1");
        Toast.makeText(this, "Wird an Jarvis geschickt …", Toast.LENGTH_SHORT).show();
        Executors.newSingleThreadExecutor().execute(() -> {
            String loc = upload(files, text);
            ui.post(() -> {
                if (web == null) return;
                if (loc == null) {
                    Toast.makeText(this, "Teilen ging nicht. Bitte in Jarvis erst anmelden und nochmal teilen.", Toast.LENGTH_LONG).show();
                    return;
                }
                web.loadUrl(loc.startsWith("http") ? loc : base + loc);
            });
        });
    }

    private static String join(String a, String b) {
        String x = a == null ? "" : a.trim(), y = b == null ? "" : b.trim();
        if (x.isEmpty()) return y;
        if (y.isEmpty() || y.contains(x)) return y.isEmpty() ? x : y;
        return x + " " + y;
    }

    /** Schickt geteilte Dateien wie das HUD-Teilen-Ziel an POST /share. Gibt die Weiterleitung zurück. */
    private String upload(List<Uri> files, String text) {
        String boundary = "jarvis" + System.nanoTime();
        try {
            HttpsURLConnection c = Pin.open(this, base + "/share");
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(15000);
            c.setReadTimeout(120000);
            c.setChunkedStreamingMode(64 * 1024);
            c.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);
            String cookie = CookieManager.getInstance().getCookie(base);
            if (cookie != null) c.setRequestProperty("Cookie", cookie);
            try (OutputStream o = c.getOutputStream()) {
                if (!text.isEmpty()) {
                    o.write(("--" + boundary + "\r\nContent-Disposition: form-data; name=\"text\"\r\n\r\n" + text + "\r\n")
                            .getBytes(StandardCharsets.UTF_8));
                }
                for (Uri u : files) {
                    String name = fileName(u).replace("\"", "");
                    String type = getContentResolver().getType(u);
                    o.write(("--" + boundary + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"" + name
                            + "\"\r\nContent-Type: " + (type == null ? "application/octet-stream" : type) + "\r\n\r\n")
                            .getBytes(StandardCharsets.UTF_8));
                    try (InputStream is = getContentResolver().openInputStream(u)) {
                        byte[] buf = new byte[64 * 1024];
                        int n;
                        while (is != null && (n = is.read(buf)) > 0) o.write(buf, 0, n);
                    }
                    o.write("\r\n".getBytes(StandardCharsets.UTF_8));
                }
                o.write(("--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
            }
            int code = c.getResponseCode();
            String loc = c.getHeaderField("Location");
            c.disconnect();
            return code >= 300 && code < 400 && loc != null ? loc : null;
        } catch (Exception e) {
            return null;
        }
    }

    private String fileName(Uri u) {
        try (Cursor cur = getContentResolver().query(u, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (cur != null && cur.moveToFirst()) {
                String n = cur.getString(0);
                if (n != null && !n.isEmpty()) return n;
            }
        } catch (Exception ignored) {}
        String last = u.getLastPathSegment();
        return last == null ? "datei" : last;
    }

    // ---------- Fehler und Sonstiges ----------

    private void openExternal(Uri u) {
        String sch = u == null || u.getScheme() == null ? "" : u.getScheme().toLowerCase(java.util.Locale.ROOT);
        if (!(sch.equals("https") || sch.equals("http") || sch.equals("mailto") || sch.equals("tel") || sch.equals("geo"))) return;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, "Keine App für diesen Link", Toast.LENGTH_SHORT).show();
        }
    }

    private void showError(String msg) {
        if (errorShown || isFinishing()) return;
        errorShown = true;
        fehlerFenster = HudDialog.show(this, "J.A.R.V.I.S · VERBINDUNG", "Jarvis nicht erreichbar", msg, null, "Nochmal", "Verbindung ändern", false, (ok, v) -> {
            errorShown = false;
            fehlerFenster = null;
            if (web == null || vonSelbst) return;
            if (ok) { ui.removeCallbacks(erreichbar); web.loadUrl(base + "/?app=1"); }
            else startActivity(new Intent(this, SetupActivity.class));
        });
    }

    private android.app.Dialog fehlerFenster;
    private boolean vonSelbst;

    /**
     * Echo/R1 (Sven 28.12.): War beim Laden kein WLAN da (z. B. nach einem Stromausfall startet der Router langsamer), blieb die
     * Fehlermeldung stehen, bis jemand „Nochmal“ tippte. Jetzt alle 5 s nachsehen und Jarvis laden, sobald der Server antwortet.
     */
    private void selbstWeiter() {
        ui.removeCallbacks(erreichbar);
        ui.postDelayed(erreichbar, 5000);
    }

    private final Runnable erreichbar = () -> new Thread(() -> {
        boolean da = WlanWaechter.serverDa(this);
        ui.post(() -> {
            if (web == null || isFinishing() || isDestroyed()) return;
            if (!da) { selbstWeiter(); return; }
            vonSelbst = true;
            if (fehlerFenster != null) try { fehlerFenster.dismiss(); } catch (Exception ignored) { }
            ui.post(() -> {  // erst nach dem Schließen (die Rückmeldung des Fensters kommt über dieselbe Warteschlange)
                vonSelbst = false;
                errorShown = false;
                if (web != null) web.loadUrl(base + "/?app=1&leise=1");
            });
        });
    }, "jarvis-erreichbar").start();

    private void notifyUser(String title, String text) {
        if (Build.VERSION.SDK_INT >= 33 && !has(Manifest.permission.POST_NOTIFICATIONS)) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFY);
            return;
        }
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("jarvis", "Jarvis", NotificationManager.IMPORTANCE_HIGH));
        Intent open = new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        android.app.PendingIntent pi = android.app.PendingIntent.getActivity(this, 0, open,
                android.app.PendingIntent.FLAG_IMMUTABLE | android.app.PendingIntent.FLAG_UPDATE_CURRENT);
        Notification n = new Notification.Builder(this, "jarvis")
                .setSmallIcon(R.drawable.ic_stat_jarvis)
                .setContentTitle(title == null || title.isEmpty() ? "Jarvis" : title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setAutoCancel(true)
                .setContentIntent(pi)
                .build();
        nm.notify((int) (System.currentTimeMillis() & 0x7fffffff), n);
    }

    /** Speichert Text in Downloads/Jarvis (Android 10+) und öffnet das Teilen-Menü mit der Datei. */
    String exportText(String name, String text) {
        if (name == null || name.isEmpty()) name = "jarvis.txt";
        if (text == null) text = "";
        String saved = "";
        if (Build.VERSION.SDK_INT >= 29) {
            try {
                android.content.ContentValues v = new android.content.ContentValues();
                v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
                v.put(MediaStore.MediaColumns.MIME_TYPE, "text/plain");
                v.put(MediaStore.MediaColumns.RELATIVE_PATH, android.os.Environment.DIRECTORY_DOWNLOADS + "/Jarvis");
                Uri u = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                if (u != null) try (java.io.OutputStream o = getContentResolver().openOutputStream(u)) {
                    if (o != null) { o.write(text.getBytes(java.nio.charset.StandardCharsets.UTF_8)); saved = "Download/Jarvis/" + name; }
                }
            } catch (Exception ignored) { }
        }
        try {
            Uri share = Aufnahme.writeText(this, name, text);
            Intent send = new Intent(Intent.ACTION_SEND).setType("text/plain")
                    .putExtra(Intent.EXTRA_STREAM, share).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            send.setClipData(android.content.ClipData.newRawUri(name, share));
            Intent ch = Intent.createChooser(send, "Unterhaltung teilen").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            ui.post(() -> { try { startActivity(ch); } catch (Exception ignored) { } });
        } catch (Exception e) {
            return saved.isEmpty() ? "Fehler: " + e.getMessage() : saved;
        }
        return saved;
    }

    /** Speichert eine Datei in Downloads/Jarvis (Android 10+) und öffnet das Teilen-Menü nur mit dieser Datei, ohne Text dazu. */
    String shareFile(String name, String mime, String b64) {
        name = name == null ? "" : name.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", "_").trim();
        if (name.isEmpty() || name.startsWith(".")) name = "jarvis" + name;
        if (mime == null || !mime.matches("[\\w.+-]+/[\\w.+-]+")) mime = "application/octet-stream";
        String saved = "";
        try {
            byte[] d = android.util.Base64.decode(b64 == null ? "" : b64, android.util.Base64.DEFAULT);
            if (Build.VERSION.SDK_INT >= 29) {
                try {
                    android.content.ContentValues v = new android.content.ContentValues();
                    v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
                    v.put(MediaStore.MediaColumns.MIME_TYPE, mime);
                    v.put(MediaStore.MediaColumns.RELATIVE_PATH, android.os.Environment.DIRECTORY_DOWNLOADS + "/Jarvis");
                    Uri u = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                    if (u != null) try (java.io.OutputStream o = getContentResolver().openOutputStream(u)) {
                        if (o != null) { o.write(d); saved = "Download/Jarvis/" + name; }
                    }
                } catch (Exception ignored) { }
            }
            Uri share = Aufnahme.writeBytes(this, name, d);
            Intent send = new Intent(Intent.ACTION_SEND).setType(mime)
                    .putExtra(Intent.EXTRA_STREAM, share).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            send.setClipData(android.content.ClipData.newRawUri(name, share));
            Intent ch = Intent.createChooser(send, "Unterhaltung teilen").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            ui.post(() -> { try { startActivity(ch); } catch (Exception ignored) { } });
        } catch (Exception e) {
            return saved.isEmpty() ? "Fehler: " + e.getMessage() : saved;
        }
        return saved;
    }

    /** Speichert eine Datei in Downloads/Jarvis (Android 10+) und bietet an, sie zu öffnen. Installationspakete werden nur gespeichert. */
    String saveFile(String name, String mime, String b64) {
        if (Build.VERSION.SDK_INT < 29) return "Fehler: Speichern geht erst ab Android 10";
        name = name == null ? "" : name.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", "_").trim();
        if (name.isEmpty() || name.startsWith(".")) name = "Anhang" + name;
        if (mime == null || !mime.matches("[\\w.+-]+/[\\w.+-]+")) mime = "application/octet-stream";
        Uri u = null;
        try {
            byte[] d = android.util.Base64.decode(b64 == null ? "" : b64, android.util.Base64.DEFAULT);
            android.content.ContentValues v = new android.content.ContentValues();
            v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
            v.put(MediaStore.MediaColumns.MIME_TYPE, mime);
            v.put(MediaStore.MediaColumns.RELATIVE_PATH, android.os.Environment.DIRECTORY_DOWNLOADS + "/Jarvis");
            u = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
            if (u == null) return "Fehler: Downloads nicht erreichbar";
            try (java.io.OutputStream o = getContentResolver().openOutputStream(u)) {
                if (o == null) throw new java.io.IOException("Downloads nicht beschreibbar");
                o.write(d);
            }
        } catch (Exception e) {
            if (u != null) try { getContentResolver().delete(u, null, null); } catch (Exception ignored) { }
            return "Fehler: " + e.getMessage();
        }
        if (!name.toLowerCase(java.util.Locale.ROOT).endsWith(".apk") && !mime.contains("android.package")) {
            Intent view = new Intent(Intent.ACTION_VIEW).setDataAndType(u, mime).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            Intent ch = Intent.createChooser(view, "Öffnen mit").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            ui.post(() -> { try { startActivity(ch); } catch (Exception ignored) { } });
        }
        return "Download/Jarvis/" + name;
    }

    /**
     * Schnittstelle für das HUD: window.JarvisApp.
     * Das HUD prüft mit `window.JarvisApp`, ob es in der App läuft, und nutzt nur, was da ist.
     * Neue Fähigkeiten hier nur selten nötig, weil die Logik im HUD bleibt.
     */
    /** Geräte-Sperre (PIN/Muster/Fingerabdruck) abfragen, z. B. bevor das HUD-Passwort gezeigt wird. Ergebnis an HPW.devResult(). */
    private void confirmDevice(String title) {
        android.app.KeyguardManager km = (android.app.KeyguardManager) getSystemService(KEYGUARD_SERVICE);
        if (km == null || !km.isDeviceSecure()) { lockResult("none"); return; }
        Intent i = km.createConfirmDeviceCredentialIntent(title, "Zum Fortfahren entsperren");
        if (i == null) { lockResult("none"); return; }
        try { startActivityForResult(i, REQ_LOCK); } catch (Exception e) { lockResult("none"); }
    }

    private void lockResult(String r) {
        if (web == null) return;
        web.evaluateJavascript("window.HPW&&HPW.devResult(" + JSONObject.quote(r) + ")", null);
    }

    private Sprecher sprecher;

    private synchronized Sprecher sprecher() {
        if (sprecher == null) sprecher = new Sprecher(this, (id, was) -> kiJs("__sprich", id, was));
        return sprecher;
    }

    private void kiJs(String f, String id, String t) {
        ui.post(() -> { if (web != null) web.evaluateJavascript("window." + f + "&&window." + f + "(" + JSONObject.quote(id) + "," + JSONObject.quote(t) + ")", null); });
    }

    final class Bridge {
        @JavascriptInterface public int api() { return 30; }
        /** api 30: Stimme vom Handy, wenn der Sprachdienst nicht erreichbar ist (Sprecher). Meldet window.__sprich(id, "start"|"ende"|"fehler"). */
        @JavascriptInterface public void sprich(String id, String text, float tempo, float hoehe) { sprecher().sprich(id, text, tempo, hoehe); }
        @JavascriptInterface public void sprichStopp() { sprecher().stopp(); }
        /** api 29: KI direkt auf diesem Handy (HandyKi). Antworten kommen als window.__kiTeil(id, text) und window.__kiEnde(id, json). */
        @JavascriptInterface public String kiStand() { return HandyKi.von(MainActivity.this).stand(); }
        @JavascriptInterface public void kiErlaubt(boolean an) { ui.post(() -> HandyKi.von(MainActivity.this).erlaubt(an)); }
        @JavascriptInterface public String kiLaden(boolean auchMobil) { return HandyKi.von(MainActivity.this).laden(auchMobil); }
        @JavascriptInterface public void kiAnhalten() { HandyKi.von(MainActivity.this).anhalten(); }
        @JavascriptInterface public void kiLoeschen() { HandyKi.von(MainActivity.this).loeschen(); }
        @JavascriptInterface public void kiWarm(String json) { HandyKi.von(MainActivity.this).warm(json); }
        @JavascriptInterface public void kiStopp(String id) { HandyKi.von(MainActivity.this).stopp(id); }
        @JavascriptInterface public void kiFrage(String id, String json) {
            HandyKi.von(MainActivity.this).frage(id, json, new HandyKi.Raus() {
                @Override public void teil(String t) { kiJs("__kiTeil", id, t); }
                @Override public void ende(String j) { kiJs("__kiEnde", id, j); }
            });
        }
        /** api 27: Datei (z. B. Mail-Anhang, Base64) in Downloads/Jarvis speichern und öffnen. Antwort: Ablageort oder "Fehler: …". */
        @JavascriptInterface public String shareFile(String name, String mime, String b64) { return MainActivity.this.shareFile(name, mime, b64); }
        @JavascriptInterface public String saveFile(String name, String mime, String b64) { return MainActivity.this.saveFile(name, mime, b64); }
        /** api 24: Abstürze der letzten 7 Tage (App, WebView, Android-Gründe) als JSON für das Geräte-Fenster am Echo. */
        @JavascriptInterface public String abstuerze() { return Absturz.bericht(MainActivity.this).toString(); }
        /** api 20: läuft die App als Jarvis-Gerät (Spot/R1)? Dann kein „Was ist neu“, eigene Lautstärke-Anzeige. */
        @JavascriptInterface public boolean geraet() { return MainActivity.this.geraet(); }
        /** api 21: Das HUD erkennt den runden Echo-Bildschirm selbst und schaltet den Geräte-Modus ein (ohne neues Einrichten):
         *  keine Android-Leisten, Lautstärke still, als Geräte-Besitzer gesperrt. Ausschalten nur auf nicht runden Bildschirmen. */
        @JavascriptInterface public void setGeraet(boolean on) {
            getSharedPreferences("jarvis_geraet", MODE_PRIVATE).edit().putBoolean("an", on).apply();
            ui.post(() -> { immersive(on || geraet()); if (geraet()) { Besitzer.sperren(MainActivity.this); Besitzer.raender(web); } });
        }
        /** api 20: Bildschirm-Helligkeit 0,05…1 (nur dieses Fenster, Jarvis ist auf dem Gerät ja immer vorne). */
        @JavascriptInterface public void brightness(float v) {
            ui.post(() -> { android.view.WindowManager.LayoutParams lp = getWindow().getAttributes();
                lp.screenBrightness = Math.max(0.05f, Math.min(1f, v)); getWindow().setAttributes(lp); });
        }

        /** api 21: Befehle aus dem Geräte-Fenster: Gerät neu starten (nur mit Root) und App neu starten. */
        @JavascriptInterface public String reboot() { return DeviceInfo.reboot(); }
        @JavascriptInterface public void restartApp() { ui.post(MainActivity.this::recreate); }

        /** api 19: Ton fürs Fenster „Audio“ (Lautstärken je Art, stumm, Mikrofon stumm, Ein-/Ausgänge). */
        @JavascriptInterface public String audioState() { return AudioCtl.state(MainActivity.this); }
        @JavascriptInterface public String setAudio(String json) { return AudioCtl.set(MainActivity.this, json); }

        /** api 18: Tasten (Lauter/Leiser/Mute) ans HUD geben (Echo Spot) oder wieder normal an Android. */
        @JavascriptInterface public void keys(boolean on) { keysToHud = on; }
        /** api 18: Lautstärke: 1 lauter, -1 leiser, 0 Ton aus/an. Zeigt den Android-Regler. */
        @JavascriptInterface public void volume(int dir) {
            AudioManager am = (AudioManager) getSystemService(AUDIO_SERVICE);
            if (am == null) return;
            int adj = dir > 0 ? AudioManager.ADJUST_RAISE : dir < 0 ? AudioManager.ADJUST_LOWER : AudioManager.ADJUST_TOGGLE_MUTE;
            if (geraet()) { ui.post(() -> volumeStill(adj)); return; }
            ui.post(() -> { try { am.adjustStreamVolume(AudioManager.STREAM_MUSIC, adj, AudioManager.FLAG_SHOW_UI); } catch (Exception ignored) { } });
        }

        @JavascriptInterface public void ytLogin() { ui.post(() -> startActivityForResult(new Intent(MainActivity.this, YtLogin.class), REQ_YT)); }
        /** api 16: Standort simulieren systemweit (Entwickleroptionen: App für simulierte Standorte). json leer = aus. */
        @JavascriptInterface public String mockGps(String json) { return MockGps.set(MainActivity.this, json); }
        /** api 15: Geräte-Sperre abfragen. Antwort kommt als HPW.devResult("ok"|"nein"|"none"). */
        @JavascriptInterface public void confirmDevice(String title) { ui.post(() -> MainActivity.this.confirmDevice(title)); }
        /** api 15: keine Bildschirmfotos/Vorschau in "Zuletzt verwendet", solange etwas Geheimes sichtbar ist. */
        @JavascriptInterface public void secureScreen(boolean on) {
            ui.post(() -> { if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE); else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE); });
        }
        /** api 14: Text (z. B. Unterhaltung) in Downloads speichern und Teilen-Menü öffnen. Gibt Fehlertext oder "" zurück. */
        @JavascriptInterface public String exportText(String name, String text) { return MainActivity.this.exportText(name, text); }
        /** api 13: Android-Schalter der Dauer-Meldung „Jarvis ist verbunden“ öffnen (zum Ausblenden). */
        @JavascriptInterface public void hideBgNote() { ui.post(MainActivity.this::openBgNoteSettings); }
        /** api 12: Gerätediagnose dieses Handys (gleiches Format wie jarvis_diag.py). */
        @JavascriptInterface public String diag(String args) { return Diagnose.handle(MainActivity.this, args); }
        /** api 11: Fernsteuerung (Bedienungshilfe): Stand und Android-Einstellungen öffnen. */
        @JavascriptInterface public String fernStatus() { return FernService.status(MainActivity.this); }
        @JavascriptInterface public void fernSetup() {
            ui.post(() -> {
                try {
                    startActivity(new Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this, "Bedienungshilfen ließen sich nicht öffnen", Toast.LENGTH_SHORT).show();
                }
            });
        }
        /** api 10: Handy als Brücke ins lokale Netz (Hotspot/WLAN) für ESP-Geräte. Antwort kommt über window.__lanDone(id, json). */
        @JavascriptInterface public String lanNets() { return Lan.nets().toString(); }
        @JavascriptInterface public void lan(String id, String action, String args) {
            new Thread(() -> {
                String r = Lan.run(action == null ? "" : action, args);
                ui.post(() -> { if (web != null) web.evaluateJavascript("window.__lanDone&&window.__lanDone(" + org.json.JSONObject.quote(id) + "," + org.json.JSONObject.quote(r) + ")", null); });
            }, "jarvis-lan").start();
        }
        /** api 7: Zuhör-Modus läuft. Ist die App zu oder das Display aus, schreibt der Hintergrund-Dienst weiter mit. */
        @JavascriptInterface public void listenMode(boolean on) {
            ui.post(() -> {
                Pin.prefs(MainActivity.this).edit().putBoolean("listenOn", on).apply();
                if (on && !has(Manifest.permission.RECORD_AUDIO))
                    requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_PERMS);
                BackgroundService.refresh(MainActivity.this, visible);
            });
        }
        /** api 6: Jarvis komplett beenden (Fenster, Kreis, Wachwort, Hintergrund-Dienst) bis zum nächsten Öffnen. */
        @JavascriptInterface public void quit() { ui.post(() -> BackgroundService.quitAll(MainActivity.this)); }
        @JavascriptInterface public void setFullscreen(boolean on) { ui.post(() -> { if (on) immersive(true); else leaveFullscreen(); }); }
        @JavascriptInterface public boolean isFullscreen() { return fullscreen; }
        /** api 4: schwebender Kreis, Wachwort im Hintergrund, Wachwort-Einstellungen vom HUD. */
        @JavascriptInterface public String features() { return MainActivity.this.features(); }
        @JavascriptInterface public void setFeature(String name, boolean on) { ui.post(() -> MainActivity.this.setFeature(name, on)); }
        @JavascriptInterface public void setPref(String key, String value) {
            if ("wake".equals(key) && value != null && value.length() < 4000) Pin.prefs(MainActivity.this).edit().putString("wake", value).apply();
        }
        /** api 3: Geräte-Werte für die Geräte-Details im HUD (RAM, Speicher, Akku, Netz, CPU-Takt). */
        @JavascriptInterface public String deviceInfo() { return DeviceInfo.get(MainActivity.this); }
        @JavascriptInterface public void openAssistantSettings() { ui.post(MainActivity.this::openAssistantSettings); }
        /** api 8: Android-Einstellungen der Jarvis-Benachrichtigungen (Ton, Vibration je Art). */
        @JavascriptInterface public void openNotifySettings() { ui.post(MainActivity.this::openNotifySettings); }
        @JavascriptInterface public String version() { return BuildConfigLite.version(MainActivity.this); }
        /** Welche App-Variante: handy, spot oder r1 (für das passende Update). Eigener Name: geraet() (boolean) gibt es schon. */
        /** api 23: Stand der Android-Leisten am Echo/R1 (nur lesen). Sven (20.12.): „ganz weg und nie wieder auftauchen“, daher kein
         *  Schalter am Gerät. Zurückholen kann sie nur der PC per USB (am start … --ez android_leisten true). */
        @JavascriptInterface public String androidLeisten() { return Besitzer.leistenStand(MainActivity.this); }
        @JavascriptInterface public String geraetArt() { return Geraet.art(MainActivity.this); }
        /** api 9: App-Update direkt in der App laden und installieren (ohne Browser/Downloads). */
        @JavascriptInterface public void installUpdate(String url, String version) { Updater.start(MainActivity.this, url, version, false); }
        @JavascriptInterface public String updateState() { return Updater.stateJson(MainActivity.this); }
        @JavascriptInterface public void setAutoUpdate(boolean on) { Updater.setAuto(MainActivity.this, on); }
        @JavascriptInterface public void openInstallSettings() {
            ui.post(() -> {
                try {
                    startActivity(new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName())));
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this, "Android-Einstellungen gingen nicht auf", Toast.LENGTH_SHORT).show();
                }
            });
        }
        @JavascriptInterface public void openSetup() { ui.post(() -> startActivity(new Intent(MainActivity.this, SetupActivity.class))); }
        @JavascriptInterface public void notify(String title, String text) { ui.post(() -> notifyUser(title, text)); }
        @JavascriptInterface public void vibrate(int ms) {
            Vibrator v = getSystemService(Vibrator.class);
            if (v != null) v.vibrate(VibrationEffect.createOneShot(Math.max(1, Math.min(ms, 2000)), VibrationEffect.DEFAULT_AMPLITUDE));
        }
        @JavascriptInterface public void keepScreenOn(boolean on) {
            ui.post(() -> {
                if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            });
        }
        @JavascriptInterface public void openExternal(String url) { ui.post(() -> MainActivity.this.openExternal(Uri.parse(url))); }
        @JavascriptInterface public void toast(String text) { ui.post(() -> Toast.makeText(MainActivity.this, text, Toast.LENGTH_SHORT).show()); }
    }
}
