"""Printable LCY Production SOP review cover + feedback forms.

Recreates pages 1–2 of the paper Annual Operating Procedure Review packet.
Uses the review-round employee assignment snapshot only — never the live roster.
PDFs are generated on demand and are not stored.
"""

from __future__ import annotations

import datetime as dt
import io
import re
from dataclasses import dataclass, field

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
DEFAULT_FEEDBACK_ENTRIES_PER_PAGE = 11
MAX_EXTRA_FEEDBACK_PAGES = 10
# Leave room on page 1 for Day Supervisor / Production Manager / MOC block.
COVER_PAGE1_RESERVED = 185.0

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class PacketTemplateSettings:
    """Layout settings shared by live packets and template previews."""

    packet_title: str = "Annual Operating Procedure Review"
    review_instructions: str | None = None
    show_shift: bool = True
    show_employee_name: bool = True
    show_employee_number: bool = True
    show_signature: bool = True
    show_completion_date: bool = True
    feedback_entries_per_page: int = DEFAULT_FEEDBACK_ENTRIES_PER_PAGE
    default_extra_feedback_pages: int = 0
    show_moc_section: bool = True
    show_rfc_field: bool = True
    show_moc_number_field: bool = True
    show_training_id_field: bool = True


@dataclass(frozen=True, slots=True)
class ProductionAssigneeRow:
    """One unique assignee from the round snapshot."""

    shift: str
    full_name: str
    employee_number: str
    employee_id: int
    first_name: str = ""
    last_name: str = ""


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
    template: PacketTemplateSettings = field(default_factory=PacketTemplateSettings)
    is_sample: bool = False
    planning_preview: bool = False
    coordinator_name: str | None = None
    assigned_groups: tuple[str, ...] = ()
    register_due_date: dt.date | None = None


def split_assignee_name(full_name: str) -> tuple[str, str]:
    """Derive first/last from a frozen snapshot name (Last, First or First Last)."""
    cleaned = (full_name or "").strip()
    if not cleaned:
        return "-", "-"
    if "," in cleaned:
        last, first = cleaned.split(",", 1)
        return (first.strip() or "-", last.strip() or "-")
    parts = cleaned.split()
    if len(parts) >= 2:
        return parts[0], " ".join(parts[1:])
    return cleaned, "-"


def make_assignee_row(
    *,
    shift: str | None,
    full_name: str | None,
    employee_number: str | None,
    employee_id: int,
    first_name: str | None = None,
    last_name: str | None = None,
) -> ProductionAssigneeRow:
    name = (full_name or "").strip() or "-"
    first = (first_name or "").strip()
    last = (last_name or "").strip()
    if not first or not last:
        parsed_first, parsed_last = split_assignee_name(name)
        first = first or parsed_first
        last = last or parsed_last
    return ProductionAssigneeRow(
        shift=(shift or "").strip() or "-",
        full_name=name,
        employee_number=(employee_number or "").strip() or "-",
        employee_id=employee_id,
        first_name=first,
        last_name=last,
    )


@dataclass(frozen=True, slots=True)
class ProductionPdfResult:
    body: bytes
    filename: str
    page_count: int


def default_packet_template_settings() -> PacketTemplateSettings:
    return PacketTemplateSettings()


