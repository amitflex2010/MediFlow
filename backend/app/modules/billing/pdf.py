"""Invoice and receipt PDFs. Clinic and patient details come from the invoice's snapshot."""

import io
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.modules.prescriptions import fonts
from app.modules.prescriptions.fonts import markup as _t


def money(v: Decimal) -> str:
    return f"₹{v:,.2f}"


def _styles() -> tuple[ParagraphStyle, ParagraphStyle]:
    fonts.register()
    base = getSampleStyleSheet()["Normal"]
    body = ParagraphStyle("body", parent=base, fontName=fonts.BASE, fontSize=9.5, leading=14, shaping=1)
    h1 = ParagraphStyle("h1", parent=body, fontName=f"{fonts.BASE}-Bold", fontSize=15, leading=20)
    return body, h1


def _grid(rows: list[list[Any]], widths: list[float]) -> Table:
    t = Table(rows, colWidths=[w * mm for w in widths], repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), fonts.BASE),
                ("FONTNAME", (0, 0), (-1, 0), f"{fonts.BASE}-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return t


def _build(title: str, snapshot: dict[str, Any], parts: list[Any]) -> bytes:
    body, h1 = _styles()
    c, p = snapshot["clinic"], snapshot["patient"]
    head = [Paragraph(_t(c["name"]), h1)]
    for line in (
        " · ".join(x for x in (c.get("address_line"), c.get("phone"), c.get("email")) if x),
        c.get("organisation"),
        f"Tax registration: {c['tax_registration']}" if c.get("tax_registration") else None,
    ):
        if line:
            head.append(Paragraph(_t(line), body))
    number = f" · Patient no. {p['number']}" if p.get("number") else ""
    head += [Spacer(1, 6), Paragraph(f"<b>{_t(title)}</b>", body), Paragraph(_t(p["name"] + number), body)]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, title=title
    )
    doc.build([*head, Spacer(1, 8), *parts])
    return buf.getvalue()


def invoice(
    snapshot: dict[str, Any],
    number: str,
    issued: str,
    lines: list[dict[str, Any]],
    totals: list[tuple[str, Decimal]],
    cancelled: bool,
) -> bytes:
    body, h1 = _styles()
    rows: list[list[Any]] = [["Item", "Qty", "Price", "Discount", "Tax", "Amount"]]
    for x in lines:
        rows.append(
            [
                Paragraph(_t(x["description"]), body),
                str(x["quantity"]),
                money(x["unit_price"]),
                money(x["discount"]) if x["discount"] else "—",
                f"{money(x['tax'])} ({x['tax_rate']:g}%)" if x["tax"] else "—",
                money(x["amount"]),
            ]
        )
    parts: list[Any] = [Paragraph("<b>CANCELLED: nothing is payable</b>", h1)] if cancelled else []
    parts += [_grid(rows, [62, 12, 26, 24, 28, 26]), Spacer(1, 8)]
    parts.append(_grid([["", "Amount"], *[[k, money(v)] for k, v in totals]], [50, 34]))
    return _build(f"Invoice {number} · {issued}", snapshot, parts)


def receipt(
    snapshot: dict[str, Any],
    number: str,
    invoice_number: str,
    received: str,
    amount: Decimal,
    method: str,
    reference: str | None,
    returned: Decimal,
) -> bytes:
    body, _ = _styles()
    rows = [["", ""], ["Received", money(amount)], ["Method", method.replace("_", " ")]]
    if reference:
        rows.append(["Reference", reference])
    if returned:
        rows.append(["Later refunded or reversed", money(returned)])
    parts = [
        Paragraph(f"Payment against invoice {_t(invoice_number)}", body),
        Spacer(1, 6),
        _grid(rows, [60, 70]),
    ]
    return _build(f"Receipt {number} · {received}", snapshot, parts)
