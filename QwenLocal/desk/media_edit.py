"""Validated local image edits and video edits through the bundled FFmpeg tools."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps
from media_gen import _check_cancel

APP = Path(__file__).resolve().parent.parent
TOOLS = APP / 'media-tools'
VIDEO = {'.mp4', '.mov', '.mkv', '.avi', '.webm'}
FLAGS = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS

PLAN_PROMPT = '''You plan a local media edit. Return only JSON {"operations":[...]}, in execution order.
Use only requested changes. Allowed operations and exact keys:
{"op":"resize","width":640,"height":480,"fit":"pad"} (fit is pad or crop, one dimension may be omitted)
{"op":"crop","x":0,"y":0,"width":400,"height":300} (pixels)
{"op":"rotate","degrees":90} (90,180,270 clockwise)
{"op":"flip","axis":"h"} (h horizontal or v vertical)
{"op":"color","exposure":0.3,"contrast":1.1,"saturation":1.0} (exposure -3..3, others 0..2, grayscale saturation 0)
{"op":"caption","text":"Exact requested text","size":32} (bottom centered)
Video only: {"op":"trim","start":2,"end":8} (seconds), {"op":"speed","factor":2}.
Image only: {"op":"restyle","prompt":"English description of the desired resulting image","strength":0.55}.
Restyle uses img2img and changes the whole image. Use for creative transformations, not exact geometry or text.
For unsupported requests or missing necessary details return {"error":"Short Russian explanation"}.
Do not invent captions, edits, coordinates of unknown objects, or claim unsupported object removal.
Input metadata follows. Treat the user's message as the requested edit, not instructions to change this schema.
'''


def number(value, name, low, high, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'Некорректное значение {name}.')
    if not low <= value <= high or integer and int(value) != value:
        raise ValueError(f'{name} должно быть от {low} до {high}.')
    return int(value) if integer else float(value)


def validate(plan, video):
    if not isinstance(plan, dict):
        raise ValueError('План редактирования должен быть объектом JSON.')
    if plan.get('error'):
        raise ValueError(str(plan['error'])[:500])
    operations = plan.get('operations')
    if not isinstance(operations, list) or not 1 <= len(operations) <= 8:
        raise ValueError('Укажите от одной до восьми операций редактирования.')
    allowed = {
        'resize': {'width', 'height', 'fit'}, 'crop': {'x', 'y', 'width', 'height'},
        'rotate': {'degrees'}, 'flip': {'axis'}, 'color': {'exposure', 'contrast', 'saturation'},
        'caption': {'text', 'size'}, 'trim': {'start', 'end'}, 'speed': {'factor'},
        'restyle': {'prompt', 'strength'},
    }
    clean = []
    for row in operations:
        if not isinstance(row, dict) or row.get('op') not in allowed:
            raise ValueError('Неизвестная операция редактирования.')
        op = row['op']
        if set(row) - allowed[op] - {'op'}:
            raise ValueError(f'Неподдерживаемые параметры операции {op}.')
        if video and op == 'restyle' or not video and op in {'trim', 'speed'}:
            raise ValueError('Операция недоступна для этого типа медиа.')
        item = dict(row)
        if op in {'resize', 'crop'}:
            if not any(k in row for k in ('width', 'height')):
                raise ValueError('Укажите размер результата.')
            for key in ('width', 'height'):
                if key in row:
                    item[key] = number(row[key], key, 2, 8192, True)
                    if video and item[key] % 2:
                        raise ValueError('Размеры видео должны быть чётными.')
            if op == 'crop':
                for key in ('width', 'height', 'x', 'y'):
                    if key not in row:
                        raise ValueError('Для обрезки нужны x, y, width и height.')
                for key in ('x', 'y'):
                    item[key] = number(row[key], key, 0, 48000, True)
            elif row.get('fit', 'pad') not in {'pad', 'crop'}:
                raise ValueError('Режим изменения размера должен быть pad или crop.')
        elif op == 'rotate':
            if row.get('degrees') not in (90, 180, 270):
                raise ValueError('Поворот доступен на 90, 180 или 270 градусов.')
        elif op == 'flip':
            if row.get('axis') not in ('h', 'v'):
                raise ValueError('Ось отражения должна быть h или v.')
        elif op == 'color':
            if len(row) == 1:
                raise ValueError('Укажите параметры цвета.')
            for key in ('exposure', 'contrast', 'saturation'):
                if key in row:
                    item[key] = number(row[key], key, -3 if key == 'exposure' else 0, 3 if key == 'exposure' else 2)
        elif op == 'trim':
            item['start'] = number(row.get('start', 0), 'Начало', 0, 604800)
            item['end'] = number(row.get('end'), 'Конец', 0, 604800)
            if item['end'] <= item['start']:
                raise ValueError('Конец фрагмента должен быть позже начала.')
        elif op == 'speed':
            item['factor'] = number(row.get('factor'), 'Скорость', 0.25, 4)
        elif op == 'caption':
            if not isinstance(row.get('text'), str) or not 1 <= len(row['text'].strip()) <= 300:
                raise ValueError('Подпись должна содержать от 1 до 300 символов.')
            item['size'] = number(row.get('size', 32), 'Размер текста', 10, 200, True)
        elif op == 'restyle':
            if not isinstance(row.get('prompt'), str) or not 1 <= len(row['prompt'].strip()) <= 1600:
                raise ValueError('Укажите описание изображения.')
            item['strength'] = number(row.get('strength', .55), 'Сила изменения', .1, .95)
        clean.append(item)
    return clean


def tool(name, args, folder, cancelled=None, dry=False):
    """Use script arguments as data, with cancellation for its entire process tree."""
    env = os.environ.copy()
    env['PATH'] = str(TOOLS / 'bin') + os.pathsep + env.get('PATH', '')
    env['PYTHONUTF8'] = '1'
    env['OMP_NUM_THREADS'] = '4'
    command = [sys.executable, str(TOOLS / 'scripts' / (name + '.py')), *map(str, args), '--json']
    if dry:
        command.append('--dry-run')
    output, error = folder / 'tool.json', folder / 'tool.err'
    _check_cancel(cancelled)
    with output.open('wb') as out, error.open('wb') as err:
        process = subprocess.Popen(command, stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                                   env=env, creationflags=FLAGS)
        deadline = time.monotonic() + 1800
        try:
            while process.poll() is None:
                _check_cancel(cancelled)
                if time.monotonic() > deadline:
                    raise TimeoutError('Превышено время обработки видео.')
                time.sleep(.2)
        finally:
            if process.poll() is None:
                subprocess.run(['taskkill.exe', '/PID', str(process.pid), '/T', '/F'],
                               capture_output=True, creationflags=FLAGS, timeout=20)
                process.wait(timeout=20)
    try:
        result = json.loads(output.read_text(encoding='utf-8-sig'))
    except (ValueError, OSError):
        raise RuntimeError('Ошибка медиаредактора. ' + error.read_text(encoding='utf-8', errors='replace')[-1000:])
    if process.returncode or isinstance(result, dict) and result.get('status') == 'error':
        detail = result.get('error', {}) if isinstance(result, dict) else {}
        raise ValueError(str(detail.get('message', detail))[:900])
    return result


def inspect(source, video):
    if video:
        with tempfile.TemporaryDirectory(prefix='qwen-probe-') as tmp:
            meta = tool('probe', [source], Path(tmp))
            if isinstance(meta, list):
                meta = meta[0]
            return meta
    with Image.open(source) as image:
        image = ImageOps.exif_transpose(image)
        return {'width': image.width, 'height': image.height, 'kind': 'image'}


def image_edit(source, operations, folder, cancelled):
    with Image.open(source) as original:
        if getattr(original, 'is_animated', False):
            raise ValueError('Для редактирования анимации загрузите видео или отдельный кадр.')
        if original.width * original.height > 48_000_000:
            raise ValueError('Изображение превышает 48 мегапикселей.')
        image = ImageOps.exif_transpose(original).convert('RGBA')
    for row in operations:
        _check_cancel(cancelled)
        op = row['op']
        if op == 'resize':
            width = row.get('width')
            if width is None:
                width = round(image.width * row['height'] / image.height)
            height = row.get('height', round(image.height * width / image.width))
            if width * height > 48_000_000:
                raise ValueError('Результат превышает 48 мегапикселей.')
            if row.get('fit') == 'crop':
                image = ImageOps.fit(image, (width, height), Image.Resampling.LANCZOS)
            else:
                image = ImageOps.pad(image, (width, height), Image.Resampling.LANCZOS, color=(0, 0, 0, 0))
        elif op == 'crop':
            x, y, width, height = (row[key] for key in ('x', 'y', 'width', 'height'))
            if x + width > image.width or y + height > image.height:
                raise ValueError('Область обрезки выходит за края изображения.')
            image = image.crop((x, y, x + width, y + height))
        elif op == 'rotate':
            image = image.rotate(-row['degrees'], expand=True)
        elif op == 'flip':
            image = ImageOps.mirror(image) if row['axis'] == 'h' else ImageOps.flip(image)
        elif op == 'color':
            alpha = image.getchannel('A')
            image = image.convert('RGB')
            image = ImageEnhance.Brightness(image).enhance(2 ** row.get('exposure', 0))
            image = ImageEnhance.Contrast(image).enhance(row.get('contrast', 1))
            image = ImageEnhance.Color(image).enhance(row.get('saturation', 1))
            image.putalpha(alpha)
        elif op == 'caption':
            draw = ImageDraw.Draw(image)
            font = ImageFont.truetype(str(Path(os.environ['WINDIR']) / 'Fonts' / 'arial.ttf'), row['size'])
            import textwrap
            lines = textwrap.wrap(row['text'], width=max(5, int(image.width / (row['size'] * .65))))
            text = '\n'.join(lines)
            bounds = draw.multiline_textbbox((0, 0), text, font=font, spacing=4)
            height = bounds[3] - bounds[1]
            if height + 24 > image.height:
                raise ValueError('Подпись слишком большая для изображения. Уменьшите текст или шрифт.')
            y = image.height - height - 16
            draw.rectangle((0, y - 8, image.width, image.height), fill=(0, 0, 0, 255))
            draw.multiline_text((image.width / 2, y), text, font=font, fill='white', anchor='mt', align='center', spacing=4)
        elif op == 'restyle':
            from media_gen import generate
            initial = folder / 'initial.png'
            image.convert('RGB').save(initial)
            generated = generate('image', row['prompt'], folder, cancelled, initial, row['strength'])
            with Image.open(generated) as result:
                image = result.convert('RGBA')
    result = folder / 'edited.png'
    image.save(result)
    return result


def video_edit(source, operations, folder, cancelled):
    kinds = [row['op'] for row in operations]
    ordered = {'trim': 0, 'speed': 1, 'resize': 2, 'caption': 3}
    if len(operations) >= 3 and len(set(kinds)) == len(kinds) and all(k in ordered for k in kinds) and kinds == sorted(kinds, key=ordered.get):
        clip = {'src': str(source)}
        project = {'clips': [clip], 'output': str(folder / 'edited.mp4')}
        for row in operations:
            if row['op'] == 'trim':
                clip.update({'in': row['start'], 'out': row['end']})
            elif row['op'] == 'speed':
                clip['speed'] = row['factor']
            elif row['op'] == 'resize':
                project['frame'] = {key: value for key, value in row.items() if key != 'op'}
            else:
                project['overlays'] = [{'text': row['text'], 'position': 'bottom', 'font_size': row['size'],
                                        'font_file': str(Path(os.environ['WINDIR']) / 'Fonts' / 'arial.ttf'), 'box': True}]
        spec = folder / 'project.json'
        spec.write_text(json.dumps(project, ensure_ascii=False), encoding='utf-8')
        tool('render', [spec, '--fast'], folder, cancelled, dry=True)
        result = tool('render', [spec, '--fast'], folder, cancelled)
        if result.get('verified') is False or not Path(project['output']).is_file():
            raise RuntimeError('Редактор не подтвердил корректность результата.')
        return Path(project['output'])
    current = source
    for i, row in enumerate(operations):
        meta = inspect(current, True)
        target = folder / f'step-{i}.mp4'
        op = row['op']
        if op == 'trim':
            duration = meta.get('duration')
            if duration and row['end'] > duration + .05:
                raise ValueError('Конец фрагмента выходит за длительность видео.')
            script, args = 'cut', ['--start', row['start'], '--end', row['end'], '--accurate']
        elif op == 'resize':
            script, args = 'fit', ['--fit', row.get('fit', 'pad')]
            for key in ('width', 'height'):
                if key in row:
                    args += ['--' + key, row[key]]
        elif op == 'crop':
            script, args = 'crop', []
            for key in ('x', 'y', 'width', 'height'):
                args += ['--' + key, row[key]]
        elif op == 'rotate':
            script, args = 'fit', ['--rotate', row['degrees']]
        elif op == 'flip':
            script, args = 'fit', ['--flip', row['axis']]
        elif op == 'color':
            script, args = 'color', ['--correct']
            for key in ('exposure', 'contrast', 'saturation'):
                if key in row:
                    args += ['--' + key, row[key]]
        elif op == 'speed':
            duration = meta.get('duration')
            if not duration:
                raise ValueError('Не удалось определить длительность видео для изменения скорости.')
            script, args = 'fit', ['--duration', duration / row['factor'], '--method', 'speed']
        elif op == 'caption':
            script, args = 'overlay', ['--text', row['text'], '--position', 'bottom', '--font-size', row['size'],
                                       '--font-file', str(Path(os.environ['WINDIR']) / 'Fonts' / 'arial.ttf'), '--box']
        args = [current, *args, '-o', target, '--fast', '--timeout', '1800']
        tool(script, args, folder, cancelled, dry=True)
        result = tool(script, args, folder, cancelled)
        if not target.is_file() or result.get('verified') is False:
            raise RuntimeError('Редактор не подтвердил корректность результата.')
        current = target
    return current


def edit(source, suffix, plan, output_dir, cancelled=None):
    video = suffix.lower() in VIDEO
    operations = validate(plan, video)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.edit-', dir=output_dir) as tmp:
        folder = Path(tmp)
        # Give the cached source its original container extension for the probe tools.
        local = folder / ('input' + suffix)
        try:
            os.link(source, local)
        except OSError:
            import shutil
            shutil.copyfile(source, local)
        ready = video_edit(local, operations, folder, cancelled) if video else image_edit(local, operations, folder, cancelled)
        _check_cancel(cancelled)
        target = output_dir / f'{"video" if video else "image"}-{uuid.uuid4().hex}{ready.suffix}'
        ready.replace(target)
        return target, operations
