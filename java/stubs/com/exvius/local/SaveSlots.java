package com.exvius.local;
import android.app.Activity;
import android.content.Context;
public final class SaveSlots {
    static native Activity activity() throws Exception;
    public static native int active();
    static native byte[][] capture() throws Exception;
    static native boolean recognize(byte[] campaign);
    static native String profileName(Context context, int slot) throws Exception;
    static native void restart(Activity activity, int slot, boolean create, boolean imported);
}
