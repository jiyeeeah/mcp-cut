"""Local CapCut video bin. All files stay at their original paths."""

import json, shutil, subprocess, time, uuid
from datetime import datetime
from pathlib import Path
from unicodedata import normalize
from threading import RLock
from . import draft as D

LOCK = RLock()
EXT = {".mov", ".mp4", ".m4v"}


def videos(folder):
    return sorted(
        p
        for p in Path(folder).expanduser().iterdir()
        if not p.name.startswith(".") and p.is_file() and p.suffix.lower() in EXT
    )


def key(p):
    return normalize("NFC", str(Path(p).expanduser().resolve()))


def load(name):
    if (
        not name
        or name.startswith(".")
        or Path(name).name != name
        or D.draft_dir(name).is_symlink()
    ):
        raise ValueError("Invalid draft name")
    d, info, meta = D._load(name)
    rows = next(g["value"] for g in meta["draft_materials"] if g["type"] == 0)
    return d, info, meta, rows


def probe(p):
    now = time.time_ns() // 1000
    cmd = [
        shutil.which("ffprobe")
        or "/Applications/CapCut.app/Contents/Resources/ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height:stream_side_data=rotation:format=duration:format_tags=creation_time,com.apple.quicktime.creationdate",
        "-of",
        "json",
        str(p),
    ]
    data = json.loads(subprocess.check_output(cmd, timeout=45))
    stream = data["streams"][0]
    width, height = stream["width"], stream["height"]
    if any(a.get("rotation", 0) % 180 for a in stream.get("side_data_list", [])):
        width, height = height, width
    tags = data["format"].get("tags", {})
    stamp = tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time")
    created = int(
        datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
        if stamp
        else p.stat().st_mtime
    )
    duration = round(float(data["format"]["duration"]) * 1000000)
    if min(width, height, duration) <= 0:
        raise ValueError(p)
    return dict(
        ai_group_type="",
        create_time=created,
        duration=duration,
        enter_from=0,
        extra_info=p.name,
        file_Path=str(p),
        height=height,
        id=str(uuid.uuid4()),
        import_time=now // 1000000,
        import_time_ms=now,
        item_source=1,
        material_color_tag="",
        md5="",
        metetype="video",
        roughcut_time_range=dict(duration=duration, start=0),
        sub_time_range=dict(duration=-1, start=-1),
        type=0,
        width=width,
    )


def register(name, paths):
    with LOCK:
        d, _, meta, rows = load(name)
        if not paths:
            raise ValueError("No supported videos")
        seen = {key(x["file_Path"]) for x in rows if x.get("file_Path")}
        added = []
        for path in paths:
            p = path.expanduser().resolve(strict=True)
            if not p.is_file() or p.suffix.lower() not in EXT:
                raise ValueError(str(p))
            if key(p) not in seen:
                added.append(probe(p))
                seen.add(key(p))
        added.sort(key=lambda x: (x["create_time"], x["extra_info"]))
        if added:
            store = d / "draft_virtual_store.json"
            folder = dict(
                creation_time=0,
                display_name="",
                filter_type=0,
                id="",
                import_time=0,
                import_time_us=0,
                material_color_tag="",
                sort_sub_type=0,
                sort_type=1,
                subdraft_filter_type=0,
            )
            virtual = (
                D._read_json(store)
                if store.exists()
                else dict(
                    draft_materials=[],
                    draft_virtual_store=[
                        dict(type=0, value=[folder]),
                        dict(type=1, value=[]),
                        dict(type=2, value=[]),
                    ],
                )
            )
            links = next(
                g["value"] for g in virtual["draft_virtual_store"] if g["type"] == 1
            )
            links.extend(dict(child_id=x["id"], parent_id="") for x in added)
            rows.extend(added)
            meta["tm_draft_modified"] = time.time_ns() // 1000
            meta["draft_timeline_materials_size_"] = int(
                meta.get("draft_timeline_materials_size_") or 0
            ) + sum(Path(x["file_Path"]).stat().st_size for x in added)
            D._write_json(store, virtual)
            D._write_json(d / "draft_meta_info.json", meta)
        return dict(
            added=len(added),
            skipped=len(paths) - len(added),
            ids=[x["id"] for x in added],
        )


def list_media(name):
    with LOCK:
        rows = load(name)[3]
        items = [
            dict(
                media_id=x["id"],
                path=x["file_Path"],
                duration_us=x["duration"],
                created=x["create_time"],
                available=Path(x["file_Path"]).is_file(),
            )
            for x in rows
            if x.get("metetype") == "video"
        ]
        return dict(count=len(items), items=items)


def append(name, media_id, has_audio):
    with LOCK:
        d, info, _, rows = load(name)
        x = next(
            (x for x in rows if x.get("metetype") == "video" and x["id"] == media_id),
            None,
        )
        if x is None or not Path(x["file_Path"]).is_file():
            raise ValueError("Unknown or unavailable video")
        sub = d / "Timelines" / str(info["id"])
        if sub.parent.exists() and (
            sub.parent.resolve() != (d / "Timelines").absolute()
            or sub.resolve().parent != sub.parent
            or not (sub / "draft_info.json").is_file()
            or D._read_json(sub / "draft_info.json") != info
        ):
            raise ValueError("Main timeline mismatch")
        result = D._add_visual(
            name=name,
            path=x["file_Path"],
            media_type="video",
            duration_seconds=x["duration"] / 1000000,
            source_start_seconds=0,
            has_audio=has_audio,
            width=x["width"],
            height=x["height"],
            start_seconds=None,
            track_index=0,
            local_media=x,
        )
        if sub.exists():
            for filename in (
                "draft_info.json",
                "draft_info.json.bak",
                "template-2.tmp",
            ):
                if (sub / filename).exists():
                    shutil.copyfile(d / "draft_info.json", sub / filename)
        return result
