import base64
import io
import re
from datetime import date
from threading import Lock
from xml.sax.saxutils import escape

import fitz
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, LongTable, TableStyle

from models import DEFAULT_SECTIONS

MAX_UPLOAD = 4 * 1024 * 1024
MAX_GUIDELINES = 12000
PDF_LOCK = Lock()
SAMPLE_TOPIC = "ERP integration details"
SAMPLE_NAME = "synthetic-company-guidelines.pdf"
SAMPLE_GUIDELINES = """Use this order for discovery drafts.

1. Cover page
2. Overview
3. Goals
4. ERP integration details
5. Risks and dependencies
6. Functional requirements
7. Non-functional requirements
8. Business rules
9. Open items
10. Traceability matrix

Required topic: ERP integration details
Record the system, data exchanged and timing, or confirm the integration is out of scope.
Show unresolved decisions and include evidence with each requirement."""

def sample_pdf():
    output = io.BytesIO()
    document = canvas.Canvas(output)
    document.setTitle("Northstar Components | Synthetic BRD guidelines")
    document.setFillColor(colors.HexColor("#18213f"))
    document.setFont("Helvetica-Bold", 23)
    document.drawString(56, 760, "Northstar Components")
    document.setFont("Helvetica-Bold", 13)
    document.drawString(56, 732, "Synthetic company guidelines")
    lines = document.beginText(56, 696)
    lines.setFont("Helvetica", 11)
    lines.setLeading(20)
    for line in SAMPLE_GUIDELINES.splitlines():
        lines.textLine(line)
    document.drawText(lines)
    document.save()
    return output.getvalue()

def required_topics(guidelines):
    topics = re.findall(r"(?im)^\s*required topic[ \t]*:[ \t]*(.{2,120})$", guidelines)
    return list(dict.fromkeys(topic.strip() for topic in topics))[:15]

def extract_pdf(content):
    if len(content) > MAX_UPLOAD or not content.startswith(b"%PDF-"):
        raise ValueError("Upload a valid PDF up to 4 MB.")
    try:
        with PDF_LOCK, fitz.open(stream=content, filetype="pdf") as document:
            if document.needs_pass or document.page_count > 20:
                raise ValueError("Use an unlocked PDF with up to 20 pages.")
            text = ""
            for page in document:
                text += page.get_text() + "\n"
                if len(text) > MAX_GUIDELINES:
                    raise ValueError("Guidelines must contain at most 12,000 extracted characters.")
    except (RuntimeError, fitz.FileDataError):
        raise ValueError("The PDF could not be read.") from None
    if not text.strip():
        raise ValueError("This PDF has no extractable text. Upload a text-based PDF.")
    return text.strip()

def evidence_label(meeting, item):
    segment = next((row for row in meeting["transcript"] if row["id"] == item["segment"]), None)
    if segment is None:
        return item["quote"]
    seconds = int(segment["at"])
    name = meeting["speakers"].get(str(segment["speaker"]), f"Speaker {segment['speaker']}")
    return f"{name} · {seconds // 60:02}:{seconds % 60:02} · {item['quote']}"

def outline(guidelines):
    aliases = {title.lower(): key for key, title in DEFAULT_SECTIONS}
    aliases.update({"overview": "summary", "goals": "objectives", "risks and dependencies": "constraints",
                    "open items": "questions", "traceability matrix": "traceability"})
    sections = []
    used = set()
    for line in guidelines.splitlines():
        match = re.match(r"^\s*\d+[.)]\s+(.{2,90})$", line)
        title = match.group(1).strip() if match else line.strip()
        key = aliases.get(title.casefold())
        if key and key not in used:
            sections.append((key, title))
            used.add(key)
        elif match and title.casefold() not in ("cover", "cover page") and not key and len(sections) < 20:
            sections.append((f"custom-{len(sections)}", title))
    if sections:
        for key, title in DEFAULT_SECTIONS:
            if key not in used and key in ("functional", "nonfunctional", "questions", "traceability"):
                sections.append((key, title))
    return sections or DEFAULT_SECTIONS

def build_sections(meeting):
    data = meeting["analysis"]
    values = {
        "summary": [data["summary"]], "objectives": data["objectives"],
        "stakeholders": [meeting["participants"]], "scope": [meeting["objective"]],
        "rules": data["rules"], "constraints": data["constraints"] + data["dependencies"],
        "assumptions": data["assumptions"], "acceptance": data["acceptance"],
    }
    sections = []
    for key, title in outline(meeting["guidelines"]):
        content = values.get(key, [])
        if title.casefold() in {topic.casefold() for topic in required_topics(meeting["guidelines"])}:
            questions = [q for q in data["questions"] if (q.get("guideline_topic") or "").casefold() == title.casefold()]
            content = [f"{q['status']} · {q['question']}" + (
                "\n" + "\n".join(evidence_label(meeting, item) for item in q["evidence"]) if q["evidence"] else "")
                for q in questions] or ["Required topic · No verified details recorded. Confirm with stakeholders."]
        sections.append(dict(key=key, title=title, text="\n".join(filter(None, content))))
    return sections

