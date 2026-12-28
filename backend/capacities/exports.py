import csv
import re
from tempfile import SpooledTemporaryFile
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED
from django.http import FileResponse, StreamingHttpResponse


def safe(value):
    text = re.sub(r"[\x00-\x1f]", " ", str(value))
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


class Echo:
    def write(self, value):
        return value


def export(kind, rows):
    data = ([safe(c) for c in row] for row in rows)
    if kind == "csv":
        writer = csv.writer(Echo(), delimiter=";")
        response = StreamingHttpResponse((writer.writerow(row) for row in data), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="capacites.csv"'
        return response
    file = SpooledTemporaryFile(max_size=2**20)
    ns = "http://schemas.openxmlformats.org"
    rel = ns + "/officeDocument/2006/relationships"
    main = ns + "/spreadsheetml/2006/main"
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    with ZipFile(file, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", f'<Types xmlns="{ns}/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{mime}.sheet.main+xml"/>'
            f'<Override PartName="/xl/sheet.xml" ContentType="{mime}.worksheet+xml"/></Types>')
        for path, target, kind in [("_rels/.rels", "xl/workbook.xml", "officeDocument"),
                                   ("xl/_rels/workbook.xml.rels", "sheet.xml", "worksheet")]:
            archive.writestr(path, f'<Relationships xmlns="{ns}/package/2006/relationships">'
                f'<Relationship Id="r1" Type="{rel}/{kind}" Target="{target}"/></Relationships>')
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}">'
                         '<sheets><sheet name="Capacités" sheetId="1" r:id="r1"/></sheets></workbook>')
        with archive.open("xl/sheet.xml", "w") as sheet:
            sheet.write(f'<worksheet xmlns="{main}"><sheetData>'.encode())
            for row in data:
                cells = ''.join(f'<c t="inlineStr"><is><t>{escape(v)}</t></is></c>' for v in row)
                sheet.write(f"<row>{cells}</row>".encode())
            sheet.write(b"</sheetData></worksheet>")
    file.seek(0)
    return FileResponse(file, as_attachment=True, filename="capacites.xlsx", content_type=mime+".sheet")
