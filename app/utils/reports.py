"""
Step 9: Create downloadable Excel (.xlsx) and PDF (.pdf) attendance reports in memory.
We build the files in RAM (BytesIO) so we do not leave temporary files on disk.
"""

import io

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


def _excel_safe(val):
    """Neutralize spreadsheet formula injection (CWE-1236)."""
    text = str(val)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def build_excel_report(rows, date_from, date_to, division):
    """Create an Excel (.xlsx) file from attendance rows and return its bytes."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance Report"

    # Title rows at the top
    ws.append(["Walk-In Face Attendance Report"])
    ws["A1"].font = Font(size=14, bold=True)
    ws.append([f"Date Range: {date_from} to {date_to}", f"Division: {_excel_safe(division or 'All')}"])
    ws.append([])

    # Table header
    headers = ["Name", "Roll No", "Division", "Date", "Time In", "Status"]
    ws.append(headers)

    header_row = ws.max_row
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row, column=col_idx)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="left")

    # Data rows
    for row in rows:
        ws.append([
            _excel_safe(row["name"]),
            _excel_safe(row["roll_no"]),
            _excel_safe(row["division"]),
            _excel_safe(row["date"]),
            _excel_safe(row["time"]),
            _excel_safe(str(row["status"]).capitalize()),
        ])

    # Set clean column widths
    widths = [24, 14, 14, 16, 14, 12]
    for idx, width in enumerate(widths, start=1):
        col_letter = chr(64 + idx)
        ws.column_dimensions[col_letter].width = width

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.getvalue()


def build_pdf_report(rows, date_from, date_to, division):
    """Create a clean PDF report from attendance rows and return its bytes."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Title
    def _pdf_text(val):
        return str(val).encode("latin-1", "replace").decode("latin-1")

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "Walk-In Face Attendance Report", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    pdf.cell(
        0,
        7,
        _pdf_text(f"From: {date_from}   To: {date_to}   Division: {division or 'All'}   Total: {len(rows)}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    # Table header
    col_widths = [48, 26, 26, 32, 28, 24]
    headers = ["Name", "Roll No", "Division", "Date", "Time In", "Status"]

    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(240, 244, 248)
    for title, w in zip(headers, col_widths):
        pdf.cell(w, 8, title, border=1, fill=True)
    pdf.ln()

    # Table rows
    pdf.set_font("Helvetica", "", 9)
    if not rows:
        pdf.cell(sum(col_widths), 9, "No attendance records found for this filter.", border=1, align="C")
        pdf.ln()
    else:
        for row in rows:
            values = [
                _pdf_text(row["name"])[:24],
                _pdf_text(row["roll_no"])[:14],
                _pdf_text(row["division"])[:14],
                _pdf_text(row["date"]),
                _pdf_text(row["time"]),
                _pdf_text(row["status"]).capitalize(),
            ]
            for val, w in zip(values, col_widths):
                pdf.cell(w, 8, val, border=1)
            pdf.ln()

    return bytes(pdf.output())
