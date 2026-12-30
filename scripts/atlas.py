"""Create the shot list and build a standalone, searchable offline gallery."""
import argparse
import base64
import hashlib
import html
import json
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def label(obj, key):
    value = obj.get(key)
    require(isinstance(value, str) and value.strip(), f"Missing text: {key}")
    return value.strip()


def slug(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", value),
            f"Invalid slug: {value}")
    return value


def expand(plan):
    for key in ("product", "scope", "build", "date"):
        label(plan, key)
    views = plan["views"]
    require(isinstance(views, dict) and views, "Missing views")
    for device, size in views.items():
        slug(device)
        require(isinstance(size, list) and len(size) == 2 and
                all(type(n) is int and 0 < n <= 16384 for n in size), f"Bad size: {device}")
    seen, rows = set(), []
    for feature in plan["features"]:
        fid = label(feature, "id")
        require(re.fullmatch(r"F[0-9]{3,}", fid) and fid not in seen, f"Bad or repeated ID: {fid}")
        seen.add(fid)
        info = {k: label(feature, k) for k in ("module", "page", "feature", "entry")}
        states = set()
        for state in feature["states"]:
            key = slug(state["key"])
            require(key not in states, f"Repeated state: {fid}/{key}")
            states.add(key)
            details = {k: label(state, k) for k in ("action", "expect")}
            exceptions = state.get("exceptions", {})
            require(isinstance(exceptions, dict) and set(exceptions) <= set(views),
                    f"Unknown exception device in {fid}/{key}")
            for device, size in views.items():
                sid = f"{fid}__{key}__{device}"
                status, reason = "missing", ""
                if device in exceptions:
                    ex = exceptions[device]
                    status, reason = label(ex, "status"), label(ex, "reason")
                    require(status in ("blocked", "na"), f"Invalid exception: {sid}")
                rows.append(dict(id=fid, **info, state=key, **details, device=device, size=size,
                                 shot=sid, path=f"shots/{fid}/{sid}.png", status=status, reason=reason))
        require(states, f"No states: {fid}")
    require(rows, "No features")
    return rows


def capture(page, root, shot, target, *, masks=()):
    """For Playwright Python sync pages. Call after observing a state-specific signal."""
    require(re.fullmatch(r"F[0-9]{3,}__[a-z][a-z0-9-]*__[a-z][a-z0-9-]*", shot), "Invalid shot")
    dest = Path(root) / "shots" / shot.split("__")[0] / (shot + ".png")
    target.wait_for(state="visible", timeout=8000)
    target.scroll_into_view_if_needed(timeout=5000)
    page.evaluate("() => Promise.race([document.fonts.ready.then(()=>true), new Promise(r=>setTimeout(()=>r(false),3000))])")
    for mask in masks:
        mask.wait_for(state="visible", timeout=5000)
    return save_capture(page, dest, target, masks)


def save_capture(page, dest, target, masks):
    from playwright.sync_api import expect
    expect(target).to_be_in_viewport(timeout=3000)
    png = page.screenshot(type="png", scale="css", full_page=False, caret="hide",
                          mask=list(masks), timeout=10000)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as stream:
        stream.write(png)
    return dest


