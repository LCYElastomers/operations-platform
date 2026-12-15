"""On-demand Document Control review PDFs (DOCCTRL-060).

Canvas layout inspired by OperatorHub SOP packets, rendered with reportlab.
Draft vs completed markers, historical revision/due-date fidelity, and
``ensure_space`` pagination avoid blank and footer-only pages.
"""

from __future__ import annotations

import datetime as dt
import io
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlparse

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from app.auth import people
from app.documents.models import DocumentReview
from app.documents.reference import (
    DOCUMENT_TYPES,
    REVIEW_ACTION_STATUSES,
    REVIEW_OUTCOMES,
    REVIEW_STATUSES,
)
from app.documents.review_schedule import format_frequency_label
from app.reports import theme
from app.safety.site_calendar import SITE_TIME_ZONE

ReviewPdfType = Literal[
    "review-sheet",
    "change-form",
    "packet",
    "production-forms",
    "complete-packet",
]
REVIEW_PDF_TYPES: tuple[ReviewPdfType, ...] = (
    "review-sheet",
    "change-form",
    "packet",
    "production-forms",
    "complete-packet",
)

ACCENT = HexColor("#1e3a5f")
INK = HexColor(theme.INK)
BODY = HexColor("#1e293b")
LABEL = HexColor("#475569")
MUTED = HexColor(theme.MUTED)
BORDER = HexColor(theme.RULE)
BORDER_LIGHT = HexColor("#e2e8f0")
SURFACE = HexColor(theme.KPI_FILL)
LINK = HexColor("#1d4ed8")
EMERALD_BG = HexColor("#ecfdf5")
EMERALD_BORDER = HexColor("#a7f3d0")
EMERALD_TEXT = HexColor("#065f46")
AMBER_BG = HexColor("#fffbeb")
AMBER_BORDER = HexColor("#fcd34d")
AMBER_TEXT = HexColor("#92400e")

MARGIN = 0.7 * inch
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class ReviewPdfResult:
    body: bytes
    filename: str
    is_draft: bool


@dataclass(frozen=True)
class ReviewRoundPdfContext:
    """Frozen employee-review round printed inside a packet. Does not write SharePoint."""

    round_number: int
    kind_label: str
    status_label: str
    assignment_date: dt.date
    due_date: dt.date
    groups: tuple[str, ...]
    employees: tuple[tuple[str, str, str], ...]
    general_findings: str | None
    operator_feedback_summary: str | None
    additional_notes: str | None
    reviewer_notes: str | None


def sanitize_sharepoint_link(url: str | None) -> str | None:
    """Only https links become clickable; invalid schemes are shown as plain text."""
    if not url or not url.strip():
        return None
    text = url.strip()
    parsed = urlparse(text)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return None
    return text


def build_review_pdf_filename(
    document_number: str,
    pdf_type: ReviewPdfType,
    *,
    is_draft: bool,
    round_number: int | None = None,
) -> str:
    safe = _UNSAFE.sub("-", document_number.strip()).strip("-") or "document"
    suffix = "-DRAFT" if is_draft else ""
    round_suffix = f"-round-{round_number}" if round_number else ""
    return f"{safe}-{pdf_type}{round_suffix}{suffix}.pdf"


def _site_dt(value: dt.datetime | None) -> str:
    if value is None:
        return "—"
    local = value.astimezone(SITE_TIME_ZONE) if value.tzinfo else value
    return f"{local:%Y-%m-%d %H:%M} {local.tzname() or ''}".strip()


def _site_date(value: dt.date | None) -> str:
    return value.isoformat() if value else "—"


def _wrap(c: canvas.Canvas, text: str, width: float, font: str, size: float) -> list[str]:
    paragraphs = (text or "—").replace("\r", "").split("\n")
    lines: list[str] = []
    c.setFont(font, size)
    for paragraph in paragraphs:
        words = paragraph.split()
        if not words:
            lines.append(" ")
            continue
        current = words[0]
        for word in words[1:]:
            trial = f"{current} {word}"
            if c.stringWidth(trial, font, size) <= width:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines or ["—"]


