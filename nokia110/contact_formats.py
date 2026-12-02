import csv
from collections import Counter
from dataclasses import asdict
from html import escape
import io
import json

from openpyxl import Workbook, load_workbook

from . import vcard
from .contacts import Contact, normalize

HEADERS = ("Név", "Mobiltelefonszám", "Otthoni telefonszám")
ALIASES = ({"név", "name", "fn"}, {"mobiltelefonszám", "mobil", "mobile", "cell", "telefon"},
           {"otthoni telefonszám", "otthoni", "home"})


def workbook(path):
    return load_workbook(path, read_only=True, data_only=True)


def table(path, sheet=None):
    if path.suffix.lower() == ".xlsx":
        book = workbook(path)
        try:
            return list(book[sheet].values if sheet else book.active.values)
        finally:
            book.close()
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1250")
    candidates = []
    errors = []
    for delimiter in (";", ",", "\t"):
        try:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True))
        except csv.Error as error:
            errors.append(error)
            continue
        widths = Counter(len(row) for row in rows if len(row) > 1)
        consistency, width = max(((count, width) for width, count in widths.items()), default=(0, 0))
        recognized = sum(normalize(value) in aliases for value in (rows[0] if rows else []) for aliases in ALIASES)
        candidates.append(((bool(width), recognized, consistency, width), rows))
    if not candidates or (errors and not any(score[0] for score, _ in candidates)):
        raise errors[0]
    return max(candidates, key=lambda candidate: candidate[0])[1]


def guess_columns(rows):
    if not rows:
        return False, [0, None, None]
    keys = [normalize(str(value)) for value in rows[0]]
    indices = [next((i for i, key in enumerate(keys) if key in aliases), None) for aliases in ALIASES]
    if any(i is not None for i in indices):
        return True, indices
    width = max(map(len, rows))
    return False, [i if i < width else None for i in range(3)]


def from_table(rows, columns, header):
    contacts, warnings = [], []
    numeric_count = 0
    for number, row in enumerate(rows[int(header):], 1 + int(header)):
        values = [row[i] if i is not None and i < len(row) else None for i in columns]
        if all(value in (None, "") for value in values):
            continue
        numeric_count += sum(isinstance(value, (int, float)) for value in values[1:])
        contact = Contact(*(str(value).strip() if value is not None else "" for value in values))
        if contact.valid:
            contacts.append(contact)
        else:
            warnings.append(f"{number}. sor: hiányzó név vagy telefonszám.")
    if numeric_count:
        warnings.append(f"{numeric_count} számtípusú Excel-cella: az elveszett kezdő nullák nem állíthatók vissza.")
    return contacts, warnings


def load(path):
    suffix = path.suffix.lower()
    if suffix == ".vcf":
        return vcard.read(path.read_bytes())
    if suffix in (".xlsx", ".csv"):
        rows = table(path)
        header, columns = guess_columns(rows)
        return from_table(rows, columns, header)
    if suffix == ".json":
        objects = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(objects, list):
            raise ValueError("A JSON gyökéreleme lista legyen.")
        contacts, warnings = [], []
        for i, item in enumerate(objects, 1):
            values = [item.get(key, "") for key in ("name", "mobile", "home")] if isinstance(item, dict) else []
            if len(values) == 3 and all(isinstance(value, str) for value in values):
                contact = Contact(*values)
                if contact.valid:
                    contacts.append(contact)
                    continue
            warnings.append(f"{i}. rekord: érvénytelen névjegy.")
        return contacts, warnings
    raise ValueError("Ismeretlen importformátum.")


def csv_cell(value):
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n", "'")):
        return "'" + value
    return value


def decode_export_csv(rows):
    # Reverse our own CSV text marker only when explicitly selected in the import dialog.
    return [[value[1:] if value.startswith("'") and csv_cell(value[1:]) == value else value
             for value in row] for row in rows]


def serialize(contacts, suffix, version="2.1"):
    rows = [HEADERS, *((c.name, c.mobile, c.home) for c in contacts)]
    if suffix == ".vcf":
        return vcard.write(contacts, version)
    if suffix == ".json":
        return json.dumps([asdict(c) for c in contacts], ensure_ascii=False, indent=2).encode()
    if suffix == ".csv":
        out = io.StringIO(newline="")
        csv.writer(out, delimiter=";").writerows([csv_cell(v) for v in row] for row in rows)
        return out.getvalue().encode("utf-8-sig")
    if suffix == ".xlsx":
        book = Workbook()
        sheet = book.active
        sheet.title = "Névjegyek"
        for row in rows:
            sheet.append(row)
            for cell in sheet[sheet.max_row]:
                cell.data_type = "s"
                cell.number_format = "@"
        out = io.BytesIO()
        book.save(out)
        return out.getvalue()
    if suffix == ".html":
        body = []
        for index, row in enumerate(rows):
            tag = "th" if index == 0 else "td"
            body.append("<tr>" + "".join(f"<{tag}>{escape(v)}</{tag}>" for v in row) + "</tr>")
        return ("<!doctype html><html lang='hu'><meta charset='utf-8'>"
                "<title>Névjegyek</title><table>" + "".join(body) + "</table></html>").encode()
    if suffix == ".txt":
        return "\n".join("\t".join(row) for row in rows).encode()
    raise ValueError("Ismeretlen exportformátum.")
