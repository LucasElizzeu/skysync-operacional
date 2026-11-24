import csv
import io
from xml.sax.saxutils import escape

from fastapi.responses import Response
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import (
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)


def export_file(title, kind, fmt, rows):
    if fmt == "csv":
        buf = io.StringIO(newline="")
        # Fórmulas de planilha não são necessárias nos relatórios.
        safe = (
            lambda c: "'" + str(c)
            if str(c).startswith(("=", "+", "-", "@"))
            else str(c)
        )
        csv.writer(buf).writerows([[safe(c) for c in row] for row in rows])
        content = buf.getvalue().encode("utf-8-sig")
        mime = "text/csv; charset=utf-8"
    else:
        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=landscape(A4),
            leftMargin=28,
            rightMargin=28,
            topMargin=26,
            bottomMargin=28,
            title=title,
        )
        styles = getSampleStyleSheet()
        cell = styles["BodyText"].clone("Célula")
        cell.fontSize, cell.leading = 8, 10
        cell.spaceBefore = 0
        weights = {
            "scale": [1, 1, 1, 1.7, 1.7, 3, 1.4],
            "audit": [1.4, 1.5, 1.2, 1.3, 2.1, 3.5],
            "report": [2.1, 1, 1, 5],
        }[kind]
        items = [[Paragraph(escape(str(v)), cell) for v in row] for row in rows]
        tab = LongTable(
            items,
            repeatRows=1,
            colWidths=[doc.width * x / sum(weights) for x in weights],
            splitInRow=1,
        )
        tab.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#cfe5e5")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f1f5f7")],
                    ),
                ]
            )
        )
        doc.build(
            [
                Paragraph("SkySync · Demonstração", styles["Normal"]),
                Paragraph(title, styles["Title"]),
                Spacer(1, 10),
                tab,
            ]
        )
        content = buf.getvalue()
        mime = "application/pdf"
    return Response(
        content,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="SkySync-{kind}.{fmt}"'},
    )
