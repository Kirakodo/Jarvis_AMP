package de.devsven.jarvis.uhr;

import android.app.PendingIntent;
import android.content.Intent;
import android.graphics.drawable.Icon;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.wear.watchface.complications.data.ComplicationData;
import androidx.wear.watchface.complications.data.ComplicationText;
import androidx.wear.watchface.complications.data.ComplicationType;
import androidx.wear.watchface.complications.data.MonochromaticImage;
import androidx.wear.watchface.complications.data.MonochromaticImageComplicationData;
import androidx.wear.watchface.complications.data.PlainComplicationText;
import androidx.wear.watchface.complications.data.ShortTextComplicationData;
import androidx.wear.watchface.complications.data.SmallImage;
import androidx.wear.watchface.complications.data.SmallImageComplicationData;
import androidx.wear.watchface.complications.data.SmallImageType;
import androidx.wear.watchface.complications.datasource.ComplicationDataSourceService;
import androidx.wear.watchface.complications.datasource.ComplicationRequest;

/** Komplikation fürs Zifferblatt: Jarvis-Symbol (und Text). Tippen = sofort sprechen. */
public class JarvisKomplikation extends ComplicationDataSourceService {

    @Override
    public void onComplicationRequest(@NonNull ComplicationRequest req, @NonNull ComplicationRequestListener l) {
        try {
            l.onComplicationData(build(req.getComplicationType(), true));
        } catch (Exception ignored) {
            // Zifferblatt nicht mehr da
        }
    }

    @Nullable
    @Override
    public ComplicationData getPreviewData(@NonNull ComplicationType type) {
        return build(type, false);
    }

    @Nullable
    private ComplicationData build(ComplicationType type, boolean tap) {
        Icon icon = Icon.createWithResource(this, R.drawable.w_ring);
        ComplicationText desc = new PlainComplicationText.Builder("Jarvis sprechen").build();
        MonochromaticImage mono = new MonochromaticImage.Builder(icon).build();
        PendingIntent pi = tap ? PendingIntent.getActivity(this, 1,
                new Intent(this, Sprechen.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE) : null;
        if (type == ComplicationType.SHORT_TEXT) {
            ShortTextComplicationData.Builder b = new ShortTextComplicationData.Builder(
                    new PlainComplicationText.Builder("Jarvis").build(), desc).setMonochromaticImage(mono);
            if (pi != null) b.setTapAction(pi);
            return b.build();
        }
        if (type == ComplicationType.MONOCHROMATIC_IMAGE) {
            MonochromaticImageComplicationData.Builder b = new MonochromaticImageComplicationData.Builder(mono, desc);
            if (pi != null) b.setTapAction(pi);
            return b.build();
        }
        if (type == ComplicationType.SMALL_IMAGE) {
            SmallImageComplicationData.Builder b = new SmallImageComplicationData.Builder(
                    new SmallImage.Builder(icon, SmallImageType.ICON).build(), desc);
            if (pi != null) b.setTapAction(pi);
            return b.build();
        }
        return null;
    }
}
