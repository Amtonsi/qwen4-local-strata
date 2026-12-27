"""Local document import and export for the Qwen desktop chat."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, time
from io import BytesIO
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile
import zipfile


_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_PKG = "{http://schemas.microsoft.com/office/2006/xmlPackage}"
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_SECTION_SIZE = 3400


def _sections(label, lines):
    sections, group, size = [], [], 0
    for line in lines:
        if not line.strip():
            continue
        if group and size + len(line) > _SECTION_SIZE:
            sections.append({"label": label, "text": "\n".join(group)})
            group, size = [], 0
        group.append(line)
        size += len(line) + 1
    if group:
        sections.append({"label": label, "text": "\n".join(group)})
    return sections


def _xml(data):
    from lxml import etree
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    return etree.fromstring(data, parser)


@contextmanager
def _office_zip(data):
    with zipfile.ZipFile(BytesIO(data)) as package:
        if sum(entry.file_size for entry in package.infolist()) > 384 * 1024**2:
            raise ValueError("Распакованный документ превышает 384 МБ. Разделите его на части.")
        yield package


def _word_blocks(parent):
    for node in parent:
        if node.tag == _NS + "p":
            text = []
            for child in node.iter():
                if child.tag == _NS + "t":
                    text.append(child.text or "")
                elif child.tag == _NS + "tab":
                    text.append("\t")
                elif child.tag in (_NS + "br", _NS + "cr"):
                    text.append("\n")
            yield "p", "".join(text).strip()
        elif node.tag == _NS + "tbl":
            rows = []
            for row in node.findall(_NS + "tr"):
                cells = []
                for cell in row.findall(_NS + "tc"):
                    parts = []
                    for kind, content in _word_blocks(cell):
                        parts.append(content if kind == "p" else " / ".join(content))
                    cells.append(" ".join(filter(None, parts)))
                if any(cells):
                    rows.append(" | ".join(cells))
            yield "table", rows
        elif node.tag in {_NS + tag for tag in ("document", "body", "sdt", "sdtContent", "ins", "customXml", "footnote", "endnote")}:
            yield from _word_blocks(node)


def _word_part(root, label):
    sections, paragraphs, table_index = [], [], 0
    for kind, content in _word_blocks(root):
        if kind == "p":
            paragraphs.append(content)
        else:
            sections.extend(_sections(label, paragraphs))
            paragraphs.clear()
            table_index += 1
            sections.extend(_sections(f"{label}, таблица {table_index}", content))
    sections.extend(_sections(label, paragraphs))
    return sections


def _word_parts(main, extra):
    sections = _word_part(main, "Документ")
    for name, root in extra:
        base = Path(name).stem
        title = next((label for prefix, label in (
            ("header", "Верхний колонтитул"), ("footer", "Нижний колонтитул"),
            ("footnotes", "Сноски"), ("endnotes", "Концевые сноски"),
        ) if base.startswith(prefix)), None)
        if title:
            sections.extend(_word_part(root, title))
    return sections


def _is_extra(name):
    return re.fullmatch(r"/?word/(?:header\d+|footer\d+|footnotes|endnotes)\.xml", name) is not None


def _docx(data):
    with _office_zip(data) as package:
        return _word_parts(
            _xml(package.read("word/document.xml")),
            ((name, _xml(package.read(name))) for name in package.namelist() if _is_extra(name)),
        )


def _word_worker(operation, folder):
    import win32api
    import win32com.client
    import win32con
    import win32job
    import win32process

    word = win32com.client.DispatchEx("Word.Application")
    try:
        word.Visible = False
        word.DisplayAlerts = 0
        word.AutomationSecurity = 3
        # The job owns only this private Word instance. A worker timeout closes it.
        blank = word.Documents.Add(Visible=False)
        _, pid = win32process.GetWindowThreadProcessId(blank.Windows(1).Hwnd)
        job = win32job.CreateJobObject(None, f"QwenLocal-Word-{os.getpid()}-{pid}")
        limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
        process = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid)
        win32job.AssignProcessToJobObject(job, process)
        process.Close()
        if operation == "read-doc":
            view = word.ProtectedViewWindows.Open(
                str(folder / "input.doc"), False, "QwenLocal-NoPassword", False
            )
            try:
                (folder / "result.xml").write_text(view.Document.Content.WordOpenXML, encoding="utf-8")
            finally:
                view.Close()
        else:
            document = word.Documents.Open(
                str(folder / "input.docx"), ReadOnly=True, AddToRecentFiles=False, Visible=False
            )
            try:
                document.SaveAs2(str(folder / "result.doc"), 0, AddToRecentFiles=False)
            finally:
                document.Close(0)
        blank.Close(0)
    finally:
        word.Quit(0)


def _convert_word(data, operation):
    reading = operation == "read-doc"
    with tempfile.TemporaryDirectory(prefix="qwen-word-") as tmp:
        folder = Path(tmp)
        (folder / ("input.doc" if reading else "input.docx")).write_bytes(data)
        try:
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), operation, tmp],
                stdin=subprocess.DEVNULL, capture_output=True, timeout=90,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Microsoft Word не завершил обработку DOC за 90 секунд.") from exc
        if proc.returncode:
            detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
            raise ValueError("Не удалось обработать DOC в Microsoft Word. " + (detail[-1][:350] if detail else ""))
        return (folder / ("result.xml" if reading else "result.doc")).read_bytes()


def _doc(data):
    root = _xml(_convert_word(data, "read-doc"))
    parts = {}
    for part in root.findall(_PKG + "part"):
        name = part.get(_PKG + "name", "")
        if name == "/word/document.xml" or _is_extra(name):
            xml = part.find(_PKG + "xmlData")
            if xml is not None and len(xml):
                parts[name] = xml[0]
    return _word_parts(parts.pop("/word/document.xml"), parts.items())


def _display(value):
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        return str(value.date()) if value.time() == time() else value.isoformat(sep=" ")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _formatted(value, number_format):
    if isinstance(value, (float, int)) and not isinstance(value, bool):
        code = (number_format or "").split(";")[0]
        if re.search(r"(?<!\\)%", code) and '"' not in code:
            return f"{value * 100:.12g}%"
        if re.fullmatch(r"0{2,}", code) and value == int(value):
            return f"{int(value):0{len(code)}d}"
    return value


def _sheet_sections(name, rows):
    from openpyxl.utils import get_column_letter
    sections, group, size, start, end = [], [], 0, 0, 0
    for row_num, values in rows:
        cells = [f"{get_column_letter(col)}={_display(value)}" for col, value in values
                 if value is not None and value != ""]
        if not cells:
            continue
        line = f"{row_num} | " + "\t".join(cells)
        if group and size + len(line) > _SECTION_SIZE:
            sections.append({"label": f"Лист «{name}», строки {start}–{end}", "text": "\n".join(group)})
            group, size = [], 0
        if not group:
            start = row_num
        end = row_num
        group.append(line)
        size += len(line) + 1
    if group:
        sections.append({"label": f"Лист «{name}», строки {start}–{end}", "text": "\n".join(group)})
    return sections


def _xlsx(data):
    from openpyxl import load_workbook
    with _office_zip(data):
        pass
    formulas = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        cached = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            sections = []
            for sheet, values_sheet in zip(formulas.worksheets, cached.worksheets):
                # Third-party files may declare dimension A1 regardless of their contents.
                sheet.reset_dimensions()
                values_sheet.reset_dimensions()
                def rows():
                    for number, (row, values) in enumerate(zip(sheet.values, values_sheet.rows), 1):
                        cells = []
                        for column, (formula, cell) in enumerate(zip(row, values), 1):
                            value = _formatted(cell.value, cell.number_format)
                            if hasattr(formula, "text"):
                                formula = formula.text
                            if isinstance(formula, str) and formula.startswith("=") and value != formula:
                                value = f"{_display(value)} ({formula})" if value is not None else formula
                            cells.append((column, value))
                        yield number, cells
                sections.extend(_sheet_sections(sheet.title, rows()))
            return sections
        finally:
            cached.close()
    finally:
        formulas.close()


def _xls(data):
    import xlrd
    book = xlrd.open_workbook(file_contents=data, on_demand=True, ragged_rows=True, formatting_info=True)
    try:
        sections = []
        for name in book.sheet_names():
            sheet = book.sheet_by_name(name)
            def rows():
                for row_idx in range(sheet.nrows):
                    cells = []
                    for idx, cell in enumerate(sheet.row(row_idx), 1):
                        value = cell.value
                        if cell.ctype == xlrd.XL_CELL_DATE:
                            value = xlrd.xldate_as_datetime(value, book.datemode)
                            if cell.value < 1:
                                value = value.time()
                        elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                            value = bool(value)
                        elif cell.ctype == xlrd.XL_CELL_ERROR:
                            value = xlrd.error_text_from_code.get(value, "#ERROR")
                        elif cell.ctype == xlrd.XL_CELL_NUMBER:
                            style = book.xf_list[cell.xf_index]
                            fmt = book.format_map.get(style.format_key)
                            value = _formatted(value, fmt.format_str if fmt else "")
                        cells.append((idx, value))
                    yield row_idx + 1, cells
            sections.extend(_sheet_sections(name, rows()))
            book.unload_sheet(name)
        return sections
    finally:
        book.release_resources()


def _ocr_page(page):
    from pymupdf import Matrix, csRGB
    script = Path(__file__).resolve().with_name("document_ocr.ps1")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    with tempfile.TemporaryDirectory(prefix="qwen-ocr-") as tmp:
        path = Path(tmp) / "page.png"
        # WinRT OCR limits either side to 4096 pixels.
        zoom = min(3.0, 4000 / max(page.rect.width, page.rect.height))
        page.get_pixmap(matrix=Matrix(zoom, zoom), colorspace=csRGB, alpha=False).save(path)
        proc = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(script), str(path)], stdin=subprocess.DEVNULL,
            capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode:
            raise ValueError("Windows не смогла распознать страницу. Проверьте компонент OCR в параметрах языка.")
        return "\n".join(s.strip() for s in proc.stdout.decode("utf-8-sig").splitlines() if s.strip())


def _pdf(data, *, web=False):
    import pymupdf
    sections = []
    remaining = 100_000
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("PDF защищён паролем. Откройте его и сохраните доступную копию.")
        pages = range(min(len(pdf),40) if web else len(pdf))
        for index in pages:
            page = pdf[index]
            i = index + 1
            label = f"Страница {i}"
            text = page.get_text("text", sort=True).strip()
            images = page.get_image_info() if not web and len(text) < 120 else []
            scan = images and (not text or any(
                pymupdf.Rect(image["bbox"]).get_area() > page.rect.get_area() * 0.45 for image in images
            ))
            if not web and (scan or (not text and page.get_drawings())):
                ocr = _ocr_page(page)
                if ocr:
                    label += " (OCR)"
                    compact = lambda s: "".join(s.casefold().split())
                    if text and compact(text) not in compact(ocr):
                        text += "\n" + ocr
                    else:
                        text = ocr
            if text:
                if web:
                    text = text[:remaining]
                    remaining -= len(text)
                sections.append({"label": label, "text": text})
                if web and remaining == 0:
                    break
    return sections


def extract_web_pdf(data):
    import pymupdf
    try:
        sections = _pdf(data, web=True)
    except (pymupdf.FileDataError, RuntimeError) as error:
        raise ValueError("Не удалось прочитать PDF по ссылке.") from error
    if not sections:
        raise ValueError("У PDF нет читаемого текстового слоя. Скачайте его и прикрепите как файл для распознавания.")
    return sections


def _plain(data):
    encodings = ("utf-16",) if data.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "cp1251")
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("Не удалось определить кодировку текста.")


def extract(name: str, data: bytes) -> list[dict[str, str]]:
    suffix = Path(name).suffix.lower()
    if suffix in (".txt", ".csv", ".tsv", ".md"):
        sections = _sections("Текст", _plain(data).splitlines())
    else:
        reader = {".pdf": _pdf, ".doc": _doc, ".docx": _docx, ".xlsx": _xlsx, ".xls": _xls}.get(suffix)
        if reader is None:
            raise ValueError("Формат файла не поддерживается.")
        sections = reader(data)
    if not sections:
        raise ValueError("В файле не найден читаемый текст или заполненные ячейки.")
    return sections


def _pipe_cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith(r"\|"):
        line = line[:-1]
    return [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", line)]


def _inline(text):
    # Keep literal markup in code blocks; remove common emphasis from prose.
    return re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)


def _blocks(text):
    lines = _CONTROL.sub("", text).splitlines()
    pos, fence = 0, None
    while pos < len(lines):
        raw = lines[pos]
        line = raw.strip()
        pos += 1
        marker = re.match(r"^(\x60{3,}|~{3,})", line)
        if marker and (fence is None or marker[1].startswith(fence)):
            fence = marker[1] if fence is None else None
            continue
        if fence:
            yield "code", raw
            continue
        if "|" in line and pos < len(lines) and "|" in lines[pos]:
            first, divider = _pipe_cells(line), _pipe_cells(lines[pos])
            if len(divider) == len(first) and all(re.fullmatch(r":?-{2,}:?", c) for c in divider):
                rows = [[_inline(cell) for cell in first]]
                pos += 1
                while pos < len(lines) and "|" in lines[pos] and lines[pos].strip():
                    row = _pipe_cells(lines[pos])
                    if len(row) != len(first):
                        break
                    rows.append([_inline(cell) for cell in row])
                    pos += 1
                yield "table", rows
                continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            yield "heading", (len(heading[1]), _inline(heading[2]))
        else:
            yield "line", _inline(raw)


def _export_docx(text):
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    for kind, value in _blocks(text):
        if kind == "table":
            table = doc.add_table(rows=0, cols=len(value[0]))
            table.style = "Light Shading Accent 1"
            for idx, row in enumerate(value):
                for cell, content in zip(table.add_row().cells, row):
                    run = cell.paragraphs[0].add_run(content)
                    run.bold = idx == 0
        elif kind == "heading":
            level, title = value
            doc.add_heading(title, level)
        else:
            paragraph = doc.add_paragraph()
            run = paragraph.add_run(value)
            if kind == "code":
                run.font.name, run.font.size = "Consolas", Pt(10)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def _export_pdf(text):
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    fonts = Path(os.environ["SystemRoot"]) / "Fonts"
    for alias, filename in (("QwenArial", "arial.ttf"), ("QwenArialBold", "arialbd.ttf")):
        if alias not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(alias, str(fonts / filename)))
    normal = ParagraphStyle("Body", fontName="QwenArial", fontSize=10.5, leading=15,
                            alignment=TA_LEFT, spaceAfter=5)
    cell = ParagraphStyle("Cell", parent=normal, fontSize=9, leading=12, spaceAfter=0)
    header = ParagraphStyle("Header", parent=cell, fontName="QwenArialBold")
    stream = BytesIO()
    document = SimpleDocTemplate(stream, pagesize=A4, leftMargin=19*mm, rightMargin=19*mm,
                                 topMargin=18*mm, bottomMargin=18*mm)
    story = []
    for kind, value in _blocks(text):
        if kind == "table" and len(value[0]) <= 10:
            widths = [max(7, min(42, max(len(row[col]) for row in value))) for col in range(len(value[0]))]
            usable = document.width - 12
            col_widths = [usable * w / sum(widths) for w in widths]
            rows = [[Paragraph(escape(part), header if idx == 0 else cell) for part in row]
                    for idx, row in enumerate(value)]
            table = LongTable(rows, colWidths=col_widths, repeatRows=int(len(rows) > 1), splitInRow=1,
                              hAlign="LEFT", style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8edf3")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b0bbc7")),
                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.extend((table, Spacer(1, 8)))
        elif kind == "table":
            for row in value:
                story.append(Paragraph(escape(" | ".join(row)), normal))
        elif kind == "heading":
            level, title = value
            size = max(11, 18 - 2 * (level - 1))
            heading = ParagraphStyle("Title", parent=normal, fontName="QwenArialBold",
                                     fontSize=size, leading=size + 4, spaceBefore=7)
            story.append(Paragraph(escape(title), heading))
        elif value:
            content = escape(value)
            if kind == "code":
                content = content.replace(" ", "&#160;").replace("\t", "&#160;" * 4)
            story.append(Paragraph(content, normal))
        else:
            story.append(Spacer(1, 5))
    document.build(story)
    return stream.getvalue()


def _excel_value(text):
    raw = text.strip()
    number = raw.replace("\u2212", "-")
    percentage = number.endswith("%")
    if percentage:
        number = number[:-1].rstrip()
    if re.fullmatch(r"[+-]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:[ \u00a0\u202f]\d{3})+)(?:[,.]\d+)?", number):
        number = re.sub(r"[ \u00a0\u202f]", "", number).replace(",", ".")
        if sum(ch.isdigit() for ch in number) <= 15:
            value = float(number) if "." in number or percentage else int(number)
            if percentage:
                return value / 100, "0.##%"
            return value, None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            return date.fromisoformat(raw), "yyyy-mm-dd"
        except ValueError:
            pass
    return text, None


def _export_xlsx(text):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = "Результат"
    widths, first_table, current = {}, None, 0
    def add_row(row, emphasis=False, numeric=False):
        nonlocal current
        if len(row) > 16384:
            raise ValueError("Строка содержит больше 16 384 столбцов Excel.")
        current += 1
        if current > 1048576:
            raise ValueError("Ответ превышает предельное число строк Excel.")
        for col, content in enumerate(row, 1):
            if len(content) > 32767:
                raise ValueError("Текст в одной ячейке превышает ограничение Excel в 32 767 знаков.")
            value, fmt = _excel_value(content) if numeric else (content, None)
            target = sheet.cell(current, col, value)
            if isinstance(value, str):
                # Keep a model-generated formula or hyperlink as literal text.
                target.data_type = "s"
            if fmt:
                target.number_format = fmt
            target.alignment = Alignment(vertical="top", wrap_text=True)
            if emphasis:
                target.font = Font(bold=True, color="203349")
                target.fill = PatternFill("solid", fgColor="E8EDF3")
            widths[col] = max(widths.get(col, 0), min(72, max(10, len(content) + 2)))
    for kind, value in _blocks(text):
        if kind == "table":
            if first_table is None:
                first_table = current + 1
            for idx, row in enumerate(value):
                add_row(row, emphasis=idx == 0, numeric=idx > 0)
        elif kind == "heading":
            add_row([value[1]], emphasis=True)
        elif kind == "line" and "\t" in value:
            add_row(value.split("\t"), numeric=True)
        else:
            add_row([value])
    for col, width in widths.items():
        sheet.column_dimensions[get_column_letter(col)].width = width
    if first_table == 1:
        sheet.freeze_panes = "A2"
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def export(format: str, text: str) -> bytes:
    fmt = format.lower().lstrip(".")
    if not text.strip():
        raise ValueError("Нечего сохранять в документ.")
    if fmt == "doc":
        return _convert_word(_export_docx(text), "write-doc")
    writer = {"pdf": _export_pdf, "docx": _export_docx, "xlsx": _export_xlsx}.get(fmt)
    if writer is None:
        raise ValueError("Для сохранения выберите PDF, DOC, DOCX или XLSX.")
    return writer(text)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("read-doc", "write-doc"):
        raise SystemExit(2)
    sys.stderr.reconfigure(encoding="utf-8")
    _word_worker(sys.argv[1], Path(sys.argv[2]))
