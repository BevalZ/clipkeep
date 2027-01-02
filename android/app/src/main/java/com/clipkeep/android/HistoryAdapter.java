package com.clipkeep.android;

import android.content.Context;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.InsetDrawable;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.*;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** One scrolling list, with the current page inserted below the open folder. */
final class HistoryAdapter extends BaseAdapter {
    private final ArrayList<ClipStore.Entry> items = new ArrayList<>();
    private final Context context;
    private long openGroup;
    private int firstCard, cardCount, highlighted;

    HistoryAdapter(Context context) { this.context = context; }

    void clear() {
        items.clear();
        firstCard = cardCount = 0;
        notifyDataSetChanged();
    }

    void display(List<ClipStore.Group> groups, long groupId, List<ClipStore.Row> cards, int selected) {
        items.clear();
        openGroup = groupId;
        firstCard = 0;
        cardCount = cards.size();
        if (groups == null) items.addAll(cards);
        else for (ClipStore.Group group : groups) {
            items.add(group);
            if (group.id == groupId) {
                firstCard = items.size();
                items.addAll(cards);
            }
        }
        highlighted = selected < 0 ? -1 : firstCard + selected;
        notifyDataSetChanged();
    }

    int headerPosition() { return firstCard - 1; }
    int cardCount() { return cardCount; }
    int highlightedPosition() { return highlighted; }
    @Override public int getCount() { return items.size(); }
    @Override public ClipStore.Entry getItem(int position) { return items.get(position); }
    @Override public long getItemId(int position) {
        ClipStore.Entry item = getItem(position);
        return item instanceof ClipStore.Group group ? -group.id : ((ClipStore.Row)item).id;
    }
    @Override public boolean hasStableIds() { return true; }
    @Override public int getViewTypeCount() { return 2; }
    @Override public int getItemViewType(int position) { return getItem(position) instanceof ClipStore.Group ? 1 : 0; }
    @Override public View getView(int position, View recycled, ViewGroup parent) {
        ClipStore.Entry item = getItem(position);
        if (item instanceof ClipStore.Group group) return header(group, (LinearLayout)recycled);
        return card((ClipStore.Row)item, position == highlighted, (LinearLayout)recycled);
    }
    private View header(ClipStore.Group group, LinearLayout row) {
        if (row == null) {
            row = new LinearLayout(context);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(12), dp(6), dp(14), dp(6));
            row.setMinimumHeight(dp(52));
            row.addView(label(18), new LinearLayout.LayoutParams(dp(24), -2));
            TextView name = label(16);
            name.setTypeface(null, Typeface.BOLD);
            name.setSingleLine(true);
            name.setEllipsize(TextUtils.TruncateAt.END);
            row.addView(name, new LinearLayout.LayoutParams(0, -2, 1));
            row.addView(label(13));
        }
        boolean open = group.id == openGroup;
        row.setBackgroundColor(open ? Color.rgb(219, 234, 254) : Color.WHITE);
        TextView arrow = (TextView) row.getChildAt(0);
        arrow.setText(open ? "▾" : "▸");
        arrow.setContentDescription(open ? "收起分组" : "展开分组");
        ((TextView)row.getChildAt(1)).setText(group.name);
        String count = context.getString(R.string.group_count, group.count);
        if (open && cardCount == 0) count = group.count == 0 ? "暂无记录" : "无匹配记录";
        ((TextView)row.getChildAt(2)).setText(count);
        return row;
    }
    private View card(ClipStore.Row clip, boolean located, LinearLayout card) {
        if (card == null) {
            card = new LinearLayout(context);
            card.setOrientation(LinearLayout.VERTICAL);
            TextView body = label(16);
            body.setMaxLines(3);
            body.setEllipsize(TextUtils.TruncateAt.END);
            card.addView(body);
            card.addView(label(12));
        }
        int inset = openGroup > 0 ? dp(20) : 0;
        int color = located ? Color.rgb(209, 244, 241) : Color.WHITE;
        card.setBackground(new InsetDrawable(new ColorDrawable(color), inset, 0, 0, 0));
        card.setPadding(dp(14) + inset, dp(10), dp(14), dp(10));
        ((TextView)card.getChildAt(0)).setText(clip.preview);
        String metadata = context.getString(R.string.clip_metadata,
            (located ? context.getString(R.string.located_prefix) : "") + (clip.pinned ? context.getString(R.string.pinned_prefix) : ""),
            clip.favorite ? context.getString(R.string.favorite_prefix) : "",
            android.text.format.DateFormat.format("MM-dd HH:mm", clip.updated),
            clip.bytes < 1024 ? clip.bytes + " B" : String.format(Locale.ROOT, "%.1f KB", clip.bytes / 1024.0));
        if (openGroup <= 0 && clip.groupName != null) metadata += " · " + clip.groupName;
        ((TextView)card.getChildAt(1)).setText(metadata);
        return card;
    }
    private TextView label(int size) {
        TextView label = new TextView(context);
        label.setTextSize(size);
        label.setTextColor(Color.rgb(31, 41, 55));
        label.setPadding(0, dp(5), 0, dp(5));
        return label;
    }
    private int dp(int value) { return Math.round(value * context.getResources().getDisplayMetrics().density); }
}
