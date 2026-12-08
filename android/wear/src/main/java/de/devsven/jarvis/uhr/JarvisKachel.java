package de.devsven.jarvis.uhr;

import androidx.annotation.NonNull;
import androidx.wear.protolayout.ActionBuilders;
import androidx.wear.protolayout.ColorBuilders;
import androidx.wear.protolayout.DimensionBuilders;
import androidx.wear.protolayout.LayoutElementBuilders;
import androidx.wear.protolayout.ModifiersBuilders;
import androidx.wear.protolayout.ResourceBuilders;
import androidx.wear.protolayout.TimelineBuilders;
import androidx.wear.tiles.RequestBuilders;
import androidx.wear.tiles.TileBuilders;
import androidx.wear.tiles.TileService;

import com.google.common.util.concurrent.Futures;
import com.google.common.util.concurrent.ListenableFuture;

/** Kachel: Jarvis-Kern in Zustandsfarbe, „Sprechen“ und die letzte Antwort. Tippen startet die Spracheingabe. */
public class JarvisKachel extends TileService {
    private static final String RES = "2";

    @NonNull
    @Override
    protected ListenableFuture<TileBuilders.Tile> onTileRequest(@NonNull RequestBuilders.TileRequest req) {
        Uhr.ping(this, false);
        int st = Uhr.state(this);
        String last = Uhr.prefs(this).getString("answer", "");

        ModifiersBuilders.Clickable speak = new ModifiersBuilders.Clickable.Builder()
                .setId("sprechen")
                .setOnClick(new ActionBuilders.LaunchAction.Builder()
                        .setAndroidActivity(new ActionBuilders.AndroidActivity.Builder()
                                .setPackageName(getPackageName())
                                .setClassName(Sprechen.class.getName())
                                .build())
                        .build())
                .build();
        ModifiersBuilders.Clickable open = new ModifiersBuilders.Clickable.Builder()
                .setId("oeffnen")
                .setOnClick(new ActionBuilders.LaunchAction.Builder()
                        .setAndroidActivity(new ActionBuilders.AndroidActivity.Builder()
                                .setPackageName(getPackageName())
                                .setClassName(UhrActivity.class.getName())
                                .build())
                        .build())
                .build();

        LayoutElementBuilders.Column.Builder col = new LayoutElementBuilders.Column.Builder()
                .setHorizontalAlignment(LayoutElementBuilders.HORIZONTAL_ALIGN_CENTER)
                .addContent(new LayoutElementBuilders.Image.Builder()
                        .setResourceId("ring")
                        .setWidth(DimensionBuilders.dp(46)).setHeight(DimensionBuilders.dp(46))
                        .setColorFilter(new LayoutElementBuilders.ColorFilter.Builder()
                                .setTint(ColorBuilders.argb(Uhr.color(st))).build())
                        .setModifiers(new ModifiersBuilders.Modifiers.Builder().setClickable(speak).build())
                        .build())
                .addContent(text("JARVIS", 13, Uhr.TEXT, 1, true))
                .addContent(text(Uhr.label(st), 11, st == 0 || st < 0 ? Uhr.MUTED : Uhr.color(st), 1, false))
                .addContent(new LayoutElementBuilders.Spacer.Builder().setHeight(DimensionBuilders.dp(6)).build())
                .addContent(new LayoutElementBuilders.Box.Builder()
                        .addContent(text("Sprechen", 14, Uhr.CYAN, 1, true))
                        .setModifiers(new ModifiersBuilders.Modifiers.Builder()
                                .setClickable(speak)
                                .setBackground(new ModifiersBuilders.Background.Builder()
                                        .setColor(ColorBuilders.argb(0x3322D3EE))
                                        .setCorner(new ModifiersBuilders.Corner.Builder().setRadius(DimensionBuilders.dp(18)).build())
                                        .build())
                                .setPadding(new ModifiersBuilders.Padding.Builder()
                                        .setStart(DimensionBuilders.dp(18)).setEnd(DimensionBuilders.dp(18))
                                        .setTop(DimensionBuilders.dp(7)).setBottom(DimensionBuilders.dp(7)).build())
                                .build())
                        .build());
        if (!last.isEmpty()) {
            String s = last.length() > 110 ? last.substring(0, 107) + " …" : last;
            col.addContent(new LayoutElementBuilders.Spacer.Builder().setHeight(DimensionBuilders.dp(6)).build())
                    .addContent(new LayoutElementBuilders.Box.Builder()
                            .setWidth(DimensionBuilders.dp(150))
                            .addContent(text(s, 11, Uhr.TEXT, 3, false))
                            .setModifiers(new ModifiersBuilders.Modifiers.Builder().setClickable(open).build())
                            .build());
        }
        LayoutElementBuilders.Box root = new LayoutElementBuilders.Box.Builder()
                .setWidth(DimensionBuilders.expand()).setHeight(DimensionBuilders.expand())
                .setHorizontalAlignment(LayoutElementBuilders.HORIZONTAL_ALIGN_CENTER)
                .setVerticalAlignment(LayoutElementBuilders.VERTICAL_ALIGN_CENTER)
                .addContent(col.build())
                .build();
        return Futures.immediateFuture(new TileBuilders.Tile.Builder()
                .setResourcesVersion(RES)
                .setFreshnessIntervalMillis(15 * 60_000)
                .setTileTimeline(TimelineBuilders.Timeline.fromLayoutElement(root))
                .build());
    }

    private static LayoutElementBuilders.Text text(String s, float sp, int color, int lines, boolean bold) {
        return new LayoutElementBuilders.Text.Builder()
                .setText(s)
                .setMaxLines(lines)
                .setMultilineAlignment(LayoutElementBuilders.TEXT_ALIGN_CENTER)
                .setFontStyle(new LayoutElementBuilders.FontStyle.Builder()
                        .setSize(DimensionBuilders.sp(sp))
                        .setColor(ColorBuilders.argb(color))
                        .setWeight(bold ? LayoutElementBuilders.FONT_WEIGHT_BOLD : LayoutElementBuilders.FONT_WEIGHT_NORMAL)
                        .build())
                .build();
    }

    @NonNull
    @Override
    protected ListenableFuture<ResourceBuilders.Resources> onTileResourcesRequest(@NonNull RequestBuilders.ResourcesRequest req) {
        return Futures.immediateFuture(new ResourceBuilders.Resources.Builder()
                .setVersion(RES)
                .addIdToImageMapping("ring", new ResourceBuilders.ImageResource.Builder()
                        .setAndroidResourceByResId(new ResourceBuilders.AndroidImageResourceByResId.Builder()
                                .setResourceId(R.drawable.w_ring).build())
                        .build())
                .build());
    }
}
