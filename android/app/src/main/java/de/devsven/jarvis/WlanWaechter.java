package de.devsven.jarvis;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.wifi.WifiConfiguration;
import android.net.wifi.WifiManager;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.Log;

import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URI;
import java.util.List;

/**
 * Jarvis-Gerät (Echo Spot, Rabbit R1): verlorenes WLAN selbst neu verbinden (Sven 28.12.).
 * Android gibt ein Netz nach mehreren Fehlversuchen auf (z. B. Router-Neustart, wird als „falsches Passwort“ gewertet) und wartet dann
 * auf jemanden in den WLAN-Einstellungen. Die gibt es auf dem gesperrten Gerät nicht. Als Geräte-Besitzer darf die App das WLAN steuern.
 * Auf normalen Handys läuft der Wächter nicht.
 */
@SuppressWarnings("deprecation")  // die neuen WLAN-Schnittstellen können nur vorschlagen, nicht verbinden
final class WlanWaechter {
    private static final String TAG = "JarvisWlan";
    private static final long TAKT = 10_000, ERST = 20_000, MAX = 300_000, STUMM = 180_000, STUMM_MAX = 1_800_000;
    private static Thread th;

    private WlanWaechter() {}

    static synchronized void start(Context c) {
        if (th != null && th.isAlive()) return;
        Context ctx = c.getApplicationContext();
        String art = Geraet.art(ctx);
        if (!"spot".equals(art) && !"r1".equals(art)) return;
        th = new Thread(() -> lauf(ctx), "jarvis-wlan");
        th.setDaemon(true);
        th.start();
    }

    private static void lauf(Context ctx) {
        WifiManager wm = (WifiManager) ctx.getSystemService(Context.WIFI_SERVICE);
        if (wm == null) return;
        wachHalten(ctx, wm);
        long weg = 0, naechster = 0, pause = ERST, stumm = 0, stummPause = STUMM;
        int versuch = 0;
        while (true) {
            SystemClock.sleep(TAKT);
            try {
                long t = SystemClock.elapsedRealtime();
                boolean darf = Besitzer.aktiv(ctx) && !Besitzer.frei(ctx)
                        && Settings.Global.getInt(ctx.getContentResolver(), Settings.Global.AIRPLANE_MODE_ON, 0) == 0;
                if (!darf) { weg = stumm = 0; continue; }
                if (verbunden(ctx)) {
                    if (weg != 0) Log.i(TAG, "WLAN wieder da nach " + (t - weg) / 1000 + " s, " + versuch + " Versuche");
                    weg = 0;
                    versuch = 0;
                    // Verbunden, aber es kommt nichts durch (kein Internet und kein Jarvis): nach 3 Min. neu verbinden, danach immer seltener
                    if (internet(ctx) || serverDa(ctx)) { stumm = 0; stummPause = STUMM; }
                    else if (stumm == 0) stumm = t;
                    else if (t - stumm > stummPause) {
                        Log.i(TAG, "WLAN ohne Verbindung nach außen: neu verbinden");
                        ausAn(wm);
                        stumm = 0;
                        stummPause = Math.min(stummPause * 2, STUMM_MAX);
                    }
                    continue;
                }
                stumm = 0;
                if (weg == 0) { weg = t; naechster = t + ERST; pause = ERST; continue; }  // kurze Aussetzer behebt Android selbst
                if (t < naechster) continue;
                versuch++;
                boolean ganz = versuch % 3 == 0;  // jeder dritte Versuch: WLAN aus und wieder an
                Log.i(TAG, "WLAN weg, Versuch " + versuch + (ganz ? " (aus/an)" : ""));
                if (ganz) ausAn(wm); else neu(wm);
                naechster = SystemClock.elapsedRealtime() + pause;
                if (ganz) pause = Math.min(pause * 2, MAX);
            } catch (Exception e) {
                Log.w(TAG, "Wächter: " + e);
            }
        }
    }

    /** Netze freigeben und neu verbinden (auch für „WLAN neu verbinden“ in der Diagnose). */
    static boolean neu(WifiManager wm) {
        if (!wm.isWifiEnabled()) return wm.setWifiEnabled(true);
        freigeben(wm);
        wm.disconnect();
        return wm.reconnect();
    }

    /** Alle gespeicherten Netze wieder zulassen, auch die von Android aufgegebenen. */
    private static void freigeben(WifiManager wm) {
        try {
            List<WifiConfiguration> l = wm.getConfiguredNetworks();
            if (l != null) for (WifiConfiguration w : l) wm.enableNetwork(w.networkId, false);  // false = andere Netze nicht sperren
        } catch (SecurityException e) {
            Log.w(TAG, "Netze: " + e);
        }
    }

    private static void ausAn(WifiManager wm) {
        try {
            wm.setWifiEnabled(false);
            SystemClock.sleep(3000);
        } finally {
            wm.setWifiEnabled(true);
        }
        SystemClock.sleep(3000);
        freigeben(wm);  // verbinden tut es nach dem Einschalten von selbst
    }

    private static NetworkCapabilities wlan(Context ctx) {
        ConnectivityManager cm = ctx.getSystemService(ConnectivityManager.class);
        for (Network n : cm.getAllNetworks()) {
            NetworkCapabilities k = cm.getNetworkCapabilities(n);
            if (k != null && k.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) return k;
        }
        return null;
    }

    private static boolean verbunden(Context ctx) { return wlan(ctx) != null; }

    private static boolean internet(Context ctx) {
        NetworkCapabilities k = wlan(ctx);
        return k != null && k.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED);
    }

    /** Nimmt der Jarvis-Server Verbindungen an? Nicht im Haupt-Faden aufrufen. */
    static boolean serverDa(Context ctx) {
        try (Socket s = new Socket()) {
            URI u = new URI(Pin.base(ctx));
            int port = u.getPort() > 0 ? u.getPort() : "http".equals(u.getScheme()) ? 80 : 443;
            s.connect(new InetSocketAddress(u.getHost(), port), 4000);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    /** Der Echo hängt am Netzteil: WLAN nicht schlafen legen, das ist eine häufige Ursache für Abbrüche. Der R1 hat einen Akku, dort nicht. */
    private static void wachHalten(Context ctx, WifiManager wm) {
        if (!"spot".equals(Geraet.art(ctx))) return;
        try {
            WifiManager.WifiLock l = wm.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "jarvis:wlan");
            l.setReferenceCounted(false);
            l.acquire();
            lock = l;  // festhalten, sonst gibt Android es beim Aufräumen wieder frei
        } catch (Exception e) {
            Log.w(TAG, "WLAN wach halten: " + e);
        }
    }

    private static WifiManager.WifiLock lock;
}