class _PdfBuilder:
    def __init__(
        self,
        title: str,
        *,
        document_number: str,
        is_draft: bool,
        total_pages: int | None = None,
    ) -> None:
        self.buffer = io.BytesIO()
        self.c = canvas.Canvas(self.buffer, pagesize=letter, pageCompression=0)
        self.width, self.height = letter
        self.left = MARGIN
        self.right = self.width - MARGIN
        self.content_width = self.right - self.left
        self.bottom = MARGIN + 18
        self.top = self.height - MARGIN
        self.y = self.top
        self.title = title
        self.document_number = document_number
        self.is_draft = is_draft
        self.page = 1
        self.total_pages = total_pages

    def ensure_space(self, needed: float) -> None:
        if self.y - needed < self.bottom:
            self.new_page()

    def new_page(self) -> None:
        self._footer()
        self.c.showPage()
        self.page += 1
        self.y = self.top
        self._continuation_header()

    def _continuation_header(self) -> None:
        c = self.c
        y = self.top + 10
        draft = "  (DRAFT)" if self.is_draft else ""
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(MUTED)
        c.drawString(
            self.left,
            y,
            f"{theme.HEADER}  •  {self.title}  •  {self.document_number}{draft}",
        )
        c.setStrokeColor(BORDER_LIGHT)
        c.setLineWidth(0.75)
        c.line(self.left, y - 4, self.right, y - 4)
        self.y = self.top - 8

    def primary_header(self, subtitle: str) -> None:
        c = self.c
        c.setFillColor(ACCENT)
        c.rect(self.left, self.y - 3, self.content_width, 3, fill=1, stroke=0)
        self.y -= 14
        status = "DRAFT" if self.is_draft else "COMPLETED"
        c.setFont("Helvetica-Bold", 8)
        pill_w = c.stringWidth(status, "Helvetica-Bold", 8) + 16
        self._pill(
            status,
            self.right - pill_w,
            self.y - 2,
            "amber" if self.is_draft else "emerald",
        )
        c.setFont("Helvetica-Bold", 8.5)
        c.setFillColor(MUTED)
        c.drawString(self.left, self.y, "LCY ELASTOMERS")
        self.y -= 16
        c.setFont("Helvetica-Bold", 16)
        c.setFillColor(INK)
        c.drawString(self.left, self.y, self.title)
        self.y -= 14
        c.setFont("Helvetica", 10.5)
        c.setFillColor(LABEL)
        for line in _wrap(c, subtitle, self.content_width, "Helvetica", 10.5):
            c.drawString(self.left, self.y, line)
            self.y -= 13
        self.y -= 4
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.75)
        c.line(self.left, self.y, self.right, self.y)
        self.y -= 12
        if self.is_draft:
            self._draft_banner()

    def _draft_banner(self) -> None:
        self.ensure_space(30)
        c = self.c
        height = 24
        c.setFillColor(AMBER_BG)
        c.setStrokeColor(AMBER_BORDER)
        c.roundRect(self.left, self.y - height, self.content_width, height, 4, fill=1, stroke=1)
        c.setFillColor(AMBER_TEXT)
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(
            self.left + self.content_width / 2,
            self.y - 15,
            "DRAFT — IN-PROGRESS REVIEW (NOT APPROVED OR COMPLETED)",
        )
        self.y -= height + 12

    def _pill(self, label: str, x: float, y: float, tone: str) -> None:
        c = self.c
        c.setFont("Helvetica-Bold", 8)
        width = c.stringWidth(label, "Helvetica-Bold", 8) + 16
        height = 18
        if tone == "emerald":
            bg, border, text = EMERALD_BG, EMERALD_BORDER, EMERALD_TEXT
        elif tone == "amber":
            bg, border, text = AMBER_BG, AMBER_BORDER, AMBER_TEXT
        else:
            bg, border, text = SURFACE, BORDER, LABEL
        c.setFillColor(bg)
        c.setStrokeColor(border)
        c.roundRect(x, y - 4, width, height, 4, fill=1, stroke=1)
        c.setFillColor(text)
        c.drawString(x + 8, y + 1, label)

    def section(self, heading: str) -> None:
        self.ensure_space(40)
        c = self.c
        self.y -= 4
        c.setFillColor(ACCENT)
        c.rect(self.left, self.y - 2, 3, 14, fill=1, stroke=0)
        c.setFont("Helvetica-Bold", 11)
        c.setFillColor(INK)
        c.drawString(self.left + 10, self.y, heading)
        self.y -= 8
        c.setStrokeColor(BORDER_LIGHT)
        c.setLineWidth(0.75)
        c.line(self.left, self.y, self.right, self.y)
        self.y -= 12

    def info_card(
        self,
        rows: list[tuple[tuple[str, str, str | None], tuple[str, str, str | None]]],
    ) -> None:
        pad_x, pad_y, gap = 12, 10, 20
        col_w = (self.content_width - pad_x * 2 - gap) / 2
        c = self.c

        def field_h(value: str) -> float:
            lines = _wrap(c, value or "—", col_w, "Helvetica", 9.5)
            return 12 + len(lines) * 12 + 4

        row_heights = [max(field_h(left[1]), field_h(right[1])) for left, right in rows]
        total = pad_y * 2 + sum(row_heights) - 4
        self.ensure_space(total + 8)
        card_y = self.y - total
        c.setFillColor(SURFACE)
        c.setStrokeColor(BORDER_LIGHT)
        c.roundRect(self.left, card_y, self.content_width, total, 4, fill=1, stroke=1)
        cursor = self.y - pad_y
        for (left, right), height in zip(rows, row_heights, strict=True):
            self._draw_field(left, self.left + pad_x, cursor, col_w)
            self._draw_field(right, self.left + pad_x + col_w + gap, cursor, col_w)
            cursor -= height
        self.y = card_y - 8

    def _draw_field(
        self, field: tuple[str, str, str | None], x: float, top: float, width: float
    ) -> None:
        label, value, link = field
        c = self.c
        c.setFont("Helvetica-Bold", 7.5)
        c.setFillColor(MUTED)
        c.drawString(x, top - 8, label.upper())
        y = top - 20
        text = value or "—"
        font = "Helvetica-Bold" if link else "Helvetica"
        c.setFont(font, 9.5)
        c.setFillColor(LINK if link else INK)
        for line in _wrap(c, text, width, font, 9.5):
            c.drawString(x, y, line)
            if link:
                c.linkURL(
                    link,
                    (x, y - 2, x + c.stringWidth(line, font, 9.5), y + 10),
                    relative=0,
                )
            y -= 12

    def paragraph(self, text: str) -> None:
        c = self.c
        lines = _wrap(c, text, self.content_width, "Helvetica", 9.5)
        self.ensure_space(len(lines) * 12 + 8)
        c.setFont("Helvetica", 9.5)
        c.setFillColor(BODY)
        for line in lines:
            c.drawString(self.left, self.y, line)
            self.y -= 12
        self.y -= 4

    def labeled_block(self, label: str, text: str | None) -> None:
        body = (text or "").strip() or "—"
        c = self.c
        lines = _wrap(c, body, self.content_width, "Helvetica", 9.5)
        self.ensure_space(14 + len(lines) * 12 + 6)
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(MUTED)
        c.drawString(self.left, self.y, label.upper())
        self.y -= 12
        c.setFont("Helvetica", 9.5)
        c.setFillColor(BODY)
        for line in lines:
            self.ensure_space(14)
            c.drawString(self.left, self.y, line)
            self.y -= 12
        self.y -= 4

    def _footer(self) -> None:
        c = self.c
        total = self.total_pages or self.page
        c.setStrokeColor(BORDER_LIGHT)
        c.setLineWidth(0.6)
        c.line(self.left, MARGIN - 4, self.right, MARGIN - 4)
        c.setFont("Helvetica", 8)
        c.setFillColor(MUTED)
        c.drawString(self.left, MARGIN - 14, "Operations Platform · Document Control")
        c.drawRightString(self.right, MARGIN - 14, f"Page {self.page} of {total}")

    def finish(self) -> bytes:
        self._footer()
        self.c.save()
        return self.buffer.getvalue()


