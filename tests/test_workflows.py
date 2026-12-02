from pathlib import Path
import tempfile
import unittest

from openpyxl import load_workbook

from nokia110 import contact_formats as formats, photos, vcard
from nokia110.contacts import Contact, duplicates
from nokia110.device import Device, exports, stage_contacts


NOKIA = (b"BEGIN:VCARD\r\nVERSION:2.1\r\n"
         b"N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:;Teszt =C3=81rp=C3=A1d;;;\r\n"
         b"FN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Teszt =C3=\r\n"
         b"=81rp=C3=A1d\r\nTEL;CELL:011111\r\nTEL;HOME:222222\r\nEND:VCARD\r\n")
CONTACT = Contact("Teszt Árpád", "011111", "222222")


class VCardTests(unittest.TestCase):
    def test_nokia_fixture(self):
        for data in (NOKIA, NOKIA.replace(b"\r\n", b"\n")):
            self.assertEqual(vcard.read(data), ([CONTACT], []))

    def test_roundtrip(self):
        long = Contact("Árvíztűrő; vessző, és \\ " * 12 + "\núj sor", "+36 12", "001")
        for version in ("2.1", "3.0"):
            with self.subTest(version=version):
                content = vcard.write([CONTACT, long], version)
                self.assertTrue(content.startswith(b"BEGIN:VCARD\r\n"))
                self.assertTrue(all(len(line) <= 75 for line in content.splitlines()))
                self.assertEqual(vcard.read(content), ([CONTACT, long], []))
                if version == "2.1":
                    self.assertIn(b"=C3=81rp=C3=A1d", content.replace(b"=\r\n", b""))

    def test_n_fallback_and_ignored_fields(self):
        data = (b"BEGIN:VCARD\nVERSION:3.0\nN:Teszt\\;nev;Egy;;;\nEMAIL:test@local\n"
                b"TEL;TYPE=HOME,VOICE:002\nTEL;TYPE=CELL:01\nEND:VCARD\n")
        contacts, warnings = vcard.read(data)
        self.assertEqual(contacts, [Contact("Teszt;nev Egy", "01", "002")])
        self.assertTrue(any("EMAIL" in warning for warning in warnings))

    def test_corrupt_file(self):
        self.assertTrue(vcard.read(b"BEGIN:VCARD\nFN:Broken")[1])


class FormatTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)

    def test_roundtrip(self):
        for extension in (".csv", ".xlsx", ".json"):
            path = self.path / ("contacts" + extension)
            path.write_bytes(formats.serialize([CONTACT], extension))
            self.assertEqual(formats.load(path), ([CONTACT], []))

    def test_safe_spreadsheets_keep_text(self):
        contact = Contact("=1+1", "+001", "001")
        path = self.path / "text.xlsx"
        path.write_bytes(formats.serialize([contact], ".xlsx"))
        workbook = load_workbook(path)
        self.assertEqual([cell.data_type for cell in workbook.active[2]], ["s", "s", "s"])
        workbook.close()
        self.assertEqual(formats.load(path), ([contact], []))
        path = self.path / "text.csv"
        path.write_bytes(formats.serialize([contact], ".csv"))
        rows = formats.table(path)
        self.assertEqual(rows[1], ["'=1+1", "'+001", "001"])
        self.assertEqual(formats.from_table(formats.decode_export_csv(rows), [0, 1, 2], True), ([contact], []))

    def test_delimiters_and_encoding(self):
        for delimiter in (",", ";", "\t"):
            path = self.path / "contacts.csv"
            path.write_bytes(f"Név{delimiter}Mobil\nÁrvíztűrő{delimiter}0012\n".encode("cp1250"))
            self.assertEqual(formats.load(path), ([Contact("Árvíztűrő", "0012")], []))

    def test_bad_rows_and_numeric_warning(self):
        records, warnings = formats.from_table([["Egy", 12], ["Kettő", None]], [0, 1, None], False)
        self.assertEqual(records, [Contact("Egy", "12")])
        self.assertEqual(len(warnings), 2)

    def test_duplicates(self):
        contacts = [CONTACT, Contact("teszt árpád", "987"), Contact("Más", "011-111"),
                    Contact("Eltérő", "999")]
        self.assertEqual(duplicates(contacts), [(0, 1), (0, 2)])


class DeviceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.root = self.base / "phone"
        self.root.mkdir()
        (self.root / "Photos").mkdir()
        (self.root / "vCard").mkdir()
        self.device = Device.open(self.root, manual=True)
        self.image = self.root / "Photos" / "photo.jpg"
        self.image.write_bytes(b"synthetic-image")

    def test_latest_and_staging(self):
        folder = self.root / "vCard"
        for name in ("VCARD_20261202_144208.vcf", "VCARD_20261202_142758.vcf", "VCARD_20261302_144208.vcf"):
            (folder / name).write_bytes(NOKIA)
        first = stage_contacts(self.device, vcard.write([CONTACT]))
        second = stage_contacts(self.device, vcard.write([CONTACT]))
        self.assertNotEqual(first, second)
        self.assertEqual(vcard.read(first.read_bytes()), ([CONTACT], []))
        self.assertEqual([p.name for _, p in exports(self.device)], [
            "VCARD_20261202_144208.vcf", "VCARD_20261202_142758.vcf"])

    def test_copy_collision_and_delete(self):
        photo, = photos.list_photos(self.device)
        existing = self.base / photo.name
        existing.write_bytes(b"keep")
        saved = photos.copy_photo(self.device, photo, self.base)
        self.assertEqual(saved.read_bytes(), self.image.read_bytes())
        self.assertEqual(existing.read_bytes(), b"keep")
        self.assertNotEqual(saved, existing)
        with self.assertRaises(PermissionError):
            photos.delete_photo(Device.open(self.root), photo)
        photos.delete_photo(self.device, photo)
        self.assertFalse(self.image.exists())

    def test_replaced_source_and_outside_path(self):
        photo, = photos.list_photos(self.device)
        self.image.write_bytes(b"changed")
        with self.assertRaises(OSError):
            photos.delete_photo(self.device, photo)
        outside = self.base / "outside.jpg"
        outside.write_bytes(b"outside")
        with self.assertRaises(OSError):
            photos.delete_photo(self.device, photos.Photo("../../outside.jpg", photo.token))
        self.assertTrue(outside.exists())

    def test_disconnect(self):
        self.root.rename(self.base / "disconnected")
        self.assertFalse(self.device.alive())
