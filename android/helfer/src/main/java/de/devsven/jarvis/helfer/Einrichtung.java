package de.devsven.jarvis.helfer;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/** Antwortet Android bei der Einrichtung per QR-Code (ab Android 12 Pflicht): Das ganze Handy gehört der Konsole. Zeigt selbst nichts an. */
public final class Einrichtung extends Activity {
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        Intent r = new Intent();
        if ("android.app.action.GET_PROVISIONING_MODE".equals(getIntent().getAction())) {
            r.putExtra("android.app.extra.PROVISIONING_MODE", 1);   // PROVISIONING_MODE_FULLY_MANAGED_DEVICE
            r.putExtra("android.app.extra.PROVISIONING_SKIP_EDUCATION_SCREENS", true);
        } else {
            Besitzer.kabel(this);
        }
        setResult(RESULT_OK, r);
        finish();
    }
}