def _draw_employee_round(builder: _PdfBuilder, packet: ReviewRoundPdfContext) -> None:
    builder.section(f"Employee Review Round {packet.round_number}")
    builder.info_card(
        [
            (
                ("Round", str(packet.round_number), None),
                ("Round Type", packet.kind_label, None),
            ),
            (
                ("Assignment Date", _site_date(packet.assignment_date), None),
                ("Round Due Date", _site_date(packet.due_date), None),
            ),
            (
                ("Round Status", packet.status_label, None),
                (
                    "Assigned Groups",
                    "; ".join(packet.groups) if packet.groups else "None",
                    None,
                ),
            ),
        ]
    )
    if not packet.employees:
        builder.paragraph("No employees were snapshotted on this review round.")
        return
    builder.paragraph("Assigned employees (snapshot for this round):")
    for name, status, source in packet.employees:
        builder.paragraph(f"{name} — {status} — {source}")


def _draw_document(
    builder: _PdfBuilder,
    review: DocumentReview,
    pdf_type: ReviewPdfType,
    *,
    names: dict[str, str],
    round_packet: ReviewRoundPdfContext | None = None,
) -> None:
    document = review.document
    department = document.department
    type_label = DOCUMENT_TYPES.get(document.document_type, document.document_type)
    sharepoint = sanitize_sharepoint_link(document.sharepoint_url)
    sharepoint_display = document.sharepoint_url or "—"
    builder.primary_header(f"{document.document_number} — {document.title}")

    if pdf_type in ("review-sheet", "packet"):
        _draw_review_sheet(
            builder,
            review,
            names=names,
            department_name=department.name,
            type_label=type_label,
            sharepoint=sharepoint,
            sharepoint_display=sharepoint_display,
            round_packet=round_packet,
        )
    if pdf_type in ("change-form", "packet"):
        if pdf_type == "change-form":
            builder.section("Document Information")
            builder.info_card(
                [
                    (
                        ("Document Number", document.document_number, None),
                        ("Title", document.title, None),
                    ),
                    (
                        ("Department", department.name, None),
                        ("Document Type", type_label, None),
                    ),
                ]
            )
        _draw_change_form(
            builder,
            review,
            names=names,
            include_form_heading=pdf_type == "packet",
        )
    if pdf_type == "packet":
        _draw_completion_evidence(builder, review, names=names)


