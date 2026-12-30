package org.json;
public class JSONObject {
    public static final Object NULL = null;
    public JSONObject() {}
    public JSONObject(String text) throws JSONException {}
    public native int length();
    public native boolean has(String key);
    public native Object opt(String key);
    public native String optString(String key, String other);
    public native int optInt(String key, int other);
    public native long optLong(String key, long other);
    public native JSONObject optJSONObject(String key);
    public native JSONArray optJSONArray(String key);
    public native String getString(String key) throws JSONException;
    public native int getInt(String key) throws JSONException;
    public native long getLong(String key) throws JSONException;
    public native JSONObject getJSONObject(String key) throws JSONException;
    public native JSONArray getJSONArray(String key) throws JSONException;
    public native JSONObject put(String key, boolean value) throws JSONException;
    public native JSONObject put(String key, int value) throws JSONException;
    public native JSONObject put(String key, long value) throws JSONException;
    public native JSONObject put(String key, Object value) throws JSONException;
}
