"""Prepare locally uploaded images and representative video frames for Qwen-VL."""
from __future__ import annotations

import base64
from collections import defaultdict
from contextlib import contextmanager
from io import BytesIO
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
from xml.etree import ElementTree as ET

from PIL import Image, ImageOps


_IMAGE_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP", ".bmp": "BMP", ".gif": "GIF"}
_VIDEO_FORMATS = {".mp4": "mov", ".mov": "mov", ".mkv": "matroska", ".webm": "matroska", ".avi": "avi"}
_SVG = "http://www.w3.org/2000/svg"
_MAX_PIXELS = 48_000_000
_SIDE = 768
_FRACTIONS = (0.1, 0.5, 0.9)


def _label_time(seconds):
    millis = max(0, round(seconds * 1000))
    minutes, ms = divmod(millis, 60000)
    hours, mins = divmod(minutes, 60)
    return f"{hours:02d}:{mins:02d}:{ms // 1000:02d}.{ms % 1000:03d}"


def _selection(count, section):
    if section is None:
        return range(count)
    if isinstance(section, bool) or not isinstance(section, int) or not 1 <= section <= count:
        raise ValueError(f"Номер кадра должен быть от 1 до {count}.")
    return (section - 1,)


def _check_image(image):
    if image.width <= 0 or image.height <= 0 or image.width * image.height > _MAX_PIXELS:
        raise ValueError("Изображение превышает допустимый размер 48 мегапикселей.")


def _jpeg(image):
    _check_image(image)
    image = ImageOps.exif_transpose(image)
    image.thumbnail((_SIDE, _SIDE), Image.Resampling.LANCZOS)
    if image.mode in ("RGBA", "LA", "P"):
        rgba = image.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, "white")
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        image = canvas
    else:
        image = image.convert("RGB")
    result = BytesIO()
    image.save(result, format="JPEG", quality=90, optimize=True)
    return result.getvalue()


def _image(data, fmt, section):
    with Image.open(BytesIO(data), formats=[fmt]) as image:
        _check_image(image)
        if not getattr(image, "is_animated", False):
            _selection(1, section)
            return [{"label": "Изображение", "jpeg": _jpeg(image)}], f"Изображение {image.width}×{image.height}."
        # Delays in GIF, APNG and WebP may vary from frame to frame.
        starts, duration = [], 0.0
        while True:
            starts.append(duration)
            wait = image.info.get("duration", 100)
            duration += max(1, int(wait or 100)) / 1000
            if len(starts) >= 5000:
                raise ValueError("Анимация содержит 5000 или более кадров. Загрузите фрагмент.")
            try:
                image.seek(len(starts))
            except EOFError:
                break
        from bisect import bisect_right
        indexes = list(dict.fromkeys(max(0, bisect_right(starts, duration * f) - 1) for f in _FRACTIONS))
        frames = []
        for i in _selection(len(indexes), section):
            index = indexes[i]
            image.seek(index)
            frames.append({"label": f"Кадр {i + 1} · {_label_time(starts[index])}", "jpeg": _jpeg(image)})
        return frames, f"Анимация {_label_time(duration)}. Выбрано кадров: {len(frames)}. Звук не обрабатывается."


