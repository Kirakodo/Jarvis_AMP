package de.devsven.jarvis.helfer;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.NetworkInfo;
import android.net.wifi.WifiConfiguration;
import android.net.wifi.WifiManager;
import android.os.Build;

/** WLAN selbst eintragen. Bis Android 9 darf das jede App, danach nur noch der Geräte-Besitzer. */
@SuppressWarnings("deprecation")
final class Wlan {
    private Wlan() {
    }

    private static WifiManager wm(Context c) {
        return (WifiManager) c.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
    }

    static boolean verbunden(Context c) {
        NetworkInfo n = ((ConnectivityManager) c.getSystemService(Context.CONNECTIVITY_SERVICE)).getActiveNetworkInfo();
        return n != null && n.isConnected();
    }

    static String stand(Context c) {
        return verbunden(c) ? "verbunden" : wm(c).isWifiEnabled() ? "kein Netz" : "aus";
    }

    static void eintragen(Context c, String ssid, String passwort) {
        if (Build.VERSION.SDK_INT >= 29 && !Besitzer.aktiv(c)) return;
        WifiManager w = wm(c);
        try {
            if (!w.isWifiEnabled()) w.setWifiEnabled(true);
            for (int i = 0; i < 50 && !w.isWifiEnabled(); i++) Thread.sleep(200);
            if (verbunden(c)) return;   // hat schon über das USB-Kabel geklappt
            WifiConfiguration k = new WifiConfiguration();
            k.SSID = "\"" + ssid + "\"";
            if (passwort == null || passwort.isEmpty()) k.allowedKeyManagement.set(WifiConfiguration.KeyMgmt.NONE);
            else k.preSharedKey = "\"" + passwort + "\"";
            int id = w.addNetwork(k);
            boolean ok = id >= 0 && w.enableNetwork(id, true);
            Dienst.LOG.zeile("WLAN „" + ssid + "“ " + (ok ? "eingetragen" : "nahm Android nicht an, bitte am Handy einrichten (Knopf „Android“)"));
        } catch (Exception e) {
            Dienst.LOG.zeile("WLAN: " + Kern.kurz(e));
        }
    }
}
