package de.devsven.jarvis;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationChannelGroup;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.RemoteInput;
import android.content.Context;
import android.content.Intent;
import android.graphics.drawable.Icon;
import android.net.Uri;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Push-Benachrichtigungen direkt vom eigenen Jarvis-Server, ohne Google-Dienste oder andere fremde Server:
 * Ein Faden im Hintergrund-Dienst fragt GET /j/push/wait (Long-Poll, bis 50 s). Neue Meldungen kommen damit sofort an.
 * Jede Art hat einen eigenen Android-Kanal (Ton/Vibration auch in den Android-Einstellungen einstellbar).
 * Android spiegelt die Benachrichtigungen auf die Wear-OS-Uhr: kurzer Titel, erster Satz, Knöpfe mit Symbol,
 * „Antworten“ per Sprache oder Schnellantwort (geht an Jarvis, die Antwort erscheint in derselben Benachrichtigung).
 */
final class Push {
    private Push() {}

    static final String GROUP = "jarvis_push";
    static final int ACCENT = 0xFF3FD4FF;
    static final String KEY_REPLY = "reply";

    private static volatile Thread loop;
    private static volatile boolean run;

    // Art -> [Kanal-Name, Wichtigkeit]
    private static final Object[][] KINDS = {
            {"alarm", "Alarme und Warnungen", NotificationManager.IMPORTANCE_HIGH},
            {"erinnerung", "Erinnerungen, Timer und Wecker", NotificationManager.IMPORTANCE_HIGH},
            {"kamera", "Kamera-Meldungen", NotificationManager.IMPORTANCE_HIGH},
            {"mail", "Wichtige Mails", NotificationManager.IMPORTANCE_DEFAULT},
            {"system", "Websites und Systeme", NotificationManager.IMPORTANCE_DEFAULT},
            {"github", "GitHub", NotificationManager.IMPORTANCE_DEFAULT},
            {"antwort", "Fertige Antworten", NotificationManager.IMPORTANCE_DEFAULT},
            {"einkauf", "Einkauf", NotificationManager.IMPORTANCE_DEFAULT},
            {"update", "Updates", NotificationManager.IMPORTANCE_DEFAULT},
            {"claude", "Claude (Kosten und Aufträge)", NotificationManager.IMPORTANCE_HIGH},
            {"sonstiges", "Sonstiges", NotificationManager.IMPORTANCE_DEFAULT},
            {"test", "Test", NotificationManager.IMPORTANCE_HIGH},
            {"leise", "Ruhezeit (lautlos)", NotificationManager.IMPORTANCE_LOW},
    };

