package com.clipkeep.android;

import android.content.*;
import android.database.Cursor;
import android.database.sqlite.*;
import java.io.*;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

final class ClipStore extends SQLiteOpenHelper {
    static final int PAGE_SIZE = 80;
    static final long DEFAULT_QUOTA = 50L * 1024 * 1024;
    private static final String LOOSE = "favorite=0 AND pinned=0 AND group_id IS NULL";
    interface Entry { }
    static final class Group implements Entry {
        final long id;
        final String name;
        final int count;
        Group(Cursor c) { id = c.getLong(0); name = c.getString(1); count = c.getInt(2); }
    }
    static final class Row implements Entry {
        final long id, updated, bytes, groupId;
        final String preview, hash, groupName;
        final boolean favorite, pinned, image;
        Row(Cursor c) {
            id = c.getLong(0); preview = c.getString(1); updated = c.getLong(2);
            bytes = c.getLong(3); favorite = c.getInt(4) != 0; pinned = c.getInt(5) != 0; image = c.getInt(6) != 0;
            hash = c.getString(7); groupId = c.getLong(8); groupName = c.getString(9);
        }
    }
    private final File images;
    private boolean imagesDirty = true;
    ClipStore(Context context) { super(context, "history.db", null, 4); images = new File(context.getFilesDir(), "images"); setWriteAheadLoggingEnabled(true); }
    @Override public void onConfigure(SQLiteDatabase db) {
        db.setForeignKeyConstraintsEnabled(true);
        db.execSQL("PRAGMA cache_size=-2048");
        db.execSQL("PRAGMA temp_store=FILE");
        // Android's connection pool owns WAL and statement-cache configuration.
        db.setMaxSqlCacheSize(8);
    }
    @Override public void onOpen(SQLiteDatabase db) {
        super.onOpen(db);
        // Additive indexes also accelerate existing installations without changing row identities.
        db.execSQL("CREATE INDEX IF NOT EXISTS clips_image_file ON clips(content) WHERE kind=1");
        db.execSQL("CREATE INDEX IF NOT EXISTS clips_favorites_order ON clips(pinned DESC,updated DESC,_id DESC) WHERE favorite=1");
        deduplicate(db);
    }
    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE clips (_id INTEGER PRIMARY KEY, content TEXT NOT NULL, preview TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, bytes INTEGER NOT NULL, favorite INTEGER NOT NULL DEFAULT 0, pinned INTEGER NOT NULL DEFAULT 0, updated INTEGER NOT NULL, kind INTEGER NOT NULL DEFAULT 0)");
        db.execSQL("CREATE INDEX clips_order ON clips(pinned DESC, updated DESC, _id DESC)");
        addGroups(db);
    }
    private static void addGroups(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE clip_groups (_id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL COLLATE NOCASE UNIQUE)");
        db.execSQL("ALTER TABLE clips ADD COLUMN group_id INTEGER REFERENCES clip_groups(_id) ON DELETE SET NULL");
        db.execSQL("CREATE INDEX clips_group_order ON clips(group_id,pinned DESC,updated DESC,_id DESC)");
        db.execSQL("DROP INDEX IF EXISTS clips_loose");
        db.execSQL("DROP INDEX IF EXISTS clips_loose_bytes");
        db.execSQL("CREATE INDEX clips_loose_bytes ON clips(updated,_id,bytes) WHERE " + LOOSE);
    }
    @Override public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        if (oldVersion < 1 || oldVersion > 3 || newVersion != 4) throw new IllegalStateException("不支持的数据库版本");
        if (oldVersion == 1) db.execSQL("ALTER TABLE clips ADD COLUMN kind INTEGER NOT NULL DEFAULT 0");
        addGroups(db);
        // onOpen repairs duplicate rows after all schema changes have committed.
    }
    synchronized long save(String text) throws IOException, GeneralSecurityException {
        if (text == null || text.trim().isEmpty()) throw new IOException("没有可保存的文本");
        if (text.contains(LanProtocol.PREFIX)) throw new IOException("配对码包含密钥，不会保存到历史");
        if (text.length() > LanProtocol.MAX_TEXT_BYTES) throw new IOException("文本超过 2 MB");
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        if (bytes.length > LanProtocol.MAX_TEXT_BYTES) throw new IOException("文本超过 2 MB");
        String hash = Base64.getEncoder().encodeToString(MessageDigest.getInstance("SHA-256").digest(bytes));
        int end = text.offsetByCodePoints(0, Math.min(400, text.codePointCount(0, text.length())));
        SQLiteDatabase db = getWritableDatabase();
        db.beginTransaction();
        try {
            ContentValues values = new ContentValues();
            values.put("content", text); values.put("preview", text.substring(0, end));
            values.put("hash", hash); values.put("bytes", bytes.length); values.put("updated", System.currentTimeMillis());
            if (db.insertWithOnConflict("clips", null, values, SQLiteDatabase.CONFLICT_IGNORE) == -1) {
                ContentValues stamp = new ContentValues(); stamp.put("updated", System.currentTimeMillis());
                db.update("clips", stamp, "hash=?", new String[]{hash});
            }
            long survivor = mergeEqual(db, idForHash(hash));
            ContentValues canonical = new ContentValues(); canonical.put("hash", hash);
            db.update("clips", canonical, "_id=?", new String[]{Long.toString(survivor)});
            imagesDirty |= trim(db);
            db.setTransactionSuccessful();
        } finally { db.endTransaction(); }
        collectImagesIfNeeded();
        return idForHash(hash);
    }
    private boolean trim(SQLiteDatabase db) {
        boolean removedImages = false;
        long total = DatabaseUtilsCompat.longQuery(db, "SELECT COALESCE(SUM(bytes),0) FROM clips INDEXED BY clips_loose_bytes WHERE " + LOOSE);
        // Bounded ID batches, never full text bodies.
        while (total > DEFAULT_QUOTA) {
            ArrayList<long[]> batch = new ArrayList<>(64);
            try (Cursor c = db.rawQuery("SELECT _id,bytes,kind FROM clips WHERE " + LOOSE + " ORDER BY updated,_id LIMIT 64", null)) {
                while (c.moveToNext() && total > DEFAULT_QUOTA) {
                    batch.add(new long[]{c.getLong(0), c.getLong(1)}); total -= c.getLong(1);
                    removedImages |= c.getInt(2) == 1;
                }
            }
            if (batch.isEmpty()) break;
            for (long[] row : batch) db.delete("clips", "_id=?", new String[]{Long.toString(row[0])});
        }
        return removedImages;
    }
    synchronized List<Group> groups(String query) {
        ArrayList<Group> result = new ArrayList<>();
        try (Cursor c = getReadableDatabase().rawQuery(
                "SELECT g._id,g.name,(SELECT COUNT(*) FROM clips WHERE group_id=g._id) FROM clip_groups g "
                + "WHERE instr(lower(g.name),lower(?))>0 ORDER BY g.name", new String[]{query})) {
            while (c.moveToNext()) result.add(new Group(c));
        }
        return result;
    }
    private static ContentValues groupValues(String raw) throws IOException {
        String name = raw.trim();
        if (name.isEmpty() || name.length() > 60 || name.indexOf('\n') >= 0 || name.indexOf('\r') >= 0)
            throw new IOException("请输入 1 至 60 个字符的单行分组名");
        if (name.contains(LanProtocol.PREFIX)) throw new IOException("不能用配对码作为分组名");
        ContentValues values = new ContentValues();
        values.put("name", name);
        return values;
    }
    synchronized long createGroup(String name, Row clip) throws IOException {
        SQLiteDatabase db = getWritableDatabase();
        db.beginTransaction();
        try {
            long id;
            try { id = db.insertOrThrow("clip_groups", null, groupValues(name)); }
            catch (SQLiteConstraintException error) { throw new IOException("已有同名分组", error); }
            if (clip != null) move(clip, id);
            db.setTransactionSuccessful();
            return id;
        } finally { db.endTransaction(); }
    }
    synchronized void renameGroup(long id, String name) throws IOException {
        try {
            if (getWritableDatabase().update("clip_groups", groupValues(name), "_id=?", new String[]{Long.toString(id)}) != 1)
                throw new IOException("分组已删除");
        } catch (SQLiteConstraintException error) { throw new IOException("已有同名分组", error); }
    }
    synchronized void deleteGroup(long id) {
        // The foreign key clears membership only. Do not trim the released clips here.
        getWritableDatabase().delete("clip_groups", "_id=?", new String[]{Long.toString(id)});
    }
    synchronized void move(Row clip, long groupId) throws IOException {
        ContentValues values = new ContentValues();
        if (groupId == 0) values.putNull("group_id");
        else values.put("group_id", groupId);
        try {
            if (getWritableDatabase().update("clips", values, "_id=? AND hash=?",
                    new String[]{Long.toString(clip.id), clip.hash}) != 1)
                throw new IOException("原记录已变化，请重新选择");
        } catch (SQLiteConstraintException error) { throw new IOException("分组已删除，请重新选择", error); }
    }
    static final class Page {
        final int offset;
        final List<Row> rows;
        Page(int offset, List<Row> rows) { this.offset = offset; this.rows = rows; }
    }

    // Keep the rank and page under the same lock as writes. Compare the indexed
    // sort keys, including the ID tie-break, without loading preceding previews.
    synchronized Page locate(long id) throws IOException {
        return locate(id, "", false);
    }
    synchronized Page locate(long id, String query, boolean favorites) throws IOException {
        return locate(id, query, favorites, 0);
    }
    synchronized Page locate(long id, String query, boolean favorites, long groupId) throws IOException {
        ArrayList<String> args = new ArrayList<>();
        String where = filter(query, favorites, groupId, args);
        args.add(Long.toString(id));
        int position;
        try (Cursor c = getReadableDatabase().rawQuery(
                "SELECT (SELECT COUNT(*) FROM clips b WHERE (b.pinned,b.updated,b._id) > (a.pinned,a.updated,a._id) AND " + where
                + ") FROM clips a WHERE a._id=?", args.toArray(new String[0]))) {
            if (!c.moveToFirst()) throw new IOException("这条记录已不存在");
            position = c.getInt(0);
        }
        // Return to the original filter's current page, even if another
        // matching row arrived and pushed the target across a page boundary.
        int offset = query.isEmpty() && !favorites && groupId == 0 ? Math.max(0, position - PAGE_SIZE / 2)
            : position / PAGE_SIZE * PAGE_SIZE;
        List<Row> rows = list(query, favorites, offset, groupId);
        int index = position - offset;
        if (index >= rows.size() || rows.get(index).id != id) throw new IOException("原记录已不在当前结果中");
        return new Page(offset, rows);
    }

    private static boolean separator(char c) {
        return Character.isWhitespace(c) || Character.isSpaceChar(c) || c == '\u0085';
    }
    // Read whole commands only at the start. The rest stays one literal Android search term.
    private static String keyword(String query, Set<String> filters) {
        int start = 0;
        commands: while (start < query.length()) {
            while (start < query.length() && separator(query.charAt(start))) start++;
            if (query.startsWith("//", start)) return query.substring(start + 1);
            if (!query.startsWith("/", start)) break;
            int end = start + 1;
            while (end < query.length() && !separator(query.charAt(end))) end++;
            switch (query.substring(start, end).toLowerCase(Locale.ROOT)) {
                case "/fav": case "/star": case "/favorite": filters.add("favorite=1"); break;
                case "/unfav": case "/unfavorite": filters.add("favorite=0"); break;
                case "/grouped": case "/group": filters.add("group_id IS NOT NULL"); break;
                case "/ungrouped": case "/ungroup": filters.add("group_id IS NULL"); break;
                default: break commands;
            }
            start = end;
        }
        return filters.isEmpty() ? query : query.substring(start);
    }
    private static String filter(String query, boolean favorites, long groupId, List<String> args) {
        Set<String> filters = new LinkedHashSet<>();
        String term = keyword(query, filters);
        if (favorites) filters.add("favorite=1");
        if (groupId > 0) {
            filters.add("group_id=?");
            args.add(Long.toString(groupId));
        }
        if (!term.isEmpty()) {
            filters.add("(content LIKE ? ESCAPE '\\' OR (kind=1 AND preview LIKE ? ESCAPE '\\'))");
            String pattern = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%";
            args.add(pattern); args.add(pattern);
        }
        return filters.isEmpty() ? "1=1" : String.join(" AND ", filters);
    }
    synchronized List<Row> list(String query, boolean favorites, int offset) {
        return list(query, favorites, offset, 0);
    }
    synchronized List<Row> list(String query, boolean favorites, int offset, long groupId) {
        ArrayList<String> args = new ArrayList<>();
        String where = filter(query, favorites, groupId, args);
        ArrayList<Row> rows = new ArrayList<>(PAGE_SIZE + 1);
        try (Cursor c = getReadableDatabase().rawQuery("SELECT _id,preview,updated,bytes,favorite,pinned,kind,hash,group_id,"
            + "(SELECT name FROM clip_groups WHERE _id=clips.group_id) FROM clips WHERE " + where
            + " ORDER BY pinned DESC,updated DESC,_id DESC LIMIT " + (PAGE_SIZE + 1) + " OFFSET " + Math.max(0, offset), args.toArray(new String[0]))) {
            while (c.moveToNext()) rows.add(new Row(c));
        }
        return rows;
    }
    synchronized String text(long id) throws IOException {
        if (isImage(id)) throw new IOException("此条目为图片");
        // Keep every CursorWindow small even for the maximum 2 MB text.
        StringBuilder result = new StringBuilder();
        int start = 1;
        while (true) {
            String part;
            try (Cursor c = getReadableDatabase().rawQuery("SELECT substr(content,?,16384) FROM clips WHERE _id=?",
                new String[]{Integer.toString(start), Long.toString(id)})) {
                if (!c.moveToFirst()) throw new IOException("条目已删除");
                part = c.getString(0);
            }
            result.append(part);
            int count = part.codePointCount(0, part.length());
            if (count < 16384) return result.toString();
            start += count;
        }
    }
    synchronized void toggle(long id, boolean favorite) {
        String column = favorite ? "favorite" : "pinned";
        SQLiteDatabase db = getWritableDatabase();
        db.beginTransaction();
        try {
            db.execSQL("UPDATE clips SET " + column + "=1-" + column + " WHERE _id=?", new Object[]{id});
            imagesDirty |= trim(db); db.setTransactionSuccessful();
        } finally { db.endTransaction(); }
        collectImagesIfNeeded();
    }
    synchronized void delete(long id) {
        SQLiteDatabase db = getWritableDatabase();
        try (Cursor c = db.rawQuery("SELECT kind FROM clips WHERE _id=?", new String[]{Long.toString(id)})) {
            if (c.moveToFirst()) imagesDirty |= c.getInt(0) == 1;
        }
        db.delete("clips", "_id=?", new String[]{Long.toString(id)});
        collectImagesIfNeeded();
    }
    synchronized void clearHistory() { getWritableDatabase().delete("clips", LOOSE, null); collectImages(); }

    private long idForHash(String hash) throws IOException {
        try (Cursor c = getReadableDatabase().rawQuery("SELECT _id FROM clips WHERE hash=?", new String[]{hash})) {
            if (!c.moveToFirst()) throw new IOException("保存后未找到记录");
            return c.getLong(0);
        }
    }
    synchronized boolean isImage(long id) throws IOException {
        try (Cursor c = getReadableDatabase().rawQuery("SELECT kind FROM clips WHERE _id=?", new String[]{Long.toString(id)})) {
            if (!c.moveToFirst()) throw new IOException("条目已删除"); return c.getInt(0) == 1;
        }
    }
    synchronized File imageFile(long id) throws IOException {
        try (Cursor c = getReadableDatabase().rawQuery("SELECT content FROM clips WHERE _id=? AND kind=1", new String[]{Long.toString(id)})) {
            if (!c.moveToFirst()) throw new IOException("图片已删除");
            String name = c.getString(0);
            if (!name.matches("[a-f0-9]{64}\\.png")) throw new IOException("图片路径无效");
            File file = new File(images, name);
            if (!file.isFile()) throw new IOException("图片文件不存在");
            return file;
        }
    }
    synchronized byte[] imageBytes(long id) throws IOException {
        try (InputStream input = new FileInputStream(imageFile(id))) { return Images.read(input); }
    }
    synchronized long saveImage(byte[] png) throws Exception {
        try {
            return saveImageInternal(png);
        } catch (Exception error) {
            // A failed DB commit can leave a fully written file. Retry cleanup on the next operation.
            imagesDirty = true;
            throw error;
        }
    }
    private long saveImageInternal(byte[] png) throws Exception {
        Images.validate(png);
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(png);
        StringBuilder hex = new StringBuilder(); for (byte value : digest) hex.append(String.format(Locale.ROOT, "%02x", value & 255));
        String hash = "image:" + hex, name = hex + ".png";
        if (!images.isDirectory() && !images.mkdirs()) throw new IOException("无法创建图片目录");
        File destination = new File(images, name);
        if (!destination.exists()) {
            File temporary = File.createTempFile("import-", ".tmp", images);
            try {
                try (FileOutputStream output = new FileOutputStream(temporary)) { output.write(png); output.getFD().sync(); }
                Files.move(temporary.toPath(), destination.toPath(), StandardCopyOption.REPLACE_EXISTING);
            } finally { if (temporary.exists() && !temporary.delete()) temporary.deleteOnExit(); }
        }
        SQLiteDatabase db = getWritableDatabase(); db.beginTransaction();
        try {
            ContentValues values = new ContentValues(); values.put("content", name); values.put("preview", "[图片]");
            values.put("hash", hash); values.put("bytes", png.length); values.put("kind", 1); values.put("updated", System.currentTimeMillis());
            if (db.insertWithOnConflict("clips", null, values, SQLiteDatabase.CONFLICT_IGNORE) == -1) {
                ContentValues stamp = new ContentValues(); stamp.put("updated", System.currentTimeMillis());
                db.update("clips", stamp, "hash=?", new String[]{hash});
            }
            long survivor = mergeEqual(db, idForHash(hash));
            ContentValues canonical = new ContentValues(); canonical.put("hash", hash);
            db.update("clips", canonical, "_id=?", new String[]{Long.toString(survivor)});
            imagesDirty |= trim(db); db.setTransactionSuccessful();
        } finally { db.endTransaction(); }
        collectImagesIfNeeded(); return idForHash(hash);
    }
    private void collectImagesIfNeeded() { if (imagesDirty) collectImages(); }
    synchronized void collectImages() {
        // Iterate directory entries without retaining every filename in memory.
        imagesDirty = true;
        if (!images.isDirectory()) {
            if (Files.notExists(images.toPath())) imagesDirty = false;
            return;
        }
        try (DirectoryStream<Path> files = Files.newDirectoryStream(images.toPath())) {
            for (Path file : files) {
                String name = file.getFileName().toString();
                try (Cursor c = getReadableDatabase().rawQuery("SELECT 1 FROM clips WHERE kind=1 AND content=? LIMIT 1", new String[]{name})) {
                    if (!c.moveToFirst()) Files.deleteIfExists(file);
                }
            }
            imagesDirty = false;
        } catch (IOException ignored) { imagesDirty = true; /* Retry during the next storage operation. */ }
    }

    /** Compare content in SQLite; never materialize large duplicate texts in CursorWindow. */
    private long mergeEqual(SQLiteDatabase db, long representative) {
        String equal = "kind=(SELECT kind FROM clips WHERE _id=?) AND content=(SELECT content FROM clips WHERE _id=?)";
        long survivor;
        try (Cursor cursor = db.rawQuery("SELECT _id FROM clips WHERE " + equal + " ORDER BY updated DESC,_id DESC LIMIT 2",
                new String[]{Long.toString(representative), Long.toString(representative)})) {
            if (!cursor.moveToFirst()) throw new SQLiteException("未找到去重记录");
            survivor = cursor.getLong(0);
            if (!cursor.moveToNext()) return survivor;
        }
        db.execSQL("UPDATE clips SET favorite=(SELECT MAX(favorite) FROM clips WHERE " + equal + "),"
            + "pinned=(SELECT MAX(pinned) FROM clips WHERE " + equal + "),"
            + "group_id=(SELECT group_id FROM clips WHERE " + equal + " AND group_id IS NOT NULL ORDER BY updated DESC,_id DESC LIMIT 1) "
            + "WHERE _id=?",
            new Object[]{representative, representative, representative, representative, representative, representative, survivor});
        // Use the surviving row as the reference so it remains valid throughout deletion.
        db.execSQL("DELETE FROM clips WHERE " + equal + " AND _id<>?", new Object[]{survivor, survivor, survivor});
        return survivor;
    }
    /** Full repair runs on open only; each save checks just the matching incoming content. */
    private void deduplicate(SQLiteDatabase db) {
        db.beginTransaction();
        try {
            while (true) {
                ArrayList<Long> ids = new ArrayList<>(64);
                try (Cursor cursor = db.rawQuery("SELECT MIN(_id) FROM clips GROUP BY kind,content HAVING COUNT(*)>1 LIMIT 64", null)) {
                    while (cursor.moveToNext()) ids.add(cursor.getLong(0));
                }
                if (ids.isEmpty()) break;
                for (long id : ids) mergeEqual(db, id);
            }
            db.setTransactionSuccessful();
        } finally { db.endTransaction(); }
    }

    private static final class DatabaseUtilsCompat {
        static long longQuery(SQLiteDatabase db, String sql) {
            try (Cursor c = db.rawQuery(sql, null)) { c.moveToFirst(); return c.getLong(0); }
        }
    }
}
