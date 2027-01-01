package com.exvius.local;

import android.app.Activity;
import android.content.Context;
import android.content.res.Resources;
import android.content.res.loader.ResourcesLoader;
import android.content.res.loader.ResourcesProvider;
import android.os.Build;
import android.os.ParcelFileDescriptor;
import android.util.Log;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.Charset;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * The House Rules button on the menu page: odds of featured units and the two chain rules. The choices belong to the
 * app, not to a save. Everything is read once per start, so a change restarts the game.
 *
 * The game draws the list, in the window of Manage saves. A tapped row comes back as it was sent, so each row carries the choices made so far, and
 * Cancel forgets them.
 */
final class HouseRules {
    private static final String TAG = "ExviusRules", FILE = "house_rules.json", ACTION = "houseRules";
    private static final String ODDS = "odds", SAME_UNIT = "same_unit", SPARK = "spark", SAVE = "save";
    private static final int[] ODDS_CHOICES = {1, 2, 3};
    private static final int USUAL_ODDS = 2;            // what custom-rules.apk itself has
    private static final Charset UTF_8 = Charset.forName("UTF-8");
    private static JSONObject inUse;
    private static volatile boolean asked;

    private HouseRules() {}

    // ---- the list ----

    /** The button was tapped: the window the game opens next is for our list (LocalGameBridge.openHouseRules). */
    static boolean open() {
        asked = true;
        return true;
    }

    /** True if this is about our list and not a save (SaveTransferActivity.perform). */
    static boolean handle(String action, JSONObject row) throws Exception {
        boolean opened = asked && "open".equals(action);
        asked = false;
        if (!opened && !ACTION.equals(action)) return false;
        Activity activity = SaveSlots.activity();
        JSONObject saved = read(activity);
        JSONObject chosen = clean(row.has(ODDS) ? row : saved);
        String tapped = row.optString("tapped", "");
        if (tapped.equals(ODDS)) {
            chosen.put(ODDS, nextOdds(activity, chosen.getInt(ODDS)));
        } else if (tapped.equals(SAME_UNIT) || tapped.equals(SPARK)) {
            chosen.put(tapped, isOn(chosen, tapped) ? 0 : 1);
        } else if (tapped.equals(SAVE)) {
            write(activity, chosen);
            Log.i(TAG, "HOUSE_RULES_SAVED " + chosen);
            SaveSlots.restart(activity, SaveSlots.active(), false, false);
            return true;
        }
        int odds = chosen.getInt(ODDS);
        JSONArray rows = new JSONArray();
        rows.put(row(chosen, ODDS, "Featured unit odds: " + (odds == 1 ? "original" : odds + "x")));
        rows.put(row(chosen, SAME_UNIT, "Same unit keeps chains: " + (isOn(chosen, SAME_UNIT) ? "on" : "off")));
        rows.put(row(chosen, SPARK, "Easier sparks: " + (isOn(chosen, SPARK) ? "on" : "off")));
        if (!chosen.toString().equals(saved.toString())) rows.put(row(chosen, SAVE, "Save and restart the game"));
        SaveTransferActivity.emit(new JSONObject().put("kind", "list").put("title", "House Rules").put("rows", rows));
        return true;
    }

    private static JSONObject row(JSONObject chosen, String tapped, String label) throws Exception {
        return clean(chosen).put("label", label).put("action", ACTION).put("tapped", tapped);
    }

    private static int nextOdds(Context context, int now) {
        int at = 0;
        while (at < ODDS_CHOICES.length && ODDS_CHOICES[at] != now) at++;
        for (int i = 1; i <= ODDS_CHOICES.length; i++) {
            int next = ODDS_CHOICES[(at + i) % ODDS_CHOICES.length];
            if (next == USUAL_ODDS || oddsFile(context, next).isFile()) return next;
        }
        return USUAL_ODDS;
    }

    // ---- the choices ----

    private static boolean isOn(JSONObject rules, String name) {
        return rules.optInt(name, 1) != 0;
    }

    /** Only our three choices, always in the same order and with a value we know. */
    private static JSONObject clean(JSONObject from) throws Exception {
        int odds = from.optInt(ODDS, USUAL_ODDS);
        boolean known = false;
        for (int choice : ODDS_CHOICES) known |= choice == odds;
        return new JSONObject().put(ODDS, known ? odds : USUAL_ODDS).put(SAME_UNIT, isOn(from, SAME_UNIT) ? 1 : 0)
                .put(SPARK, isOn(from, SPARK) ? 1 : 0);
    }

    private static JSONObject read(Context context) throws Exception {
        File file = new File(context.getFilesDir(), FILE);
        JSONObject found = new JSONObject();
        if (file.isFile()) {
            try {
                FileInputStream in = new FileInputStream(file);
                try {
                    byte[] bytes = new byte[4096];
                    int size = in.read(bytes);
                    found = new JSONObject(new String(bytes, 0, Math.max(size, 0), UTF_8));
                } finally {
                    in.close();
                }
            } catch (Exception e) {
                Log.e(TAG, "HOUSE_RULES_UNREADABLE", e);        // the usual rules
            }
        }
        return clean(found);
    }

    private static void write(Context context, JSONObject rules) throws Exception {
        File file = new File(context.getFilesDir(), FILE), part = new File(context.getFilesDir(), FILE + ".new");
        FileOutputStream out = new FileOutputStream(part);
        try {
            out.write(rules.toString().getBytes(UTF_8));
            out.getFD().sync();
        } finally {
            out.close();
        }
        if (!part.renameTo(file)) throw new java.io.IOException("Unable to store the house rules");
    }

    // ---- what they change ----

    /** Asked by the game's chain code at the first hit where the rule matters (patch_chain_rules.py). */
    static synchronized boolean isOff(String name) {
        try {
            if (inUse == null) {
                inUse = read(SaveSlots.activity());
                Log.i(TAG, "HOUSE_RULES_IN_USE " + inUse);
            }
            return !isOn(inUse, name);
        } catch (Throwable e) {
            Log.e(TAG, "HOUSE_RULES_FAILED", e);
            return false;
        }
    }

    private static File oddsFile(Context context, int odds) {
        return new File(DataUpdates.dataRoot(context), "client/summon-odds-" + odds + "x.apk");
    }

    /** Lays the summons with other odds over custom-rules.apk (GameAssets.attach, right after ours). */
    static void attach(Context context, Resources resources) {
        try {
            int odds = read(context).getInt(ODDS);
            File file = oddsFile(context, odds);
            if (odds == USUAL_ODDS || !file.isFile()) return;
            if (Build.VERSION.SDK_INT >= 30) {
                ResourcesLoader loader = new ResourcesLoader();
                ParcelFileDescriptor opened = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
                try {
                    loader.addProvider(ResourcesProvider.loadFromApk(opened));
                } finally {
                    opened.close();
                }
                resources.addLoaders(new ResourcesLoader[] {loader});
            } else {
                context.getAssets().getClass().getMethod("addAssetPath", String.class)
                        .invoke(context.getAssets(), file.getPath());
            }
            Log.i(TAG, "HOUSE_RULES_ODDS " + odds + "x");
        } catch (Throwable e) {
            Log.e(TAG, "HOUSE_RULES_ODDS_FAILED", e);
        }
    }
}
