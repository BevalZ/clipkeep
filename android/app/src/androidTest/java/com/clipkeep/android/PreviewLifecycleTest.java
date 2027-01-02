package com.clipkeep.android;

import android.app.*;
import android.content.*;
import android.graphics.Rect;
import android.os.ParcelFileDescriptor;
import android.view.*;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.ListView;
import android.widget.EditText;
import android.widget.TextView;
import androidx.lifecycle.Lifecycle;
import androidx.test.core.app.ActivityScenario;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.Before;
import org.junit.Test;
import static org.junit.Assert.*;
import java.io.*;
import java.util.concurrent.*;
import java.util.function.BooleanSupplier;

public class PreviewLifecycleTest {
    private UiAutomation ui;

    @Before public void connectBeforeOpeningWindows() {
        // Observe the Activity and dialog focus events from the start.
        ui = InstrumentationRegistry.getInstrumentation().getUiAutomation();
    }

    private void await(BooleanSupplier condition) throws Exception {
        long until = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
        while (!condition.getAsBoolean()) {
            if (System.nanoTime() >= until) fail("Timed out waiting for history state");
            Thread.sleep(50);
        }
    }
    private ListView list(View view) {
        if (view instanceof ListView) return (ListView)view;
        if (view instanceof ViewGroup) for (int i = 0; i < ((ViewGroup)view).getChildCount(); i++) {
            ListView result = list(((ViewGroup)view).getChildAt(i)); if (result != null) return result;
        }
        return null;
    }
    private boolean visible(String text, Rect bounds) {
        AccessibilityNodeInfo root = ui.getRootInActiveWindow();
        if (root == null) return false;
        for (AccessibilityNodeInfo node : root.findAccessibilityNodeInfosByText(text)) {
            if (!node.isVisibleToUser() || !text.contentEquals(node.getText())) continue;
            node.getBoundsInScreen(bounds);
            if (!bounds.isEmpty()) return true;
        }
        return false;
    }
    private Rect awaitText(String text) throws Exception {
        Rect bounds = new Rect();
        try {
            await(() -> visible(text, bounds));
        } catch (AssertionError error) {
            AccessibilityNodeInfo root = ui.getRootInActiveWindow();
            throw new AssertionError("Missing " + text + ", active window: " +
                (root == null ? "none" : root.getPackageName() + "/" + root.getClassName()), error);
        }
        return bounds;
    }
    private void click(String text) throws Exception {
        Rect bounds = awaitText(text);
        long now = android.os.SystemClock.uptimeMillis();
        MotionEvent down = MotionEvent.obtain(now, now, MotionEvent.ACTION_DOWN, bounds.centerX(), bounds.centerY(), 0);
        MotionEvent up = MotionEvent.obtain(now, now + 50, MotionEvent.ACTION_UP, bounds.centerX(), bounds.centerY(), 0);
        down.setSource(InputDevice.SOURCE_TOUCHSCREEN);
        up.setSource(InputDevice.SOURCE_TOUCHSCREEN);
        try { assertTrue(ui.injectInputEvent(down, true)); assertTrue(ui.injectInputEvent(up, true)); }
        finally { down.recycle(); up.recycle(); }
    }
    @Test public void communityCreditsOpenWithoutLeavingTheApp() throws Exception {
        Instrumentation instrumentation = InstrumentationRegistry.getInstrumentation();
        BlockingQueue<String> links = new LinkedBlockingQueue<>();
        Instrumentation.ActivityMonitor browser = new Instrumentation.ActivityMonitor() {
            @Override public Instrumentation.ActivityResult onStartActivity(Intent intent) {
                if (!Intent.ACTION_VIEW.equals(intent.getAction())) return null;
                links.add(intent.getDataString());
                return new Instrumentation.ActivityResult(Activity.RESULT_CANCELED, null);
            }
        };
        instrumentation.addMonitor(browser);
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            click("设备");
            click("关于拾贴");
            String credits = instrumentation.getTargetContext().getString(R.string.credits);
            assertTrue(credits.contains("Linux.do"));
            awaitText(credits);
            awaitText("访问 Linux.do");
            click("关闭");
            awaitText("设备");
            assertTrue(links.isEmpty());
            click("设备");
            click("关于拾贴");
            click("访问 Linux.do");
            assertEquals("https://linux.do/", links.poll(3, TimeUnit.SECONDS));
            awaitText("设备");
            assertEquals(Lifecycle.State.RESUMED, scenario.getState());
        } finally {
            instrumentation.removeMonitor(browser);
        }
    }

    @Test public void locateAcrossPageBoundaryAndCenterVariableHeightCards() throws Exception {
        Instrumentation instrumentation = InstrumentationRegistry.getInstrumentation();
        Context context = instrumentation.getTargetContext();
        ClipkeepApp app = (ClipkeepApp)context.getApplicationContext();
        app.store.clearHistory();
        long[] ids = new long[161];
        for (int i = 160; i >= 0; i--) {
            if (i == 79) {
                android.graphics.Bitmap image = android.graphics.Bitmap.createBitmap(4, 4, android.graphics.Bitmap.Config.ARGB_8888);
                ByteArrayOutputStream png = new ByteArrayOutputStream();
                image.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, png);
                image.recycle();
                ids[i] = app.store.saveImage(png.toByteArray());
            } else {
                ids[i] = app.store.save("record-" + i + "!" + (i == 80 ? "\n第二行\n第三行" : ""));
            }
        }
        Activity activity = instrumentation.startActivitySync(new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        try {
            ListView[] view = new ListView[1];
            java.util.ArrayList<View> inputs = new java.util.ArrayList<>();
            instrumentation.runOnMainSync(() -> {
                View root = activity.getWindow().getDecorView();
                view[0] = list(root);
                root.findViewsWithText(inputs, "搜索剪贴板历史", View.FIND_VIEWS_WITH_CONTENT_DESCRIPTION);
            });
            ListView history = view[0];
            EditText search = (EditText) inputs.get(0);
            for (int i : new int[]{80, 79, 0, 160, 1, 159}) {
                instrumentation.runOnMainSync(() -> search.setText(i == 79 ? "图片" : "record-" + i + "!"));
                await(() -> {
                    boolean[] ready = {false};
                    instrumentation.runOnMainSync(() -> ready[0] = activity.hasWindowFocus() && history.isShown()
                        && history.getCount() == 1 && history.getItemIdAtPosition(0) == ids[i]
                        && history.getChildAt(0) != null && history.getChildAt(0).isLaidOut());
                    return ready[0];
                });
                instrumentation.runOnMainSync(() -> history.getOnItemLongClickListener().onItemLongClick(history, history.getChildAt(0), 0, ids[i]));
                if (i == 80 || i == 79) {
                    click("预览");
                    awaitText(i == 79 ? "图片预览" : "文本预览");
                }
                click("定位到历史记录");
                String[] details = {""};
                long until = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
                do {
                    instrumentation.waitForIdleSync();
                    instrumentation.runOnMainSync(() -> {
                        details[0] = "target=" + i + ", search=" + search.getText() + ", count=" + history.getCount()
                            + ", first=" + history.getFirstVisiblePosition() + ", height=" + history.getHeight()
                            + ", padding=" + history.getListPaddingTop() + "/" + history.getListPaddingBottom();
                        if (search.length() > 0 || history.getCount() <= 1) return;
                        for (int n = 0; n < history.getChildCount(); n++) {
                            if (history.getItemIdAtPosition(history.getFirstVisiblePosition() + n) != ids[i]) continue;
                            ViewGroup card = (ViewGroup) history.getChildAt(n);
                            String label = ((TextView) card.getChildAt(1)).getText().toString();
                            double delta = (card.getTop() + card.getBottom() - history.getHeight()) / 2.0;
                            int position = history.getFirstVisiblePosition() + n;
                            boolean above = i == 0 || (n > 0 && history.getItemIdAtPosition(position - 1) == ids[i - 1]);
                            boolean below = i == 160 || (n + 1 < history.getChildCount() && history.getItemIdAtPosition(position + 1) == ids[i + 1]);
                            if (Math.abs(delta) <= 1 && label.startsWith("已定位") && above && below) details[0] = "";
                            else details[0] += ", delta=" + delta + ", label=" + label + ", neighbors=" + above + "/" + below;
                        }
                    });
                    if (details[0].isEmpty()) break;
                    Thread.sleep(50);
                } while (System.nanoTime() < until);
                assertTrue(details[0], details[0].isEmpty());
            }
        } finally {
            instrumentation.runOnMainSync(activity::finish);
            instrumentation.waitForIdleSync();
            app.store.clearHistory();
        }
    }

    private EditText search(Activity activity) {
        java.util.ArrayList<View> inputs = new java.util.ArrayList<>();
        activity.getWindow().getDecorView().findViewsWithText(inputs, "搜索", View.FIND_VIEWS_WITH_CONTENT_DESCRIPTION);
        return (EditText) inputs.get(0);
    }
    private void awaitTarget(ActivityScenario<MainActivity> scenario, long id, int count, String query) throws Exception {
        String[] state = {"not loaded"};
        try {
            await(() -> {
                scenario.onActivity(activity -> {
                    ListView list = list(activity.getWindow().getDecorView());
                    String input = search(activity).getText().toString();
                    state[0] = "rows=" + list.getCount() + ", query=" + input;
                    if (!input.equals(query) || list.getCount() != count) return;
                    for (int i = 0; i < list.getChildCount(); i++) {
                        if (list.getItemIdAtPosition(list.getFirstVisiblePosition() + i) != id) continue;
                        ViewGroup card = (ViewGroup) list.getChildAt(i);
                        String label = ((TextView) card.getChildAt(1)).getText().toString();
                        int delta = card.getTop() + card.getBottom() - list.getHeight();
                        state[0] += ", label=" + label + ", twiceDelta=" + delta;
                        if (label.startsWith("已定位") && Math.abs(delta) <= 2) state[0] = "";
                    }
                });
                return state[0].isEmpty();
            });
        } catch (AssertionError error) {
            throw new AssertionError("Expected centered ID " + id + ", " + state[0], error);
        }
    }
    private void longPress(String text) throws Exception {
        Rect bounds = awaitText(text);
        long now = android.os.SystemClock.uptimeMillis();
        MotionEvent down = MotionEvent.obtain(now, now, MotionEvent.ACTION_DOWN, bounds.centerX(), bounds.centerY(), 0);
        down.setSource(InputDevice.SOURCE_TOUCHSCREEN);
        try {
            assertTrue(ui.injectInputEvent(down, true));
            Thread.sleep(ViewConfiguration.getLongPressTimeout() + 250L);
            MotionEvent up = MotionEvent.obtain(now, android.os.SystemClock.uptimeMillis(),
                MotionEvent.ACTION_UP, bounds.centerX(), bounds.centerY(), 0);
            up.setSource(InputDevice.SOURCE_TOUCHSCREEN);
            try { assertTrue(ui.injectInputEvent(up, true)); }
            finally { up.recycle(); }
        } finally { down.recycle(); }
    }
    private void awaitEntries(ActivityScenario<MainActivity> scenario, String query, long... ids) throws Exception {
        await(() -> {
            boolean[] ready = {false};
            scenario.onActivity(activity -> {
                ListView view = list(activity.getWindow().getDecorView());
                if (!query.contentEquals(search(activity).getText()) || view.getCount() != ids.length) return;
                for (int i = 0; i < ids.length; i++)
                    if (view.getItemIdAtPosition(i) != ids[i]) return;
                ready[0] = true;
            });
            return ready[0];
        });
    }

    @Test public void directoryMovesCancelSearchAndReturn() throws Exception {
        ClipkeepApp app = (ClipkeepApp)InstrumentationRegistry.getInstrumentation().getTargetContext().getApplicationContext();
        ClipStore store = app.store;
        store.clearHistory();
        long inbox = store.createGroup("Inbox", null);
        long project = store.createGroup("Project", null);
        long other = store.save("atlas notes");
        store.move(store.list("notes", false, 0).get(0), inbox);
        long extra = store.save("other record");
        store.move(store.list("other", false, 0).get(0), project);
        long target = store.save("atlas target");
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            longPress("atlas target");
            click("移动到分组");
            click("取消");
            awaitText("atlas target");
            assertEquals(0, store.list("target", false, 0).get(0).groupId);
            longPress("atlas target");
            click("移动到分组");
            click("Project");
            awaitText("atlas target");
            click("分组");
            awaitEntries(scenario, "", -inbox, -project);
            scenario.onActivity(activity -> search(activity).setText("pro"));
            awaitEntries(scenario, "pro", -project);
            click("Project");
            awaitEntries(scenario, "", -inbox, -project, target, extra);
            Rect title = awaitText("Project");
            Rect card = awaitText("atlas target");
            assertTrue("card must follow the group row", card.top >= title.bottom);
            scenario.onActivity(activity -> {
                ListView view = list(activity.getWindow().getDecorView());
                int first = view.getFirstVisiblePosition();
                assertTrue(view.getChildAt(2 - first).getPaddingLeft() > view.getChildAt(1 - first).getPaddingLeft());
                search(activity).setText("atlas");
            });
            awaitEntries(scenario, "atlas", -inbox, -project, target);
            click("Inbox");
            awaitEntries(scenario, "atlas", -inbox, other, -project);
            click("Project");
            awaitEntries(scenario, "atlas", -inbox, -project, target);
            String filtered = "/grouped /unfav atlas";
            scenario.onActivity(activity -> search(activity).setText("/ungrouped"));
            awaitEntries(scenario, "/ungrouped", -inbox, -project);
            scenario.onActivity(activity -> search(activity).setText(filtered));
            awaitEntries(scenario, filtered, -inbox, -project, target);
            longPress("atlas target");
            click("定位到历史记录");
            awaitTarget(scenario, target, 3, "");
            scenario.recreate();
            awaitTarget(scenario, target, 3, "");
            click("返回搜索结果");
            awaitTarget(scenario, target, 3, filtered);
            awaitEntries(scenario, filtered, -inbox, -project, target);
            scenario.onActivity(activity -> search(activity).setText(""));
            awaitEntries(scenario, "", -inbox, -project, target, extra);
            scenario.onActivity(activity -> search(activity).setText("atlas"));
            awaitEntries(scenario, "atlas", -inbox, -project, target);
            longPress("atlas target");
            click("移动到分组");
            click("Inbox");
            awaitEntries(scenario, "atlas", -inbox, -project);
            awaitText("无匹配记录");
            click("Inbox");
            awaitEntries(scenario, "atlas", -inbox, target, other, -project);
            click("Inbox");
            awaitEntries(scenario, "", -inbox, -project);
            assertEquals(inbox, store.list("target", false, 0).get(0).groupId);
        } finally {
            store.deleteGroup(inbox);
            store.deleteGroup(project);
            store.clearHistory();
        }
    }

    @Test public void returnAfterReceiveStopAndRecreate() throws Exception {
        Instrumentation instrumentation = InstrumentationRegistry.getInstrumentation();
        ClipkeepApp app = (ClipkeepApp)instrumentation.getTargetContext().getApplicationContext();
        app.store.clearHistory();
        for (int i = 0; i < 6; i++) app.store.save("普通记录 " + i);
        long target = app.store.save("查找的记录");
        app.store.toggle(target, true);
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            click("收藏");
            scenario.onActivity(activity -> search(activity).setText("查找"));
            awaitText("查找的记录");
            scenario.onActivity(activity -> {
                ListView list = list(activity.getWindow().getDecorView());
                assertEquals(1, list.getCount());
                list.getOnItemLongClickListener().onItemLongClick(list, list.getChildAt(0), 0, target);
            });
            click("定位到历史记录");
            awaitTarget(scenario, target, 7, "");
            app.store.save("查找的记录（未收藏）");
            scenario.onActivity(activity -> app.notifyChanged(null));
            awaitTarget(scenario, target, 8, "");
            scenario.moveToState(Lifecycle.State.CREATED);
            app.store.save("后台新增");
            scenario.moveToState(Lifecycle.State.RESUMED);
            awaitTarget(scenario, target, 9, "");
            scenario.recreate();
            awaitTarget(scenario, target, 9, "");
            click("返回搜索结果");
            awaitTarget(scenario, target, 1, "查找");
            awaitText("全部");
            assertFalse(visible("返回搜索结果", new Rect()));
            // A reused SQLite row ID must not transfer the highlight to a
            // different record, even if the replacement also matches.
            app.store.delete(target);
            long other = app.store.save("查找替代项");
            app.store.getWritableDatabase().execSQL("UPDATE clips SET _id=?,favorite=1 WHERE _id=?",
                new Object[]{target, other});
            scenario.onActivity(activity -> app.notifyChanged(null));
            awaitText("查找替代项");
            scenario.onActivity(activity -> {
                ListView list = list(activity.getWindow().getDecorView());
                assertEquals(1, list.getCount());
                ViewGroup card = (ViewGroup) list.getChildAt(0);
                assertFalse(((TextView) card.getChildAt(1)).getText().toString().startsWith("已定位"));
            });
        } finally {
            app.store.delete(target);
            app.store.clearHistory();
        }
    }

    @Test public void queuedPreviewDoesNotReappearAfterBackgroundAndReturn() throws Exception {
        Instrumentation instrumentation = InstrumentationRegistry.getInstrumentation();
        Context context = instrumentation.getTargetContext();
        ClipkeepApp app = (ClipkeepApp)context.getApplicationContext();
        ReceiveService.setEnabled(context, false); context.stopService(new Intent(context, ReceiveService.class));
        app.store.clearHistory();
        android.graphics.Bitmap source = android.graphics.Bitmap.createBitmap(4, 4, android.graphics.Bitmap.Config.ARGB_8888);
        ByteArrayOutputStream png = new ByteArrayOutputStream(); source.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, png); source.recycle();
        long id = app.store.saveImage(png.toByteArray());
        Activity activity = instrumentation.startActivitySync(new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        CountDownLatch release = new CountDownLatch(1), blocked = new CountDownLatch(1), stopped = new CountDownLatch(1);
        Application.ActivityLifecycleCallbacks callbacks = new Application.ActivityLifecycleCallbacks() {
            public void onActivityStopped(Activity value) { if (value == activity) stopped.countDown(); }
            public void onActivityCreated(Activity value, android.os.Bundle state) { }
            public void onActivityStarted(Activity value) { }
            public void onActivityResumed(Activity value) { }
            public void onActivityPaused(Activity value) { }
            public void onActivitySaveInstanceState(Activity value, android.os.Bundle state) { }
            public void onActivityDestroyed(Activity value) { }
        };
        app.registerActivityLifecycleCallbacks(callbacks);
        try {
            ListView[] target = new ListView[1];
            instrumentation.runOnMainSync(() -> target[0] = list(activity.getWindow().getDecorView()));
            await(() -> {
                boolean[] ready = {false};
                instrumentation.runOnMainSync(() -> ready[0] = activity.hasWindowFocus() && target[0].getChildAt(0) != null);
                return ready[0];
            });
            app.worker.execute(() -> { blocked.countDown(); try { release.await(10, TimeUnit.SECONDS); } catch (InterruptedException error) { Thread.currentThread().interrupt(); } });
            assertTrue(blocked.await(3, TimeUnit.SECONDS));
            instrumentation.runOnMainSync(() -> target[0].getOnItemLongClickListener().onItemLongClick(target[0], target[0].getChildAt(0), 0, id));
            click("预览");
            // Wait for the click to queue its work before leaving the activity.
            instrumentation.waitForIdleSync();
            assertTrue(app.worker.getQueue().size() > 0);
            try (ParcelFileDescriptor command = ui.executeShellCommand("input keyevent KEYCODE_HOME");
                 InputStream output = new FileInputStream(command.getFileDescriptor())) { while (output.read() != -1) { } }
            assertTrue(stopped.await(3, TimeUnit.SECONDS));
            context.startActivity(new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            await(activity::hasWindowFocus);
            release.countDown(); app.worker.submit(() -> { }).get(5, TimeUnit.SECONDS);
            instrumentation.waitForIdleSync();
            assertFalse(visible("图片预览", new Rect()));
            // A fresh request still works after the stale request was discarded.
            instrumentation.runOnMainSync(() -> target[0].getOnItemLongClickListener().onItemLongClick(target[0], target[0].getChildAt(0), 0, id));
            click("预览");
            awaitText("图片预览");
            click("关闭");
        } finally {
            release.countDown(); app.unregisterActivityLifecycleCallbacks(callbacks);
            instrumentation.runOnMainSync(activity::finish); instrumentation.waitForIdleSync();
            app.worker.submit(() -> { }).get(5, TimeUnit.SECONDS); app.store.delete(id);
        }
    }
}
