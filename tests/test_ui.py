import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QSettings, Qt, QTimer
from PyQt5.QtGui import QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialogButtonBox, QFileDialog

from nokia110 import vcard
from nokia110.contacts import Contact
from nokia110.dialogs import ContactDialog
from nokia110.main_window import MainWindow


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        QSettings.setDefaultFormat(QSettings.IniFormat)
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, directory.name)
        self.window = MainWindow()
        self.window.prefs.setValue("auto_detect", False)
        self.window.show()
        self.addCleanup(self.close_window)

    def close_window(self):
        self.window.dirty = False
        self.window.close()
        self.app.processEvents()

    def wait_for(self, condition):
        until = time.monotonic() + 3
        while not condition() and time.monotonic() < until:
            QTest.qWait(20)
        self.assertTrue(condition())

    def submit_contact(self, values):
        dialog = self.app.activeModalWidget()
        self.assertIsInstance(dialog, ContactDialog)
        for field, value in zip(dialog.fields, values):
            field.setText(value)
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()

    def test_create_edit_filter_and_save(self):
        window = self.window
        self.assertFalse(window.stage_action.isEnabled())
        QTimer.singleShot(0, lambda: self.submit_contact(("Teszt Árpád", "00001", "")))
        window.new_action.trigger()
        self.assertEqual(window.contacts, [Contact("Teszt Árpád", "00001")])
        self.assertTrue(window.dirty)
        window.search.setText("nincs ilyen")
        self.assertTrue(window.table.isRowHidden(0))
        window.search.setText("000-01")
        self.assertFalse(window.table.isRowHidden(0))
        window.table.selectRow(0)
        QTimer.singleShot(0, lambda: self.submit_contact(("Teszt Árpád", "+00001", "0002")))
        window.edit_action.trigger()
        self.assertEqual(window.contacts, [Contact("Teszt Árpád", "+00001", "0002")])
        file = self.root / "saved.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(file), "")):
            self.assertTrue(window.save())
        self.assertIn("+00001", file.read_text(encoding="utf-8"))
        self.assertFalse(window.dirty)

    def test_manual_phone_thumbnail_and_disconnect(self):
        window = self.window
        phone = self.root / "phone"
        (phone / "vCard").mkdir(parents=True)
        (phone / "Photos").mkdir()
        (phone / "vCard" / "VCARD_20261202_112233.vcf").write_bytes(vcard.write([Contact("Minta", "001")]))
        image = QImage(320, 240, QImage.Format_RGB32)
        image.fill(Qt.blue)
        self.assertTrue(image.save(str(phone / "Photos" / "test.jpg")))
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(phone)):
            window.choose_action.trigger()
        self.wait_for(lambda: not window.busy and len(window.images) == 1)
        self.assertTrue(window.read_phone_action.isEnabled())
        window.tabs.setCurrentIndex(1)
        window.gallery.setCurrentRow(0)
        self.wait_for(lambda: window.cached_images == {0})
        self.assertEqual(window.gallery.item(0).icon().actualSize(window.gallery.iconSize()).width(), 320)
        self.assertTrue(window.download_action.isEnabled())
        self.assertTrue(window.delete_photos_action.isEnabled())
        window.resize(800, 550)
        QTest.qWait(20)
        self.assertEqual(window.width(), 800)
        phone.rename(self.root / "removed")
        window.poll()
        self.assertIsNone(window.device)
        self.assertFalse(window.download_action.isEnabled())
        self.assertEqual(window.gallery.count(), 0)
