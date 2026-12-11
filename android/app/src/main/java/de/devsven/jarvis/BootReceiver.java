package de.devsven.jarvis;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Nach dem Neustart des Handys den Hintergrund-Dienst wieder starten (wenn Jarvis eingerichtet ist und nicht per "Beenden" geschlossen wurde). */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent i) {
        String a = i == null ? null : i.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(a) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)) {
            if (Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)) Updater.updated(c);  // „Jarvis aktualisiert auf X“
            BackgroundService.start(c);
            PushJob.schedule(c);
        }
    }
}
