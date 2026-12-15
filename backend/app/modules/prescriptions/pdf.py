"""Draws a prescription PDF from its issued snapshot, never from live data, so the document always matches
what the doctor issued even if the clinic, doctor or catalogue records change later.

Limitation: the built-in PDF fonts cover Latin text only. Other scripts (for example Devanagari) show as
'?' until a Unicode font is bundled; the on-screen prescription is unaffected.
"""

import io
from datetime import datetime
from typing import Any
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FOOD = {
    "before_food": "before food",
    "after_food": "after food",
    "with_food": "with food",
    "empty_stomach": "on an empty stomach",
    "any": "any time",
}


def _t(value: object) -> str:
    """Escapes for the PDF paragraph markup and degrades unsupported characters instead of failing."""
    text = "" if value is None else str(value)
    return escape(text.encode("latin-1", "replace").decode("latin-1"))


def _when(iso: str, tz: str, with_time: bool = True) -> str:
    d = datetime.fromisoformat(iso).astimezone(ZoneInfo(tz))
    return d.strftime("%d %b %Y, %H:%M") if with_time else d.strftime("%d %b %Y")


def render(
    snapshot: dict[str, Any], status: str, content_hash: str, superseded_by_revision: int | None = None
) -> bytes:
    s = snapshot
    tz = s["clinic"]["timezone"]
    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["Normal"], fontSize=9.5, leading=13)
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#444444"))
    h1 = ParagraphStyle("h1", parent=base["Title"], fontSize=16, alignment=0, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=base["Heading2"], fontSize=11, spaceBefore=8, spaceAfter=3)
    buf = io.BytesIO()
    ref = s["reference"] + (f"  (revision {s['revision']})" if s["revision"] > 1 else "")
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=f"Prescription {ref}",
        author=s["doctor"]["name"],
    )
    out: list[Any] = []
    c = s["clinic"]
    out.append(Paragraph(_t(c["name"]), h1))
    contact = " · ".join(x for x in (c.get("address_line"), c.get("phone"), c.get("email")) if x)
    if contact:
        out.append(Paragraph(_t(contact), small))
    if c.get("organisation") and c["organisation"] != c["name"]:
        out.append(Paragraph(_t(c["organisation"]), small))
    out.append(Spacer(1, 4))
    if status == "superseded":
        note = (
            f"SUPERSEDED by revision {superseded_by_revision}: do not use"
            if superseded_by_revision
            else "SUPERSEDED"
        )
        banner = Table([[Paragraph(f"<b>{_t(note)}</b>", body)]], colWidths=[178 * mm])
        banner.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fde2e2")),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.red),
                ]
            )
        )
        out += [banner, Spacer(1, 4)]
    head = Table(
        [
            [
                Paragraph(f"<b>Prescription</b> {_t(ref)}", body),
                Paragraph(f"Issued: {_t(_when(s['issued_at'], tz))}", body),
            ],
            [
                Paragraph(f"Consultation: {_t(_when(s['consultation_at'], tz, False))}", body),
                Paragraph(f"Clinic: {_t(c['name'])}", body),
            ],
        ],
        colWidths=[89 * mm, 89 * mm],
    )
    head.setStyle(
        TableStyle(
            [("LINEBELOW", (0, -1), (-1, -1), 0.6, colors.black), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        )
    )
    out.append(head)

    p, d = s["patient"], s["doctor"]
    out.append(Paragraph("Patient", h2))
    out.append(
        Paragraph(
            f"<b>{_t(p['name'])}</b> · {_t(p['age'])} years · {_t(p['gender'])}"
            f" · Patient no. {_t(p['clinic_patient_number'])}",
            body,
        )
    )
    out.append(Paragraph("Doctor", h2))
    quals = ", ".join(q.get("degree", "") for q in d.get("qualifications", []) if q.get("degree"))
    reg = ", ".join(x for x in (d.get("registration_council"), d.get("registration_number")) if x)
    out.append(
        Paragraph(
            f"<b>Dr {_t(d['name'].removeprefix('Dr ').removeprefix('Dr. '))}</b>"
            + (f" · {_t(quals)}" if quals else ""),
            body,
        )
    )
    out.append(Paragraph(f"Registration: {_t(reg) if reg else 'not recorded'}", body))

    out.append(Paragraph("Medicines", h2))
    if s["items"]:
        rows = [["#", "Medicine", "Dose", "Frequency", "Duration", "Instructions"]]
        for i, it in enumerate(s["items"], 1):
            instr = [FOOD[it["food"]]] if it.get("food") else []
            if it.get("route"):
                instr.append(f"route: {it['route']}")
            if it.get("instructions"):
                instr.append(it["instructions"])
            if it.get("start_date") or it.get("end_date"):
                instr.append(f"{it.get('start_date') or ''} to {it.get('end_date') or ''}".strip())
            rows.append(
                [
                    str(i),
                    Paragraph(f"<b>{_t(it['name'])}</b>", body),
                    Paragraph(_t(it["dose"]), body),
                    Paragraph(_t(it["frequency"]), body),
                    f"{it['duration_days']} days" if it.get("duration_days") else "—",
                    Paragraph(_t("; ".join(instr) or "—"), body),
                ]
            )
        t = Table(rows, colWidths=[8 * mm, 52 * mm, 24 * mm, 28 * mm, 20 * mm, 46 * mm], repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        out.append(t)
    else:
        out.append(Paragraph("No medicines prescribed.", body))
    if s.get("advice"):
        out.append(Paragraph("Advice", h2))
        out.append(Paragraph(_t(s["advice"]).replace("\n", "<br/>"), body))
    if s.get("follow_up_note") or s.get("follow_up_date"):
        out.append(Paragraph("Follow-up", h2))
        bits = [
            x
            for x in (
                s.get("follow_up_note"),
                f"on or after {s['follow_up_date']}" if s.get("follow_up_date") else None,
            )
            if x
        ]
        out.append(Paragraph(_t(" · ".join(bits)), body))
    if s.get("amendment"):
        out.append(Spacer(1, 4))
        out.append(
            Paragraph(
                f"Amends revision {s['amendment']['of_revision']}: {_t(s['amendment']['reason'])}", small
            )
        )

    sig = s["signature"]
    out.append(Spacer(1, 14))
    out.append(
        Paragraph(
            f"<b>Electronically issued by Dr {_t(d['name'].removeprefix('Dr ').removeprefix('Dr. '))}</b>",
            body,
        )
    )
    out.append(Paragraph(_t(f"on {_when(sig['at'], tz)}" + (f" · Reg. {reg}" if reg else "")), small))
    out.append(Spacer(1, 10))
    out.append(
        Paragraph(
            f"Reference {_t(ref)} · integrity code {_t(content_hash[:16])}. "
            "This is an electronically issued prescription. Check the reference with the clinic if in doubt.",
            small,
        )
    )
    doc.build(out)
    return buf.getvalue()
