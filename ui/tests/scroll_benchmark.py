"""Compare two production UI builds on synthetic history in headless Chromium.

Run from the repository root after npm ci in ui. See PERFORMANCE.md for the
full protocol. Only temporary copies of the two Git revisions are instrumented.
"""
import argparse
import base64
import csv
import json
import math
import platform
import re
import subprocess
import tarfile
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

MATERIALS = ("classic", "mist", "pure")
VARIANTS = ("base", "new")
MOCK = r"""
import {mockIPC, mockWindows} from '@tauri-apps/api/mocks';
mockWindows('main');
const material = new URLSearchParams(location.search).get('material');
const rows=Array.from({length:100000},(_,i)=>{
  const image=i%10===0;
  const preview=i%3===0?'消息-'+i:i%3===1?'标题-'+i+'\n第二行':'长句编号-'+i+' 测试'.repeat(50);
  return {id:100000-i,kind:image?'image':'text',preview,source:image?'capture.png':null,appName:'Demo',
          hasOcr:image,width:image?96:null,height:image?64:null,note:i%7===0?'备注 #工作':null,
          favorite:false,pinned:false,size:100,updatedAt:1704067200000-i*1000,groupId:null,thumb:null};
});
mockIPC(async (cmd,args={})=>{
  if(cmd==='plugin:window|is_visible') return true;
  if(cmd==='list_groups') return [];
  if(cmd==='get_settings') return {settings:{theme:'light',density:'standard',material,panelOpacity:88},hotkeys:[]};
  if(cmd==='get_update_state') return {kind:'idle'};
  if(cmd==='get_capture_paused') return 0;
  if(cmd==='list_clips') return rows.slice(args.offset,args.offset+args.limit);
  return false;
},{shouldMockEvents:true});
"""

NAMES = ("itemHint", "resizeCards", "measure", "onScroll", "date")
RESET = {n + s: 0 for n in NAMES for s in ("", "Ms")} | {"rect": 0, "formats": 0, "reads": []}
READS = """const probe = (window as any).__scroll = { reads: [] as number[][] };
const listClips = api.listClips;
api.listClips = async (...args) => {
  const t = performance.now();
  const result = await listClips(...args);
  probe.reads.push([args[3], args[4], result[0]?.id, performance.now()-t]);
  return result;
};
"""


def replace_once(text, target, replacement):
    if text.count(target) != 1:
        raise ValueError("Probe no longer matches the UI source")
    return text.replace(target, replacement)


def time_function(text, name):
    # These functions end on their own line at their declaration indentation.
    match, = re.finditer(r"^( *)function " + name + r"\(.*?\) \{\n", text, re.M)
    end = text.index("\n" + match[1] + "}", match.end())
    before = "const stats=(window as any).__scroll; const started=performance.now(); try {\n"
    after = "\n} finally { stats." + name + "++; stats." + name + "Ms += performance.now() - started; }"
    return text[:match.end()] + before + text[match.end():end] + after + text[end:]


def instrument(src):
    path = src / "App.vue"
    text = path.read_text(encoding="utf-8")
    for name in ("itemHint", "resizeCards", "onScroll"):
        text = time_function(text, name)
    # Count every timestamp lookup separately from actual localized conversions.
    code, = re.findall(r"`记录于 \$\{(.*)\}`", text)
    text = replace_once(text, "  return [\n    `记录于 ${" + code + "}`,",
                        "  const formatted = " + code + "; stats.dateMs += performance.now()-started;"
                        " stats.date++;\n  return [\n    `记录于 ${formatted}`,")
    if "function hintTime(" in text:
        line = 'const text = date.toLocaleString("zh-CN");'
        text = replace_once(text, line, "(window as any).__scroll.formats++; " + line)
    else:
        line = 'const formatted = new Date(c.updatedAt).toLocaleString("zh-CN")'
        text = replace_once(text, line, "stats.formats++; " + line)
    start = "const page = ref<"
    path.write_text(replace_once(text, start, READS + start), encoding="utf-8")

    path = src / "cardLayout.ts"
    text = time_function(path.read_text(encoding="utf-8"), "measure")
    line = "const height = card.getBoundingClientRect().height;"
    path.write_text(replace_once(text, line, "stats.rect++; " + line), encoding="utf-8")


