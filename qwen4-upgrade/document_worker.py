"""Create DOCX, XLSX, PDF or TXT from one JSON argument (local managed Python)."""
import json
from pathlib import Path
import sys


def main():
    data = json.loads(sys.argv[1])
    path = Path(data["path"])
    path.parent.mkdir(parents=True, exist_ok=True)
    title = str(data.get("title") or path.stem)
    text = str(data.get("text") or "")
    rows = data.get("rows") or []
    suffix = path.suffix.casefold()
    if suffix == ".txt":
        path.write_text((title + "\n\n" + text).rstrip() + "\n", encoding="utf-8")
    elif suffix == ".docx":
        from docx import Document
        document = Document()
        document.add_heading(title, 0)
        for paragraph in text.split("\n"):
            document.add_paragraph(paragraph)
        if rows:
            table = document.add_table(rows=0, cols=max(len(row) for row in rows))
            table.style = "Table Grid"
            for source in rows:
                cells = table.add_row().cells
                for index, value in enumerate(source):
                    cells[index].text = str(value)
        document.save(path)
    elif suffix == ".xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = title[:31] or "Данные"
        if text:
            for line in text.split("\n"):
                sheet.append([line])
        for row in rows:
            sheet.append(list(row))
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="365F91")
        sheet.freeze_panes = "A2"
        for column in sheet.columns:
            letter = column[0].column_letter
            sheet.column_dimensions[letter].width = min(60, max(12, max(len(str(cell.value or "")) for cell in column) + 2))
        workbook.save(path)
    elif suffix == ".pdf":
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib import colors
        from matplotlib import font_manager
        font = font_manager.findfont("DejaVu Sans")
        pdfmetrics.registerFont(TTFont("LocalUnicode", font))
        styles = getSampleStyleSheet()
        for style in styles.byName.values():
            style.fontName = "LocalUnicode"
        story = [Paragraph(title, styles["Title"]), Spacer(1, 5 * mm)]
        story += [Paragraph(line or " ", styles["BodyText"]) for line in text.split("\n")]
        if rows:
            story.append(Table([[str(value) for value in row] for row in rows], repeatRows=1,
                               style=TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#365F91")),
                                                 ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                                 ("FONTNAME", (0, 0), (-1, -1), "LocalUnicode"),
                                                 ("FONTSIZE", (0, 0), (-1, -1), 8),
                                                 ("GRID", (0, 0), (-1, -1), .25, colors.grey)])))
        SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                          topMargin=18 * mm, bottomMargin=18 * mm, title=title).build(story)
    else:
        raise ValueError("Поддерживаются только .docx, .xlsx, .pdf и .txt")
    print(json.dumps({"path": str(path), "bytes": path.stat().st_size}, ensure_ascii=False))


if __name__ == "__main__":
    main()