def _draw_review_sheet(
    builder: _PdfBuilder,
    review: DocumentReview,
    *,
    names: dict[str, str],
    department_name: str,
    type_label: str,
    sharepoint: str | None,
    sharepoint_display: str,
    round_packet: ReviewRoundPdfContext | None = None,
) -> None:
    document = review.document
    builder.section("Document Information")
    builder.info_card(
        [
            (
                ("Document Number", document.document_number, None),
                ("Title", document.title, None),
            ),
            (
                ("Document Type", type_label, None),
                ("Owning Department", department_name, None),
            ),
            (
                (
                    "SharePoint Link",
                    sharepoint_display if sharepoint else (document.sharepoint_url or "—"),
                    sharepoint,
                ),
                (
                    "Review Frequency",
                    format_frequency_label(
                        review.frequency_days_snapshot,
                        getattr(review, "frequency_unit_snapshot", None) or "days",
                    ),
                    None,
                ),
            ),
            (
                ("Original Scheduled Due Date", _site_date(review.due_date), None),
                ("Workflow Status", REVIEW_STATUSES.get(review.status, review.status), None),
            ),
            (
                (
                    "Revision Effective Date",
                    _site_date(getattr(document, "revision_effective_date", None)),
                    None,
                ),
                (
                    "Classification",
                    (
                        document.classification.name
                        if getattr(document, "classification", None) is not None
                        else "—"
                    ),
                    None,
                ),
            ),
        ]
    )

    builder.section("Review Information")
    outcome = (
        REVIEW_OUTCOMES.get(review.outcome, review.outcome)
        if review.outcome
        else ("Pending" if review.status != "completed" else "—")
    )
    builder.info_card(
        [
            (
                (
                    "Assigned Reviewer",
                    people.actor_label(review.assigned_reviewer_user_id, names),
                    None,
                ),
                ("Review Start Date", _site_dt(review.started_at), None),
            ),
            (
                ("Review Outcome", outcome or "—", None),
                (
                    "Open Changes",
                    str(sum(1 for action in review.actions if action.status == "open")),
                    None,
                ),
            ),
        ]
    )
    findings = review.general_findings
    operator_feedback = review.operator_feedback_summary
    additional = review.additional_notes
    reviewer_notes = review.reviewer_notes
    if round_packet is not None:
        findings = round_packet.general_findings
        operator_feedback = round_packet.operator_feedback_summary
        additional = round_packet.additional_notes
        reviewer_notes = round_packet.reviewer_notes
    builder.labeled_block("Consolidated Employee Feedback", operator_feedback)
    builder.labeled_block("General Findings", findings)
    builder.labeled_block("Additional Notes", additional)
    if reviewer_notes:
        builder.labeled_block("Reviewer Notes", reviewer_notes)
    if round_packet is not None:
        _draw_employee_round(builder, round_packet)

    builder.section("Completion Information")
    revision_value = review.revision_at_sign_off or (
        "—" if review.status == "completed" else "Not yet verified"
    )
    ack = "Acknowledged" if review.revision_verified else "Not acknowledged"
    rows: list[tuple[tuple[str, str, str | None], tuple[str, str, str | None]]] = [
        (
            ("Verified Revision", revision_value, None),
            ("Revision Acknowledgment", ack, None),
        ),
        (
            (
                "Signed Off By",
                people.actor_label(review.signed_off_by, names) if review.signed_off_by else "—",
                None,
            ),
            ("Sign-Off Timestamp", _site_dt(review.signed_off_at), None),
        ),
    ]
    if review.requires_secondary_approval:
        rows.append(
            (
                (
                    "Secondary Approver",
                    people.actor_label(review.secondary_approver, names)
                    if review.secondary_approver
                    else "—",
                    None,
                ),
                ("Secondary Approved At", _site_dt(review.secondary_approved_at), None),
            )
        )
    rows.append(
        (
            ("Completion Date", _site_dt(review.completed_at), None),
            ("Next Scheduled Review Date", _site_date(document.due_next), None),
        )
    )
    builder.info_card(rows)
    # Draft status is already signaled by the header pill + amber banner; avoid a
    # trailing multi-line note that orphaned onto a near-empty continuation page.


