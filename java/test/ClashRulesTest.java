package com.exvius.local;
import java.nio.file.*;
import org.json.*;
/** ClashRulesTest campaign.json rewards.json boss time out.json: ends one season on a copy, for test_clash_season.py */
public final class ClashRulesTest {
    public static void main(String[] a) throws Exception {
        JSONObject campaign = new JSONObject(new String(Files.readAllBytes(Paths.get(a[0])), "UTF-8"));
        JSONObject rewards = new JSONObject(new String(Files.readAllBytes(Paths.get(a[1])), "UTF-8"));
        int cleared = ClashRules.clearedLevel(ClashRules.season(campaign, a[2]));
        JSONObject rank = ClashRules.payout(rewards.getJSONObject(a[2]), cleared);
        if (rank == null) { System.out.println("no reward"); return; }
        ClashRules.end(campaign, a[2], rank, Long.parseLong(a[3]));
        Files.write(Paths.get(a[4]), campaign.toString().getBytes("UTF-8"));
        System.out.println(rank.getString("rank"));
    }
}