    static void channels(Context c) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        nm.createNotificationChannelGroup(new NotificationChannelGroup(GROUP, "Jarvis-Benachrichtigungen"));
        for (Object[] k : KINDS) {
            NotificationChannel ch = new NotificationChannel("p_" + k[0], (String) k[1], (Integer) k[2]);
            ch.setGroup(GROUP);
            ch.enableLights(true);
            ch.setLightColor(ACCENT);
            if ("alarm".equals(k[0])) ch.setVibrationPattern(new long[]{0, 400, 200, 400, 200, 400});
            if ("alarm".equals(k[0]) || "erinnerung".equals(k[0])) ch.enableVibration(true);
            nm.createNotificationChannel(ch);
        }
    }

    /** Long-Poll starten (im Hintergrund-Dienst). Läuft nur einmal. */
    static synchronized void start(Context ctx) {
        if (loop != null && loop.isAlive()) return;
        Context c = ctx.getApplicationContext();
        run = true;
        loop = new Thread(() -> {
            long backoff = 5000;
            while (run) {
                try {
                    long since = Pin.prefs(c).getLong("pushLast", -1);
                    Net.Result r = Net.get(c, "/j/push/wait?wait=50&since=" + since, 70000);
                    if (r.code == 404) { sleep(10 * 60_000); continue; }  // alter Server ohne Push
                    if (r.code != 200) { sleep(backoff); backoff = Math.min(backoff * 2, 5 * 60_000); continue; }
                    backoff = 5000;
                    JSONObject j = new JSONObject(r.body);
                    JSONArray items = j.optJSONArray("items");
                    long last = j.optLong("last", since);
                    if (items != null) for (int i = 0; i < items.length(); i++) {
                        JSONObject it = items.getJSONObject(i);
                        try { show(c, it); } catch (Exception ignored) {}
                        last = Math.max(last, it.optLong("id", last));
                    }
                    Pin.prefs(c).edit().putLong("pushLast", last).apply();
                } catch (InterruptedException e) {
                    break;
                } catch (Exception e) {
                    // Server kurz weg, Netz aus: später wieder
                    sleep(backoff);
                    backoff = Math.min(backoff * 2, 5 * 60_000);
                }
            }
        }, "jarvis-push");
        loop.setDaemon(true);
        loop.start();
    }

    static boolean running() {
        Thread t = loop;
        return run && t != null && t.isAlive();
    }

    static synchronized void stop() {
        run = false;
        if (loop != null) loop.interrupt();
        loop = null;
    }

    private static void sleep(long ms) {
        try { Thread.sleep(ms); } catch (InterruptedException ignored) { Thread.currentThread().interrupt(); }
    }

    static int idOf(JSONObject it) {
        return 0x4A00000 + (int) (it.optLong("id", System.currentTimeMillis()) & 0xFFFFF);
    }

    /** Eine Meldung anzeigen: Handy groß, Uhr kurz (erster Satz), Knöpfe „Antworten“ und ggf. „Öffnen“. */
    static void show(Context c, JSONObject it) {
        channels(c);
        String kind = it.optString("kind", "sonstiges");
        boolean quiet = it.optBoolean("quiet", false) && !"alarm".equals(kind);
        String title = it.optString("title", "Jarvis");
        String text = it.optString("text", "");
        String shortText = it.optString("short", text);
        String url = it.optString("url", "");
        int id = idOf(it);
        if ("update".equals(kind)) {
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("Jarvis-App (\\d+\\.\\d+\\.\\d+)").matcher(text);
            if (m.find()) {
                String v = m.group(1);
                boolean newer = !v.equals(BuildConfigLite.version(c)) && !v.equals(Pin.prefs(c).getString("updNotified", ""));
                Pin.prefs(c).edit().putString("updNotified", v).apply();
                // App-Update gleich in der App laden + installieren (oder Hinweis „Tippen installiert“)
                if (newer) PushJob.offer(c, url, v, false);
                return;
            }
        }

        // Antippen: App im Chat-Vollbild, die Meldung steht im Chat (dort direkt antworten). Link nur über „Öffnen“.
        PendingIntent chat = PendingIntent.getActivity(c, id, new Intent(c, MainActivity.class)
                        .putExtra("path", "/?act=chatonly&push=" + it.optLong("id"))
                        .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent open = url.startsWith("https://") || url.startsWith("http://")
                ? PendingIntent.getActivity(c, id ^ 0x100000, new Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)
                : chat;

        String chId = "p_" + (quiet ? "leise" : kind);
        if (c.getSystemService(NotificationManager.class).getNotificationChannel(chId) == null) chId = "p_sonstiges";  // neue Art vom Server
        Notification.Builder b = new Notification.Builder(c, chId)
                .setSmallIcon(R.drawable.ic_stat_jarvis)
                .setColor(ACCENT)
                .setContentTitle(title)
                .setContentText(shortText)
                .setStyle(new Notification.BigTextStyle().bigText(text).setBigContentTitle(title))
                .setSubText("Jarvis")
                .setWhen((long) (it.optDouble("t", System.currentTimeMillis() / 1000.0) * 1000))
                .setShowWhen(true)
                .setAutoCancel(true)
                .setContentIntent(chat)
                .setLocalOnly(!it.optBoolean("watch", true))
                .setCategory(category(kind));
        if ("alarm".equals(kind) || "rot".equals(it.optString("level"))) b.setPriority(Notification.PRIORITY_MAX);

        // Knöpfe der Meldung (z. B. „Mergen“, „Erledigt“), auf der Uhr als eigene Knöpfe; danach „Antworten“
        JSONArray acts = it.optJSONArray("actions");
        int n = 0;
        if (acts != null) for (int i = 0; i < acts.length() && n < 2; i++) {
            JSONObject a = acts.optJSONObject(i);
            if (a == null || a.optString("l").isEmpty()) continue;
            String au = a.optString("url", "");
            PendingIntent pi;
            if (!au.isEmpty()) {
                pi = PendingIntent.getActivity(c, id ^ (0x200000 + i), new Intent(Intent.ACTION_VIEW, Uri.parse(au)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                        PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            } else {
                pi = PendingIntent.getBroadcast(c, id ^ (0x300000 + i), new Intent(c, PushAction.class).putExtra("nid", id)
                                .putExtra("id", it.optLong("id")).putExtra("i", i).putExtra("title", title).putExtra("label", a.optString("l")),
                        PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            }
            b.addAction(new Notification.Action.Builder(Icon.createWithResource(c, au.isEmpty() ? R.drawable.w_bolt : R.drawable.w_open), a.optString("l"), pi).build());
            n++;
        }
        // Antworten (Handy: Textfeld, Uhr: Sprache/Tastatur/Schnellantworten) -> Jarvis
        RemoteInput ri = new RemoteInput.Builder(KEY_REPLY).setLabel("Antwort an Jarvis").setChoices(choices(kind)).build();
        Intent rI = new Intent(c, PushReply.class).putExtra("nid", id).putExtra("title", title).putExtra("text", text).putExtra("kind", kind);
        int fl = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
        PendingIntent reply = PendingIntent.getBroadcast(c, id, rI, fl);
        b.addAction(new Notification.Action.Builder(Icon.createWithResource(c, R.drawable.w_chat), "Antworten", reply)
                .addRemoteInput(ri).setAllowGeneratedReplies(true).build());
        if (!url.isEmpty() && n < 2 && (acts == null || !acts.toString().contains("\"url\""))) {
            b.addAction(new Notification.Action.Builder(Icon.createWithResource(c, R.drawable.w_open),
                    "update".equals(kind) ? "Laden" : "Öffnen", open).build());
        }
        c.getSystemService(NotificationManager.class).notify(id, b.build());
    }

    private static String category(String kind) {
        switch (kind) {
            case "alarm": return Notification.CATEGORY_ALARM;
            case "erinnerung": return Notification.CATEGORY_REMINDER;
            case "mail": return Notification.CATEGORY_EMAIL;
            case "antwort": return Notification.CATEGORY_MESSAGE;
            case "system": case "update": return Notification.CATEGORY_STATUS;
            default: return Notification.CATEGORY_EVENT;
        }
    }

    private static CharSequence[] choices(String kind) {
        switch (kind) {
            case "erinnerung": return new CharSequence[]{"Erledigt", "In 10 Minuten nochmal", "Danke"};
            case "alarm": return new CharSequence[]{"Ok, gesehen", "Was ist los?", "Licht an"};
            case "kamera": return new CharSequence[]{"Zeig mir das Bild", "Ok", "Ignorieren"};
            case "mail": return new CharSequence[]{"Lies sie mir vor", "Später", "Ok"};
            default: return new CharSequence[]{"Ok", "Danke", "Mehr Details"};
        }
    }

    /** Antwort zur Benachrichtigung in derselben Benachrichtigung zeigen (Handy und Uhr). */
    static void answered(Context c, int nid, String title, String you, String ans, boolean ok) {
        channels(c);
        String body = "Du: " + you + "\n\nJarvis: " + ans;
        Notification n = new Notification.Builder(c, "p_antwort")
                .setSmallIcon(R.drawable.ic_stat_jarvis)
                .setColor(ACCENT)
                .setContentTitle(ok ? title : "Jarvis")
                .setContentText(ans)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setSubText("Jarvis")
                .setOnlyAlertOnce(true)
                .setAutoCancel(true)
                .setContentIntent(PendingIntent.getActivity(c, nid, new Intent(c, MainActivity.class).putExtra("path", "/?act=chatonly")
                        .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE))
                .setCategory(Notification.CATEGORY_MESSAGE)
                .build();
        c.getSystemService(NotificationManager.class).notify(nid, n);
    }
}
