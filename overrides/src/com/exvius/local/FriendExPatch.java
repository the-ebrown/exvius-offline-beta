package com.exvius.local;

import android.content.Context;
import android.content.res.AssetManager;
import android.content.res.Resources;
import android.content.res.loader.ResourcesLoader;
import android.content.res.loader.ResourcesProvider;
import android.os.Build;
import android.os.ParcelFileDescriptor;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;

/**
 * Exvius Custom friend enhancements:
 * 1. patchResponse: Sets NV EX awakening level (f8vk4JrD) to "3" (EX+3) on
 *    all friend/reinforcement unit entries in local server JSON responses,
 *    and sets limit_ex_level (P8S2IV7C) to "10" for Lv.121+ friends.
 * 2. attachCustomRules: Overlays client/custom-rules.apk (if present in the
 *    downloaded data root) on top of client/game-assets.apk so small custom
 *    rules packs (e.g. rules/friends.json) work without repacking 114MB.
 */
public final class FriendExPatch {

    private static final String[] FRIEND_LIST_KEYS = new String[] {
        "Txkgy80q",
        "56gJBnVh",
        "9Qt5cI0n",
        "hZR64mDe",
        "f6yGgCj2",
        "Zry21RW3",
        "RQg4Db0L"
    };

    private FriendExPatch() {}

    public static byte[] patchResponse(String url, byte[] body) {
        if (body == null || body.length < 24 || body[0] != '{') {
            return body;
        }
        try {
            String text = new String(body, StandardCharsets.UTF_8);
            boolean hasKey = false;
            for (int i = 0; i < FRIEND_LIST_KEYS.length; i++) {
                if (text.indexOf(FRIEND_LIST_KEYS[i]) >= 0) {
                    hasKey = true;
                    break;
                }
            }
            if (!hasKey) {
                return body;
            }

            JSONObject root = new JSONObject(text);
            boolean modified = false;
            for (int i = 0; i < FRIEND_LIST_KEYS.length; i++) {
                JSONArray arr = root.optJSONArray(FRIEND_LIST_KEYS[i]);
                if (arr == null) {
                    continue;
                }
                int len = arr.length();
                for (int j = 0; j < len; j++) {
                    JSONObject item = arr.optJSONObject(j);
                    if (item == null || !item.has("3HriTp6B")) {
                        continue;
                    }
                    item.put("f8vk4JrD", "3");
                    String lvStr = item.optString("B6H34Mea", "");
                    if (lvStr.length() > 0) {
                        try {
                            if (Integer.parseInt(lvStr) > 120) {
                                item.put("P8S2IV7C", "10");
                            }
                        } catch (NumberFormatException ignored) {
                        }
                    }
                    modified = true;
                }
            }
            if (!modified) {
                return body;
            }
            return root.toString().getBytes(StandardCharsets.UTF_8);
        } catch (Throwable ignored) {
            return body;
        }
    }

    public static void attachCustomRules(Context context, Resources resources) {
        try {
            File root = DataUpdates.dataRoot(context);
            File custom = new File(root, "client/custom-rules.apk");
            if (!custom.isFile()) {
                File ext = context.getExternalFilesDir(null);
                if (ext != null) {
                    custom = new File(ext, "custom-rules.apk");
                }
            }
            if (!custom.isFile()) {
                return;
            }
            if (Build.VERSION.SDK_INT >= 30) {
                ResourcesLoader loader = new ResourcesLoader();
                ParcelFileDescriptor fd = ParcelFileDescriptor.open(custom, ParcelFileDescriptor.MODE_READ_ONLY);
                try {
                    loader.addProvider(ResourcesProvider.loadFromApk(fd));
                } finally {
                    if (fd != null) {
                        fd.close();
                    }
                }
                resources.addLoaders(new ResourcesLoader[] { loader });
            } else {
                Method add = AssetManager.class.getMethod("addAssetPath", new Class[] { String.class });
                add.invoke(context.getAssets(), new Object[] { custom.getPath() });
            }
        } catch (Throwable ignored) {
        }
    }
}
