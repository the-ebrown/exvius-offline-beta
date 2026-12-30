package android.app;
import android.content.Context;
import android.content.DialogInterface;
public class AlertDialog extends Dialog {
    public native android.widget.Button getButton(int which);
    public static class Builder {
        public Builder(Context context, int theme) {}
        public native Builder setTitle(CharSequence title);
        public native Builder setMessage(CharSequence text);
        public native Builder setCancelable(boolean on);
        public native Builder setPositiveButton(CharSequence text, DialogInterface.OnClickListener listener);
        public native Builder setNegativeButton(CharSequence text, DialogInterface.OnClickListener listener);
        public native AlertDialog create();
        public native AlertDialog show();
    }
}
