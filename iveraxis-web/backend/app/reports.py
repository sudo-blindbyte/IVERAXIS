"""PDF scan report generation (Part 8)."""
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from .models import Asset, Finding, FindingNote, Organization, Scan, now


def _safe(text: str) -> str:
    """Normalize text for built-in core PDF fonts (Latin-1 safe)."""
    if not text:
        return ""
    replacements = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2026": "...",
        "\u2022": "*",
        "\u2192": "->",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text.encode("latin-1", "replace").decode("latin-1")


class _ReportPDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(110, 110, 115)
        self.cell(0, 8, "IVERAXIS SECURITY REPORT", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(130, 130, 135)
        self.cell(0, 10, f"Automated assessment report - Page {self.page_no()}/{{nb}}", align="C")


def _line(pdf: FPDF, h: float, text: str, **kw) -> None:
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, h, _safe(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT, **kw)


def build_scan_pdf(db: Session, scan: Scan) -> bytes:
    org = db.get(Organization, scan.organization_id)
    asset = db.get(Asset, scan.asset_id)
    order = case({"critical": 0, "high": 1, "medium": 2, "low": 3}, value=Finding.severity, else_=4)
    findings = db.scalars(select(Finding).where(Finding.last_scan_id == scan.id).order_by(order, Finding.title)).all()
    notes_by_finding: dict[str, list[FindingNote]] = {}
    if findings:
        f_ids = [f.id for f in findings]
        for n in db.scalars(select(FindingNote).where(FindingNote.finding_id.in_(f_ids)).order_by(FindingNote.created_at)).all():
            notes_by_finding.setdefault(n.finding_id, []).append(n)

    pdf = _ReportPDF()
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(17, 17, 17)
    _line(pdf, 9, f"Security Assessment: {asset.hostname if asset else scan.asset_id}")

    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(90, 90, 95)
    _line(pdf, 6, f"Organization: {org.name if org else ''}   |   Environment: {asset.environment if asset else ''}")
    _line(pdf, 6, f"Scan ID: {scan.id}   |   Category: {scan.category.title()}   |   Status: {scan.status.title()}")
    finished = scan.finished_at.isoformat() + "Z" if scan.finished_at else "In progress"
    _line(pdf, 6, f"Created: {scan.created_at.isoformat()}Z   |   Finished: {finished}   |   Generated: {now().isoformat()}Z")
    pdf.ln(4)

    pdf.set_fill_color(245, 245, 243)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(70, 70, 75)
    _line(
        pdf,
        5,
        "Note: Findings come from automated checks and passive analysis. An automated scan is not a human-led penetration test, and a clean result does not guarantee that a website is free of vulnerabilities.",
        fill=True,
    )
    pdf.ln(6)

    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(17, 17, 17)
    _line(pdf, 8, "Summary by severity")
    pdf.set_font("Helvetica", "", 10)
    sev_order = ["critical", "high", "medium", "low", "informational"]
    sev_counts = {s: sum(1 for f in findings if f.severity == s) for s in sev_order}
    _line(pdf, 6, "   |   ".join(f"{s.title()}: {sev_counts[s]}" for s in sev_order))
    status_counts = {st: sum(1 for f in findings if f.status == st) for st in ("open", "fixed", "accepted", "false_positive")}
    _line(pdf, 6, f"Triage status - Open: {status_counts['open']}  |  Fixed: {status_counts['fixed']}  |  Accepted: {status_counts['accepted']}  |  False positive: {status_counts['false_positive']}")
    pdf.ln(6)

    pdf.set_font("Helvetica", "B", 13)
    _line(pdf, 8, f"Findings ({len(findings)})")
    pdf.ln(2)

    if not findings:
        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(90, 90, 95)
        _line(pdf, 6, "No findings recorded in this scan.")
    else:
        for idx, f in enumerate(findings, 1):
            pdf.set_font("Helvetica", "B", 11)
            pdf.set_text_color(17, 17, 17)
            _line(pdf, 6, f"{idx}. [{f.severity.upper()}] {f.title}")

            pdf.set_font("Helvetica", "", 9)
            pdf.set_text_color(95, 95, 100)
            _line(pdf, 5, f"Status: {f.status}  |  Confidence: {f.confidence}  |  Category: {f.category}  |  Source: {f.source}")
            _line(pdf, 5, f"URL: {f.url}")

            pdf.set_text_color(35, 35, 40)
            pdf.set_font("Helvetica", "", 10)
            _line(pdf, 5, f"What was observed: {f.description}")
            _line(pdf, 5, f"How to fix: {f.remediation}")

            f_notes = notes_by_finding.get(f.id, [])
            if f_notes:
                pdf.set_font("Helvetica", "I", 9)
                pdf.set_text_color(70, 70, 75)
                for n in f_notes:
                    _line(pdf, 5, f"Note ({n.author_name}, {n.created_at.strftime('%Y-%m-%d')}): {n.body}")
            pdf.ln(4)

    return bytes(pdf.output())
