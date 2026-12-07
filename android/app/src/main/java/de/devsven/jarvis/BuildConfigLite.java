package de.devsven.jarvis;

import android.content.Context;

/** Versionsname der App, ohne BuildConfig-Erzeugung. */
final class BuildConfigLite {
    private BuildConfigLite() {}

    static String version(Context c) {
        try {
            return c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "?";
        }
    }
}