def inspect(root, rows, reviews):
    from PIL import Image
    groups, images = defaultdict(list), {}
    paths = {row["path"] for row in rows if row["status"] == "missing"}
    extras = [p.relative_to(root).as_posix() for p in (root / "shots").rglob("*")
              if p.is_file() and p.relative_to(root).as_posix() not in paths]
    require(not extras, f"Remove unrelated or excluded files before building: {extras[:5]}")
    require(isinstance(reviews, dict) and set(reviews) <= {r["shot"] for r in rows}, "Unknown review key")
    for row in rows:
        sid = row["shot"]
        path = root / row["path"]
        if row["status"] != "missing" or not path.is_file():
            continue
        require(path.resolve().is_relative_to(root.resolve()), "Unexpected source path")
        try:
            with Image.open(path) as im:
                require(im.format == "PNG" and list(im.size) == row["size"], "PNG size or format mismatch")
                require(not getattr(im, "is_animated", False), "Animated file")
                im.load()
                rgb = im.convert("RGBA")
                bg = Image.new("RGB", im.size, "white")
                bg.paste(rgb, mask=rgb.getchannel("A"))
                require(any(lo != hi for lo, hi in bg.getextrema()), "Solid color image")
                digest = hashlib.sha256(str(im.size).encode() + bg.tobytes()).hexdigest()
        except (ValueError, OSError, Image.DecompressionBombError) as exc:
            row.update(status="invalid", reason=str(exc) if isinstance(exc, ValueError) else "Unreadable PNG")
            continue
        groups[digest].append(sid)
        images[sid] = path
        row.update(status="review", sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        review = reviews.get(sid)
        if review is not None:
            if review.get("sha256") != row["sha256"]:
                row.update(reason="图片已变化，需重新核对")
                continue
            status = label(review, "status")
            require(status in ("verified", "invalid"), f"Bad review: {sid}")
            row.update(status=status, reason=label(review, "note"))
    by_shot = {r["shot"]: r for r in rows}
    for ids in groups.values():
        if len(ids) > 1:
            for sid in ids:
                match = by_shot[sid]
                match.update(status="duplicate", reason="像素重复 · " + ", ".join(i for i in ids if i != sid))
    return images


def summarize(rows):
    by_id = defaultdict(list)
    for row in rows:
        if row["status"] != "na":
            by_id[row["id"]].append(row["status"])
    return dict(inventory=len(set(r["id"] for r in rows)), applicable=len(by_id),
                complete=sum(all(v == "verified" for v in states) for states in by_id.values()),
                planned=sum(map(len, by_id.values())), verified=sum(r["status"] == "verified" for r in rows),
                counts=dict(Counter(r["status"] for r in rows)))


NAMES = dict(verified="已核图", review="待核图", missing="缺图", invalid="需重拍",
             duplicate="重复图", blocked="受阻", na="不适用")
esc = html.escape


def render(out, plan, rows, total, images):
    template = Path(__file__).with_name("gallery.html").read_text(encoding="utf-8")
    title = esc(plan["product"])
    features = f"{total['complete']} / {total['applicable']} 项功能" if total["applicable"] else "无适用功能"
    shots = f"{total['verified']} / {total['planned']} 张" if total["planned"] else "无适用截图"
    heading = f"""<h1>{title}</h1><p>{esc(plan['scope'])}</p>
    <p>{esc(plan['date'])} · {esc(plan['build'])}</p>
    <strong><span>已完整记录 {features}</span> <span>已核图 {shots}</span></strong>
    <p>{'　'.join(f'{NAMES[k]} {v}' for k,v in total['counts'].items())}</p>"""
    filters = ""
    for key, name in (("module", "模块"), ("device", "设备"), ("status", "状态")):
        filters += f'<select aria-label="{name}" data-key="{key}"><option value="">全部{name}</option>'
        for value in dict.fromkeys(r[key] for r in rows):
            filters += f'<option value="{esc(value)}">{esc(NAMES[value] if key=="status" else value)}</option>'
        filters += "</select>"
    with out.open("w", encoding="utf-8") as stream:
        before, after = template.split("<!--cards-->")
        stream.write(before.replace("<!--title-->", title).replace("<!--filters-->", filters).replace("<!--heading-->", heading))
        for r in rows:
            sid, status = r["shot"], r["status"]
            w, h = r["size"]
            stream.write(f"""<article data-module="{esc(r['module'])}" data-device="{r['device']}" data-status="{status}">
            <small>{esc(r['module'])} / {esc(r['page'])} <b>{NAMES[status]}</b></small>
            <h2>{r['id']} · {esc(r['feature'])}</h2>
            <small>{r['state']} · {r['device']} · {w} × {h}</small>""")
            if sid in images and status != "invalid":
                data = base64.b64encode(images[sid].read_bytes()).decode("ascii")
                stream.write(f'<button aria-label="放大 {sid}"><img loading="lazy" alt="{sid}" src="data:image/png;base64,{data}"></button>')
            stream.write(f"""<p>入口　{esc(r['entry'])}</p><p>操作　{esc(r['action'])}</p>
            <p>预期　{esc(r['expect'])}</p><p class="note">{esc(r['reason'])}</p><code>{sid}.png</code></article>""")
        stream.write(after)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=("plan", "build"))
    p.add_argument("plan", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--reviews", type=Path)
    p.add_argument("--archive", type=Path, help="Package a reviewed build into a new ZIP")
    args = p.parse_args()
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    rows = expand(plan)
    root = args.out
    root.mkdir(parents=True, exist_ok=True)
    if args.command == "plan":
        for row in rows:
            (root / row["path"]).parent.mkdir(parents=True, exist_ok=True)
        (root / "queue.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(len(rows), "rows")
        return
    reviews = json.loads(args.reviews.read_text(encoding="utf-8")) if args.reviews else {}
    images = inspect(root, rows, reviews)
    if args.archive:
        require(not any(r["status"] in ("review", "duplicate", "invalid") for r in rows),
                "Resolve unreviewed, duplicate or invalid files before packaging")
        require(not args.archive.exists() and args.archive.suffix.lower() == ".zip", "Choose a new ZIP name")
        require(not args.archive.resolve().is_relative_to((root / "shots").resolve()), "Place archive outside shots")
    total = summarize(rows)
    report = dict(context={k:plan[k] for k in ("product","scope","date","build","views")}, summary=total, rows=rows)
    (root / "manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    render(root / "index.html", plan, rows, total, images)
    if args.archive:
        with zipfile.ZipFile(args.archive, "x", compression=zipfile.ZIP_DEFLATED) as package:
            for file in ("index.html", "manifest.json"):
                package.write(root / file, file)
            package.writestr("plan.json", json.dumps(plan, ensure_ascii=False, indent=2))
            for row in rows:
                if row["status"] == "verified":
                    package.write(images[row["shot"]], row["path"])
    print(json.dumps(total, ensure_ascii=False))
    return 0 if total["planned"] and total["verified"] == total["planned"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