def _safe_svg(data):
    from defusedxml import ElementTree as safe_et
    if len(data) > 8 * 1024**2:
        raise ValueError("SVG превышает 8 МБ.")
    # Common SVG 1.0/1.1 exporters add this inert W3C declaration.
    data = re.sub(rb'<!DOCTYPE\s+svg\s+PUBLIC\s+"-//W3C//DTD SVG 1\.[01]//EN"\s+'
                  rb'"https?://www\.w3\.org/[^"<>]+"[\s]*>', b"", data, count=1)
    root = safe_et.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    def local(tag):
        return tag.rsplit("}", 1)[-1]
    if local(root.tag) != "svg":
        raise ValueError("В файле отсутствует корневой элемент SVG.")
    # Draw.io and Mermaid commonly put HTML labels inside foreignObject.
    # Convert plain text locally; scripts, HTML styles and HTML resources never reach the renderer.
    def sanitize_labels(parent, depth=0):
        if depth > 80:
            raise ValueError("Слишком много уровней вложенности SVG.")
        for child in list(parent):
            typ = local(child.tag)
            if typ == "metadata":
                parent.remove(child)
            elif typ == "foreignObject":
                fallback = local(parent.tag) == "switch" and any(local(e.tag) == "text" for e in parent)
                if fallback:
                    parent.remove(child)
                    continue
                text = " ".join(" ".join(child.itertext()).split())
                geom = []
                for key in ("x", "y", "width", "height"):
                    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)(?:px)?", child.get(key, "0").strip())
                    geom.append(float(match[1]) if match else 0)
                x, y, w, h = geom
                child.clear()
                child.tag = f"{{{_SVG}}}text"
                child.attrib.update({"x": str(x+w/2), "y": str(y+h/2+5), "text-anchor": "middle",
                                     "font-size": "14", "font-family": "Arial"})
                child.text = text
            else:
                sanitize_labels(child, depth+1)
    sanitize_labels(root)
    tags = set(("svg g defs title desc path rect circle ellipse line polyline polygon text tspan "
                "textPath marker linearGradient radialGradient stop clipPath mask pattern symbol use "
                "style switch a metadata image").split())
    def check_style(value):
        urls = re.findall(r"url\s*\(([^)]*)\)", value, re.I)
        if ("@" in value or "\\" in value or "/*" in value or
                any(not re.fullmatch(r"#[\w.:-]+", url.strip().strip("'\"").strip()) for url in urls)):
            raise ValueError("SVG содержит ссылку на внешний ресурс или неподдерживаемый стиль.")
    count = 0
    defs, refs = set(), set()
    for element in root.iter():
        count += 1
        typ = local(element.tag)
        if count > 40000 or typ not in tags:
            raise ValueError(f"SVG содержит неподдерживаемый элемент или слишком много элементов: {typ}.")
        if typ == "style":
            check_style(element.text or "")
        if "id" in element.attrib:
            defs.add(element.get("id"))
        for key, value in element.attrib.items():
            attribute = local(key).lower()
            if attribute.startswith("on") or attribute in {"base", "src"}:
                raise ValueError("SVG содержит активный обработчик или внешний источник.")
            if attribute == "href":
                if value.startswith("#"):
                    refs.add(value[1:])
                    continue
                if typ == "image" and re.fullmatch(r"data:image/(?:png|jpeg);base64,[a-zA-Z0-9+/=\s]+", value):
                    embedded = base64.b64decode(value.split(",", 1)[1])
                    with Image.open(BytesIO(embedded), formats=["PNG", "JPEG"]) as image:
                        _check_image(image)
                    continue
                raise ValueError("SVG содержит внешнюю ссылку. Вложите изображение в саму схему.")
            if attribute == "style" or "url" in value.lower():
                check_style(value)
    if refs - defs:
        raise ValueError("SVG ссылается на отсутствующий элемент.")
    return ET.tostring(root, encoding="utf-8")


def _svg(data, section):
    import pymupdf
    _selection(1, section)
    with pymupdf.open(stream=_safe_svg(data), filetype="svg") as graphic:
        page = graphic[0]
        side = max(page.rect.width, page.rect.height)
        if side <= 0 or not math.isfinite(side):
            raise ValueError("В SVG указан некорректный размер.")
        scale = _SIDE / side
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        return [{"label": "Схема SVG", "jpeg": pix.tobytes("jpeg", jpg_quality=92)}], "Схема SVG, локальная растеризация."


