"""One disposable GitHub-hosted desktop, one fixed seed, two QA executables."""
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import sqlite3
from statistics import median
import subprocess
import sys
import time

import psutil
from prepare import VERSIONS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from focus_regression import Probe

ROUNDS = 21
CHANNELS = ("host_ws", "webview_ws", "tree_ws", "host_private", "webview_private", "tree_private")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def snapshot(root):
    # Sum instantaneous readings. Never add historical, per-process peaks.
    info = root.memory_info()
    working = private = count = 0
    for child in root.children(recursive=True):
        try:
            if child.name().lower() != "msedgewebview2.exe":
                continue
            mem = child.memory_info()
            working += mem.rss
            private += mem.private
            count += 1
        except psutil.NoSuchProcess:
            continue
    values = [info.rss, working, info.rss + working, info.private, private, info.private + private]
    return {**dict(zip(CHANNELS, values, strict=True)), "webview_count": count}


def read_event(data, stage, pid):
    event = json.loads((data / f"n3-{stage}.json").read_text(encoding="utf-8"))
    assert event["pid"] == pid
    return event


def validate_seed(path):
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (6,)
        assert db.execute("SELECT count(*),sum(kind='image'),count(delete_at) FROM clips").fetchone() == (100000, 10000, 0)
        assert db.execute("SELECT count(*) FROM image_ocr").fetchone() == (10000,)
    db.close()


def sample(work, variant, index, output, target):
    profile = work / f"profile-{index:02}-{variant}"
    assert not profile.exists()
    if target is not None:
        target.call("focus", index=index % 2)
        assert target.call("status") == {"foreground": True, "field": index % 2}
    data = work / "data"
    db = data / "clipkeep.db"
    for suffix in ("", "-wal", "-shm"):
        Path(str(db) + suffix).unlink(missing_ok=True)
    for stage in ("ready", "done", "failed"):
        (data / f"n3-{stage}.json").unlink(missing_ok=True)
    shutil.copyfile(data / "seed.db", db)
    (data / "settings.json").write_text(json.dumps({
        "hotkeyEnabled": False, "captureImages": False, "checkUpdateOnStart": False,
        "keepOnBlur": True, "retentionDays": 0, "maxStorageMb": 0,
    }), encoding="utf-8")
    series = []
    done = None
    on_hide = None
    start = time.perf_counter()
    start_us = time.time_ns() // 1000
    proc = subprocess.Popen([str(work / (variant + ".exe"))], cwd=work,
                            env={**os.environ, "N3_DESKTOP_QA": "1",
                                 "WEBVIEW2_USER_DATA_FOLDER": str(profile)})
    root = psutil.Process(proc.pid)
    children = []
    try:
        while True:
            assert proc.poll() is None, ("Unexpected exit", proc.returncode)
            if (data / "n3-failed.json").exists():
                raise RuntimeError(read_event(data, "failed", proc.pid))
            if done is None and (data / "n3-done.json").exists():
                done = read_event(data, "done", proc.pid)
                if target:
                    on_hide = target.call("status")
            snap = snapshot(root)
            snap["ms"] = (time.perf_counter() - start) * 1000
            series.append(snap)
            if done is not None and snap["ms"] > (done["time_us"] - start_us) / 1000 + 10000:
                break
            if snap["ms"] > 60000:
                raise TimeoutError((variant, index, "ready", (data / "n3-ready.json").exists(), snap))
            time.sleep(0.025)

        drift = abs(time.time_ns() / 1000 - start_us - 1000000 * (time.perf_counter() - start))
        assert drift < 50000, ("wall clock moved", drift)
        children = root.children(recursive=True)
        ready = read_event(data, "ready", proc.pid)
        elapsed = (ready["time_us"] - start_us) / 1000
        hidden = (done["time_us"] - start_us) / 1000
        assert 0 < elapsed < hidden
        metrics = done["result"]["metrics"]
        metrics["startup_ms"] = elapsed
        metrics["sampling_gap_ms"] = max(b["ms"] - a["ms"] for a, b in zip(series, series[1:]))
        idle = [s for s in series if 2000 <= s["ms"] - hidden <= 3000]
        assert len(idle) >= 10 and min(s["webview_count"] for s in idle) >= 2, ("Incomplete process tree", idle)
        for key in CHANNELS:
            metrics["idle_" + key + "_mib"] = median(s[key] for s in idle) / 1048576
            metrics["peak_" + key + "_mib"] = max(s[key] for s in series) / 1048576
        assert all(math.isfinite(v) and v >= 0 for v in metrics.values())
        before_exit = target.call("status") if target else None
        assert proc.wait(timeout=10) == 0
        _, survivors = psutil.wait_procs(children, timeout=8)
        assert not survivors, ("WebView children remained alive", survivors)
        # An existing Default profile would invalidate the fresh-profile comparison.
        assert any(p.is_dir() for p in profile.rglob("Default")), "WebView2 did not use the new directory"
        after_exit = target.call("status") if target else None
        # Hiding and process shutdown are different observations. The probe
        # checks actual HWND focus at each point. Preserve every observation,
        # including dismiss failures, for the independent focus regression.
        if target:
            assert target.call("text") == ["左右", "左右"]
            print("focus on hide / at 10 s / after exit", on_hide, before_exit, after_exit,
                  "dismiss error", repr(done["result"]["dismissError"]), flush=True)
        validate_seed(db)
        run = {"profile": profile.name, "focus": on_hide, "before_exit": before_exit,
               "after_exit": after_exit, "dismissError": done["result"]["dismissError"],
               "round": index, "version": variant, "pid": proc.pid, "hidden_ms": hidden,
               "clock_drift_us": drift, "ready": ready["result"], "dismissed": done["result"]["dismissed"],
               "calls": done["result"]["calls"], "metrics": metrics, "samples": series}
        name = output / f"{index:02}-{variant}.json"
        name.write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
        print(f"{index:02} {variant:6} ready={elapsed:.1f}ms "
              f"hidden={metrics['idle_tree_ws_mib']:.1f}MiB peak={metrics['peak_tree_ws_mib']:.1f}MiB "
              f"scroll640={metrics['scroll640_total_ms']:.1f}ms tail={metrics['img_tail_ipc_ms']:.1f}ms",
              flush=True)
        return run
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=8)