SCROLL = """({duration,reset}) => new Promise(resolve=>{
  const list=document.querySelector('.list');
  const stamp=[], actual=[];
  let start;
  function tick(ts){
    if (!stamp.length) {
      start=ts;
      Object.assign(window.__scroll,reset);
      performance.mark('scrollBeginQA');
    }
    stamp.push(ts);
    actual.push(performance.now());
    const progress = Math.min(1,(ts-start)/duration);
    list.scrollTop=Math.round(30000*(1-Math.abs(2*progress-1)));
    if (progress<1) requestAnimationFrame(tick);
    else requestAnimationFrame(()=>requestAnimationFrame(()=>{
      performance.mark('scrollEndQA');
      resolve({...window.__scroll,stamp,actual,top:list.scrollTop,first:document.querySelector('.item').dataset.id,
        mounted:list.querySelectorAll('.item').length,focused:document.activeElement===document.querySelector('.search input')});
    }));
  }
  requestAnimationFrame(tick);
})"""


def build(commit, root):
    archive = subprocess.check_output(["git", "archive", "--format=tar", commit + ":ui"])
    with tarfile.open(fileobj=BytesIO(archive)) as tar:
        tar.extractall(root, filter="data")
    (root / "node_modules").symlink_to(Path("ui/node_modules").resolve(), target_is_directory=True)
    src = root / "src"
    instrument(src)
    (src / "mock.js").write_text(MOCK, encoding="utf-8")
    main = src / "main.ts"
    main.write_text('import "./mock.js";\n' + main.read_text(encoding="utf-8"), encoding="utf-8")
    subprocess.run(["npm", "run", "build"], cwd=root, check=True)


def trace_metrics(events):
    """Union overlapping spans within each event type on the marked renderer thread."""
    start, end = [e for e in events if e["name"] in ("scrollBeginQA", "scrollEndQA")]
    assert start["name"] == "scrollBeginQA" and end["name"] == "scrollEndQA"
    spans = {name: [] for name in ("Paint", "Layout", "UpdateLayoutTree", "PrePaint")}
    for event in events:
        if event["name"] not in spans or event["ph"] != "X":
            continue
        if event["pid"] != start["pid"] or event["tid"] != start["tid"]:
            continue
        ts = event["ts"]
        if start["ts"] <= ts < end["ts"]:
            spans[event["name"]].append((ts, ts + event["dur"]))
    assert spans["Paint"]
    for name, intervals in spans.items():
        total = last = 0
        for left, right in sorted(intervals):
            total += max(0, right - max(left, last))
            last = max(right, last)
        yield name, [len(intervals), total / 1000]


def trace_scroll(page):
    session = page.context.new_cdp_session(page)
    completed = []
    session.on("Tracing.tracingComplete", completed.append)
    session.send("Tracing.start", {"categories": "devtools.timeline,blink.user_timing",
                                   "transferMode": "ReturnAsStream"})
    stats = page.evaluate(SCROLL, {"duration": 10000, "reset": RESET})
    session.send("Tracing.end")
    for _ in range(200):
        if completed:
            break
        page.wait_for_timeout(50)
    if not completed:
        raise TimeoutError("Chromium did not return the scroll trace")
    stream = completed[0]["stream"]
    data = bytearray()
    while True:
        part = session.send("IO.read", {"handle": stream, "size": 1048576})
        data.extend(base64.b64decode(part["data"]) if part.get("base64Encoded") else part["data"].encode())
        if part["eof"]:
            break
    session.send("IO.close", {"handle": stream})
    session.detach()
    stats.update(trace_metrics(json.loads(data)["traceEvents"]))
    return stats


def percentile(values, p):
    return sorted(values)[math.ceil(len(values) * p / 100) - 1]


def sample(browser, dist, material):
    page = browser.new_page(viewport={"width": 400, "height": 600}, locale="zh-CN",
                            timezone_id="Asia/Shanghai", user_agent="Windows NT 10.0")
    errors = []
    page.on("pageerror", errors.append)

    def serve(route):
        name = route.request.url.split("?")[0].removeprefix("http://localhost/") or "index.html"
        path = (dist / name).resolve()
        if path.is_relative_to(dist) and path.is_file():
            route.fulfill(path=path)
        else:
            route.fulfill(status=404)

    page.route("http://localhost/**", serve)
    page.goto("http://localhost/?material=" + material)
    page.wait_for_selector(".shell.standard .item")
    page.wait_for_function("m => document.documentElement.dataset.material === m", arg=material)
    page.wait_for_timeout(350)
    env = page.evaluate("""() => ({width:innerWidth, height:innerHeight, dpr:devicePixelRatio,
        ua:navigator.userAgent, locale:navigator.language, material:document.documentElement.dataset.material,
        fill:getComputedStyle(document.querySelector('.shell')).backgroundColor,
        first:document.querySelector('.item').dataset.id, zone:new Intl.DateTimeFormat().resolvedOptions().timeZone})""")
    env["chromium"] = browser.version
    page.mouse.move(1, 1)
    stats = trace_scroll(page)
    assert not errors, errors
    gaps = [b - a for a, b in zip(stats["stamp"], stats["stamp"][1:])]
    stats.update(frames=len(gaps), p50=percentile(gaps, 50), p95=percentile(gaps, 95),
                 p99=percentile(gaps, 99), over50=sum(g > 50 for g in gaps), maxGap=max(gaps), env=env)
    return stats