def sample_preview_assignees() -> tuple[ProductionAssigneeRow, ...]:
    """Representative multi-shift sample rows for template preview only."""
    return (
        make_assignee_row(shift="A", full_name="Balderaz, Angie", employee_number="SAMPLE-A1", employee_id=-1),
        make_assignee_row(shift="A", full_name="Fisher, Gary", employee_number="SAMPLE-A2", employee_id=-2),
        make_assignee_row(shift="B", full_name="Niemtschk, Myral", employee_number="SAMPLE-B1", employee_id=-3),
        make_assignee_row(shift="B", full_name="Oppenheimer, Will", employee_number="SAMPLE-B2", employee_id=-4),
        make_assignee_row(shift="C", full_name="Espinosa, Taylor", employee_number="SAMPLE-C1", employee_id=-5),
        make_assignee_row(shift="C", full_name="Gill, Allen", employee_number="SAMPLE-C2", employee_id=-6),
        make_assignee_row(shift="D", full_name="Chapa, Dale", employee_number="SAMPLE-D1", employee_id=-7),
        make_assignee_row(shift="D", full_name="Stanfill, Cody", employee_number="SAMPLE-D2", employee_id=-8),
    )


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
    document_number: str,
    *,
    round_number: int,
    is_sample: bool = False,
    planning_preview: bool = False,
) -> str:
    safe = _UNSAFE.sub("-", document_number.strip()).strip("-") or "document"
    if is_sample:
        return f"{safe}-TEMPLATE-PREVIEW.pdf"
    if planning_preview:
        return f"{safe}-PLANNING-PREVIEW.pdf"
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
            make_assignee_row(
                shift=shift,
                full_name=full_name,
                employee_number=employee_number,
                employee_id=employee_id,
            )
        )
    # Stable presentation: shift then name (matches paper roster order).
    # Missing shifts sort last so lettered shifts stay grouped first.
    out.sort(
        key=lambda row: (
            row.shift == "-",
            row.shift,
            row.last_name.lower(),
            row.first_name.lower(),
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

    @property
    def template(self) -> PacketTemplateSettings:
        return self.ctx.template

    def _footer(self) -> None:
        c = self.c
        total = self.total_pages or self.page
        c.setStrokeColor(RULE_LIGHT)
        c.setLineWidth(0.5)
        c.line(self.left, MARGIN_BOTTOM - 2, self.right, MARGIN_BOTTOM - 2)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(MUTED)
        label = self.template.packet_title.strip() or "Annual Operating Procedure Review"
        if self.ctx.is_sample:
            prefix = "SAMPLE / TEMPLATE PREVIEW - "
        elif self.ctx.planning_preview:
            prefix = "PLANNING PREVIEW - REVIEW NOT STARTED - "
        else:
            prefix = ""
        c.drawString(self.left, MARGIN_BOTTOM - 12, f"LCY Elastomers, LP - {prefix}{label}"[:90])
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
        title = self.template.packet_title.strip() or "Annual Operating Procedure Review"
        c.drawString(self.left + box_w + 8, self.y - 16, title[:70])

    def _draw_sample_banner(self) -> None:
        if self.ctx.is_sample:
            message = "SAMPLE / TEMPLATE PREVIEW - NOT A LIVE REVIEW - NO RECORDS CREATED"
        elif self.ctx.planning_preview:
            message = "PLANNING PREVIEW - REVIEW NOT STARTED"
        else:
            return
        c = self.c
        height = 22
        self.y -= 6
        c.setFillColor(HexColor("#fffbeb"))
        c.setStrokeColor(HexColor("#f59e0b"))
        c.roundRect(self.left, self.y - height, self.content_w, height, 3, fill=1, stroke=1)
        c.setFillColor(HexColor("#92400e"))
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(
            self.left + self.content_w / 2,
            self.y - 14,
            message,
        )
        self.y -= height + 8

    def _draw_dates(self) -> None:
        c = self.c
        issued = _fmt_date(self.ctx.date_issued)
        due = _fmt_date(self.ctx.date_due)
        register_due = _fmt_date(self.ctx.register_due_date)
        c.setFont("Helvetica", 9)
        c.setFillColor(INK)
        right_x = self.right
        c.drawRightString(right_x, self.y - 2, f"Assignment: {issued}")
        c.drawRightString(right_x, self.y - 15, f"Employee Due: {due}")
        if register_due:
            c.drawRightString(right_x, self.y - 28, f"Register Due: {register_due}")

    def _draw_round_line(self) -> None:
        c = self.c
        self.y -= 36 if self.ctx.register_due_date else 28
        c.setFont("Helvetica", 9)
        c.setFillColor(LABEL)
        rev = (self.ctx.revision or "").strip()
        rev_part = f"    Revision: {rev}" if rev else "    Revision: Not Verified"
        c.drawString(
            self.left,
            self.y,
            f"Review Round: {self.ctx.round_number}    SOP No.: {self.ctx.document_number}{rev_part}",
        )

    def _draw_assignment_meta(self) -> None:
        """Coordinator + assigned groups under the title band (page 1 / continuation)."""
        coordinator = (self.ctx.coordinator_name or "").strip()
        groups = [g.strip() for g in self.ctx.assigned_groups if g and g.strip()]
        if not coordinator and not groups:
            return
        c = self.c
        c.setFont("Helvetica", 9)
        c.setFillColor(LABEL)
        if coordinator:
            c.drawString(self.left, self.y, f"Review Coordinator: {coordinator}")
            self.y -= 12
        if groups:
            label = "Assigned Groups: " + "; ".join(groups)
            for line in _wrap(c, label, self.content_w, "Helvetica", 9)[:3]:
                c.drawString(self.left, self.y, line)
                self.y -= 12
        self.y -= 2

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

    def _draw_instructions(self) -> None:
        text = (self.template.review_instructions or "").strip()
        if not text:
            return
        c = self.c
        lines = _wrap(c, text, self.content_w, "Helvetica", 8.5)
        needed = 12 + len(lines) * 11
        if self.y - needed < self.bottom:
            self.new_page()
            self._draw_brand_header(continuation=True)
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(MUTED)
        c.drawString(self.left, self.y, "REVIEW INSTRUCTIONS")
        self.y -= 12
        c.setFont("Helvetica", 8.5)
        c.setFillColor(LABEL)
        for line in lines[:8]:
            c.drawString(self.left, self.y, line)
            self.y -= 11
        self.y -= 4

    def _draw_brand_header(self, *, continuation: bool = False) -> None:
        self._draw_logo_and_brand()
        self._draw_dates()
        self._draw_sample_banner()
        if continuation:
            self.y -= 36 if self.ctx.register_due_date else 28
            c = self.c
            c.setFont("Helvetica-Oblique", 9)
            c.setFillColor(MUTED)
            if self.ctx.is_sample:
                sample = "SAMPLE - "
            elif self.ctx.planning_preview:
                sample = "PLANNING - "
            else:
                sample = ""
            c.drawString(
                self.left,
                self.y,
                f"{sample}Continued - Review Round {self.ctx.round_number} - {self.ctx.document_number}",
            )
            self.y -= 8
            c.setStrokeColor(RULE)
            c.setLineWidth(1.2)
            c.line(self.left, self.y, self.right, self.y)
            self.y -= 10
            self._draw_assignment_meta()
        else:
            self._draw_round_line()
            self._draw_sop_title_band()
            self._draw_assignment_meta()
            self._draw_instructions()

    def _column_layout(self) -> dict[str, float]:
        """Compute x positions for enabled acknowledgment columns."""
        x = self.left
        layout: dict[str, float] = {}
        if self.template.show_shift:
            layout["shift"] = x
            x += 36
        if self.template.show_employee_name:
            layout["first"] = x
            x += 88
            layout["last"] = x
            x += 100
        if self.template.show_employee_number:
            layout["number"] = x
            x += 58
        if self.template.show_signature:
            layout["signature"] = x
        if self.template.show_completion_date:
            layout["date"] = self.right - 55
        return layout

    def _employee_table_header(self) -> None:
        c = self.c
        layout = self._column_layout()
        self.y -= 2
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(MUTED)
        if "shift" in layout:
            c.drawString(layout["shift"], self.y, "SHIFT")
        if "first" in layout:
            c.drawString(layout["first"], self.y, "FIRST NAME")
        if "last" in layout:
            c.drawString(layout["last"], self.y, "LAST NAME")
        if "number" in layout:
            c.drawString(layout["number"], self.y, "EMP. #")
        if "signature" in layout:
            c.drawString(layout["signature"], self.y, "SIGNATURE")
        if "date" in layout:
            c.drawRightString(self.right, self.y, "DATE")
        self.y -= 4
        c.setStrokeColor(RULE)
        c.setLineWidth(0.9)
        c.line(self.left, self.y, self.right, self.y)
        self.y -= 14

    def _row_height(self, row: ProductionAssigneeRow) -> float:
        first_lines = _wrap(self.c, row.first_name or row.full_name, 84, "Helvetica", 9)
        last_lines = _wrap(self.c, row.last_name, 96, "Helvetica", 9)
        return max(EMPLOYEE_ROW_H, 10 + max(len(first_lines), len(last_lines)) * 11)

    def _paint_employee_row(self, row: ProductionAssigneeRow) -> None:
        """Draw one assignee row at the current y (caller handles pagination)."""
        c = self.c
        layout = self._column_layout()
        first_lines = _wrap(c, row.first_name or row.full_name, 84, "Helvetica", 9)
        last_lines = _wrap(c, row.last_name, 96, "Helvetica", 9)
        row_h = max(EMPLOYEE_ROW_H, 10 + max(len(first_lines), len(last_lines)) * 11)
        c.setFont("Helvetica", 9)
        c.setFillColor(INK)
        if "shift" in layout:
            c.drawString(layout["shift"], self.y, row.shift)
        if "first" in layout:
            name_y = self.y
            for line in first_lines:
                c.drawString(layout["first"], name_y, line)
                name_y -= 11
        if "last" in layout:
            name_y = self.y
            for line in last_lines:
                c.drawString(layout["last"], name_y, line)
                name_y -= 11
        if "number" in layout:
            c.drawString(layout["number"], self.y, row.employee_number)
        c.setStrokeColor(RULE_LIGHT)
        c.setLineWidth(0.7)
        if "signature" in layout:
            sig_end = layout["date"] - 10 if "date" in layout else self.right
            c.line(layout["signature"], self.y - 2, sig_end, self.y - 2)
        if "date" in layout:
            c.line(layout["date"], self.y - 2, self.right, self.y - 2)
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
        if not self.template.show_moc_section:
            return
        c = self.c
        lines = 1  # MOC Required always when section shown
        if self.template.show_rfc_field:
            lines += 1
        if self.template.show_moc_number_field:
            lines += 1
        if self.template.show_training_id_field:
            lines += 1
        box_h = 18 + lines * 18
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
        c.setStrokeColor(black)
        c.setLineWidth(0.8)
        c.rect(self.left + 95, ty - 2, 9, 9, fill=0, stroke=1)
        c.drawString(self.left + 108, ty, "Yes")
        c.rect(self.left + 140, ty - 2, 9, 9, fill=0, stroke=1)
        c.drawString(self.left + 153, ty, "No")
        if self.template.show_rfc_field:
            ty -= 18
            c.setFillColor(INK)
            c.drawString(self.left + 8, ty, "RFC Number:")
            c.setStrokeColor(RULE_LIGHT)
            c.line(self.left + 78, ty - 2, self.left + box_w - 10, ty - 2)
        if self.template.show_moc_number_field:
            ty -= 18
            c.setStrokeColor(black)
            c.setFillColor(INK)
            c.drawString(self.left + 8, ty, "MOC Number:")
            c.setStrokeColor(RULE_LIGHT)
            c.line(self.left + 80, ty - 2, self.left + box_w - 10, ty - 2)
        if self.template.show_training_id_field:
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
        reserve = COVER_PAGE1_RESERVED if self.template.show_moc_section else 100.0
        drawn = 0
        for row in assignees:
            row_h = self._row_height(row)
            if drawn > 0 and self.y - row_h < self.bottom + reserve:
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
        entries = max(1, min(int(self.template.feedback_entries_per_page), 20))
        for page_index in range(page_count):
            if page_index > 0:
                self.new_page()
            self._draw_feedback_header()
            for _ in range(entries):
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
            ctx.document_number,
            round_number=ctx.round_number,
            is_sample=ctx.is_sample,
            planning_preview=ctx.planning_preview,
        ),
        page_count=total,
    )
