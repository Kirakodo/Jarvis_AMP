package de.devsven.jarvis;

import android.app.Activity;
import android.content.Intent;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;

/** Unsichtbar: fragt Android einmal nach "Bildschirm aufnehmen" und gibt die Freigabe an den Dienst weiter. */
public class ProjectionActivity extends Activity {
    private static final int REQ = 7;

    @Override
    protected void onCreate(Bundle s) {
        super.onCreate(s);
        MediaProjectionManager m = getSystemService(MediaProjectionManager.class);
        try {
            startActivityForResult(m.createScreenCaptureIntent(), REQ);
        } catch (Exception e) {
            finish();
        }
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code == REQ && result == RESULT_OK && data != null) {
            Intent i = new Intent(this, BackgroundService.class).setAction(BackgroundService.SHOT)
                    .putExtra("code", result).putExtra("data", data);
            startForegroundService(i);
        }
        finish();
        overridePendingTransition(0, 0);
    }
}
