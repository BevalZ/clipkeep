"""Pack the desktop probes' JSON runs into reviewable CSVs or recheck saved CSVs."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import median

MEMORY = ("processes", "main_rss", "children_rss", "rss", "main_uss", "children_uss", "uss")
STAGES = ("pre_setup", "settings", "tray", "recovery", "await_db", "references", "gc",
          "history", "expiry", "show", "native_total")
IMAGE_PAGES = tuple(f"page{offset}" for offset in range(80, 641, 80))
# probe.js issues these serially, one list read per query, before the scroll test.
QUERIES = ("search", "images", *IMAGE_PAGES, "ocr")
LOOPS = ("text", "image", "ocr", "settings", "tray")
P2_ORDER = {"forward": ("before", "final"), "reverse": ("final", "before")}


def peaks(run):
    # Components at the peak of each sum, not the sum of component peaks.
    result = {}
    for metric, index in (("rss", 4), ("uss", 7)):
        sweep = max(run["samples"], key=lambda s: s[index])
        result["peak_" + metric] = sweep[index]
        result["peak_main_" + metric] = sweep[index - 2]
        result["peak_children_" + metric] = sweep[index - 1]
    assert result["peak_rss"] == run["peak"] and result["peak_uss"] == run["peak_uss"]
    return result


def snapshot(run, sample):
    # Recompute both windows from the original process-tree sweeps.
    result = {}
    assert not (sample["nodes"] or sample["preview"] or sample["rows"])
    for name, offset in (("early", 2), ("late", 9)):
        start = sample["stamp"] + offset
        rows = [s[1:] for s in run["samples"] if start <= s[0] < start + 1]
        assert len(rows) >= 5
        columns = [median(values) for values in zip(*rows)]
        assert columns == sample[name]
        result[name + "_n"] = len(rows)
        result.update(zip((name + "_" + field for field in MEMORY), columns, strict=True))
    return result


def summary_rows(paths):
    timings, cycles = [], []
    for folder in paths:
        if not any(folder.glob("*.json")):
            raise ValueError(f"No desktop results in {folder}")
        for path in sorted(folder.glob("*.json")):
            run = json.loads(path.read_text())
            scene, number, variant = path.stem.split("_")
            assert scene == run["scene"]
            first, *wakes = run["ready"]
            assert all(r["listeners"] == 12 and r["shows"] == i + 1 and
                       (r["width"], r["height"], r["dpr"]) == (400, 600, 1) and
                       r["material"] == run["material"] for i, r in enumerate(run["ready"]))
            row = dict(series=folder.name, scene=scene, run=int(number), variant=variant,
                       revision=run["revision"], material=run["material"])
            if scene in LOOPS:
                assert len(wakes) == 100
                assert [h["cycle"] for h in run["hidden"]] == list(range(0, 101, 10))
                reads = 1 if scene in ("text", "tray") else 2
                assert len(run["native_reads"]) == 101 * reads
                row.update(peaks(run))
                row["menu_run"] = median(x["tray_ms"] for x in wakes) if scene == "tray" else ""
                for hidden in run["hidden"]:
                    assert hidden["reads"] == reads
                    end = hidden["cycle"]
                    batch = wakes[end - 10:end] if end else [first]
                    cycles.append(dict(row, cycle=end, windows=hidden["windows"], listeners=hidden["listeners"],
                                       rows=hidden["rows"], nodes=hidden["nodes"], preview=int(hidden["preview"]),
                                       reads=hidden["reads"],
                                       wake=median(x["elapsed"] for x in batch) if end else "",
                                       menu=median(x["tray_ms"] for x in batch) if scene == "tray" else "",
                                       **snapshot(run, hidden)))
                continue
            assert scene in ("quick", "full") and len(wakes) == 1
            row.update((k, run["native"][k]) for k in STAGES)
            row.update((k, first[k]) for k in ("subscribe", "visibility", "ipc", "render", "mounted"))
            wake, = wakes
            row.update(startup=first["elapsed"], read=run["native_reads"][0],
                       wake=wake["elapsed"], wake_read=run["native_reads"][1],
                       wake_ipc=wake["ipc"], wake_render=wake["render"], reads=len(run["native_reads"]))
            if scene == "full":
                hidden, = run["hidden"]
                assert hidden["listeners"] == 12 and hidden["windows"] == 1
                assert len(run["native_reads"]) == hidden["reads"] + 1
                if "db_reads" in run:
                    assert len(run["db_reads"]) == len(run["native_reads"])
                    row.update(first_sample=run["samples"][0][0], last_sample=run["samples"][-1][0])
                    if "shared_db" in run:
                        row["shared_db"] = run["shared_db"]
                # Startup and wake precede the fixed query sequence. The trailing
                # reads come from scrolling and do not belong to any query.
                for index, name in enumerate(QUERIES, start=2):
                    result = run["results"][name]
                    row.update((name + "_" + key, result[key]) for key in ("total", "ipc", "render"))
                    row[name + "_read"] = run["native_reads"][index]
                    if "db_reads" in run:
                        row[name + "_db"] = run["db_reads"][index]
                row.update(run["results"]["scroll"])
                row.update(peaks(run))
                row.update(snapshot(run, hidden))
            else:
                assert len(run["native_reads"]) == 2
            timings.append(row)
    return timings, cycles


def write_csv(dest, rows):
    names = dict.fromkeys(k for row in rows for k in row)
    with dest.open("x", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=names, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()})


def percentile(values, q):
    return sorted(values)[math.ceil(q * len(values)) - 1]


def quantiles(values):
    return "/".join(f"{percentile(values, q):.2f}" for q in (.5, .95))


def compare(rows, base, candidate):
    def samples(variant):
        matches = [row for row in rows if row["variant"] == variant]
        items = sorted(matches, key=lambda r: int(r["run"]))
        assert [int(row["run"]) for row in items] == list(range(22)), variant
        assert len({(r["revision"], r["material"]) for r in items}) == 1
        return items

    left, right = samples(base), samples(candidate)
    print(f"\n{left[0]['series']}   {base} -> {candidate}")
    segmented = bool(left[0].get("search_db"))
    print("metric                   first A/B       A p50/p95       B p50/p95   B-A p50/p95   B<A"
          + ("   p95 change" if segmented else ""))
    for key in left[0]:
        if key in ("series", "scene", "run", "variant", "revision", "material",
                   "first_sample", "last_sample", "shared_db"):
            continue
        if left[0][key] == "":
            continue
        a, b = ([float(row[key]) for row in group] for group in (left, right))
        diff = [y - x for x, y in zip(a[1:], b[1:])]
        change = ""
        if segmented and key.endswith("_total") and (base_tail := percentile(a[1:], .95)) > 0:
            # Compare the two tails, independently of the paired B-A percentile.
            change = f"   {percentile(b[1:], .95) / base_tail - 1:+9.2%}"
        print(f"{key:18s} {a[0]:7.2f}/{b[0]:7.2f} {quantiles(a[1:]):>15s} "
              f"{quantiles(b[1:]):>15s} {quantiles(diff):>13s} {sum(d < 0 for d in diff):5d}{change}")


def check_samples(rows, revisions):
    # A resumed run may use a new directory. Do not silently mix revisions,
    # materials or independently sampled process peaks when joining the files.
    for row in rows:
        build, _, material = row["variant"].partition("-")
        assert (material or "classic") == row["material"], row["variant"]
        assert row["revision"] == revisions.setdefault(build, row["revision"]), build
        if row["scene"] == "quick":
            assert int(row["reads"]) == 2
            continue
        assert int(row["early_n"]) >= 5 and int(row["late_n"]) >= 5
        for metric in ("rss", "uss"):
            total = float(row["peak_" + metric])
            components = float(row["peak_main_" + metric]) + float(row["peak_children_" + metric])
            assert abs(total - components) < .001


def check_order(rows):
    # Use the observed sampling windows, independent of JSON filenames or CSV order.
    expected = []
    for series, pair in P2_ORDER.items():
        if "shared_db" in rows[0]:
            files = {row["shared_db"] for row in rows if row["series"] == series}
            assert len(files) == 1 and all(files), (series, files)
        for n in range(22):
            expected.extend((series, n, build) for build in (pair if n % 2 else pair[::-1]))
    observed = sorted(rows, key=lambda r: float(r["first_sample"]))
    assert [(r["series"], int(r["run"]), r["variant"]) for r in observed] == expected, "wrong P2 run order"
    last = 0
    for row in observed:
        assert row["scene"] == "full" and row["material"] == "classic"
        assert last < float(row["first_sample"]) < float(row["last_sample"]), "overlapping samples"
        last = float(row["last_sample"])


def report(folder):
    with (folder / "timings.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert rows
    revisions = {}
    check_samples(rows, revisions)
    series_names = {row["series"] for row in rows}
    p2 = series_names == P2_ORDER.keys()
    if p2:
        check_order(rows)
    for row in rows:
        assert row["scene"] in ("quick", "full")
        if row["scene"] == "full":
            assert int(row["frames"]) > 0 and int(row["reads"]) >= 2 + len(QUERIES)
            for name in QUERIES:
                read, ipc, total, render = (float(row[name + "_" + k]) for k in ("read", "ipc", "total", "render"))
                # The JS clock has coarser resolution than the native timer.
                assert 0 <= read <= ipc + 1 and 0 <= ipc <= total, (row["series"], row["run"], name)
                if p2 or row.get(name + "_db"):
                    db = float(row[name + "_db"])
                    assert 0 <= db <= read and 0 <= render <= total - ipc
                    row[name + "_wait"] = total - ipc - render
                    row[name + "_preview"] = read - db
                    row[name + "_ipc_other"] = ipc - read
            # Compute per-run sums and residuals before sorting for percentiles.
            row["pages_total"] = sum(float(row[name + "_total"]) for name in IMAGE_PAGES)
            if not row.get("page640_db"):
                row["page640_ipc_other"] = float(row["page640_ipc"]) - float(row["page640_read"])
    for series in sorted(series_names):
        group = [r for r in rows if r["series"] == series]
        variants = sorted({r["variant"] for r in group})
        base, = [v for v in variants if v in ("original", "before")]
        candidate, = [v for v in variants if v != base and "-" not in v]
        assert len({r["scene"] for r in group}) == 1
        compare(group, base, candidate)
        for v in variants:
            if "-" in v:
                compare(group, v.split("-")[0], v)
    if p2 and not (folder / "hidden.csv").exists():
        return
    with (folder / "hidden.csv").open() as f:
        rows = list(csv.DictReader(f))
    check_samples(rows, revisions)
    print("\n9–10 s, MiB at cycles 0 / 50 / 100, RSS and USS")
    variants = sorted({r["variant"] for r in rows})
    assert len(variants) >= 2
    assert len(rows) == len(variants) * len(LOOPS) * 22
    for scene in LOOPS:
        part = [r for r in rows if r["scene"] == scene]
        for variant in variants:
            for n in ("0", "1"):
                seq = [r for r in part if r["variant"] == variant and r["run"] == n]
                assert [int(r["cycle"]) for r in seq] == list(range(0, 101, 10))
                assert all(r["nodes"] == r["preview"] == r["rows"] == "0" for r in seq)
                assert {int(r["reads"]) for r in seq} == ({1} if scene in ("text", "tray") else {2})
                expected = ("2", "17") if scene == "tray" and variant != "before" else ("1", "12")
                assert {(r["windows"], r["listeners"]) for r in seq} == {expected}
                print(scene, variant, n, *(f"{float(row[key]):.1f}" for key in ("late_rss", "late_uss")
                                            for row in seq[::5]), "peak", seq[0]["peak_rss"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="CSV directory (new when collecting raw samples)")
    parser.add_argument("--collect", nargs="+", type=Path, help="desktop.py output directories")
    args = parser.parse_args()
    if args.collect:
        timings, cycles = summary_rows(args.collect)
        args.folder.mkdir()
        write_csv(args.folder / "timings.csv", timings)
        if cycles:
            write_csv(args.folder / "hidden.csv", cycles)
    report(args.folder)
