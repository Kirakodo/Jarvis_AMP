package de.devsven.jarvis;

import android.Manifest;
import android.app.Activity;
import android.app.ActivityManager;
import android.app.AlertDialog;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Color;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.BatteryManager;
import android.os.Bundle;
import android.os.Environment;
import android.os.StatFs;
import android.os.SystemClock;
import android.os.Handler;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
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
    private static final int REQ_PERMS = 1, REQ_FILES = 2, REQ_NOTIFY = 3;

    private WebView web;
    private String base = "";
    private String pin = "";
    private PermissionRequest pendingWebPerm;
    private GeolocationPermissions.Callback pendingGeo;
    private String pendingGeoOrigin;
    private ValueCallback<Uri[]> fileCb;
    private boolean errorShown;
    private final Handler ui = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        base = Pin.base(this);
        pin = Pin.pin(this);
        if (base.isEmpty()) {
            startActivity(new Intent(this, SetupActivity.class).putExtra("first", true));
            finish();
            return;
        }
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#050B14"));
        setContentView(web);
        setup();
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
        if (web != null) web.onResume();
    }

    @Override
    protected void onPause() {
        if (web != null) web.onPause();
        CookieManager.getInstance().flush();
        super.onPause();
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
        handle(intent, false);
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    private void setup() {
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);
        s.setSupportMultipleWindows(false);
        s.setUserAgentString(s.getUserAgentString() + " JarvisApp/" + BuildConfigLite.version(this));
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.addJavascriptInterface(new Bridge(), "JarvisApp");

        web.setWebViewClient(new WebViewClient() {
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

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) {
                    showError("Jarvis ist gerade nicht erreichbar.\n\n" + base + "\n" + e.getDescription()
                            + "\n\nLäuft die Jarvis-Instanz in AMP?");
                }
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                errorShown = false;
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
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
                Intent i = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                if (p.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                try {
                    startActivityForResult(Intent.createChooser(i, "Datei für Jarvis"), REQ_FILES);
                } catch (ActivityNotFoundException e) {
                    fileCb = null;
                    return false;
                }
                return true;
            }
        });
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
        fileCb.onReceiveValue(out);
        fileCb = null;
    }

    // ---------- Start, Kurzbefehle, Teilen ----------

    private void handle(Intent in, boolean fresh) {
        String action = in == null ? null : in.getAction();
        if (Intent.ACTION_ASSIST.equals(action) || Intent.ACTION_VOICE_COMMAND.equals(action)) {
            listen();
            return;
        }
        if (Intent.ACTION_SEND.equals(action) || Intent.ACTION_SEND_MULTIPLE.equals(action)) {
            share(in);
            return;
        }
        String path = in == null ? null : in.getStringExtra("path");
        if (path != null && path.startsWith("/")) web.loadUrl(base + path + (path.contains("?") ? "&" : "?") + "app=1");
        else if (fresh) web.loadUrl(base + "/?app=1");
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
        new AlertDialog.Builder(this)
                .setTitle("Jarvis")
                .setMessage(msg)
                .setCancelable(false)
                .setPositiveButton("Nochmal", (d, w) -> { errorShown = false; web.loadUrl(base + "/?app=1"); })
                .setNegativeButton("Verbindung ändern", (d, w) -> {
                    errorShown = false;
                    startActivity(new Intent(this, SetupActivity.class));
                })
                .show();
    }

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
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle(title == null || title.isEmpty() ? "Jarvis" : title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setAutoCancel(true)
                .setContentIntent(pi)
                .build();
        nm.notify((int) (System.currentTimeMillis() & 0x7fffffff), n);
    }

    /**
     * Schnittstelle für das HUD: window.JarvisApp.
     * Das HUD prüft mit `window.JarvisApp`, ob es in der App läuft, und nutzt nur, was da ist.
     * Neue Fähigkeiten hier nur selten nötig, weil die Logik im HUD bleibt.
     */
    final class Bridge {
        @JavascriptInterface public int api() { return 3; }
        /** api 3: Geräte-Werte für die Geräte-Details im HUD (RAM, Speicher, Akku, Netz, CPU-Takt). */
        @JavascriptInterface public String deviceInfo() { return MainActivity.this.deviceInfo(); }
        @JavascriptInterface public void openAssistantSettings() { ui.post(MainActivity.this::openAssistantSettings); }
        @JavascriptInterface public String version() { return BuildConfigLite.version(MainActivity.this); }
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

    private static long readLong(String file) {
        try (BufferedReader r = new BufferedReader(new FileReader(file))) { return Long.parseLong(r.readLine().trim()); }
        catch (Exception e) { return -1; }
    }

    /**
     * Werte dieses Handys als JSON. Android lässt Apps die echte CPU-Auslastung nicht lesen (seit Android 8),
     * deshalb melden wir den aktuellen Takt im Verhältnis zum Höchsttakt als Ersatz.
     */
    String deviceInfo() {
        JSONObject o = new JSONObject();
        try {
            o.put("app", "android");
            o.put("host", Build.MANUFACTURER + " " + Build.MODEL);
            o.put("os", "Android " + Build.VERSION.RELEASE + " (API " + Build.VERSION.SDK_INT + ")");
            o.put("arch", Build.SUPPORTED_ABIS.length > 0 ? Build.SUPPORTED_ABIS[0] : "");
            o.put("cpu_name", Build.VERSION.SDK_INT >= 31 ? Build.SOC_MANUFACTURER + " " + Build.SOC_MODEL : Build.HARDWARE);
            int cores = Runtime.getRuntime().availableProcessors();
            o.put("cpu_count", cores);
            long cur = 0, max = 0;
            for (int i = 0; i < cores; i++) {
                long c = readLong("/sys/devices/system/cpu/cpu" + i + "/cpufreq/scaling_cur_freq");
                long m = readLong("/sys/devices/system/cpu/cpu" + i + "/cpufreq/cpuinfo_max_freq");
                if (c > 0 && m > 0) { cur += c; max += m; }
            }
            if (max > 0) o.put("cpu_freq_percent", Math.round(100.0 * cur / max));
            double gb = 1024.0 * 1024 * 1024;
            ActivityManager am = getSystemService(ActivityManager.class);
            if (am != null) {
                ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
                am.getMemoryInfo(mi);
                o.put("ram_total_gb", Math.round(mi.totalMem / gb * 10) / 10.0);
                o.put("ram_used_gb", Math.round((mi.totalMem - mi.availMem) / gb * 10) / 10.0);
                o.put("ram_percent", Math.round(100.0 * (mi.totalMem - mi.availMem) / mi.totalMem));
                o.put("ram_low", mi.lowMemory);
            }
            StatFs fs = new StatFs(Environment.getDataDirectory().getPath());
            long tot = fs.getTotalBytes(), free = fs.getAvailableBytes();
            o.put("disk_total_gb", Math.round(tot / gb));
            o.put("disk_used_gb", Math.round((tot - free) / gb));
            o.put("disk_percent", Math.round(100.0 * (tot - free) / tot));
            Intent b = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            if (b != null) {
                int lvl = b.getIntExtra(BatteryManager.EXTRA_LEVEL, -1), sc = b.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
                int st = b.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
                JSONObject bat = new JSONObject();
                bat.put("percent", Math.round(100f * lvl / sc));
                bat.put("plugged", st == BatteryManager.BATTERY_STATUS_CHARGING || st == BatteryManager.BATTERY_STATUS_FULL);
                int t = b.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, Integer.MIN_VALUE);
                if (t != Integer.MIN_VALUE) bat.put("temp_c", t / 10.0);
                o.put("battery", bat);
            }
            ConnectivityManager cm = getSystemService(ConnectivityManager.class);
            if (cm != null && cm.getActiveNetwork() != null) {
                NetworkCapabilities nc = cm.getNetworkCapabilities(cm.getActiveNetwork());
                if (nc != null) o.put("net", nc.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) ? "WLAN"
                        : nc.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) ? "Mobilfunk"
                        : nc.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) ? "LAN" : "andere");
            }
            o.put("uptime_s", SystemClock.elapsedRealtime() / 1000);
            o.put("app_version", BuildConfigLite.version(this));
        } catch (Exception ignored) { }
        return o.toString();
    }
}
