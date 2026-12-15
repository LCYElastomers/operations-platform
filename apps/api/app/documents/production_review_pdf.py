"""Printable LCY Production SOP review cover + feedback forms.

Recreates pages 1–2 of the paper Annual Operating Procedure Review packet.
Uses the review-round employee assignment snapshot only — never the live roster.
PDFs are generated on demand and are not stored.
"""

from __future__ import annotations

import datetime as dt
import io
import re
from dataclasses import dataclass

from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from app.reports import theme

INK = HexColor(theme.INK)
LABEL = HexColor("#334155")
MUTED = HexColor(theme.MUTED)
RULE = HexColor("#0f172a")
RULE_LIGHT = HexColor("#94a3b8")
ACCENT = HexColor("#0f172a")

MARGIN_X = 0.65 * inch
MARGIN_TOP = 0.55 * inch
MARGIN_BOTTOM = 0.55 * inch
EMPLOYEE_ROW_H = 22.0
FEEDBACK_ROW_H = 54.0
FEEDBACK_ROWS_PER_PAGE = 11
MAX_EXTRA_FEEDBACK_PAGES = 10
# Leave room on page 1 for Day Supervisor / Production Manager / MOC block.
COVER_PAGE1_RESERVED = 170.0

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class ProductionAssigneeRow:
    """One unique assignee from the round snapshot."""

    shift: str
    full_name: str
    employee_number: str
    employee_id: int


@dataclass(frozen=True, slots=True)
class ProductionFormContext:
    document_number: str
    document_title: str
    revision: str | None
    date_issued: dt.date | None
    date_due: dt.date | None
    round_number: int
    assignees: tuple[ProductionAssigneeRow, ...]
    extra_feedback_pages: int = 0


@dataclass(frozen=True, slots=True)
class ProductionPdfResult:
    body: bytes
    filename: str
    page_count: int


def _fmt_date(value: dt.date | None) -> str:
    if value is None:
        return ""
    return value.strftime("%d-%b-%y")


def _wrap(c: canvas.Canvas, text: str, width: float, font: str, size: float) -> list[str]:
    words = (text or "").split()
    if not words:
        return [""]
    c.setFont(font, size)
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = f"{current} {word}"
        if c.stringWidth(trial, font, size) <= width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def build_production_forms_filename(
    document_number: str, *, round_number: int
) -> str:
    safe = _UNSAFE.sub("-", document_number.strip()).strip("-") or "document"
    return f"{safe}-production-forms-round-{round_number}.pdf"


def dedupe_assignees(
    rows: list[tuple[int, str | None, str, str | None]],
) -> tuple[ProductionAssigneeRow, ...]:
    """Deduplicate by employee_id; preserve first occurrence order.

    Input tuples: (employee_id, shift, full_name, employee_number).
    """
    seen: set[int] = set()
    out: list[ProductionAssigneeRow] = []
    for employee_id, shift, full_name, employee_number in rows:
        if employee_id in seen:
            continue
        seen.add(employee_id)
        out.append(
            ProductionAssigneeRow(
                shift=(shift or "").strip() or "-",
                full_name=(full_name or "").strip() or "-",
                employee_number=(employee_number or "").strip() or "-",
                employee_id=employee_id,
            )
        )
    # Stable presentation: shift then name (matches paper roster order).
    # Missing shifts sort last so lettered shifts stay grouped first.
    out.sort(
        key=lambda row: (
            row.shift == "-",
            row.shift,
            row.full_name.lower(),
            row.employee_id,
        )
    )
    return tuple(out)