def make_pdf(meeting):
    target = io.BytesIO()
    doc = SimpleDocTemplate(target, title=meeting["project"], author="Briefline", topMargin=54, bottomMargin=54)
    styles = getSampleStyleSheet()
    ink = colors.HexColor("#16233d")
    blue = colors.HexColor("#3159d4")
    styles.add(ParagraphStyle("Cover", fontName="Helvetica-Bold", fontSize=34, leading=41, textColor=ink))
    styles.add(ParagraphStyle("Section", fontName="Helvetica-Bold", fontSize=15, leading=20,
                              textColor=ink, spaceBefore=16, spaceAfter=7, keepWithNext=True))
    styles.add(ParagraphStyle("Copy", fontSize=10, leading=15, textColor=ink, spaceAfter=8, splitLongWords=True))
    styles.add(ParagraphStyle("Cell", parent=styles["Copy"], fontSize=9, leading=12, alignment=TA_LEFT))
    styles.add(ParagraphStyle("Header", parent=styles["Cell"], textColor=colors.white, fontName="Helvetica-Bold"))

    def paragraph(value, style="Copy"):
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), styles[style])

    def table(headers, rows, widths):
        entries = [[paragraph(item, "Header") for item in headers]]
        entries.extend([paragraph(item, "Cell") for item in row] for row in rows)
        result = LongTable(entries, colWidths=widths, repeatRows=1, hAlign="LEFT", splitInRow=1)
        result.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), blue),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#f0f4fe"), colors.white]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ]))
        return result

    today = date.today().isoformat()
    story = [Spacer(1, 92), paragraph("BRIEFLINE  /  DISCOVERY WORKSPACE"), Spacer(1, 24),
             paragraph("Business Requirements Document", "Cover"), Spacer(1, 20),
             paragraph(meeting["project"], "Section"), paragraph(f"{meeting['client']} · {meeting['industry']}"),
             paragraph(f"Generated {today}"), Spacer(1, 26), paragraph("DRAFT · Stakeholder approval required"),
             paragraph("Fictional demonstration data") if meeting["mode"] == "demo" else Spacer(1, 1), PageBreak()]
    data = meeting["analysis"]
    sections = list(meeting["sections"] or build_sections(meeting))
    for key, title in DEFAULT_SECTIONS:
        if key in ("functional", "nonfunctional", "questions", "traceability") and not any(s["key"] == key for s in sections):
            sections.append(dict(key=key, title=title, text=""))
    for section in sections:
        key = section["key"]
        story.append(paragraph(section["title"], "Section"))
        start = len(story)
        if section["text"].strip():
            story.append(paragraph(section["text"]))
        if key in ("functional", "nonfunctional"):
            category = "Functional" if key == "functional" else "Non-functional"
            rows = [(r["id"], f"{r['title']}\n{r['description']}", r["status"] +
                     (" · Approved" if r["approved"] else " · Pending review") +
                     (f"\nPriority: {r['priority']}" if r["priority"] else ""))
                    for r in data["requirements"] if r["category"] == category]
            if rows:
                story.append(table(["ID", "Requirement", "Status"], rows, [62, 270, 116]))
        if key == "questions":
            for q in data["questions"]:
                evidence = "\n".join(evidence_label(meeting, e) for e in q["evidence"])
                guideline = f"\nRequired guideline topic: {q['guideline_topic']}" if q.get("guideline_topic") else ""
                story.append(paragraph(f"{q['id']} · {q['status']} · {q['question']}" + guideline + (f"\n{evidence}" if evidence else "")))
            for heading, values in (("Missing information", data["missing"]), ("Contradiction", data["contradictions"])):
                for value in values:
                    story.append(paragraph(f"{heading}: {value}"))
        if key == "traceability" and data["requirements"]:
            rows = [(r["id"], "\n".join(evidence_label(meeting, e) for e in r["evidence"]) or "Analyst entry")
                    for r in data["requirements"]]
            story.append(table(["ID", "Transcript evidence"], rows, [62, 386]))
        if start == len(story):
            story.append(paragraph("No details recorded."))

    def footer(canvas, document):
        canvas.setStrokeColor(colors.HexColor("#dce4f5"))
        canvas.line(72, 45, 523, 45)
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor(ink)
        canvas.drawString(72, 30, "BRIEFLINE   /   DRAFT")
        canvas.drawRightString(523, 30, str(document.page))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return target.getvalue()

def preview_pdf(meeting, byte_budget=None):
    pdf = make_pdf(meeting)
    with PDF_LOCK, fitz.open(stream=pdf, filetype="pdf") as document:
        pages = []
        used = 256
        for index in range(min(20, document.page_count)):
            pixels = document[index].get_pixmap(matrix=fitz.Matrix(1.25, 1.25), alpha=False)
            encoded = base64.b64encode(pixels.tobytes("jpeg", jpg_quality=82)).decode("ascii")
            page = "data:image/jpeg;base64," + encoded
            used += len(page) + 4
            if byte_budget is not None and used > byte_budget:
                break
            pages.append(page)
        return {"pages": pages, "page_count": document.page_count}
