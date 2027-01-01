package com.exvius.local;
import android.content.Context;
public final class SaveTransferActivity {
    static native void emit(org.json.JSONObject event);
    static native void finishInstalled(Context context) throws Exception;
    static native void prepare(Context context, byte[][] save, int slot, boolean create, boolean confirmed, String name)
            throws Exception;
}
