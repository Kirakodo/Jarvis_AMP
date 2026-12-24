package de.devsven.jarvis;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.webkit.CookieManager;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

/** Sven (18.12.): YouTube-Anmeldung für die Musik-Bots am Handy. Er meldet sich nur an, die App liest die
 *  YouTube-Cookies und gibt sie an Jarvis (der Server verteilt sie an den Botserver). */
public class YtLogin extends Activity {
    static final String URL = "https://accounts.google.com/ServiceLogin?service=youtube&continue=https%3A%2F%2Fwww.youtube.com%2F";
    static final String EXTRA = "cookies";
    private final Handler ui = new Handler(Looper.getMainLooper());
    private WebView web;
    private boolean fertig;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        // Google lehnt die Anmeldung in eingebetteten Ansichten ab, wenn sie sich als WebView zu erkennen geben.
        s.setUserAgentString(s.getUserAgentString().replace("; wv", "").replace(" Version/4.0", ""));
        CookieManager cm = CookieManager.getInstance();
        cm.setAcceptCookie(true);
        cm.setAcceptThirdPartyCookies(web, true);
        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageFinished(WebView v, String url) { pruefen(url); }
        });
        Toast.makeText(this, "Bei YouTube anmelden – den Rest macht Jarvis.", Toast.LENGTH_LONG).show();
        web.loadUrl(URL);
    }

    @Override protected void onStart() { super.onStart(); MainActivity.andereWeb++; web.resumeTimers(); }
    @Override protected void onStop() { MainActivity.andereWeb--; super.onStop(); }

    private void pruefen(String url) {
        if (fertig || url == null || !url.contains("youtube.com")) return;
        String ck = CookieManager.getInstance().getCookie("https://www.youtube.com");
        if (ck == null || !ck.contains("LOGIN_INFO=")) return;
        fertig = true;
        // YouTube setzt nach der Weiterleitung noch ein paar Cookies
        ui.postDelayed(() -> {
            CookieManager.getInstance().flush();
            String text = netscape(CookieManager.getInstance().getCookie("https://www.youtube.com"));
            setResult(RESULT_OK, new Intent().putExtra(EXTRA, text));
            finish();
        }, 2500);
    }

    static String netscape(String ck) {
        StringBuilder sb = new StringBuilder("# Netscape HTTP Cookie File\n");
        if (ck == null) return sb.toString();
        long ab = System.currentTimeMillis() / 1000 + 180L * 86400;
        for (String teil : ck.split(";")) {
            String t = teil.trim();
            int i = t.indexOf('=');
            if (i <= 0) continue;
            sb.append(".youtube.com\tTRUE\t/\tTRUE\t").append(ab).append('\t')
              .append(t.substring(0, i)).append('\t').append(t.substring(i + 1)).append('\n');
        }
        return sb.toString();
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else { setResult(RESULT_CANCELED); finish(); }
    }

    @Override
    protected void onDestroy() {
        if (web != null) web.destroy();
        super.onDestroy();
    }
}
