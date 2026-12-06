from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.attendance.models import AttendanceEvent, AttendanceRecord
from apps.attendance.services.attendance import _permanent_id
from apps.attendance.services.authorization import require_event_operator


def _rows(event, actor):
    require_event_operator(actor, event)
    records = AttendanceRecord.objects.filter(event=event).select_related(
        "member", "session", "checked_in_by", "checked_out_by",
    ).order_by("member__last_name", "member__first_name", "session__starts_at")
    rows = [["Permanent MOD ID", "Member", "Session", "Status", "Checked in", "Check-in officer", "Checked out", "Check-out officer", "Verification method"]]
    for record in records:
        rows.append([
            _permanent_id(record.member), record.member.full_name,
            record.session.name if record.session else "Overall event",
            record.get_status_display(),
            record.checked_in_at.isoformat() if record.checked_in_at else "",
            record.checked_in_by.get_full_name() if record.checked_in_by else "",
            record.checked_out_at.isoformat() if record.checked_out_at else "",
            record.checked_out_by.get_full_name() if record.checked_out_by else "",
            record.get_verification_method_display(),
        ])
    _audit_report_export(event, actor, len(rows) - 1)
    return rows


def _audit_report_export(event, actor, row_count):
    AuditEvent.objects.create(
        actor=actor,
        actor_name_snapshot=actor.get_full_name().strip() or actor.get_username(),
        action=AuditEvent.Action.ATTENDANCE_REPORT_EXPORTED,
        content_type=ContentType.objects.get_for_model(AttendanceEvent),
        object_id=event.pk,
        diocese=event.diocese,
        deanery=event.deanery,
        parish=event.parish,
        metadata={"format": "nominal_roll", "row_count": row_count, "exported_at": timezone.now().isoformat()},
    )


def nominal_roll_pdf(*, event, actor):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

    rows = _rows(event, actor)
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=landscape(letter), title=f"{event.name} nominal roll")
    story = [Paragraph(event.name, getSampleStyleSheet()["Title"]), Paragraph("Attendance nominal roll", getSampleStyleSheet()["Heading2"]), Spacer(1, 12)]
    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#174B38")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#bfc8c2")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eff3f0")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(table)
    document.build(story)
    return output.getvalue()


def nominal_roll_xlsx(*, event, actor):
    rows = _rows(event, actor)
    output = BytesIO()
    def xml_cell(value, ref):
        value = escape(str(value or ""))
        return f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>'
    sheet_rows = []
    for row_number, row in enumerate(rows, 1):
        cells = "".join(xml_cell(value, f"{_column_name(index)}{row_number}") for index, value in enumerate(row, 1))
        sheet_rows.append(f'<row r="{row_number}">{cells}</row>')
    sheet = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + "".join(sheet_rows) + "</sheetData></worksheet>"
    workbook = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Nominal Roll" sheetId="1" r:id="rId1"/></sheets></workbook>'
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        archive.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
    return output.getvalue()


def _column_name(index):
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name
