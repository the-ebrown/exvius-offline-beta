package com.exvius.local;

import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Ending a Clash of Wills season inside campaign.json. The same rules as scripts/clash_seasons.py and grant() in
 * scripts/edit_save.py: change them together. scripts/test_clash_season.py compares the two.
 */
final class ClashRules {
    static final int MAX_LEVEL = 99;

    private ClashRules() {}

    /** The boss on screen: the server writes it at the top level when its event screen opens. */
    static String openBoss(JSONObject campaign) {
        JSONObject tfa = campaign.optJSONObject("exvius_tfa");
        return tfa == null ? "" : tfa.optString("dungeon", "");
    }

    static boolean inBattle(JSONObject campaign) {
        JSONObject tfa = campaign.optJSONObject("exvius_tfa");
        if (tfa == null) return false;
        Object active = tfa.opt("active");
        if (active == null || active == JSONObject.NULL || Boolean.FALSE.equals(active)) return false;
        if (active instanceof JSONObject) return ((JSONObject) active).length() > 0;
        return !(active instanceof Number && ((Number) active).intValue() == 0) && !"".equals(active);
    }

    static JSONObject season(JSONObject campaign, String dungeon) {
        JSONObject tfa = campaign.optJSONObject("exvius_tfa");
        JSONObject seasons = tfa == null ? null : tfa.optJSONObject("seasons");
        return seasons == null ? null : seasons.optJSONObject(dungeon);
    }

    private static JSONObject first(JSONObject season, String group) {
        JSONObject groups = season.optJSONObject("groups");
        JSONArray rows = groups == null ? null : groups.optJSONArray(group);
        return rows == null ? null : rows.optJSONObject(0);
    }

    static int clearedLevel(JSONObject season) {
        JSONObject head = first(season, "L6XRZb0z");
        return head == null ? 0 : head.optInt("RdD05iaE", 0);
    }

    /** What the season pays, or null when no level was cleared. Level 99 is the top rank. */
    static JSONObject payout(JSONObject reward, int cleared) throws JSONException {
        JSONArray ranks = reward.getJSONArray("ranks");
        if (cleared <= 0) return null;
        int last = ranks.length() - 1;
        int i = cleared >= MAX_LEVEL ? 0
                : Math.min(last, 1 + (MAX_LEVEL - 1 - cleared) * last / (MAX_LEVEL - 1));
        return ranks.getJSONObject(i);
    }

    /** Pays the rank and puts the boss back to the state the game writes for a boss not fought yet. */
    static void end(JSONObject campaign, String dungeon, JSONObject rank, long now) throws JSONException {
        JSONObject season = season(campaign, dungeon);
        JSONObject head = season == null ? null : first(season, "L6XRZb0z");
        if (rank == null || head == null) throw new JSONException("This season has nothing to end");
        grant(campaign, rank.getJSONArray("rewards"), now);

        JSONObject tfa = campaign.getJSONObject("exvius_tfa");
        JSONObject seasons = tfa.getJSONObject("seasons");
        seasons.put(dungeon, fresh(season, head, dungeon));
        if (dungeon.equals(tfa.optString("dungeon", ""))) {
            JSONObject top = fresh(season, head, dungeon);
            top.put("seasons", seasons);
            campaign.put("exvius_tfa", top);
        }
    }

    private static JSONObject fresh(JSONObject season, JSONObject head, String dungeon) throws JSONException {
        JSONObject clean = new JSONObject(head.toString());
        clean.put("CTnSr2yb", "1").put("RdD05iaE", "0").put("SM7fdQe1", "1");
        String lots = season.optString("pass", "");
        if (lots.isEmpty()) lots = "0:" + head.getString("pvS5A4kE") + ":4";
        JSONArray info = season.getJSONObject("groups").optJSONArray("x51bb135");
        if (info == null || info.length() == 0) info = one(new JSONObject().put("dc10ae96", "0").put("cEVau7d8", "1"));
        JSONObject groups = new JSONObject();
        groups.put("L6XRZb0z", one(clean));
        groups.put("x51bb135", new JSONArray(info.toString()));
        groups.put("Fs0sexp7", one(new JSONObject().put("mXQWZ5Ql", "").put("IX1hKI6g", "0").put("bcd49985", lots)));
        groups.put("AJb8pF71", new JSONArray());
        groups.put("cBHNnXQZ", one(new JSONObject().put("3HbFrqo5", "1").put("8s9wNSpd", "1").put("52ibRBqw", "0")
                .put("23qt9g1x", "0:0").put("UbQ26oH4", "0")));
        return new JSONObject().put("dungeon", dungeon).put("groups", groups).put("pending", false)
                .put("claimed", false).put("slots", "").put("pass", lots).put("selection", false);
    }