class _ProductionPdf:
    def __init__(self, ctx: ProductionFormContext, *, total_pages: int | None = None) -> None:
        self.ctx = ctx
        self.buffer = io.BytesIO()
        self.c = canvas.Canvas(self.buffer, pagesize=letter, pageCompression=0)
        self.width, self.height = letter
        self.left = MARGIN_X
        self.right = self.width - MARGIN_X
        self.content_w = self.right - self.left
        self.top = self.height - MARGIN_TOP
        self.bottom = MARGIN_BOTTOM + 16
        self.y = self.top
        self.page = 1
        self.total_pages = total_pages

    def _footer(self) -> None:
        c = self.c
        total = self.total_pages or self.page
        c.setStrokeColor(RULE_LIGHT)
        c.setLineWidth(0.5)
        c.line(self.left, MARGIN_BOTTOM - 2, self.right, MARGIN_BOTTOM - 2)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(MUTED)
        c.drawString(self.left, MARGIN_BOTTOM - 12, "LCY Elastomers, LP - Annual Operating Procedure Review")
        c.drawRightString(self.right, MARGIN_BOTTOM - 12, f"Page {self.page} of {total}")

    def new_page(self) -> None:
        self._footer()
        self.c.showPage()
        self.page += 1
        self.y = self.top

    def finish(self) -> bytes:
        self._footer()
        self.c.save()
        return self.buffer.getvalue()

    def _draw_logo_and_brand(self) -> None:
        c = self.c
        # Compact LCY wordmark block (no external logo asset).
        box_w, box_h = 42, 22
        c.setFillColor(ACCENT)
        c.roundRect(self.left, self.y - box_h + 4, box_w, box_h, 2, fill=1, stroke=0)
        c.setFillColor(white)
        c.setFont("Helvetica-Bold", 12)
        c.drawCentredString(self.left + box_w / 2, self.y - 10, "LCY")
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(self.left + box_w + 8, self.y - 2, "LCY Elastomers, LP")
        c.setFont("Helvetica", 10)
        c.setFillColor(LABEL)
        c.drawString(self.left + box_w + 8, self.y - 16, "Annual Operating Procedure Review")

    def _draw_dates(self) -> None:
        c = self.c
        issued = _fmt_date(self.ctx.date_issued)
        due = _fmt_date(self.ctx.date_due)
        c.setFont("Helvetica", 9)
        c.setFillColor(INK)
        right_x = self.right
        c.drawRightString(right_x, self.y - 2, f"Date Issued: {issued}")
        c.drawRightString(right_x, self.y - 15, f"Date Due: {due}")

    def _draw_round_line(self) -> None:
        c = self.c
        self.y -= 28
        c.setFont("Helvetica", 9)
        c.setFillColor(LABEL)
        rev = (self.ctx.revision or "").strip()
        rev_part = f"    Revision: {rev}" if rev else "    Revision: none"
        c.drawString(
            self.left,
            self.y,
            f"Review Round: {self.ctx.round_number}    SOP No.: {self.ctx.document_number}{rev_part}",
        )

    def _draw_sop_title_band(self) -> None:
        c = self.c
        self.y -= 14
        c.setStrokeColor(RULE)
        c.setLineWidth(1.6)
        c.line(self.left, self.y, self.right, self.y)
        self.y -= 16
        title = (self.ctx.document_title or "").strip().upper() or "-"
        lines = _wrap(c, title, self.content_w - 8, "Helvetica-Bold", 12)
        c.setFont("Helvetica-Bold", 12)
        c.setFillColor(INK)
        for line in lines:
            c.drawCentredString(self.left + self.content_w / 2, self.y, line)
            self.y -= 14
        self.y -= 2
        c.setStrokeColor(RULE)
        c.setLineWidth(1.6)
        c.line(self.left, self.y, self.right, self.y)
        self.y -= 10

    def _draw_brand_header(self, *, continuation: bool = False) -> None:
        self._draw_logo_and_brand()
        self._draw_dates()
        if continuation:
            self.y -= 28
            c = self.c
            c.setFont("Helvetica-Oblique", 9)
            c.setFillColor(MUTED)
            c.drawString(
                self.left,
                self.y,
                f"Continued - Review Round {self.ctx.round_number} - {self.ctx.document_number}",
            )
            self.y -= 8
            c.setStrokeColor(RULE)
            c.setLineWidth(1.2)
            c.line(self.left, self.y, self.right, self.y)
            self.y -= 10
        else:
            self._draw_round_line()
            self._draw_sop_title_band()

    def _employee_table_header(self) -> None:
        c = self.c
        self.y -= 2
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(MUTED)
        c.drawString(self.left, self.y, "SHIFT")
        c.drawString(self.left + 48, self.y, "EMPLOYEE")
        c.drawString(self.left + 250, self.y, "EMP. #")
        c.drawString(self.left + 320, self.y, "SIGNATURE")
        c.drawRightString(self.right, self.y, "DATE")
        self.y -= 4
        c.setStrokeColor(RULE)
        c.setLineWidth(0.9)
        c.line(self.left, self.y, self.right, self.y)
        self.y -= 14

    def _row_height(self, row: ProductionAssigneeRow) -> float:
        name_lines = _wrap(self.c, row.full_name, 190, "Helvetica", 9)
        return max(EMPLOYEE_ROW_H, 10 + len(name_lines) * 11)

    def _paint_employee_row(self, row: ProductionAssigneeRow) -> None:
        """Draw one assignee row at the current y (caller handles pagination)."""
        c = self.c
        name_lines = _wrap(c, row.full_name, 190, "Helvetica", 9)
        row_h = max(EMPLOYEE_ROW_H, 10 + len(name_lines) * 11)
        c.setFont("Helvetica", 9)
        c.setFillColor(INK)
        c.drawString(self.left, self.y, row.shift)
        name_y = self.y
        for line in name_lines:
            c.drawString(self.left + 48, name_y, line)
            name_y -= 11
        c.drawString(self.left + 250, self.y, row.employee_number)
        c.setStrokeColor(RULE_LIGHT)
        c.setLineWidth(0.7)
        c.line(self.left + 320, self.y - 2, self.right - 70, self.y - 2)
        c.line(self.right - 60, self.y - 2, self.right, self.y - 2)
        self.y -= row_h

    def _draw_employee_row(self, row: ProductionAssigneeRow) -> None:
        row_h = self._row_height(row)
        if self.y - row_h < self.bottom + 8:
            self.new_page()
            self._draw_brand_header(continuation=True)
            self._employee_table_header()
        self._paint_employee_row(row)

    def _draw_management_block(self) -> None:
        c = self.c
        needed = 78
        if self.y - needed < self.bottom:
            self.new_page()
            self._draw_brand_header(continuation=True)
        self.y -= 8
        c.setStrokeColor(RULE)
        c.setLineWidth(1.5)
        c.line(self.left, self.y, self.right, self.y)
        self.y -= 22
        c.setFont("Helvetica", 10)
        c.setFillColor(INK)
        c.drawString(self.left, self.y, "Day Supervisor Reviewed:")
        c.setStrokeColor(RULE_LIGHT)
        c.setLineWidth(0.8)
        c.line(self.left + 145, self.y - 2, self.right - 90, self.y - 2)
        c.drawString(self.right - 85, self.y, "Date:")
        c.line(self.right - 55, self.y - 2, self.right, self.y - 2)
        self.y -= 26
        c.drawString(self.left, self.y, "Production Manager Reviewed:")
        c.line(self.left + 168, self.y - 2, self.right - 90, self.y - 2)
        c.drawString(self.right - 85, self.y, "Date:")
        c.line(self.right - 55, self.y - 2, self.right, self.y - 2)
        self.y -= 18

    def _draw_moc_box(self) -> None:
        c = self.c
        box_h = 78
        if self.y - box_h < self.bottom:
            self.new_page()
            self._draw_brand_header(continuation=True)
        box_w = 250
        box_y = self.y - box_h
        c.setStrokeColor(RULE)
        c.setLineWidth(1.0)
        c.setFillColor(white)
        c.rect(self.left, box_y, box_w, box_h, fill=1, stroke=1)
        c.setFillColor(INK)
        c.setFont("Helvetica", 9)
        ty = self.y - 14
        c.drawString(self.left + 8, ty, "MOC Required:")
        # Yes / No checkbox squares
        c.setStrokeColor(black)
        c.setLineWidth(0.8)
        c.rect(self.left + 95, ty - 2, 9, 9, fill=0, stroke=1)
        c.drawString(self.left + 108, ty, "Yes")
        c.rect(self.left + 140, ty - 2, 9, 9, fill=0, stroke=1)
        c.drawString(self.left + 153, ty, "No")
        ty -= 18
        c.drawString(self.left + 8, ty, "RFC Number:")
        c.setStrokeColor(RULE_LIGHT)
        c.line(self.left + 78, ty - 2, self.left + box_w - 10, ty - 2)
        ty -= 18
        c.setStrokeColor(black)
        c.setFillColor(INK)
        c.drawString(self.left + 8, ty, "MOC Number:")
        c.setStrokeColor(RULE_LIGHT)
        c.line(self.left + 80, ty - 2, self.left + box_w - 10, ty - 2)
        ty -= 18
        c.setStrokeColor(black)
        c.setFillColor(INK)
        c.drawString(self.left + 8, ty, "Training ID:")
        c.setStrokeColor(RULE)
        c.rect(self.left + 78, ty - 4, 70, 14, fill=0, stroke=1)
        self.y = box_y - 8

    def draw_cover(self) -> None:
        self._draw_brand_header(continuation=False)
        self._employee_table_header()
        assignees = list(self.ctx.assignees)
        if not assignees:
            c = self.c
            c.setFont("Helvetica-Oblique", 9)
            c.setFillColor(MUTED)
            c.drawString(self.left, self.y, "No employees were assigned on this review round.")
            self.y -= 20
            self._draw_management_block()
            self._draw_moc_box()
            return

        # Keep Day Supervisor / Production Manager / MOC on page 1.
        drawn = 0
        for row in assignees:
            row_h = self._row_height(row)
            if drawn > 0 and self.y - row_h < self.bottom + COVER_PAGE1_RESERVED:
                break
            self._paint_employee_row(row)
            drawn += 1

        self._draw_management_block()
        self._draw_moc_box()

        remaining = assignees[drawn:]
        if remaining:
            self.new_page()
            self._draw_brand_header(continuation=True)
            self._employee_table_header()
            for row in remaining:
                self._draw_employee_row(row)

    def _draw_feedback_row(self) -> None:
        c = self.c
        if self.y - FEEDBACK_ROW_H < self.bottom:
            self.new_page()
            self._draw_feedback_header()
        top = self.y
        # SOP Line box
        box = 28
        c.setStrokeColor(RULE)
        c.setLineWidth(0.9)
        c.rect(self.left, top - box, box, box, fill=0, stroke=1)
        c.setFont("Helvetica", 7)
        c.setFillColor(MUTED)
        c.drawCentredString(self.left + box / 2, top - box - 10, "SOP Line")
        # Change Requested
        c.setFont("Helvetica", 8)
        c.setFillColor(LABEL)
        label_x = self.left + box + 10
        c.drawString(label_x, top - 10, "Change Requested:")
        c.setStrokeColor(RULE_LIGHT)
        c.setLineWidth(0.7)
        c.line(label_x + 95, top - 12, self.right, top - 12)
        # Reason for Change
        c.setFillColor(LABEL)
        c.setFont("Helvetica", 8)
        c.drawString(label_x, top - 32, "Reason for Change:")
        c.setStrokeColor(RULE_LIGHT)
        c.line(label_x + 95, top - 34, self.right, top - 34)
        self.y = top - FEEDBACK_ROW_H
        c.setStrokeColor(RULE)
        c.setLineWidth(1.0)
        c.line(self.left, self.y + 6, self.right, self.y + 6)

    def _draw_feedback_header(self) -> None:
        self._draw_logo_and_brand()
        self._draw_dates()
        self._draw_round_line()
        self._draw_sop_title_band()

    def draw_feedback_pages(self, page_count: int) -> None:
        """Caller places us on a fresh page before the first feedback page."""
        for page_index in range(page_count):
            if page_index > 0:
                self.new_page()
            self._draw_feedback_header()
            for _ in range(FEEDBACK_ROWS_PER_PAGE):
                self._draw_feedback_row()


def render_production_review_forms(ctx: ProductionFormContext) -> ProductionPdfResult:
    """Render cover + feedback forms. Two-pass for accurate page numbers."""
    extra = max(0, min(int(ctx.extra_feedback_pages), MAX_EXTRA_FEEDBACK_PAGES))
    feedback_pages = 1 + extra

    def _paint(builder: _ProductionPdf) -> None:
        builder.draw_cover()
        builder.new_page()
        builder.draw_feedback_pages(feedback_pages)

    counter = _ProductionPdf(ctx)
    _paint(counter)
    total = counter.page
    counter._footer()  # noqa: SLF001 — count-only pass
    counter.c.save()

    final = _ProductionPdf(ctx, total_pages=total)
    _paint(final)
    body = final.finish()
    return ProductionPdfResult(
        body=body,
        filename=build_production_forms_filename(
            ctx.document_number, round_number=ctx.round_number
        ),
        page_count=total,
    )
