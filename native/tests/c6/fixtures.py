"""Synthetic backups, offline storage checks and cold snapshots for the C6 drill."""
import base64
from contextlib import closing, contextmanager
from io import BytesIO
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile

from PIL import Image

from assets import sha


def fixture():
    # Cross two 128-item export boundaries. Every image has a distinct pixel.
    clips = []
    for i in range(130):
        common = dict(createdAt=i + 10, updatedAt=i + 1000, pinned=i % 19 == 0,
                      favorite=i % 3 == 0, groupId=1 if i % 4 == 0 else None)
        meta = dict(note=f"出差 #{i}", appName="C6", useCount=i + 1,
                    pinnedAt=i + 100 if common["pinned"] else None)
        clips.append(dict(kind="text", text=f"第 {i} 条 📄\r\n第二行", imageB64=None,
                          meta=dict(meta, template=i % 7 == 3, source=None), **common))
        png = BytesIO()
        Image.new("RGBA", (1, 1), (i, 17, 88, 255)).save(png, "PNG")
        image_meta = dict(meta, template=False, source=f"合成图{i}.png")
        if i % 2 == 0:
            image_meta["ocrText"] = f" 车票\r\n{i}__50%🚢 " + ("退票" if i % 10 == 0 else "")
        clips.append(dict(kind="image", text=None, imageB64=base64.b64encode(png.getvalue()).decode(),
                          meta=image_meta, **common))
    return dict(app="clipkeep", version=1, groups=[dict(id=1, name="出差", sortOrder=0)], clips=clips)


def read_export(file, expected, *, first=False):
    """Ignore the export clock. Only the initial conversion may re-encode PNGs."""
    data = json.loads(file.read_bytes())
    assert data.pop("exportedAt") > 0
    if first:
        for i, item in enumerate(data["clips"][1::2]):
            raw = base64.b64decode(item["imageB64"], validate=True)
            with Image.open(BytesIO(raw)) as image:
                assert image.format == "PNG" and image.size == (1, 1)
                assert image.convert("RGBA").getpixel((0, 0)) == (i, 17, 88, 255)
            expected["clips"][2 * i + 1]["imageB64"] = item["imageB64"]
    assert data == expected, f"unexpected payload in {file.name}"
    print("PASS", file.name, "payload", sha(json.dumps(data, sort_keys=True).encode()))
    return data


def check_db(folder, expected):
    """Read only a closed fixture database. Compare every record to the backup."""
    path = folder / "data" / "clipkeep.db"
    assert not list(path.parent.glob("recovery-*"))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA user_version").fetchone() == (6,)
        groups = db.execute("SELECT id,name,sort_order FROM clipboard_groups ORDER BY id").fetchall()
        assert groups == [(g["id"], g["name"], g["sortOrder"]) for g in expected["groups"]]
        ocr = {i: c["meta"]["ocrText"] for i, c in enumerate(expected["clips"], 1)
               if "ocrText" in c["meta"]}
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name='image_ocr'").fetchone():
            assert dict(db.execute("SELECT clip_id,body FROM image_ocr")) == ocr
        else:
            assert not ocr
        totals = [0, 0]
        rows = db.execute("""SELECT id,kind,content,size,created_at,updated_at,favorite,pinned,
                            group_id,app_name,source,note,template,use_count,pinned_at,delete_at
                            FROM clips ORDER BY id""")
        for i, (row, clip) in enumerate(zip(rows, expected["clips"], strict=True), 1):
            meta = clip["meta"]
            if clip["kind"] == "image":
                content = row[2]
                assert len(content) == 68 and all(c in "0123456789abcdef" for c in content[:-4])
                assert content.endswith(".png")
                png = (path.parent / "images" / content[:2] / content).read_bytes()
                assert base64.b64encode(png).decode() == clip["imageB64"]
                size = len(png) + len(ocr.get(i, "").encode())
            else:
                content = clip["text"]
                size = len(content.encode())
            assert row == (i, clip["kind"], content, size, clip["createdAt"], clip["updatedAt"],
                           clip["favorite"], clip["pinned"], clip["groupId"], meta["appName"],
                           meta["source"], meta["note"], meta["template"], meta["useCount"],
                           meta["pinnedAt"], None), f"record {i}"
            protected = clip["favorite"] or clip["pinned"] or clip["groupId"] is not None
            totals[protected] += size
        assert db.execute("SELECT ordinary_bytes,protected_bytes FROM storage_totals").fetchall() == [tuple(totals)]
        print("PASS schema 6, SQLite integrity, IDs, metadata, PNGs and storage totals",
              totals, "OCR", len(ocr))


def inventory(folder):
    result = {}
    for p in folder.rglob("*"):
        assert not p.is_symlink() and not p.is_junction()
        result[p.relative_to(folder).as_posix()] = sha(p.read_bytes()) if p.is_file() else None
    return result


@contextmanager
def snapshot(folder):
    """Save the closed portable folder and restore it even when an assertion fails."""
    before = inventory(folder)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        saved = Path(temp) / "saved"
        shutil.copytree(folder, saved)
        assert inventory(saved) == before
        stamp = sha(json.dumps(before, sort_keys=True).encode())
        print("SNAPSHOT", folder.name, stamp)
        try:
            yield
        finally:
            assert inventory(saved) == before
            folder.rename(Path(temp) / "used")
            saved.rename(folder)
            assert inventory(folder) == before
            print("RESTORED", folder.name, stamp)
