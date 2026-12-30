package org.json;
public class JSONArray {
    public JSONArray() {}
    public JSONArray(String text) throws JSONException {}
    public native int length();
    public native int optInt(int index);
    public native JSONObject optJSONObject(int index);
    public native JSONObject getJSONObject(int index) throws JSONException;
    public native JSONArray put(int value);
    public native JSONArray put(Object value);
}
