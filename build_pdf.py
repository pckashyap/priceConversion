#!/usr/bin/env python3
"""Render design_doc.md to a PDF using ReportLab."""
import re
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Preformatted, Table, TableStyle,
    PageBreak, KeepTogether,
)
from reportlab.lib.enums import TA_LEFT

SRC = "/home/user/priceConversion/design_doc.md"
OUT = "/home/user/priceConversion/design_doc.pdf"

styles = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=20, spaceAfter=12,
                   textColor=colors.HexColor("#1a365d"))
H2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=15, spaceBefore=14,
                    spaceAfter=8, textColor=colors.HexColor("#2c5282"))
H3 = ParagraphStyle("H3", parent=styles["Heading3"], fontSize=12, spaceBefore=10,
                    spaceAfter=6, textColor=colors.HexColor("#2c5282"))
BODY = ParagraphStyle("Body", parent=styles["BodyText"], fontSize=10, leading=14,
                      alignment=TA_LEFT, spaceAfter=6)
BULLET = ParagraphStyle("Bullet", parent=BODY, leftIndent=14, bulletIndent=2,
                        spaceAfter=2)
CODE = ParagraphStyle("Code", parent=styles["Code"], fontSize=8, leading=10,
                      backColor=colors.HexColor("#f5f5f5"),
                      borderColor=colors.HexColor("#dddddd"),
                      borderWidth=0.5, borderPadding=6, leftIndent=4,
                      rightIndent=4, spaceBefore=4, spaceAfter=8)


def inline(text):
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`([^`]+)`", r'<font face="Courier">\1</font>', text)
    return text


def parse(md):
    lines = md.split("\n")
    flow = []
    i = 0
    while i < len(lines):
        line = lines[i]

        if line.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            flow.append(Preformatted("\n".join(buf), CODE))
            continue

        if line.startswith("# "):
            flow.append(Paragraph(inline(line[2:]), H1))
        elif line.startswith("## "):
            flow.append(Paragraph(inline(line[3:]), H2))
        elif line.startswith("### "):
            flow.append(Paragraph(inline(line[4:]), H3))
        elif line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i + 1]):
            # markdown table
            header = [c.strip() for c in line.strip("|").split("|")]
            i += 2
            rows = [header]
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip("|").split("|")])
                i += 1
            wrapped = [[Paragraph(inline(c), BODY) for c in r] for r in rows]
            ncols = len(header)
            avail = 17 * cm
            col_widths = [avail / ncols] * ncols
            t = Table(wrapped, colWidths=col_widths, repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2c5282")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1),
                 [colors.white, colors.HexColor("#f7fafc")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            flow.append(t)
            flow.append(Spacer(1, 6))
            continue
        elif re.match(r"^\s*[-*]\s+", line):
            text = re.sub(r"^\s*[-*]\s+", "", line)
            flow.append(Paragraph(inline(text), BULLET, bulletText="•"))
        elif re.match(r"^\s*\d+\.\s+", line):
            text = re.sub(r"^\s*\d+\.\s+", "", line)
            flow.append(Paragraph(inline(text), BULLET, bulletText="‣"))
        elif line.strip() == "":
            flow.append(Spacer(1, 4))
        else:
            flow.append(Paragraph(inline(line), BODY))
        i += 1
    return flow


def header_footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.grey)
    canvas.drawString(2 * cm, 1 * cm, "The Simple Order Book - Design Document")
    canvas.drawRightString(A4[0] - 2 * cm, 1 * cm, f"Page {doc.page}")
    canvas.restoreState()


def main():
    with open(SRC) as f:
        md = f.read()
    doc = SimpleDocTemplate(
        OUT, pagesize=A4,
        leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm,
        title="The Simple Order Book - Design Document",
        author="Architecture",
    )
    doc.build(parse(md), onFirstPage=header_footer, onLaterPages=header_footer)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