@contextmanager
def video_source(data, suffix):
    """Provide a temporary local container and its FFmpeg stream metadata."""
    import imageio_ffmpeg
    executable = imageio_ffmpeg.get_ffmpeg_exe()
    # A forced local container demuxer prevents uploads from being interpreted as playlists.
    base = [executable, "-hide_banner", "-nostdin", "-protocol_whitelist", "file,pipe",
            "-f", _VIDEO_FORMATS[suffix], "-threads", "2", "-max_pixels", str(_MAX_PIXELS)]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    with tempfile.TemporaryDirectory(prefix="qwen-video-") as tmp:
        path = Path(tmp) / ("input" + suffix)
        path.write_bytes(data)
        meta = subprocess.run([*base, "-i", str(path)], capture_output=True, timeout=25, creationflags=flags)
        report = meta.stderr.decode("utf-8", "replace")
        match = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", report)
        if not re.search(r"Stream #.*Video:", report):
            raise ValueError("FFmpeg не обнаружил доступной видеодорожки.")
        duration = int(match[1])*3600 + int(match[2])*60 + float(match[3]) if match else None
        start_match = re.search(r"Duration:.*?start:\s*(-?[\d.]+)", report)
        start = float(start_match[1]) if start_match else 0
        fps_match = re.search(r"Video:[^\r\n]*?(\d+(?:\.\d+)?) fps", report)
        fps = float(fps_match[1]) if fps_match else 25.0
        # Restrict the match to FFmpeg's actual stream descriptor.
        has_audio = re.search(r"^\s*Stream #0:\d+(?:\[[^\]\n]+\])?(?:\([^)\n]+\))?: Audio:", report, re.M) is not None
        yield base, path, duration, start, fps, has_audio, flags


def video_window(duration, start_seconds):
    if isinstance(start_seconds, bool) or not isinstance(start_seconds, (int, float)):
        raise ValueError("Укажите время начала в секундах.")
    if not math.isfinite(start_seconds) or start_seconds < 0 or (duration is not None and start_seconds >= duration):
        raise ValueError("Начало интервала находится за пределами видео.")
    end = start_seconds + 180 if duration is None else min(duration, start_seconds + 180)
    return float(start_seconds), float(end)


def _video(data, suffix, section, timeline=False, start_seconds=None):
    with video_source(data, suffix) as (base, path, duration, start, fps, has_audio, flags):
        last = max(0, duration - 1 / max(fps, 1)) if duration is not None else 0
        requested = None if start_seconds is None else video_window(duration, start_seconds)
        if requested:
            left, right = requested
            times = [max(left, min(last, left + f*(right-left))) for f in _FRACTIONS] if duration else [left]
        elif timeline and duration and duration > 90:
            count = min(15, max(5, math.ceil(duration/30)))
            times = [min(last, (i + .5)*duration/count) for i in range(count)]
        else:
            times = [min(last, f * duration) for f in _FRACTIONS] if duration else [0]
        times = list(dict.fromkeys(times))
        scale = ("scale=w='max(2,trunc(min(768,768*dar)/2)*2)':"
                 "h='max(2,trunc(min(768,768/dar)/2)*2)',setsar=1,showinfo")
        def decode(target):
            result = subprocess.run([
                *base, "-ss", f"{target:.6f}", "-copyts", "-i", str(path),
                "-map", "0:V:0", "-an", "-sn", "-dn", "-vf", scale, "-frames:v", "1",
                "-threads", "1", "-fps_mode", "passthrough", "-c:v", "mjpeg", "-q:v", "3",
                "-f", "image2pipe", "pipe:1"
            ], capture_output=True, timeout=55, creationflags=flags)
            log = result.stderr.decode("utf-8", "replace")
            pts = re.search(r"\bn:\s*0\s+pts:\s*-?\d+\s+pts_time:([-+\d.eE]+)", log)
            if result.returncode or not result.stdout.startswith(b"\xff\xd8") or not pts:
                return None
            return max(0.0, float(pts[1]) - start), result.stdout
        frames, used = [], set()
        for i in _selection(len(times), section):
            target = times[i]
            item = decode(target)
            if item is None and target > 0:
                item = decode(max(0, target - max(.5, 1/max(fps, 1))))
            if item is None:
                raise ValueError("FFmpeg не смог прочитать кадр видео. Проверьте целостность файла и видеокодек.")
            timestamp, jpeg = item
            if timestamp not in used:
                frames.append({"label": f"Кадр {i+1} · {_label_time(timestamp)}", "jpeg": jpeg})
                used.add(timestamp)
    length = _label_time(duration) if duration is not None else "длительность неизвестна"
    audio = "Есть звуковая дорожка." if has_audio else "Звуковой дорожки нет."
    interval = f" Интервал {_label_time(requested[0])}–{_label_time(requested[1])}." if requested else ""
    return frames, f"Видео {length}.{interval} Выбрано кадров: {len(frames)}. {audio}"


