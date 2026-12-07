package de.devsven.jarvis;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.util.concurrent.Executors;

/**
 * Verbindung einrichten, im Jarvis-HUD-Look (assets/setup/index.html).
 * Adresse eintippen, App liest das Zertifikat vom Server, Fingerabdruck mit der AMP-Konsole vergleichen, speichern.
 */
public class SetupActivity extends Activity {
    private WebView web;
    private final Handler ui = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle s) {
        super.onCreate(s);
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#050B14"));
        web.getSettings().setJavaScriptEnabled(true);
        web.addJavascriptInterface(new Bridge(), "Setup");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return true; // Diese Seite verlässt nichts
            }
        });
        setContentView(web);
        web.loadUrl("file:///android_asset/setup/index.html");
    }

    private void reply(JSONObject o) {
        ui.post(() -> web.evaluateJavascript("window.onProbe(" + JSONObject.quote(o.toString()) + ")", null));
    }

    final class Bridge {
        @JavascriptInterface
        public String current() {
            try {
                return new JSONObject().put("url", Pin.base(SetupActivity.this)).put("pin", Pin.pin(SetupActivity.this)).toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public void probe(String input) {
            String u = Pin.normalizeUrl(input);
            Executors.newSingleThreadExecutor().execute(() -> {
                JSONObject o = new JSONObject();
                try {
                    if (u.isEmpty()) throw new Exception("Adresse ist ungültig");
                    Pin.Probe p = Pin.probe(u);
                    o.put("ok", true).put("url", u).put("fp", p.fingerprint).put("official", p.official);
                } catch (Exception e) {
                    try {
                        o.put("ok", false).put("error", e.getMessage() == null ? e.toString() : e.getMessage());
                    } catch (Exception ignored) {}
                }
                reply(o);
            });
        }

        @JavascriptInterface
        public void save(String url, String fp) {
            String u = Pin.normalizeUrl(url);
            if (u.isEmpty()) return;
            ui.post(() -> {
                Pin.save(SetupActivity.this, u, Pin.cleanFp(fp));
                startActivity(new Intent(SetupActivity.this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP));
                finish();
            });
        }
    }
}