def _draw_change_form(
    builder: _PdfBuilder,
    review: DocumentReview,
    *,
    names: dict[str, str],
    include_form_heading: bool,
) -> None:
    actions = sorted(review.actions, key=lambda row: row.id)
    if not actions:
        # Keep heading + empty-state message together to avoid orphan / footer-only pages.
        builder.ensure_space(56)
        if include_form_heading:
            builder.section("Change Request Form")
        builder.paragraph("No changes were requested during this review.")
        return
    if include_form_heading:
        builder.section("Change Request Form")
    for index, action in enumerate(actions, start=1):
        builder.ensure_space(80)
        builder.section(f"Change Request {index}")
        status = REVIEW_ACTION_STATUSES.get(action.status, action.status)
        resolver = people.actor_label(action.resolved_by, names) if action.resolved_by else "—"
        builder.info_card(
            [
                (
                    ("Status", status, None),
                    ("Resolved By", resolver, None),
                ),
                (
                    ("Resolved At", _site_dt(action.resolved_at), None),
                    ("Change ID", str(action.id), None),
                ),
            ]
        )
        builder.labeled_block("Description", action.description)
        builder.labeled_block("Existing Wording / Procedure", action.existing_wording)
        builder.labeled_block("Proposed Wording / Modification", action.proposed_change)
        builder.labeled_block("Reason for Change", action.reason_for_change)
        builder.labeled_block("Resolution Notes", action.resolution_notes)


def _draw_completion_evidence(
    builder: _PdfBuilder, review: DocumentReview, *, names: dict[str, str]
) -> None:
    builder.section("Completion Evidence")
    if review.status != "completed":
        builder.paragraph(
            "Completion evidence appears when the review cycle is finished. "
            f"Current workflow status: {REVIEW_STATUSES.get(review.status, review.status)}."
        )
        return
    secondary = (
        f"{people.actor_label(review.secondary_approver, names)} · "
        f"{_site_dt(review.secondary_approved_at)}"
        if review.requires_secondary_approval and review.secondary_approver
        else ("Required" if review.requires_secondary_approval else "Not required")
    )
    builder.info_card(
        [
            (
                (
                    "Review Outcome",
                    REVIEW_OUTCOMES.get(review.outcome or "", review.outcome or "—"),
                    None,
                ),
                ("Verified Revision", review.revision_at_sign_off or "—", None),
            ),
            (
                (
                    "Signed Off By",
                    people.actor_label(review.signed_off_by, names)
                    if review.signed_off_by
                    else "—",
                    None,
                ),
                ("Signed Off At", _site_dt(review.signed_off_at), None),
            ),
            (
                ("Completed At", _site_dt(review.completed_at), None),
                ("Secondary Approval", secondary, None),
            ),
        ]
    )


def render_review_pdf(
    review: DocumentReview,
    pdf_type: ReviewPdfType,
    *,
    names: dict[str, str],
    round_packet: ReviewRoundPdfContext | None = None,
    filename_round_number: int | None = None,
) -> ReviewPdfResult:
    document = review.document
    is_draft = review.status != "completed"
    titles = {
        "review-sheet": "Controlled Document Review Sheet",
        "change-form": "Document Change Request Form",
        "packet": "Controlled Document Review Packet",
    }
    title = titles[pdf_type]
    filename = build_review_pdf_filename(
        document.document_number,
        pdf_type,
        is_draft=is_draft,
        round_number=filename_round_number,
    )

    counter = _PdfBuilder(title, document_number=document.document_number, is_draft=is_draft)
    _draw_document(counter, review, pdf_type, names=names, round_packet=round_packet)
    total_pages = counter.page

    final = _PdfBuilder(
        title,
        document_number=document.document_number,
        is_draft=is_draft,
        total_pages=total_pages,
    )
    _draw_document(final, review, pdf_type, names=names, round_packet=round_packet)
    return ReviewPdfResult(body=final.finish(), filename=filename, is_draft=is_draft)