def validate(stats, material):
    env = stats["env"]
    assert (env["width"], env["height"], env["dpr"], env["material"]) == (400, 600, 1, material)
    assert stats["first"] == env["first"] == "100000" and stats["top"] == 0 and stats["focused"]
    assert 0 < stats["mounted"] < 24 and stats["measure"] and stats["itemHint"] == stats["date"]
    assert [row[:3] for row in stats["reads"]] == [[i, 81, 100000 - i] for i in (80, 160, 240)]


def measure(output, base, candidate, rounds):
    from playwright.sync_api import sync_playwright

    revisions = {k: subprocess.check_output(["git", "rev-parse", "--verify", rev + "^{commit}"],
                                           text=True).strip()
                 for k, rev in zip(VARIANTS, (base, candidate))}
    output.mkdir()
    meta = dict(revisions=revisions, rounds=rounds, system=platform.platform(),
                playwright=version("playwright"), node=subprocess.check_output(["node", "-v"], text=True).strip())
    (output / "run.json").write_text(json.dumps(meta, indent=2))
    with TemporaryDirectory() as temp, sync_playwright() as playwright:
        for key, commit in revisions.items():
            build(commit, Path(temp) / key)
        for i in range(rounds + 1):
            shift = i % len(MATERIALS)
            for material in MATERIALS[shift:] + MATERIALS[:shift]:
                for key in VARIANTS if i % 2 else reversed(VARIANTS):
                    path = output / f"{key}-{material}-{i:02}.json"
                    print(path.name, flush=True)
                    browser = playwright.chromium.launch()
                    try:
                        stats = sample(browser, Path(temp) / key / "dist", material)
                    finally:
                        browser.close()
                    validate(stats, material)
                    path.write_text(json.dumps(stats))


METRICS = ("measure", "rect", "measureMs", "resizeCards", "resizeCardsMs", "itemHint",
           "itemHintMs", "formats", "dateMs", "PaintCount", "Paint", "Layout", "PrePaint",
           "UpdateLayoutTree", "frames", "p95", "over50", "maxGap")


def export_samples(output):
    """Keep one row per scroll for offline review without the full Chromium traces."""
    rounds = json.loads((output / "run.json").read_text())["rounds"]
    path = output / "scroll.csv"
    with path.open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["material", "variant", "round", *METRICS])
        for material in MATERIALS:
            for key in VARIANTS:
                for i in range(rounds + 1):
                    row = json.loads((output / f"{key}-{material}-{i:02}.json").read_text())
                    validate(row, material)
                    for event in ("Paint", "Layout", "PrePaint", "UpdateLayoutTree"):
                        row[event + "Count"], row[event] = row[event]
                    writer.writerow([material, key, i, *(row[k] for k in METRICS)])
    return path


def summarize(path):
    with path.open(newline="") as file:
        samples = list(csv.DictReader(file))
    rounds = max(int(row["round"]) for row in samples)
    rows = {(r["material"], r["variant"], int(r["round"])): r for r in samples}
    if len(rows) != len(samples) or len(rows) != len(MATERIALS) * len(VARIANTS) * (rounds + 1):
        raise ValueError("Expected complete pairs for every material and round")

    def series(material, key, metric):
        return [float(rows[material, key, i][metric]) for i in range(rounds + 1)]

    for material in MATERIALS:
        print(material, "round 0 (base/new), warm base, warm new, paired new - base (p50/p95)")
        for metric in METRICS:
            a, b = [series(material, key, metric) for key in VARIANTS]
            delta = [y - x for x, y in zip(a[1:], b[1:])]
            pairs = [f"{percentile(v, 50):.2f}/{percentile(v, 95):.2f}" for v in (a[1:], b[1:], delta)]
            print(metric, f"{a[0]:.2f}/{b[0]:.2f}", *pairs)
        print("warm frames >50 ms", [sum(series(material, k, "over50")[1:]) for k in VARIANTS])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for samples, or CSV file with --summary-only")
    parser.add_argument("--base", default="db337a4")
    parser.add_argument("--candidate", default="HEAD")
    parser.add_argument("--rounds", type=int, default=21, help="paired warm rounds in addition to round 0")
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    if args.summary_only:
        summarize(args.output)
    else:
        measure(args.output, args.base, args.candidate, args.rounds)
        summarize(export_samples(args.output))
