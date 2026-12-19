package de.devsven.jarvis;

import android.content.Context;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

/** api 19: Ton am Handy/Echo Spot fürs Jarvis-Fenster „Audio“: Lautstärken je Art, stumm, Mikrofon stumm, Ein-/Ausgänge (nur Anzeige). */
final class AudioCtl {
    private AudioCtl() { }

    static final String[] ARTEN = { "medien", "wecker", "klingeln", "benachrichtigung", "anruf", "system" };
    static final String[] NAMEN = { "Medien (Musik, Jarvis-Stimme)", "Wecker", "Klingelton", "Benachrichtigungen", "Anrufe", "System" };
    static final int[] STREAMS = { AudioManager.STREAM_MUSIC, AudioManager.STREAM_ALARM, AudioManager.STREAM_RING,
            AudioManager.STREAM_NOTIFICATION, AudioManager.STREAM_VOICE_CALL, AudioManager.STREAM_SYSTEM };

    static int idx(String art) {
        for (int i = 0; i < ARTEN.length; i++) if (ARTEN[i].equals(art)) return i;
        return 0;
    }

    static String typ(int t) {
        switch (t) {
            case AudioDeviceInfo.TYPE_BUILTIN_SPEAKER: return "Lautsprecher";
            case AudioDeviceInfo.TYPE_BUILTIN_EARPIECE: return "Hörmuschel";
            case AudioDeviceInfo.TYPE_BUILTIN_MIC: return "Eingebautes Mikrofon";
            case AudioDeviceInfo.TYPE_WIRED_HEADPHONES: return "Kopfhörer (Kabel)";
            case AudioDeviceInfo.TYPE_WIRED_HEADSET: return "Headset (Kabel)";
            case AudioDeviceInfo.TYPE_BLUETOOTH_A2DP: return "Bluetooth";
            case AudioDeviceInfo.TYPE_BLUETOOTH_SCO: return "Bluetooth (Anrufe)";
            case AudioDeviceInfo.TYPE_USB_DEVICE: case AudioDeviceInfo.TYPE_USB_HEADSET: case AudioDeviceInfo.TYPE_USB_ACCESSORY: return "USB";
            case AudioDeviceInfo.TYPE_HDMI: return "HDMI";
            case AudioDeviceInfo.TYPE_LINE_ANALOG: case AudioDeviceInfo.TYPE_LINE_DIGITAL: return "Line-Ausgang";
            default: return "";
        }
    }

    static String state(Context c) {
        try {
            AudioManager am = (AudioManager) c.getSystemService(Context.AUDIO_SERVICE);
            JSONObject o = new JSONObject();
            JSONArray st = new JSONArray();
            for (int i = 0; i < ARTEN.length; i++) {
                int s = STREAMS[i], max = am.getStreamMaxVolume(s), min = Build.VERSION.SDK_INT >= 28 ? am.getStreamMinVolume(s) : 0, cur = am.getStreamVolume(s);
                st.put(new JSONObject().put("art", ARTEN[i]).put("name", NAMEN[i]).put("stufe", cur).put("max", max).put("min", min)
                        .put("lautstaerke", max > 0 ? Math.round(cur * 100f / max) : 0).put("stumm", am.isStreamMute(s)));
            }
            o.put("streams", st);
            o.put("mikro_stumm", am.isMicrophoneMute());
            o.put("lautsprecher_an", am.isSpeakerphoneOn());
            o.put("klingelmodus", am.getRingerMode() == AudioManager.RINGER_MODE_SILENT ? "lautlos" : am.getRingerMode() == AudioManager.RINGER_MODE_VIBRATE ? "vibration" : "normal");
            o.put("ausgaenge", geraete(am, AudioManager.GET_DEVICES_OUTPUTS));
            o.put("eingaenge", geraete(am, AudioManager.GET_DEVICES_INPUTS));
            o.put("android", true);
            return o.toString();
        } catch (Exception e) {
            return "{\"fehler\":" + JSONObject.quote("Ton: " + e.getMessage()) + "}";
        }
    }

    private static JSONArray geraete(AudioManager am, int flag) throws Exception {
        JSONArray a = new JSONArray();
        java.util.HashSet<String> seen = new java.util.HashSet<>();
        for (AudioDeviceInfo d : am.getDevices(flag)) {
            String t = typ(d.getType());
            if (t.isEmpty()) continue;
            CharSequence pn = d.getProductName();
            String n = t + (pn != null && pn.length() > 0 && !t.startsWith("Eingebaut") && d.getType() != AudioDeviceInfo.TYPE_BUILTIN_SPEAKER ? " – " + pn : "");
            if (seen.add(n)) a.put(new JSONObject().put("id", d.getId()).put("name", n));
        }
        return a;
    }

    /** {art, prozent | delta, stumm (true/false), mikro_stumm (true/false), lautsprecher (true/false)} -> neuer Zustand */
    static String set(Context c, String json) {
        try {
            AudioManager am = (AudioManager) c.getSystemService(Context.AUDIO_SERVICE);
            JSONObject a = new JSONObject(json == null ? "{}" : json);
            int s = STREAMS[idx(a.optString("art", "medien"))];
            int max = am.getStreamMaxVolume(s), min = Build.VERSION.SDK_INT >= 28 ? am.getStreamMinVolume(s) : 0;
            if (a.has("prozent") && !a.isNull("prozent")) {
                int v = Math.round((float) Math.max(0, Math.min(100, a.optDouble("prozent", 50))) * max / 100f);
                am.setStreamVolume(s, Math.max(min, Math.min(max, v)), 0);
            } else if (a.has("delta") && !a.isNull("delta")) {
                int cur = am.getStreamVolume(s);
                int v = Math.round(cur + (float) a.optDouble("delta", 0) * max / 100f);
                if (v == cur) v += a.optDouble("delta", 0) > 0 ? 1 : -1;
                am.setStreamVolume(s, Math.max(min, Math.min(max, v)), 0);
            }
            if (a.has("stumm") && !a.isNull("stumm")) am.adjustStreamVolume(s, a.optBoolean("stumm") ? AudioManager.ADJUST_MUTE : AudioManager.ADJUST_UNMUTE, 0);
            if (a.has("mikro_stumm") && !a.isNull("mikro_stumm")) am.setMicrophoneMute(a.optBoolean("mikro_stumm"));
            if (a.has("lautsprecher") && !a.isNull("lautsprecher")) am.setSpeakerphoneOn(a.optBoolean("lautsprecher"));
            return state(c);
        } catch (SecurityException e) {
            return "{\"fehler\":" + JSONObject.quote("Android erlaubt das gerade nicht (Bitte nicht stören?): " + e.getMessage()) + "}";
        } catch (Exception e) {
            return "{\"fehler\":" + JSONObject.quote("Ton: " + e.getMessage()) + "}";
        }
    }
}