def quantiles(values):
    assert len(values) == ROUNDS
    ordered = sorted(values)
    return [round(ordered[k], 3) for k in (10, 19)]


def summarize(runs):
    assert len(runs) == ROUNDS * 2
    fields = sorted(runs[0]["metrics"])
    assert all(sorted(r["metrics"]) == fields and r["ready"] == runs[0]["ready"] and
               r["calls"] == runs[0]["calls"] for r in runs)
    stats = {}
    for key in fields:
        stats[key] = {v: quantiles([r["metrics"][key] for r in runs if r["version"] == v]) for v in VERSIONS}
    return stats


def main(work, output):
    assert sys.platform == "win32" and os.environ["RUNNER_ENVIRONMENT"] == "github-hosted"
    assert work == Path(os.environ["RUNNER_TEMP"]).resolve() / "n3"
    data = work / "data"
    assert (work / "portable.flag").is_file() and not (data / "clipkeep.db").exists()
    validate_seed(data / "seed.db")
    output.mkdir(exist_ok=False)
    paths = [data / "seed.db", work / "before.exe", work / "after.exe"]
    hashes = {f.name: sha(f) for f in paths}
    assert hashes["before.exe"] != hashes["after.exe"]
    meta = {"platform": platform.platform(), "cpu": platform.processor(), "threads": os.cpu_count(),
            "memory": psutil.virtual_memory().total, "python": sys.version, "psutil": psutil.__version__,
            "sha256": hashes, "versions": VERSIONS, "qa": os.environ["GITHUB_SHA"],
            "run": os.environ["GITHUB_RUN_ID"]}
    print(meta)
    (output / "environment.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for folder in ("images", "thumbs"):
        assert len(list((data / folder).glob("*/*.png"))) == 10000
    measured = []
    # Reverse the machine's first launch. Record both warmups without a target,
    # then give each measured dismissal a real, disposable Windows edit control.
    for variant in ("before", "after"):
        sample(work, variant, 0, output, None)
    target = Probe(Path("native/target/release/examples/focus_probe.exe").resolve(), "--target")
    try:
        for index in range(1, ROUNDS + 1):
            for variant in (["after", "before"] if index % 2 else ["before", "after"]):
                measured.append(sample(work, variant, index, output, target))
    finally:
        target.close()
    assert hashes == {f.name: sha(f) for f in paths}
    for folder in ("images", "thumbs"):
        assert len(list((data / folder).glob("*/*.png"))) == 10000
    for variant in VERSIONS:
        runs = [r for r in measured if r["version"] == variant]
        for key in ("focus", "before_exit", "after_exit"):
            matches = sum(r[key] == {"foreground": True, "field": r["round"] % 2} for r in runs)
            print(variant, key, "original field", matches, "/", len(runs))
            if matches < len(runs) and variant == "before":
                print(f"::warning::{variant} {key}: original input focused in {matches}/{len(runs)}")
        print(variant, "dismiss succeeded", sum(r["dismissed"] for r in runs), "/", len(runs))
    report = summarize(measured)
    print(json.dumps(report, indent=1))
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for row in measured:
        if row["version"] != "after":
            continue
        assert row["dismissed"] and not row["dismissError"], row["dismissError"]
        for key in ("focus", "before_exit", "after_exit"):
            assert row[key] == {"foreground": True, "field": row["round"] % 2}, (row["round"], key, row[key])
    print("PASS 21/21 direct launches: original EDIT on hide, at 10 s and after exit")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
