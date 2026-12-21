package com.clipkeep.android;

import android.content.*;

final class ClipboardActions {
    static void copy(Context context, ClipStore store, long id) throws Exception {
        ClipData data = store.isImage(id) ? ClipData.newUri(context.getContentResolver(), "拾贴图片", ImageProvider.uri(store, id))
            : ClipData.newPlainText("拾贴", store.text(id));
        context.getSystemService(ClipboardManager.class).setPrimaryClip(data);
    }
}
