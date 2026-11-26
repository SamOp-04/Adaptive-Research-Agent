from __future__ import annotations

from html import escape
import os
from pathlib import Path
import sys
from xml.sax.saxutils import escape as xml_escape

from backend.files.markdown_rendering import (
    MarkdownBlock,
    inline_markdown_to_html,
    iter_inline_segments,
    markdown_to_html,
    parse_markdown_blocks,
)
from backend.graph.state import SourceFinding


_DLL_DIRECTORY_HANDLES: list[object] = []


def write_pdf(
    content: str,
    path: str | Path,
    *,
    title: str = "Adaptive Research Report",
    key_findings: list[str] | None = None,
    sources: list[SourceFinding] | None = None,
) -> Path:
    destination = Path(path)
    try:
        _configure_weasyprint_dlls()
        from weasyprint import HTML
    except (ImportError, OSError):
        # WeasyPrint (or its native Pango/Cairo libs) is missing, e.g. on Vercel.
        return _write_pdf_reportlab(
            content, destination, title=title, key_findings=key_findings, sources=sources
        )

    body = markdown_to_html(content)
    findings_html = "".join(f"<li>{inline_markdown_to_html(finding)}</li>" for finding in key_findings or [])
    sources_html = "".join(
        "<li>"
        f"<span class=\"cred-badge {_credibility_class(source)}\">[{_credibility_tier(source)}]</span>"
        f"{escape(source.get('title', 'Untitled source'))}"
        f" - {escape(source.get('credibility', {}).get('domain', ''))}"
        f"<br><span class=\"source\"><a href=\"{escape(source.get('url', ''), quote=True)}\">"
        f"{escape(source.get('url', ''))}</a></span>"
        "</li>"
        for source in (sources or [])[:12]
    )
    html = f"""
    <!doctype html>
    <html>
      <head>
        <meta charset="utf-8">
        <style>
          body {{ font-family: 'Inter', 'Helvetica', sans-serif; margin: 40px; color: #1a1a1a; }}
          h1 {{ font-size: 22px; color: #0f766e; border-bottom: 2px solid #0f766e; padding-bottom: 8px; }}
          h2 {{ font-size: 16px; margin-top: 24px; color: #1a1a1a; border-bottom: 1px solid #e5e5e3; padding-bottom: 4px; }}
          h3, h4 {{ color: #0f766e; margin: 18px 0 8px; }}
          p {{ font-size: 13px; line-height: 1.5; }}
          li {{ margin-bottom: 6px; font-size: 13px; }}
          table {{ border-collapse: collapse; width: 100%; margin: 12px 0; font-size: 12px; table-layout: fixed; }}
          th, td {{ border: 1px solid #d4d4d0; padding: 6px 8px; vertical-align: top; overflow-wrap: anywhere; word-break: break-word; }}
          th {{ background: #f7f7f6; text-align: left; }}
          code {{ background: #f7f7f6; padding: 1px 3px; font-family: monospace; }}
          pre {{ background: #f7f7f6; padding: 10px; overflow-wrap: anywhere; }}
          hr {{ border: 0; border-top: 1px solid #e5e5e3; margin: 16px 0; }}
          a {{ color: #0f766e; overflow-wrap: anywhere; word-break: break-word; }}
          .source {{ font-size: 11px; color: #6b6b68; }}
          .cred-badge {{ font-size: 10px; font-weight: 600; margin-right: 6px; }}
          .cred-high {{ color: #0f766e; }}
          .cred-medium {{ color: #b45309; }}
          .cred-low {{ color: #9ca3af; }}
        </style>
      </head>
      <body>
        <h1>{escape(title)}</h1>
        <h2>Summary</h2>
        {body or "<p>No content generated.</p>"}
        <h2>Key Findings</h2>
        <ul>{findings_html or "<li>None</li>"}</ul>
        <h2>Sources</h2>
        <ul>{sources_html or "<li>None</li>"}</ul>
      </body>
    </html>
    """
    HTML(string=html).write_pdf(destination)
    return destination


# ---------------------------------------------------------------------------
# ReportLab fallback (pure Python, works on serverless hosts)
# ---------------------------------------------------------------------------

_ACCENT = "#0f766e"
_TEXT = "#1a1a1a"
_MUTED = "#6b6b68"
_PANEL = "#f7f7f6"
_BORDER = "#e5e5e3"
_TABLE_BORDER = "#d4d4d0"
_CRED_COLORS = {"High": "#0f766e", "Medium": "#b45309", "Low": "#9ca3af"}


