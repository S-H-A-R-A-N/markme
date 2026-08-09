"""
reports.py
----------
Excel report generation for MarkMe Student Portal.
Produces styled .xlsx files for:
  • Daily Attendance Report  – all classes + per-student status for one date
  • Monthly Attendance Report – per-student, per-subject summary for one month
"""

import io
import logging
from datetime import datetime
from collections import defaultdict

import openpyxl
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side, GradientFill
)
from openpyxl.utils import get_column_letter
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.series import DataPoint

logger = logging.getLogger(__name__)

# ─────────────────────── COLOUR PALETTE ──────────────────────────────────────
C_HEADER_BG    = "1E293B"   # Dark navy
C_HEADER_FG    = "F8FAFC"   # White
C_SUBHEADER_BG = "3B82F6"   # Blue
C_SUBHEADER_FG = "FFFFFF"

C_PRESENT      = "D1FAE5"   # Light green
C_PRESENT_FG   = "065F46"
C_ABSENT       = "FEE2E2"   # Light red
C_ABSENT_FG    = "991B1B"
C_OD           = "FEF3C7"   # Light amber
C_OD_FG        = "92400E"
C_LEAVE        = "EDE9FE"   # Light purple
C_LEAVE_FG     = "5B21B6"

C_WARN         = "FEF9C3"   # Yellow row (< 75%)
C_CRIT         = "FFE4E6"   # Red row   (< 65%)
C_SAFE         = "F0FDF4"   # Green row (>= 75%)

C_ALT_ROW      = "F1F5F9"   # Alternate row shading
C_BORDER       = "CBD5E1"


# ─────────────────────── STYLE HELPERS ───────────────────────────────────────

def _thin_border():
    side = Side(border_style="thin", color=C_BORDER)
    return Border(left=side, right=side, top=side, bottom=side)


def _cell(ws, row, col, value="", bold=False, fg="000000", bg=None,
          align="left", wrap=False, num_fmt=None):
    cell = ws.cell(row=row, column=col, value=value)
    cell.font = Font(name="Calibri", bold=bold, color=fg, size=11)
    if bg:
        cell.fill = PatternFill("solid", fgColor=bg)
    cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=wrap)
    cell.border = _thin_border()
    if num_fmt:
        cell.number_format = num_fmt
    return cell


def _header_row(ws, row, columns: list, bg=C_HEADER_BG, fg=C_HEADER_FG):
    for col, text in enumerate(columns, start=1):
        _cell(ws, row, col, text, bold=True, fg=fg, bg=bg, align="center")


def _title_block(ws, title: str, subtitle: str, generated_at: str, col_span: int):
    """Write the top title banner spanning col_span columns."""
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_span)
    c = ws.cell(row=1, column=1, value=title)
    c.font      = Font(name="Calibri", bold=True, size=16, color=C_HEADER_FG)
    c.fill      = PatternFill("solid", fgColor=C_HEADER_BG)
    c.alignment = Alignment(horizontal="center", vertical="center")

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_span)
    c2 = ws.cell(row=2, column=1, value=subtitle)
    c2.font      = Font(name="Calibri", bold=False, size=12, color="94A3B8")
    c2.fill      = PatternFill("solid", fgColor=C_HEADER_BG)
    c2.alignment = Alignment(horizontal="center", vertical="center")

    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=col_span)
    c3 = ws.cell(row=3, column=1, value=f"Generated: {generated_at}")
    c3.font      = Font(name="Calibri", italic=True, size=10, color="64748B")
    c3.fill      = PatternFill("solid", fgColor="F8FAFC")
    c3.alignment = Alignment(horizontal="right", vertical="center")

    ws.row_dimensions[1].height = 36
    ws.row_dimensions[2].height = 24
    ws.row_dimensions[3].height = 18


# ─────────────────────── DAILY REPORT ────────────────────────────────────────

