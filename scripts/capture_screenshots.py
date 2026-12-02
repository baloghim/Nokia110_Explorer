"""Render real Qt widgets using disposable, synthetic phone data."""
from pathlib import Path
import tempfile

from PyQt5.QtCore import QLineF, QPoint, QSettings, Qt, QTimer
from PyQt5.QtGui import QColor, QImage, QLinearGradient, QPainter, QPolygon
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from nokia110 import vcard
from nokia110.contacts import Contact
from nokia110.device import Device
from nokia110.dialogs import ContactDialog
from nokia110.main_window import MainWindow


def landscape(path, variant):
    image = QImage(320, 240, QImage.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    sky = QLinearGradient(QLineF(0, 0, 0, 240).p1(), QLineF(0, 0, 0, 240).p2())
    sky.setColorAt(0, QColor(("#7faccd", "#f0ac70", "#90bed1")[variant]))
    sky.setColorAt(1, QColor(("#d7ead8", "#857d9c", "#e7ede2")[variant]))
    painter.fillRect(image.rect(), sky)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#ffebac" if variant == 1 else "#f2e7c4"))
    painter.drawEllipse(218 - variant * 17, 29 + variant * 5, 38, 38)
    for color, points in (
        (("#52796d", "#536879", "#577e74")[variant],
         [(0, 166), (86, 73 + variant * 19), (172, 151), (247, 87 + variant * 18), (320, 143), (320, 240), (0, 240)]),
        (("#90a863", "#4d7176", "#84a678")[variant],
         [(0, 186), (101, 154), (204, 177), (320, 150 + variant * 11), (320, 240), (0, 240)]),
    ):
        painter.setBrush(QColor(color))
        painter.drawPolygon(QPolygon([QPoint(*point) for point in points]))
    for x, y in ((26, 176), (70, 193), (156, 179), (217, 197), (269, 173)):
        x = (x + variant * 23) % 303
        painter.fillRect(x, y, 4, 25, QColor("#5e513f"))
        painter.setBrush(QColor("#355e50" if variant != 1 else "#35545d"))
        painter.drawEllipse(x - 9, y - 11, 22, 23)
    painter.end()
    assert image.save(str(path), "JPEG", 92)


def wait_until(predicate):
    for _ in range(150):
        if predicate():
            return
        QTest.qWait(20)
    raise RuntimeError("A felület nem érte el a várt állapotot.")


def capture():
    app = QApplication([])
    output = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        QSettings.setDefaultFormat(QSettings.IniFormat)
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, directory)
        root = base / "demo-phone"
        (root / "Photos").mkdir(parents=True)
        (root / "vCard").mkdir()
        contacts = [
            Contact("Minta Anna", "00001"), Contact("Minta Péter", "+000 02", "00012"),
            Contact("Próba István", "00003"), Contact("Teszt Árpád", "111111", "222222"),
            Contact("Teszt Éva", "00005"),
        ]
        filename = "VCARD_20261202_144208.vcf"
        (root / "vCard" / filename).write_bytes(vcard.write(contacts))
        for index in range(3):
            landscape(root / "Photos" / f"photo{index + 1:05d}.jpg", index)

        window = MainWindow()
        window.resize(1080, 690)
        window.show()
        window.attach(Device.open(root, manual=True, name="Nokia 110 4G (TA-1543) • Minta"))
        wait_until(lambda: not window.busy and len(window.images) == 3)
        window.contacts = contacts
        window.source_text = f"{filename}  •  Export: 2026.12.02. 14:42 (pillanatkép)"
        window.sync_contacts()
        window.table.selectRow(3)
        QTest.qWait(100)
        assert window.grab().save(str(output / "nevjegyek.png"))

        dialog = ContactDialog(contacts[3], window)
        dialog.setWindowTitle("Új névjegy")
        dialog.show()
        QTest.qWait(100)
        # Compose the live top-level modal over the live main window for offscreen Qt.
        canvas = window.grab()
        painter = QPainter(canvas)
        painter.fillRect(canvas.rect(), QColor(57, 78, 100, 38))
        frame = dialog.grab()
        painter.drawPixmap((canvas.width() - frame.width()) // 2, (canvas.height() - frame.height()) // 2, frame)
        painter.end()
        assert canvas.save(str(output / "nevjegyszerkeszto.png"))
        dialog.close()

        window.tabs.setCurrentIndex(1)
        window.gallery.setCurrentRow(1)
        wait_until(lambda: len(window.cached_images) == 3)
        assert window.gallery.item(0).icon().actualSize(window.gallery.iconSize()).width() == 320
        assert window.grab().save(str(output / "fenykepek.png"))
        window.resize(800, 550)
        QTest.qWait(100)
        assert window.gallery.visualItemRect(window.gallery.item(2)).y() > window.gallery.visualItemRect(window.gallery.item(0)).y()
        window.tabs.setCurrentIndex(0)
        assert window.width() == 800
        assert window.height() == 550
        window.close()


if __name__ == "__main__":
    capture()
