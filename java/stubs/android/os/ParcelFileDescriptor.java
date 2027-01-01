package android.os;
public class ParcelFileDescriptor {
    public static final int MODE_READ_ONLY = 0x10000000;
    public static native ParcelFileDescriptor open(java.io.File file, int mode) throws java.io.FileNotFoundException;
    public native void close() throws java.io.IOException;
}