def generate_daily_report(rows: list, report_date: str) -> bytes:
    """
    rows: list of dicts from database.get_daily_report_data()
    Returns bytes of the .xlsx file.
    """
    wb = openpyxl.Workbook()
    generated_at = datetime.now().strftime("%d %b %Y %I:%M %p")

    # ── Sheet 1: Raw Attendance ───────────────────────────────────────────────
    ws = wb.active
    ws.title = "Daily Attendance"
    ws.freeze_panes = "A5"

    col_span = 12
    _title_block(ws, "MarkMe — Daily Attendance Report",
                 f"Date: {report_date}", generated_at, col_span)

    HEADERS = [
        "S.No", "Reg No", "Student Name", "Section", "Subject",
        "Faculty", "Room", "Time Slot", "Marked At", "Status",
        "Beacon ✓", "Face ✓"
    ]
    _header_row(ws, 4, HEADERS, bg=C_SUBHEADER_BG)

    # Group rows by class, then list students
    if not rows:
        ws.merge_cells(start_row=5, start_column=1, end_row=5, end_column=col_span)
        ws.cell(row=5, column=1, value="No attendance records found for this date.").alignment = \
            Alignment(horizontal="center")
    else:
        sno = 1
        for i, r in enumerate(rows, start=1):
            row_num = i + 4
            bg_row = C_ALT_ROW if i % 2 == 0 else "FFFFFF"

            status = r.get("status") or "absent"
            if status == "present":
                bg_row = C_PRESENT
            elif status == "absent":
                bg_row = C_ABSENT
            elif status == "od":
                bg_row = C_OD
            elif status == "leave":
                bg_row = C_LEAVE

            vals = [
                sno,
                r.get("reg_no", "—"),
                r.get("student_name", "—"),
                r.get("section", "A"),
                r.get("subject_name", "—"),
                r.get("faculty", "—"),
                r.get("room_no", "—"),
                f"{r.get('start_time','')}–{r.get('end_time','')}",
                r.get("marked_time", "—"),
                (status or "absent").upper(),
                "✓" if r.get("beacon_verified") else "✗",
                "✓" if r.get("face_verified")   else "✗",
            ]
            aligns = ["center","center","left","center","left","left",
                      "center","center","center","center","center","center"]
            for col, (v, al) in enumerate(zip(vals, aligns), start=1):
                c = _cell(ws, row_num, col, v, bg=bg_row, align=al)
                if col == 10:  # Status column
                    if status == "present":
                        c.font = Font(name="Calibri", bold=True, color=C_PRESENT_FG, size=11)
                    elif status == "absent":
                        c.font = Font(name="Calibri", bold=True, color=C_ABSENT_FG, size=11)
            sno += 1

    # Column widths
    widths = [6, 16, 24, 10, 28, 22, 12, 14, 12, 12, 10, 10]
    for col, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = w

    # ── Sheet 2: Summary by Subject ───────────────────────────────────────────
    ws2 = wb.create_sheet("Subject Summary")
    _title_block(ws2, "Subject-wise Summary", f"Date: {report_date}",
                 generated_at, 6)
    _header_row(ws2, 4, ["Subject", "Code", "Faculty", "Room", "Total Students", "Present"])

    # Aggregate
    subj_map = defaultdict(lambda: {"present": 0, "total": 0,
                                     "code": "", "faculty": "", "room": ""})
    for r in rows:
        key = r.get("subject_name", "—")
        subj_map[key]["code"]    = r.get("code", "")
        subj_map[key]["faculty"] = r.get("faculty", "")
        subj_map[key]["room"]    = r.get("room_no", "")
        subj_map[key]["total"]  += 1
        if r.get("status") == "present":
            subj_map[key]["present"] += 1

    for i, (subj, data) in enumerate(subj_map.items(), start=1):
        rn = i + 4
        bg = C_ALT_ROW if i % 2 == 0 else "FFFFFF"
        pct = round(data["present"] / data["total"] * 100, 1) if data["total"] else 0
        _cell(ws2, rn, 1, subj,            bg=bg)
        _cell(ws2, rn, 2, data["code"],    bg=bg, align="center")
        _cell(ws2, rn, 3, data["faculty"], bg=bg)
        _cell(ws2, rn, 4, data["room"],    bg=bg, align="center")
        _cell(ws2, rn, 5, data["total"],   bg=bg, align="center")
        _cell(ws2, rn, 6, data["present"], bg=bg, align="center")

    for col, w in enumerate([30, 10, 22, 12, 16, 12], start=1):
        ws2.column_dimensions[get_column_letter(col)].width = w

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


# ─────────────────────── MONTHLY REPORT ──────────────────────────────────────