def _pdf_text(text: str) -> str:
    """Escape XML and drop characters the built-in PDF fonts cannot render."""
    safe = str(text or "").encode("cp1252", errors="replace").decode("cp1252")
    return xml_escape(safe)


def _inline_markup(text: str) -> str:
    parts: list[str] = []
    for segment in iter_inline_segments(str(text or "")):
        piece = _pdf_text(segment.text)
        if segment.code:
            piece = f'<font face="Courier" size="9">{piece}</font>'
        if segment.bold:
            piece = f"<b>{piece}</b>"
        if segment.italic:
            piece = f"<i>{piece}</i>"
        if segment.url:
            href = _pdf_text(segment.url).replace('"', "&quot;")
            piece = f'<a href="{href}" color="{_ACCENT}">{piece}</a>'
        parts.append(piece)
    return "".join(parts)


def _write_pdf_reportlab(
    content: str,
    path: str | Path,
    *,
    title: str = "Adaptive Research Report",
    key_findings: list[str] | None = None,
    sources: list[SourceFinding] | None = None,
) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        HRFlowable,
        Paragraph,
        Preformatted,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    destination = Path(path)
    doc = SimpleDocTemplate(
        str(destination),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=_strip_for_metadata(title),
    )

    accent = colors.HexColor(_ACCENT)
    base = ParagraphStyle(
        "Body", fontName="Helvetica", fontSize=10, leading=14.5,
        textColor=colors.HexColor(_TEXT), alignment=TA_LEFT, spaceAfter=6,
    )
    title_style = ParagraphStyle(
        "ReportTitle", parent=base, fontName="Helvetica-Bold", fontSize=20, leading=25,
        textColor=accent, spaceAfter=4,
    )
    h2 = ParagraphStyle(
        "H2", parent=base, fontName="Helvetica-Bold", fontSize=14, leading=18,
        spaceBefore=14, spaceAfter=4,
    )
    h3 = ParagraphStyle(
        "H3", parent=base, fontName="Helvetica-Bold", fontSize=11.5, leading=15,
        textColor=accent, spaceBefore=10, spaceAfter=4,
    )
    bullet = ParagraphStyle("Bullet", parent=base, leftIndent=14, bulletIndent=3, spaceAfter=3)
    cell = ParagraphStyle("Cell", parent=base, fontSize=9, leading=12, spaceAfter=0)
    cell_head = ParagraphStyle("CellHead", parent=cell, fontName="Helvetica-Bold")
    code_style = ParagraphStyle(
        "Code", parent=base, fontName="Courier", fontSize=8.5, leading=11,
        backColor=colors.HexColor(_PANEL), borderPadding=5, spaceBefore=4, spaceAfter=8,
    )
    source_style = ParagraphStyle("Source", parent=bullet, fontSize=9, leading=12.5)

    def heading(text: str, style: ParagraphStyle, rule: bool = False) -> list:
        items: list = [Paragraph(text, style)]
        if rule:
            items.append(HRFlowable(width="100%", thickness=0.6, color=colors.HexColor(_BORDER), spaceAfter=6))
        return items

    story: list = [Paragraph(_pdf_text(title), title_style)]
    story.append(HRFlowable(width="100%", thickness=1.5, color=accent, spaceAfter=8))
    story.extend(heading("Summary", h2, rule=True))

    blocks = parse_markdown_blocks(content or "")
    if not blocks:
        story.append(Paragraph("No content generated.", base))
    for block in blocks:
        story.extend(_reportlab_block(
            block, base=base, h2=h2, h3=h3, bullet=bullet, cell=cell, cell_head=cell_head,
            code_style=code_style, doc_width=doc.width,
            Paragraph=Paragraph, Preformatted=Preformatted, Table=Table, TableStyle=TableStyle,
            HRFlowable=HRFlowable, Spacer=Spacer, colors=colors,
        ))

    story.extend(heading("Key Findings", h2, rule=True))
    if key_findings:
        for finding in key_findings:
            story.append(Paragraph(_inline_markup(finding), bullet, bulletText="\u2022"))
    else:
        story.append(Paragraph("None", bullet, bulletText="\u2022"))

    story.extend(heading("Sources", h2, rule=True))
    if sources:
        for source in sources[:12]:
            tier = _credibility_tier(source)
            domain = source.get("credibility", {}).get("domain", "")
            url = source.get("url", "")
            markup = (
                f'<font color="{_CRED_COLORS[tier]}" size="8"><b>[{tier}]</b></font> '
                f"<b>{_pdf_text(source.get('title', 'Untitled source'))}</b>"
                + (f" - {_pdf_text(domain)}" if domain else "")
            )
            if url:
                href = _pdf_text(url).replace('"', "&quot;")
                markup += (
                    f'<br/><font size="8" color="{_MUTED}">'
                    f'<a href="{href}" color="{_ACCENT}">{_pdf_text(url)}</a></font>'
                )
            story.append(Paragraph(markup, source_style, bulletText="\u2022"))
    else:
        story.append(Paragraph("None", bullet, bulletText="\u2022"))

    doc.build(story)
    return destination


