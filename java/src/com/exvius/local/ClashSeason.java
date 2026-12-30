package com.exvius.local;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.util.Log;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.Charset;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * The End Season button on a Clash of Wills boss screen. Shows what the season pays, then changes the save the way the
 * app's own save import does: staged copy, recovery copy of the old save, restart.
 */
final class ClashSeason {
    private static final String TAG = "ExviusClash";
    private static final String REWARDS = "clash_season_rewards.json";
    private static final Charset UTF_8 = Charset.forName("UTF-8");
    private static boolean open;

    private ClashSeason() {}

    /** Called by the game when the button is tapped (LocalGameBridge.clashSeason). */
    static boolean open() {
        synchronized (ClashSeason.class) {
            if (open) return true;
            open = true;
        }
        new Thread("ClashSeason") {
            @Override public void run() {
                try {
                    ask(SaveSlots.activity());
                } catch (Throwable e) {
                    Log.e(TAG, "CLASH_SEASON_OPEN_FAILED", e);
                    done();
                }
            }
        }.start();
        return true;
    }

    private static synchronized void done() {
        open = false;
    }

    private static JSONObject read(byte[] bytes) throws Exception {
        return new JSONObject(new String(bytes, UTF_8));
    }

    private static JSONObject rewards(Context context, String dungeon) throws Exception {
        InputStream in = context.getAssets().open(REWARDS);
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] part = new byte[16384];
            for (int n; (n = in.read(part)) > 0; ) out.write(part, 0, n);
            return read(out.toByteArray()).optJSONObject(dungeon);
        } finally {
            in.close();
        }
    }

    private static void ask(final Activity activity) throws Exception {
        JSONObject campaign = read(SaveSlots.capture()[0]);
        final String dungeon = ClashRules.openBoss(campaign);
        JSONObject season = ClashRules.season(campaign, dungeon);
        JSONObject reward = rewards(activity, dungeon);
        if (season == null || reward == null) {
            tell(activity, "End Season", "This boss has no season to end.");
            return;
        }
        final int cleared = ClashRules.clearedLevel(season);
        JSONObject rank = ClashRules.payout(reward, cleared);
        final boolean ready = rank != null && !ClashRules.inBattle(campaign);
        final String title = "End Season: " + reward.getString("boss");
        final StringBuilder text = new StringBuilder();
        if (rank == null) {
            text.append("You haven't cleared any level of this boss yet, so there are no rewards.\n\n"
                    + "Clear at least level 1 first.");
        } else if (!ready) {
            text.append("A battle against this boss is still open. Finish or leave it first.");
        } else {
            text.append("Highest level cleared: ").append(cleared);
            text.append("\nYour rank: ").append(rank.getString("rank")).append("\n\nYou get:\n");
            JSONArray list = rank.getJSONArray("rewards");
            for (int i = 0; i < list.length(); i++) {
                JSONObject row = list.getJSONObject(i);
                text.append("\u2022 ").append(row.getString("name"));
                if (row.has("count")) text.append("  x").append(String.format("%,d", row.getLong("count")));
                text.append('\n');
            }
            text.append("\nThe boss goes back to level 1 and your score is cleared.\n"
                    + "A recovery copy of your save is kept. The game restarts by itself.");
        }
        activity.runOnUiThread(new Runnable() {
            @Override public void run() {
                try {
                    AlertDialog window = builder(activity, title, text.toString())
                            .setNegativeButton("Cancel", closer())
                            .setPositiveButton("End Season", new DialogInterface.OnClickListener() {
                                @Override public void onClick(DialogInterface dialog, int which) {
                                    if (ready) finish(activity, dungeon, cleared);
                                    else done();
                                }
                            }).create();
                    window.show();
                    window.getButton(DialogInterface.BUTTON_POSITIVE).setEnabled(ready);
                } catch (RuntimeException e) {
                    Log.e(TAG, "CLASH_SEASON_WINDOW_FAILED", e);
                    done();
                }
            }
        });
    }

    /** On the screen's thread. The waiting window keeps the game from being played until it restarts. */
    private static void finish(final Activity activity, final String dungeon, final int cleared) {
        final AlertDialog wait = builder(activity, "End Season", "Ending the season. The game restarts by itself...")
                .create();
        wait.show();
        new Thread("ClashSeasonEnd") {
            @Override public void run() {
                try {
                    end(activity, dungeon, cleared);
                } catch (Throwable e) {
                    Log.e(TAG, "CLASH_SEASON_FAILED", e);
                    activity.runOnUiThread(new Runnable() {
                        @Override public void run() {
                            wait.dismiss();
                        }
                    });
                    tell(activity, "End Season", "The season could not be ended. Your save has not changed.");
                }
            }
        }.start();
    }

    private static void end(Activity activity, String dungeon, int cleared) throws Exception {
        byte[][] save = SaveSlots.capture();
        JSONObject campaign = read(save[0]);
        JSONObject season = ClashRules.season(campaign, dungeon);
        if (!dungeon.equals(ClashRules.openBoss(campaign)) || season == null || ClashRules.inBattle(campaign)
                || ClashRules.clearedLevel(season) != cleared) {
            throw new IllegalStateException("The save changed while the window was open");
        }
        JSONObject rank = ClashRules.payout(rewards(activity, dungeon), cleared);
        ClashRules.end(campaign, dungeon, rank, System.currentTimeMillis());
        save[0] = campaign.toString().getBytes(UTF_8);
        if (!SaveSlots.recognize(save[0])) throw new IllegalStateException("The game can't read the changed save");

        int slot = SaveSlots.active();
        SaveTransferActivity.finishInstalled(activity);     // clears what an earlier, finished import left
        SaveTransferActivity.prepare(activity, save, slot, false, true, SaveSlots.profileName(activity, slot));
        Log.i(TAG, "CLASH_SEASON_ENDED boss=" + dungeon + " level=" + cleared + " slot=" + slot);
        SaveSlots.restart(activity, slot, false, true);
    }

    private static AlertDialog.Builder builder(Activity activity, String title, String text) {
        return new AlertDialog.Builder(activity, android.R.style.Theme_Material_Dialog_Alert).setTitle(title)
                .setMessage(text).setCancelable(false);
    }

    private static DialogInterface.OnClickListener closer() {
        return new DialogInterface.OnClickListener() {
            @Override public void onClick(DialogInterface dialog, int which) {
                done();
            }
        };
    }

    private static void tell(final Activity activity, final String title, final String text) {
        activity.runOnUiThread(new Runnable() {
            @Override public void run() {
                try {
                    builder(activity, title, text).setPositiveButton("OK", closer()).show();
                } catch (RuntimeException e) {
                    Log.e(TAG, "CLASH_SEASON_WINDOW_FAILED", e);
                    done();
                }
            }
        });
    }
}