def generate_monthly_report(rows: list, year_month: str) -> bytes:
    """
    rows: list of dicts from database.get_monthly_report_data()
    Returns bytes of the .xlsx file.
    """
    wb = openpyxl.Workbook()
    generated_at = datetime.now().strftime("%d %b %Y %I:%M %p")

    try:
        dt = datetime.strptime(year_month, "%Y-%m")
        month_label = dt.strftime("%B %Y")
    except ValueError:
        month_label = year_month

    # ── Sheet 1: Student-Subject Matrix ──────────────────────────────────────
    ws = wb.active
    ws.title = "Monthly Summary"
    ws.freeze_panes = "F6"

    # Pivot: students × subjects
    students_data = defaultdict(lambda: defaultdict(dict))
    all_subjects = []

    for r in rows:
        key = (r.get("reg_no",""), r.get("student_name",""), r.get("section",""), r.get("year",""), r.get("dept",""))
        subj = r.get("subject_name","")
        if subj not in all_subjects:
            all_subjects.append(subj)
        students_data[key][subj] = {
            "attended": r.get("attended", 0),
            "total":    r.get("total_classes", 0),
            "pct":      r.get("percentage", 0) or 0,
        }

    col_span = 5 + len(all_subjects) + 1  # meta cols + subjects + overall

    _title_block(ws, "MarkMe — Monthly Attendance Report",
                 f"Month: {month_label}", generated_at, col_span)

    # Sub-header: subject names span 2 rows
    ws.row_dimensions[4].height = 20
    ws.row_dimensions[5].height = 36
    meta_headers = ["S.No", "Reg No", "Student Name", "Section", "Dept/Year"]
    for col, h in enumerate(meta_headers, start=1):
        ws.merge_cells(start_row=4, start_column=col, end_row=5, end_column=col)
        c = ws.cell(row=4, column=col, value=h)
        c.font      = Font(name="Calibri", bold=True, size=11, color=C_HEADER_FG)
        c.fill      = PatternFill("solid", fgColor=C_HEADER_BG)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border    = _thin_border()

    for si, subj in enumerate(all_subjects):
        col = 6 + si
        ws.merge_cells(start_row=4, start_column=col, end_row=4, end_column=col)
        c = ws.cell(row=4, column=col, value=subj)
        c.font      = Font(name="Calibri", bold=True, size=10, color=C_SUBHEADER_FG)
        c.fill      = PatternFill("solid", fgColor=C_SUBHEADER_BG)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border    = _thin_border()
        # Sub-row: Attended / Total %
        ws.cell(row=5, column=col, value="Att./Total  %").font = \
            Font(name="Calibri", bold=True, size=9, color=C_SUBHEADER_FG)
        ws.cell(row=5, column=col).fill      = PatternFill("solid", fgColor=C_SUBHEADER_BG)
        ws.cell(row=5, column=col).alignment = Alignment(horizontal="center", vertical="center")
        ws.cell(row=5, column=col).border    = _thin_border()

    overall_col = 6 + len(all_subjects)
    ws.merge_cells(start_row=4, start_column=overall_col, end_row=5, end_column=overall_col)
    c = ws.cell(row=4, column=overall_col, value="Overall %")
    c.font      = Font(name="Calibri", bold=True, size=11, color=C_HEADER_FG)
    c.fill      = PatternFill("solid", fgColor=C_HEADER_BG)
    c.alignment = Alignment(horizontal="center", vertical="center")
    c.border    = _thin_border()

    # Data rows
    for i, (stu_key, subj_data) in enumerate(students_data.items(), start=1):
        rn = i + 5
        reg_no, stu_name, section, year, dept = stu_key

        # Compute overall %
        total_att   = sum(v["attended"] for v in subj_data.values())
        total_cls   = sum(v["total"]    for v in subj_data.values())
        overall_pct = round(total_att / total_cls * 100, 1) if total_cls > 0 else 0.0

        bg_row = C_CRIT if overall_pct < 65 else C_WARN if overall_pct < 75 else C_SAFE
        if i % 2 == 0 and bg_row == "F0FDF4":
            bg_row = "DCFCE7"

        _cell(ws, rn, 1, i,                          bg=bg_row, align="center")
        _cell(ws, rn, 2, reg_no,                     bg=bg_row, align="center")
        _cell(ws, rn, 3, stu_name,                   bg=bg_row)
        _cell(ws, rn, 4, section,                    bg=bg_row, align="center")
        _cell(ws, rn, 5, f"{dept} / Yr {year}",     bg=bg_row, align="center")

        for si, subj in enumerate(all_subjects):
            col = 6 + si
            sd  = subj_data.get(subj, {})
            pct = sd.get("pct", 0) or 0
            att = sd.get("attended", 0)
            tot = sd.get("total", 0)
            val = f"{att}/{tot}  ({pct}%)" if tot > 0 else "—"
            sub_bg = C_CRIT if pct < 65 else C_WARN if pct < 75 else C_SAFE
            c = _cell(ws, rn, col, val, bg=sub_bg, align="center", wrap=True)
            if pct < 65:
                c.font = Font(name="Calibri", bold=True, color=C_ABSENT_FG, size=10)
            elif pct < 75:
                c.font = Font(name="Calibri", bold=True, color=C_OD_FG, size=10)

        ov_c = _cell(ws, rn, overall_col, f"{overall_pct}%",
                     bold=True, bg=bg_row, align="center")
        if overall_pct < 65:
            ov_c.font = Font(name="Calibri", bold=True, color=C_ABSENT_FG, size=12)
        elif overall_pct < 75:
            ov_c.font = Font(name="Calibri", bold=True, color=C_OD_FG, size=12)
        else:
            ov_c.font = Font(name="Calibri", bold=True, color=C_PRESENT_FG, size=12)

    # Column widths
    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 26
    ws.column_dimensions["D"].width = 10
    ws.column_dimensions["E"].width = 16
    for si in range(len(all_subjects)):
        ws.column_dimensions[get_column_letter(6 + si)].width = 20
    ws.column_dimensions[get_column_letter(overall_col)].width = 14

    # ── Sheet 2: At-Risk Students ─────────────────────────────────────────────
    ws3 = wb.create_sheet("⚠ At-Risk Students")
    _title_block(ws3, "At-Risk Students", f"Attendance < 75% — {month_label}",
                 generated_at, 7)
    _header_row(ws3, 4, ["Reg No","Student Name","Subject","Attended","Total","Percentage","Status"],
                bg="DC2626", fg="FFFFFF")

    rn = 5
    at_risk_sno = 0
    for r in rows:
        pct = r.get("percentage") or 0
        if pct < 75:
            at_risk_sno += 1
            bg = C_CRIT if pct < 65 else C_WARN
            _cell(ws3, rn, 1, r.get("reg_no",""),          bg=bg, align="center")
            _cell(ws3, rn, 2, r.get("student_name",""),     bg=bg)
            _cell(ws3, rn, 3, r.get("subject_name",""),     bg=bg)
            _cell(ws3, rn, 4, r.get("attended",0),          bg=bg, align="center")
            _cell(ws3, rn, 5, r.get("total_classes",0),     bg=bg, align="center")
            pct_cell = _cell(ws3, rn, 6, f"{pct}%", bold=True, bg=bg, align="center")
            if pct < 65:
                pct_cell.font = Font(name="Calibri", bold=True, color=C_ABSENT_FG, size=11)
            status_val = "CRITICAL (<65%)" if pct < 65 else "WARNING (<75%)"
            sc = _cell(ws3, rn, 7, status_val, bold=True, bg=bg, align="center")
            if pct < 65:
                sc.font = Font(name="Calibri", bold=True, color=C_ABSENT_FG, size=11)
            rn += 1

    if at_risk_sno == 0:
        ws3.merge_cells(start_row=5, start_column=1, end_row=5, end_column=7)
        ws3.cell(row=5, column=1, value="🎉 No at-risk students this month!").alignment = \
            Alignment(horizontal="center")

    for col, w in enumerate([16, 26, 28, 12, 12, 14, 18], start=1):
        ws3.column_dimensions[get_column_letter(col)].width = w

    # ── Sheet 3: Legend ───────────────────────────────────────────────────────
    ws4 = wb.create_sheet("Legend")
    ws4.column_dimensions["A"].width = 30
    ws4.column_dimensions["B"].width = 40
    legends = [
        ("Colour", "Meaning"),
        ("Green row", "Attendance ≥ 75% (Safe)"),
        ("Yellow row", "Attendance 65–74% (Warning)"),
        ("Red row",    "Attendance < 65% (Critical)"),
        ("✓ in Beacon/Face", "Verified via hardware"),
        ("✗ in Beacon/Face", "Not verified (manual or legacy)"),
    ]
    _header_row(ws4, 1, ["Colour / Symbol", "Meaning"])
    for i, (sym, meaning) in enumerate(legends[1:], start=2):
        bg = "FFFFFF" if i % 2 == 0 else C_ALT_ROW
        _cell(ws4, i, 1, sym,     bg=bg)
        _cell(ws4, i, 2, meaning, bg=bg)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()