def _strip_for_metadata(text: str) -> str:
    return str(text or "").encode("cp1252", errors="replace").decode("cp1252")


def _reportlab_block(
    block: MarkdownBlock,
    *,
    base, h2, h3, bullet, cell, cell_head, code_style, doc_width,
    Paragraph, Preformatted, Table, TableStyle, HRFlowable, Spacer, colors,
) -> list:
    if block.type == "heading":
        # Section headings inside the body sit below the "Summary" H2.
        style = h2 if block.level <= 2 else h3
        return [Paragraph(_inline_markup(block.text), style)]
    if block.type == "paragraph":
        return [Paragraph(_inline_markup(block.text), base)]
    if block.type == "bullet_list":
        return [Paragraph(_inline_markup(item), bullet, bulletText="\u2022") for item in block.items or []]
    if block.type == "ordered_list":
        return [
            Paragraph(_inline_markup(item), bullet, bulletText=f"{number}.")
            for number, item in enumerate(block.items or [], start=1)
        ]
    if block.type == "table":
        headers = block.headers or []
        if not headers:
            return []
        data = [[Paragraph(_inline_markup(h), cell_head) for h in headers]]
        for row in block.rows or []:
            data.append([Paragraph(_inline_markup(value), cell) for value in row])
        width = doc_width / len(headers)
        table = Table(data, colWidths=[width] * len(headers), repeatRows=1)
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor(_TABLE_BORDER)),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_PANEL)),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        return [table, Spacer(1, 8)]
    if block.type == "rule":
        return [HRFlowable(width="100%", thickness=0.6, color=colors.HexColor(_BORDER), spaceBefore=4, spaceAfter=8)]
    if block.type == "code":
        # Paragraph (not Preformatted) so long lines wrap instead of running off the page.
        lines = []
        for line in block.text.split("\n"):
            indent = len(line) - len(line.lstrip(" "))
            lines.append("&nbsp;" * indent + _pdf_text(line.lstrip(" ")))
        return [Paragraph("<br/>".join(lines) or "&nbsp;", code_style)]
    return []


def _credibility_tier(source: SourceFinding) -> str:
    score = float(source.get("credibility", {}).get("score", 0) or 0)
    if score >= 0.75:
        return "High"
    if score >= 0.5:
        return "Medium"
    return "Low"


def _credibility_class(source: SourceFinding) -> str:
    return f"cred-{_credibility_tier(source).lower()}"


def _configure_weasyprint_dlls() -> None:
    if sys.platform != "win32":
        return

    candidates = [
        Path(r"C:\msys64\mingw64\bin"),
        Path(r"C:\msys64\ucrt64\bin"),
        Path(r"C:\Program Files\GTK3-Runtime Win64\bin"),
    ]
    dll_dirs = [path for path in candidates if (path / "libgobject-2.0-0.dll").exists()]
    if not dll_dirs:
        return

    current_dll_dirs = [
        item
        for item in os.environ.get("WEASYPRINT_DLL_DIRECTORIES", "").split(";")
        if item
    ]
    for dll_dir in dll_dirs:
        dll_dir_text = str(dll_dir)
        if dll_dir_text not in current_dll_dirs:
            current_dll_dirs.insert(0, dll_dir_text)
        path_entries = os.environ.get("PATH", "").split(os.pathsep)
        if dll_dir_text not in path_entries:
            os.environ["PATH"] = dll_dir_text + os.pathsep + os.environ.get("PATH", "")
        if hasattr(os, "add_dll_directory"):
            handle = os.add_dll_directory(dll_dir_text)
            _DLL_DIRECTORY_HANDLES.append(handle)

    os.environ["WEASYPRINT_DLL_DIRECTORIES"] = ";".join(current_dll_dirs)