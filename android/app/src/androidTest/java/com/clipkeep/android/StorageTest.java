package com.clipkeep.android;

import android.content.Context;
import android.content.ContextWrapper;
import android.database.sqlite.SQLiteDatabase;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.*;
import static org.junit.Assert.*;
import java.io.*;
import java.util.*;

public class StorageTest {
    // ClipkeepApp also opens history.db on its cleanup worker. Never delete
    // or migrate that database while testing a separate SQLiteOpenHelper.
    private final Context fixtures = new ContextWrapper(InstrumentationRegistry.getInstrumentation().getTargetContext()) {
        @Override public File getDatabasePath(String name) { return super.getDatabasePath("storage-test-" + name); }
        @Override public File getFilesDir() { return getDir("storage-tests", MODE_PRIVATE); }
    };
    private Context getContext() { return fixtures; }
    private File database() { return fixtures.getDatabasePath("history.db"); }
    private ClipStore store;
    @Before public void setUp() {
        SQLiteDatabase.deleteDatabase(database());
        store = new ClipStore(fixtures);
        store.collectImages();
    }
    @After public void tearDown() {
        store.close();
        SQLiteDatabase.deleteDatabase(database());
    }
    @Test public void testDeduplicationProtectionAndUnicodeChunks() throws Exception {
        String text = String.join("", Collections.nCopies(30000, "中😀"));
        store.save(text); store.save(text);
        List<ClipStore.Row> rows = store.list("", false, 0);
        assertEquals(1, rows.size()); assertEquals(text, store.text(rows.get(0).id));
        assertEquals(400, rows.get(0).preview.codePointCount(0, rows.get(0).preview.length()));
        store.toggle(rows.get(0).id, true); store.clearHistory(); assertEquals(1, store.list("", false, 0).size());
        store.toggle(rows.get(0).id, true); store.clearHistory(); assertTrue(store.list("", false, 0).isEmpty());
    }
    @Test public void testPaginationSearchAndPairingExclusion() throws Exception {
        for (int i = 0; i < 190; i++) store.save("item " + i);
        List<ClipStore.Row> first = store.list("", false, 0), second = store.list("", false, ClipStore.PAGE_SIZE);
        assertEquals(81, first.size()); assertEquals(81, second.size()); assertEquals(first.get(80).id, second.get(0).id);
        store.save("literal % _ \\"); assertEquals(1, store.list("% _ \\", false, 0).size());
        try { store.save("cklan1://secret"); fail("pairing code stored"); } catch (IOException expected) { }
    }
    @Test public void locateImageAcrossPagesWithEqualTimestamps() throws Exception {
        for (int i = 0; i < 80; i++) store.save("older " + i);
        long image = store.saveImage(png());
        for (int i = 0; i < 80; i++) store.save("newer " + i);
        store.getWritableDatabase().execSQL("UPDATE clips SET updated=123");
        store.toggle(image, true);
        assertEquals(image, store.list("图片", true, 0).get(0).id);
        ClipStore.Page page = store.locate(image);
        assertEquals(40, page.offset);
        assertEquals(ClipStore.PAGE_SIZE + 1, page.rows.size());
        assertEquals("newer 0", page.rows.get(39).preview);
        assertEquals(image, page.rows.get(40).id);
        assertEquals("older 79", page.rows.get(41).preview);
        store.toggle(image, false);
        assertEquals(image, store.locate(image).rows.get(0).id);
        store.delete(image);
        assertThrows(IOException.class, () -> store.locate(image));
    }
    @Test public void returnToFilteredPageAfterInsert() throws Exception {
        long target = store.save("100%_目标");
        store.toggle(target, true);
        for (int i = 0; i < 79; i++) store.toggle(store.save("100%_新 " + i), true);
        store.save("100%_非收藏");
        store.toggle(store.save("100xx"), true);
        ClipStore.Page first = store.locate(target, "100%_", true);
        assertEquals(0, first.offset);
        assertEquals(target, first.rows.get(79).id);
        store.toggle(store.save("100%_收到"), true);
        ClipStore.Page moved = store.locate(target, "100%_", true);
        assertEquals(80, moved.offset);
        assertEquals(target, moved.rows.get(0).id);
        store.toggle(target, true);
        assertThrows(IOException.class, () -> store.locate(target, "100%_", true));
        assertThrows(IOException.class, () -> store.locate(target, "不匹配", false));
        assertEquals(target, store.locate(target, "目标", false).rows.get(0).id);
    }
    @Test public void testDuplicateRowsAreRemovedAndFlagsMerged() throws Exception {
        android.database.sqlite.SQLiteDatabase db = store.getWritableDatabase();
        android.content.ContentValues first = new android.content.ContentValues();
        first.put("content", "legacy duplicate"); first.put("preview", "legacy duplicate"); first.put("hash", "legacy-a");
        first.put("bytes", 16); first.put("favorite", 1); first.put("updated", 10); db.insertOrThrow("clips", null, first);
        android.content.ContentValues second = new android.content.ContentValues();
        second.put("content", "legacy duplicate"); second.put("preview", "legacy duplicate"); second.put("hash", "legacy-b");
        second.put("bytes", 16); second.put("pinned", 1); second.put("updated", 20); db.insertOrThrow("clips", null, second);
        store.save("legacy duplicate");
        List<ClipStore.Row> rows = store.list("", false, 0);
        assertEquals(1, rows.size()); assertTrue(rows.get(0).favorite); assertTrue(rows.get(0).pinned);
    }
    @Test public void testStartupRepairHandlesMaximumTextWithoutLargeCursorWindow() throws Exception {
        // Full 2 MiB texts must remain inside SQLite during the duplicate scan.
        String text = "x".repeat(LanProtocol.MAX_TEXT_BYTES);
        long id = store.save(text);
        android.database.sqlite.SQLiteDatabase db = store.getWritableDatabase();
        db.execSQL("INSERT INTO clips(content,preview,hash,bytes,favorite,pinned,updated,kind) SELECT content,preview,'legacy-long',bytes,1,1,9999999999999,kind FROM clips WHERE _id=?", new Object[]{id});
        long survivor = android.database.DatabaseUtils.longForQuery(db, "SELECT _id FROM clips WHERE hash='legacy-long'", null);
        store.close(); store = new ClipStore(getContext());
        List<ClipStore.Row> rows = store.list("", false, 0);
        assertEquals(1, rows.size()); assertEquals(survivor, rows.get(0).id);
        assertTrue(rows.get(0).favorite && rows.get(0).pinned);
        assertEquals(text, store.text(survivor));
        assertEquals(survivor, store.save(text)); assertEquals(survivor, store.save(text));
        assertEquals(1, store.list("", false, 0).size());
    }
    @Test public void testSaveReturnsFutureDatedSurvivorAndRepairsCanonicalHash() throws Exception {
        android.database.sqlite.SQLiteDatabase db = store.getWritableDatabase();
        db.execSQL("INSERT INTO clips(content,preview,hash,bytes,favorite,pinned,updated,kind) VALUES('same','same','legacy-future',4,1,1,9999999999999,0)");
        long id = android.database.DatabaseUtils.longForQuery(db, "SELECT _id FROM clips WHERE hash='legacy-future'", null);
        assertEquals(id, store.save("same")); assertEquals(id, store.save("same"));
        List<ClipStore.Row> rows = store.list("", false, 0);
        assertEquals(1, rows.size()); assertTrue(rows.get(0).favorite && rows.get(0).pinned);
    }
    @Test public void testImageRepairKeepsSharedFileAndDoesNotMergeTextWithFilename() throws Exception {
        byte[] original = png(); long id = store.saveImage(original); File file = store.imageFile(id);
        android.database.sqlite.SQLiteDatabase db = store.getWritableDatabase();
        db.execSQL("INSERT INTO clips(content,preview,hash,bytes,favorite,pinned,updated,kind) SELECT content,preview,'legacy-image',bytes,1,1,9999999999999,kind FROM clips WHERE _id=?", new Object[]{id});
        store.save(file.getName());
        long survivor = store.saveImage(original);
        assertEquals(2, store.list("", false, 0).size());
        assertArrayEquals(original, store.imageBytes(survivor)); assertTrue(file.exists());
        store.close(); store = new ClipStore(getContext());
        assertEquals(2, store.list("", false, 0).size());
        store.collectImages(); assertTrue(file.exists());
        store.delete(survivor); assertFalse(file.exists());
    }
    @Test public void testSaveMergeFailureRollsBackInsertionAndFlags() throws Exception {
        android.database.sqlite.SQLiteDatabase db = store.getWritableDatabase();
        db.execSQL("INSERT INTO clips(content,preview,hash,bytes,favorite,pinned,updated,kind) VALUES('same','same','legacy-failure',4,1,1,1,0)");
        db.execSQL("CREATE TRIGGER fail_merge BEFORE DELETE ON clips BEGIN SELECT RAISE(ABORT,'simulated failure'); END");
        assertThrows(android.database.sqlite.SQLiteException.class, () -> store.save("same"));
        assertEquals(1, store.list("", false, 0).size());
        assertEquals(1, android.database.DatabaseUtils.longForQuery(db, "SELECT COUNT(*) FROM clips WHERE hash='legacy-failure' AND updated=1 AND favorite=1 AND pinned=1", null));
        db.execSQL("DROP TRIGGER fail_merge"); store.save("same");
        assertEquals(1, store.list("", false, 0).size());
    }
    @Test public void testExactContentAndStartupBatches() throws Exception {
        android.database.sqlite.SQLiteDatabase db = store.getWritableDatabase();
        for (int i=0; i<70; i++) {
            long id = store.save("item " + i);
            db.execSQL("INSERT INTO clips(content,preview,hash,bytes,updated,kind) SELECT content,preview,?,bytes,1,kind FROM clips WHERE _id=?", new Object[]{"legacy-" + i, id});
        }
        String prefix = "x".repeat(400);
        for (String text : new String[]{prefix + "a", prefix + "b", " A ", "a", "A"}) store.save(text);
        store.close(); store = new ClipStore(getContext());
        assertEquals(75, store.list("", false, 0).size());
        store.close(); store = new ClipStore(getContext());
        assertEquals(75, store.list("", false, 0).size());
    }
    private byte[] png() {
        return png(android.graphics.Color.RED);
    }
    private byte[] png(int color) {
        android.graphics.Bitmap bitmap = android.graphics.Bitmap.createBitmap(4, 4, android.graphics.Bitmap.Config.ARGB_8888);
        bitmap.eraseColor(color);
        ByteArrayOutputStream out = new ByteArrayOutputStream(); bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, out); bitmap.recycle();
        return out.toByteArray();
    }
    @Test public void testImageUriCannotReadReplacementAfterRowIdReuse() throws Exception {
        long first = store.saveImage(png());
        android.net.Uri old = ImageProvider.uri(store, first);
        assertEquals(store.imageFile(first), ImageProvider.resolve(store, old));
        store.delete(first);
        assertThrows(FileNotFoundException.class, () -> ImageProvider.resolve(store, old));
        long replacement = store.saveImage(png(android.graphics.Color.BLUE));
        assertEquals(first, replacement); // Reproduce SQLite's reuse of the maximum row ID.
        android.net.Uri current = ImageProvider.uri(store, replacement);
        assertNotEquals(old, current);
        assertThrows(FileNotFoundException.class, () -> ImageProvider.resolve(store, old));
        assertEquals(store.imageFile(replacement), ImageProvider.resolve(store, current));
        android.net.Uri legacy = android.net.Uri.parse("content://" + ImageProvider.AUTHORITY + "/" + first);
        assertThrows(FileNotFoundException.class, () -> ImageProvider.resolve(store, legacy));
    }
    @Test public void testFailedImageSaveIsCleanedOnNextTextSave() throws Exception {
        long kept = store.saveImage(png(android.graphics.Color.BLUE));
        File keptFile = store.imageFile(kept);
        store.toggle(kept, true);
        android.database.sqlite.SQLiteDatabase db = store.getWritableDatabase();
        db.execSQL("CREATE TRIGGER fail_image BEFORE INSERT ON clips WHEN NEW.kind=1 BEGIN SELECT RAISE(ABORT,'simulated failure'); END");
        assertThrows(Exception.class, () -> store.saveImage(png()));
        db.execSQL("DROP TRIGGER fail_image");
        store.save("retry orphan cleanup");
        assertTrue(keptFile.exists());
        File[] files = keptFile.getParentFile().listFiles();
        assertNotNull(files); assertEquals(1, files.length);
    }
    @Test public void testQuotaTrimmingAndDeletingImagesStillRemoveFiles() throws Exception {
        long id = store.saveImage(png()); File file = store.imageFile(id);
        // Exercise the exact quota path without writing 50 MB of fixture images.
        store.getWritableDatabase().execSQL("UPDATE clips SET bytes=? WHERE _id=?", new Object[]{ClipStore.DEFAULT_QUOTA, id});
        store.save("forces image trimming");
        assertFalse(file.exists());
        id = store.saveImage(png()); file = store.imageFile(id);
        store.save("unrelated text"); store.toggle(id, true);
        assertTrue(file.exists());
        store.delete(id); assertFalse(file.exists());
    }
    @Test public void testImagesProviderAndProtection() throws Exception {
        byte[] png = png(); long id = store.saveImage(png);
        assertEquals(id, store.saveImage(png)); assertTrue(store.isImage(id));
        assertEquals(1, store.list("", false, 0).size()); assertTrue(store.list("", false, 0).get(0).image);
        assertArrayEquals(png, store.imageBytes(id));
        assertThrows(IOException.class, () -> store.text(id));
        store.toggle(id, true); store.clearHistory(); assertTrue(store.imageFile(id).exists());
        File file = store.imageFile(id); store.delete(id); assertFalse(file.exists());
        assertThrows(Exception.class, () -> store.saveImage(new byte[]{1,2,3}));
    }
    @Test public void oldDatabasesUpgradeWithGroupsAndKeepImages() throws Exception {
        byte[] original = png();
        for (int version : new int[]{2, 3}) {
            long image = store.saveImage(original);
            File file = store.imageFile(image);
            String imageHash = store.list("图片", false, 0).get(0).hash;
            store.close();
            SQLiteDatabase.deleteDatabase(database());
            android.database.sqlite.SQLiteDatabase db = SQLiteDatabase.openOrCreateDatabase(database(), null);
            db.execSQL("CREATE TABLE clips (_id INTEGER PRIMARY KEY, content TEXT NOT NULL, preview TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, bytes INTEGER NOT NULL, favorite INTEGER NOT NULL DEFAULT 0, pinned INTEGER NOT NULL DEFAULT 0, updated INTEGER NOT NULL, kind INTEGER NOT NULL DEFAULT 0)");
            db.execSQL("CREATE INDEX clips_loose_bytes ON clips(updated,_id,bytes) WHERE favorite=0 AND pinned=0");
            db.execSQL("INSERT INTO clips VALUES(1,'旧文本','旧文本','old',9,1,1,100,0)");
            db.execSQL("INSERT INTO clips VALUES(2,?,'[图片]',?,?,0,0,200,1)", new Object[]{file.getName(), imageHash, original.length});
            db.setVersion(version); db.close();
            store = new ClipStore(getContext());
            assertEquals("旧文本", store.text(1));
            assertTrue(store.list("", true, 0).get(0).pinned);
            assertTrue(store.groups("").isEmpty());
            assertEquals(0, store.list("", false, 0).get(0).groupId);
            assertArrayEquals(original, store.imageBytes(2));
            long folder = store.createGroup("历史图片", store.list("图片", false, 0).get(0));
            store.clearHistory();
            store.close(); store = new ClipStore(getContext());
            assertEquals(4, store.getReadableDatabase().getVersion());
            assertEquals(folder, store.list("图片", false, 0, folder).get(0).groupId);
            assertArrayEquals(original, store.imageBytes(2));
            assertEquals(2, store.saveImage(original));
            store.deleteGroup(folder);
            assertArrayEquals(original, store.imageBytes(2));
            assertEquals(0, store.list("图片", false, 0).get(0).groupId);
            store.clearHistory();
            assertFalse(file.exists());
        }
    }
    @Test public void groupMovesSearchAndCleanup() throws Exception {
        long first = store.createGroup("  Inbox  ", null);
        long second = store.createGroup("项目_%", null);
        assertEquals(1, store.groups("_%").size());
        assertEquals("Inbox", store.groups("INb").get(0).name);
        assertThrows(IOException.class, () -> store.renameGroup(second, "inbox"));
        assertThrows(IOException.class, () -> store.createGroup(" ", null));
        assertThrows(IOException.class, () -> store.createGroup("cklan1://example", null));
        store.renameGroup(second, "项目");
        long id = store.save("100%_目标");
        ClipStore.Row clip = store.list("", false, 0).get(0);
        store.move(clip, first);
        assertEquals(id, store.save("100%_目标"));
        store.save("100%_其他");
        assertEquals(1, store.list("%_", false, 0, first).size());
        assertEquals(2, store.list("%_", false, 0).size());
        store.move(clip, second);
        assertTrue(store.list("", false, 0, first).isEmpty());
        assertEquals(1, store.groups("项目").get(0).count);
        assertEquals("项目", store.list("目标", false, 0).get(0).groupName);
        long image = store.saveImage(png());
        store.move(store.list("图片", false, 0).get(0), second);
        store.getWritableDatabase().execSQL("UPDATE clips SET bytes=? WHERE group_id IS NOT NULL", new Object[]{ClipStore.DEFAULT_QUOTA});
        store.save("ordinary");
        assertEquals(4, store.list("", false, 0).size());
        store.clearHistory();
        assertEquals(2, store.list("", false, 0).size());
        assertTrue(store.imageFile(image).isFile());
        assertEquals("100%_目标", store.text(id));
        store.move(clip, 0);
        store.clearHistory();
        assertEquals(1, store.list("", false, 0).size());
        store.deleteGroup(second);
        assertThrows(IOException.class, () -> store.move(store.list("", false, 0).get(0), second));
        assertTrue(store.imageFile(image).isFile());
        assertEquals(0, store.list("", false, 0).get(0).groupId);
    }
    private void assertMatches(String query, long... expected) {
        List<ClipStore.Row> rows = store.list(query, false, 0);
        assertEquals(query, expected.length, rows.size());
        for (int i = 0; i < expected.length; i++) assertEquals(query, expected[i], rows.get(i).id);
    }
    @Test public void statusFiltersIntersectScopesKeywordsAndEscapes() throws Exception {
        long folder = store.createGroup("/grouped", null);
        long a = store.save("车票 上海");
        long b = store.save("车票 北京");
        long c = store.save("车票 广州");
        long d = store.save("车票 深圳 /grouped");
        long other = store.save("酒店 /unfav");
        store.move(store.list("上海", false, 0).get(0), folder);
        store.move(store.list("北京", false, 0).get(0), folder);
        store.toggle(a, true);
        store.toggle(c, true);
        store.toggle(d, false);
        store.getWritableDatabase().execSQL("UPDATE clips SET updated=123");
        assertMatches("/fav", c, a);
        assertMatches("/unfav", d, other, b);
        assertMatches("/grouped", b, a);
        assertMatches("/ungrouped", d, other, c);
        assertMatches("/grouped /fav 车票", a);
        assertMatches("/unfav /grouped 车票", b);
        assertMatches("/fav /ungrouped 车票", c);
        assertMatches("/ungrouped /unfav 车票", d);
        assertMatches(" /STAR /favorite /group　车票", a);
        assertMatches("/ungroup /UNFAVORITE /unfav 车票", d);
        assertMatches("/unfav //grouped", d);
        assertMatches("//unfav", other);
        assertMatches("酒店 /unfav", other);
        assertMatches("/fav /unfav");
        assertMatches("/ungrouped /group");
        assertMatches("/grouped /fav 北京");
        assertTrue(store.list("/unfav", true, 0).isEmpty());
        assertTrue(store.list("/ungrouped", false, 0, folder).isEmpty());
        assertEquals(b, store.list("/unfav", false, 0, folder).get(0).id);
        assertEquals(1, store.groups("/grouped").size());
        assertMatches("", d, other, c, b, a);
        assertEquals(2, store.groups("").get(0).count);
        assertTrue(store.list("", false, 0).get(0).pinned);
        long image = store.saveImage(png());
        assertMatches("/unfav /ungrouped 图片", image);
    }
    @Test public void returnToGroupAfterInsertAndRejectStaleMoves() throws Exception {
        long folder = store.createGroup("Project", null);
        long target = store.save("100%_目标");
        ClipStore.Row clip = store.list("", false, 0).get(0);
        store.move(clip, folder);
        store.save("100%_其他");
        for (int i = 0; i < ClipStore.PAGE_SIZE; i++) {
            String text = "100%_新 " + i + "!";
            store.save(text);
            store.move(store.list(text, false, 0).get(0), folder);
        }
        store.getWritableDatabase().execSQL("UPDATE clips SET updated=123");
        ClipStore.Page page = store.locate(target, "%_", false, folder);
        assertEquals(80, page.offset);
        assertEquals(target, page.rows.get(0).id);
        assertEquals(1, page.rows.size());
        String query = "/grouped /unfav 100%_";
        store.save("100xx");
        store.toggle(store.save("100%_收藏"), true);
        store.move(store.list("收藏", false, 0).get(0), folder);
        store.move(store.list("100xx", false, 0).get(0), folder);
        List<ClipStore.Row> first = store.list(query, false, 0);
        List<ClipStore.Row> second = store.list(query, false, ClipStore.PAGE_SIZE);
        assertEquals(81, first.size());
        assertEquals(target, first.get(80).id);
        assertEquals(1, second.size());
        assertEquals(target, second.get(0).id);
        assertEquals(80, store.locate(target, query, false, folder).offset);
        assertTrue(store.list(query, false, 160).isEmpty());
        store.move(clip, 0);
        assertThrows(IOException.class, () -> store.locate(target, query, false));
        assertThrows(IOException.class, () -> store.locate(target, "%_", false, folder));
        store.delete(target);
        store.getWritableDatabase().execSQL("INSERT INTO clips(_id,content,preview,hash,bytes,updated) VALUES(?,'new','new','new',3,1)", new Object[]{target});
        assertThrows(IOException.class, () -> store.move(clip, folder));
        assertThrows(IOException.class, () -> store.createGroup("stale", clip));
        assertTrue(store.groups("stale").isEmpty());
        assertEquals(0, store.list("new", false, 0).get(0).groupId);
    }
    @Test public void testMigrationKeepsTextAndFlags() throws Exception {
        store.close(); SQLiteDatabase.deleteDatabase(database());
        android.database.sqlite.SQLiteDatabase db = SQLiteDatabase.openOrCreateDatabase(database(), null);
        db.execSQL("CREATE TABLE clips (_id INTEGER PRIMARY KEY, content TEXT NOT NULL, preview TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, bytes INTEGER NOT NULL, favorite INTEGER NOT NULL DEFAULT 0, pinned INTEGER NOT NULL DEFAULT 0, updated INTEGER NOT NULL)");
        db.execSQL("INSERT INTO clips VALUES(1,'旧文本','旧文本','legacy',9,1,1,1)"); db.setVersion(1); db.close();
        store = new ClipStore(getContext()); assertEquals("旧文本", store.text(1));
        assertFalse(store.isImage(1)); assertTrue(store.list("", true, 0).get(0).pinned);
        assertTrue(store.isImage(store.saveImage(png())));
    }
    @Test public void testDiscoveryNonceAndNoKeyLeak() throws Exception {
        java.net.DatagramSocket server = new java.net.DatagramSocket(0, java.net.InetAddress.getByName("127.0.0.1"));
        Thread responder = new Thread(() -> Discovery.respond(server, "test-device")); responder.start();
        try (java.net.DatagramSocket client = new java.net.DatagramSocket()) {
            client.setSoTimeout(1500);
            byte[] query = "CKD1? 0123456789abcdef0123456789abcdef".getBytes();
            client.send(new java.net.DatagramPacket(query, query.length, java.net.InetAddress.getByName("127.0.0.1"), server.getLocalPort()));
            byte[] bytes = new byte[1024]; java.net.DatagramPacket reply = new java.net.DatagramPacket(bytes, bytes.length); client.receive(reply);
            org.json.JSONObject json = new org.json.JSONObject(new String(bytes,0,reply.getLength()));
            assertEquals("0123456789abcdef0123456789abcdef", json.getString("nonce"));
            assertFalse(json.has("key")); assertFalse(json.has("code"));
        } finally { server.close(); responder.join(2000); }
    }
    @Test public void testReceiverImageAckAndRejectInvalidImage() throws Exception {
        byte[] key = LanProtocol.newKey();
        try (LanReceiver receiver = new LanReceiver(getContext(), key, store, new LanReceiver.Listener() {
            public void received(long id) { }
            public void failed(Exception error) { }
        })) {
            try (java.net.Socket socket = new java.net.Socket("127.0.0.1", LanProtocol.PORT)) {
                socket.setSoTimeout(3000);
                LanProtocol.writePayload(socket.getOutputStream(), key, 0x434b4931, png());
                LanProtocol.verifyAck(socket.getInputStream(), key);
            }
            assertEquals(1, store.list("", false, 0).size());
            try (java.net.Socket socket = new java.net.Socket("127.0.0.1", LanProtocol.PORT)) {
                socket.setSoTimeout(3000);
                LanProtocol.writePayload(socket.getOutputStream(), key, 0x434b4931, new byte[]{1,2,3});
                assertThrows(IOException.class, () -> LanProtocol.verifyAck(socket.getInputStream(), key));
            }
            assertEquals(1, store.list("", false, 0).size());
        }
    }
    @Test public void testAuthenticatedProbeNeverChangesHistoryOrPairing() throws Exception {
        byte[] key = LanProtocol.newKey(); long id = store.save("keep existing");
        String peers = LanSettings.peers(getContext()).toString();
        java.util.concurrent.atomic.AtomicInteger changes = new java.util.concurrent.atomic.AtomicInteger();
        try (LanReceiver receiver = new LanReceiver(getContext(), key, store, new LanReceiver.Listener() {
            public void received(long saved) { changes.incrementAndGet(); }
            public void failed(Exception error) { }
        })) {
            Transfer.probe(LanProtocol.parseCode("cklan1://127.0.0.1:45788/" + Base64.getUrlEncoder().withoutPadding().encodeToString(key)));
            assertEquals(0, changes.get()); assertEquals(1, store.list("", false, 0).size());
            assertEquals(id, store.list("", false, 0).get(0).id);
            assertEquals(peers, LanSettings.peers(getContext()).toString());
        }
    }
    @Test public void testDeviceCryptoProvider() throws Exception {
        ByteArrayOutputStream frame = new ByteArrayOutputStream(); byte[] key = LanProtocol.newKey();
        LanProtocol.writeText(frame, key, "Android 设备加密测试");
        assertEquals("Android 设备加密测试", LanProtocol.readText(new ByteArrayInputStream(frame.toByteArray()), key));
    }
    @Test public void testCapabilityNegotiationAndChunkedTextTransfer() throws Exception {
        byte[] key = LanProtocol.newKey();
        LanProtocol.Peer peer = LanProtocol.parseCode("cklan1://127.0.0.1:45788/" + Base64.getUrlEncoder().withoutPadding().encodeToString(key));
        byte[] text = new byte[700000]; for (int i = 0; i < text.length; i++) text[i] = (byte)('a' + (i % 23));
        try (LanReceiver receiver = new LanReceiver(getContext(), key, store, new LanReceiver.Listener() { public void received(long id) { } public void failed(Exception error) { } })) {
            assertTrue(Transfer.supportsChunked(peer));
            Transfer.sendChunked(peer, new byte[]{'C','K','L','1'}, text);
            assertEquals(new String(text, java.nio.charset.StandardCharsets.UTF_8), store.text(store.list("", false, 0).get(0).id));
        }
    }    @Test public void testPartialChunksAndMalformedUtf8NeverCommit() throws Exception {
        byte[] key = LanProtocol.newKey(), id = new byte[16];
        try (LanReceiver receiver = new LanReceiver(getContext(), key, store, new LanReceiver.Listener() { public void received(long saved) { } public void failed(Exception error) { } })) {
            try (java.net.Socket socket = new java.net.Socket("127.0.0.1", LanProtocol.PORT)) {
                LanProtocol.writeChunk(socket.getOutputStream(), key, id, new byte[]{'C','K','L','1'}, 0, 2, LanProtocol.CHUNK_BYTES + 1, new byte[LanProtocol.CHUNK_BYTES]);
                socket.shutdownOutput(); socket.setSoTimeout(3000);
                assertEquals(-1, socket.getInputStream().read());
            }
            assertTrue(store.list("", false, 0).isEmpty());
            try (java.net.Socket socket = new java.net.Socket("127.0.0.1", LanProtocol.PORT)) {
                LanProtocol.writeChunk(socket.getOutputStream(), key, id, new byte[]{'C','K','L','1'}, 0, 1, 1, new byte[]{(byte)0xff});
                socket.setSoTimeout(3000); assertEquals(-1, socket.getInputStream().read());
            }
            assertTrue(store.list("", false, 0).isEmpty());
        }
    }
    @Test public void testCancelClosesPendingAckWithoutRetry() throws Exception {
        byte[] key = LanProtocol.newKey();
        LanProtocol.Peer peer = LanProtocol.parseCode("cklan1://127.0.0.1:45788/" + Base64.getUrlEncoder().withoutPadding().encodeToString(key));
        long clip = store.save("cancel pending ACK");
        Transfer.Control control = new Transfer.Control();
        java.util.concurrent.ExecutorService worker = java.util.concurrent.Executors.newSingleThreadExecutor();
        try (java.net.ServerSocket server = new java.net.ServerSocket(LanProtocol.PORT)) {
            server.setSoTimeout(3000);
            java.util.concurrent.Future<?> send = worker.submit(() -> {
                try { Transfer.clip(store, clip, peer, control); fail("cancelled send succeeded"); }
                catch (Exception error) { assertTrue(error.getMessage().contains("取消")); }
            });
            try (java.net.Socket socket = server.accept()) {
                socket.setSoTimeout(3000); assertEquals("cancel pending ACK", LanProtocol.readText(socket.getInputStream(), key));
                control.cancel(); send.get(3, java.util.concurrent.TimeUnit.SECONDS);
                assertEquals(-1, socket.getInputStream().read());
                server.setSoTimeout(500); assertThrows(java.net.SocketTimeoutException.class, server::accept);
            }
        } finally { worker.shutdownNow(); }
    }

}
