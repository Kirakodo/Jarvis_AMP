package de.devsven.jarvis.helfer;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Process;

/** Alte Server-Daten vergessen, damit Jarvis das Handy per USB neu einrichten kann. Braucht das Recht DUMP: Das hat nur adb, keine andere App. */
public final class Neu extends BroadcastReceiver {
    @Override
    @SuppressWarnings("ApplySharedPref")
    public void onReceive(Context c, Intent i) {
        Dienst.prefs(c).edit().clear().commit();
        Process.killProcess(Process.myPid());
    }
}