def prepare_visual(name: str, data: bytes, section: int | None = None) -> tuple[list[dict], str]:
    """section selects one 1-based representative frame from the default sample."""
    suffix = Path(name).suffix.lower()
    if suffix in _IMAGE_FORMATS:
        return _image(data, _IMAGE_FORMATS[suffix], section)
    if suffix == ".svg":
        return _svg(data, section)
    if suffix in _VIDEO_FORMATS:
        return _video(data, suffix, section)
    raise ValueError("Для просмотра выберите изображение, схему SVG или поддерживаемое видео.")


def timeline_views(name: str, data: bytes, start_seconds: float | None = None) -> tuple[list[dict], str]:
    """Return a time-addressable selection of up to fifteen actual video frames."""
    suffix = Path(name).suffix.lower()
    if suffix in _VIDEO_FORMATS:
        return _video(data, suffix, None, timeline=True, start_seconds=start_seconds)
    if start_seconds is not None:
        raise ValueError("Выбор времени доступен для видео.")
    return prepare_visual(name, data)


def render_diagram(spec: dict, output: Path) -> Path:
    """Write an SVG from nodes [{id,label}] and directed edges [{from,to,label?}]."""
    if not isinstance(spec, dict):
        raise ValueError("Описание схемы должно быть объектом JSON.")
    nodes, links = spec.get("nodes"), spec.get("edges", [])
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 32 or not isinstance(links, list) or len(links) > 64:
        raise ValueError("Схема может содержать 1–32 узла и до 64 связей.")
    def clean(value, limit, required=True):
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError("Подпись или идентификатор схемы имеет недопустимый формат.")
        value = " ".join(value.split())
        if (required and not value) or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", value):
            raise ValueError("В схеме присутствует пустое или недопустимое значение.")
        return value
    names = {}
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("Узел должен содержать id и label.")
        key = clean(node.get("id"), 128)
        if key in names:
            raise ValueError("Идентификаторы узлов должны быть уникальными.")
        names[key] = clean(node.get("label"), 220)
    edges, parents = [], defaultdict(set)
    for item in links:
        if not isinstance(item, dict):
            raise ValueError("Связь должна содержать поля from и to.")
        source, target = clean(item.get("from"), 128), clean(item.get("to"), 128)
        if source not in names or target not in names:
            raise ValueError("Связь указывает на отсутствующий узел.")
        edges.append((source, target, clean(item.get("label", ""), 90, required=False)))
        if source != target:
            parents[target].add(source)
    # Kahn layers group independent branches. Break cycles in input order.
    layers, remaining = [], list(names)
    while remaining:
        left = set(remaining)
        batch = [key for key in remaining if not parents[key].intersection(left)] or [remaining[0]]
        for i in range(0, len(batch), 4):
            layers.append(batch[i:i+4])
        remaining = [key for key in remaining if key not in batch]
    wrapped = {key: textwrap.wrap(name, width=20) for key, name in names.items()}
    rank = {key: r for r, layer in enumerate(layers) for key in layer}
    # Allocate separate horizontal lanes to connections passing through each gap.
    slots = defaultdict(int)
    def gap_slot(gap):
        slot = slots[gap]
        slots[gap] += 1
        return slot
    routes, detours = [], 0
    for source, target, label in edges:
        a, b = rank[source], rank[target]
        departure = gap_slot(a)
        if b == a + 1:
            routes.append((source, target, label, departure, departure, None))
        else:
            arrival = gap_slot(b - 1)
            routes.append((source, target, label, departure, arrival, detours))
            detours += 1
    width, horizontal_gap = 228, 64
    grid_width = max(len(layer) * (width + horizontal_gap) - horizontal_gap for layer in layers)
    margin = 52
    diagram_width = 2 * margin + grid_width + (64 + 26 * detours if detours else 0)
    pos, gap_y = {}, {}
    y = margin
    gap_y[-1] = y
    y += slots[-1] * 35
    for r, layer in enumerate(layers):
        row_h = max(68, max(len(wrapped[key]) for key in layer) * 23 + 32)
        row_w = len(layer) * (width + horizontal_gap) - horizontal_gap
        start_x = margin + (grid_width - row_w) / 2
        for col, key in enumerate(layer):
            pos[key] = (start_x + col * (width + horizontal_gap), y, row_h)
        gap_y[r] = y + row_h + 19
        y += row_h + 38 + max(1, slots[r]) * 35
    height = max(p[1] + p[2] for p in pos.values()) + margin + slots[len(layers)-1]*35
    ET.register_namespace("", _SVG)
    root = ET.Element(f"{{{_SVG}}}svg", {"width": str(diagram_width), "height": str(height),
                                        "viewBox": f"0 0 {diagram_width} {height}", "role": "img"})
    def el(tag, **attrs):
        return ET.SubElement(root, f"{{{_SVG}}}{tag}", {k.replace("_", "-"): str(v) for k, v in attrs.items()})
    if spec.get("title"):
        el("title").text = clean(spec["title"], 220)
    el("rect", x=0, y=0, width=diagram_width, height=height, fill="#ffffff")
    outgoing, incoming = defaultdict(list), defaultdict(list)
    for nr, (source, target, _) in enumerate(edges):
        outgoing[source].append(nr)
        incoming[target].append(nr)
    def port(key, nr, side):
        order = outgoing[key] if side == "out" else incoming[key]
        x, y, h = pos[key]
        return x + width * (order.index(nr) + 1) / (len(order) + 1), y + h if side == "out" else y
    labels = []
    for nr, (source, target, label, departure, arrival, detour) in enumerate(routes):
        ax, ay = port(source, nr, "out")
        bx, by = port(target, nr, "in")
        via_y = gap_y[rank[source]] + departure * 35
        points = [(ax, ay), (ax, via_y)]
        if detour is not None:
            side_x = margin + grid_width + 32 + detour * 26
            end_y = gap_y[rank[target]-1] + arrival * 35 - (15 if rank[target] == 0 else 0)
            points.extend(((side_x, via_y), (side_x, end_y), (bx, end_y)))
            label_x = (ax + side_x) / 2
        else:
            points.append((bx, via_y))
            label_x = (ax + bx) / 2
        points.append((bx, by-6))
        el("polyline", points=" ".join(f"{x:.1f},{v:.1f}" for x, v in points), fill="none",
           stroke="#536c89", stroke_width=2.4, stroke_linejoin="round")
        el("polygon", points=f"{bx},{by} {bx-5},{by-9} {bx+5},{by-9}", fill="#536c89")
        if label:
            labels.append((label_x, via_y-5, label))
    for x, y, label in labels:
        # Keep labels inside the viewport, including long labels on single-column chains.
        max_chars = max(14, min(60, (diagram_width-16)//8))
        lines = textwrap.wrap(label, width=max_chars)
        label_width = min(diagram_width-8, max(len(s) for s in lines)*8.4+10)
        x = max(4+label_width/2, min(diagram_width-4-label_width/2, x))
        el("rect", x=x-label_width/2, y=y-13, width=label_width, height=len(lines)*16+1, fill="#ffffff")
        for i, line in enumerate(lines):
            el("text", x=x, y=y+i*16, text_anchor="middle", font_family="Arial", font_size=14, fill="#344861").text = line
    for key, (x, y, node_height) in pos.items():
        el("rect", x=x, y=y, rx=10, width=width, height=node_height,
           fill="#f0f5fb", stroke="#456280", stroke_width=1.7)
        lines = wrapped[key]
        baseline = y + (node_height - (len(lines)-1)*23)/2 + 6
        for i, line in enumerate(lines):
            el("text", x=x+width/2, y=baseline+i*23, text_anchor="middle", font_family="Arial",
               font_size=18, fill="#132b44").text = line
    content = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".svg", delete=False) as tmp:
        partial = Path(tmp.name)
    try:
        partial.write_bytes(content)
        os.replace(partial, output)
    finally:
        partial.unlink(missing_ok=True)
    return output
