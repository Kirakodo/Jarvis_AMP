package de.devsven.jarvis.helfer;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Nach dem Einschalten und nach einem Update von selbst weitermachen. */
public final class Start extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent i) {
        String a = i.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(a) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)) {
            try {
                Dienst.start(c);
            } catch (RuntimeException e) {
                Dienst.LOG.zeile("Start im Hintergrund ging nicht: " + Kern.kurz(e));
            }
        }
    }
}