    private static JSONArray one(JSONObject row) {
        return new JSONArray().put(row);
    }

    private static void grant(JSONObject campaign, JSONArray rewards, long now) throws JSONException {
        JSONArray roster = campaign.getJSONArray("roster");
        JSONObject inventory = campaign.getJSONObject("inventory");
        JSONArray items = inventory.optJSONArray("items");
        if (items == null) inventory.put("items", items = new JSONArray());

        long next = now;
        for (int i = 0; i < roster.length(); i++) {
            next = Math.max(next, roster.getJSONObject(i).optLong("instance_id", 0));
        }
        next++;
        Map<String, JSONObject> owned = new HashMap<String, JSONObject>();
        for (int i = 0; i < items.length(); i++) {
            JSONObject row = items.getJSONObject(i);
            if (row.has("item_type") && row.has("item_id")) {
                owned.put(row.getInt("item_type") + ":" + row.getLong("item_id"), row);
            }
        }
        for (int i = 0; i < rewards.length(); i++) {
            JSONObject reward = rewards.getJSONObject(i);
            if (reward.has("emblem")) {
                addEmblem(campaign, reward.getInt("emblem"));
            } else if (reward.has("item")) {
                JSONObject item = reward.getJSONObject("item");
                String key = item.getInt("item_type") + ":" + item.getLong("item_id");
                JSONObject row = owned.get(key);
                if (row == null) {
                    row = new JSONObject().put("item_type", item.getInt("item_type"))
                            .put("item_id", item.getLong("item_id")).put("count", 0);
                    items.put(row);
                    owned.put(key, row);
                }
                row.put("count", row.optLong("count", 0) + reward.getLong("count"));
            } else {
                for (int n = reward.getInt("count"); n > 0; n--) {
                    roster.put(unit(reward.getJSONObject("unit"), next++));
                }
            }
        }

        JSONObject counts = campaign.optJSONObject("counts");
        if (counts == null) campaign.put("counts", counts = new JSONObject());
        int stored = 0;
        for (int i = 0; i < roster.length(); i++) {
            if (roster.getJSONObject(i).optInt("storage_state", 0) != 0) stored++;
        }
        int materia = 0;
        for (int i = 0; i < items.length(); i++) {
            if (items.getJSONObject(i).optInt("item_type", 0) == 22) materia++;
        }
        JSONArray equipment = inventory.optJSONArray("equipment");
        counts.put("unit", roster.length() - stored).put("storage", stored);
        counts.put("equip_item", equipment == null ? 0 : equipment.length()).put("materia", materia);
    }

    private static void addEmblem(JSONObject campaign, int emblem) throws JSONException {
        JSONObject profile = campaign.optJSONObject("profile");
        if (profile == null) campaign.put("profile", profile = new JSONObject());
        JSONArray emblems = profile.optJSONArray("owned_emblems");
        if (emblems == null) profile.put("owned_emblems", emblems = new JSONArray());
        Set<Integer> have = new HashSet<Integer>();
        for (int i = 0; i < emblems.length(); i++) have.add(emblems.optInt(i));
        if (!have.contains(emblem)) emblems.put(emblem);
    }

    private static JSONObject unit(JSONObject spec, long id) throws JSONException {
        JSONObject gear = new JSONObject();
        for (int slot = 1; slot <= 6; slot++) gear.put(String.valueOf(slot), "0");
        boolean trust = spec.has("trust");              // tenths of a percent; Trust Moogles only
        return new JSONObject().put("instance_id", String.valueOf(id)).put("master_id", spec.getString("master_id"))
                .put("level", spec.optInt("level", 1)).put("exp", 0).put("total_exp", spec.optLong("total_exp", 0))
                .put("lb_exp", 0).put("nv_ex_level", 0).put("guest", 0)
                .put("storage_state", spec.optInt("storage_state", 0)).put("favourite", 0)
                .put("granted_rarity", JSONObject.NULL).put("first_get_unit_id", JSONObject.NULL)
                .put("lb_level", trust ? 0 : 1).put("equipment", gear).put("materia", new JSONArray())
                .put("vision_card", "")
                .put("affinity_points", new JSONArray().put(trust ? String.valueOf(spec.getInt("trust")) : "").put(""))
                .put("affinity_info", new JSONArray().put(trust ? "70:0:0:1000:0:0:0" : "").put(""))
                .put("brave_shift", 0).put("skin_id", 0);
    }
}
