from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from . import contact_formats as formats
from .contacts import Contact


def buttons(dialog, accept, cancel="Mégse"):
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.button(QDialogButtonBox.Ok).setText(accept)
    box.button(QDialogButtonBox.Cancel).setText(cancel)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


class ContactDialog(QDialog):
    def __init__(self, contact, parent):
        super().__init__(parent)
        self.setWindowTitle("Névjegy szerkesztése" if contact else "Új névjegy")
        self.setMinimumWidth(420)
        self.fields = [QLineEdit(value) for value in (vars(contact).values() if contact else ("", "", ""))]
        form = QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        for label, field in zip(("&Név", "&Mobiltelefonszám", "&Otthoni telefonszám"), self.fields):
            form.addRow(label, field)
        self.error = QLabel()
        form.addRow(self.error)
        form.addRow(buttons(self, "Mentés"))
        self.fields[0].setFocus()

    def accept(self):
        self.contact = Contact(*(field.text().strip() for field in self.fields))
        if self.contact.valid:
            super().accept()
        else:
            self.error.setText("Adj meg nevet és legalább egy telefonszámot.")


class ImportDialog(QDialog):
    def __init__(self, path, parent, payload=None):
        super().__init__(parent)
        self.path = path
        self.setWindowTitle("Importálási előnézet")
        self.resize(690, 430)
        self.layout = QVBoxLayout(self)
        self.layout.addWidget(QLabel(path.name))
        self.sheet = QComboBox()
        if path.suffix.lower() == ".xlsx":
            self.sheet.addItems(list(payload))
            self.layout.addWidget(QLabel("Munkalap"))
            self.layout.addWidget(self.sheet)
        self.preview = QTableWidget()
        self.preview.setEditTriggers(QTableWidget.NoEditTriggers)
        self.layout.addWidget(self.preview)
        self.header = QCheckBox("Az első sor fejléc")
        self.layout.addWidget(self.header)
        self.marker = QCheckBox("Nokia110 Explorer CSV szövegjelölőinek eltávolítása")
        if path.suffix.lower() == ".csv":
            self.layout.addWidget(self.marker)
        form = QFormLayout()
        self.columns = [QComboBox() for _ in formats.HEADERS]
        for label, column in zip(formats.HEADERS, self.columns):
            form.addRow(label, column)
        self.layout.addLayout(form)
        self.mode = QComboBox()
        self.mode.addItems(["Hozzáfűzés a meglévő listához", "Új lista létrehozása"])
        self.layout.addWidget(self.mode)
        self.layout.addWidget(buttons(self, "Importálás"))
        self.payload = payload
        self.update_sheet()
        self.sheet.currentIndexChanged.connect(self.update_sheet)

    def update_sheet(self):
        self.rows = self.payload[self.sheet.currentText()] if self.sheet.count() else self.payload
        header, indices = formats.guess_columns(self.rows)
        width = max((len(row) for row in self.rows), default=0)
        self.header.setChecked(header)
        self.preview.setColumnCount(width)
        self.preview.setRowCount(min(12, len(self.rows)))
        for row, values in enumerate(self.rows[:12]):
            for column, value in enumerate(values):
                if value is not None:
                    self.preview.setItem(row, column, QTableWidgetItem(str(value)))
        for combo, index in zip(self.columns, indices):
            combo.clear()
            combo.addItem("Kihagyás", None)
            for i in range(width):
                label = str(self.rows[0][i]) if header and i < len(self.rows[0]) else ""
                combo.addItem(f"{i + 1}. oszlop {label}", i)
            combo.setCurrentIndex(0 if index is None or index >= width else index + 1)

    def accept(self):
        columns = [combo.currentData() for combo in self.columns]
        selected = [column for column in columns if column is not None]
        if columns[0] is None or not any(column is not None for column in columns[1:]) or len(set(selected)) != len(selected):
            QMessageBox.warning(self, "Importálás", "Válassz külön oszlopot a névhez és legalább egy telefonszámhoz.")
            return
        rows = formats.decode_export_csv(self.rows) if self.marker.isChecked() else self.rows
        self.result_data = formats.from_table(rows, columns, self.header.isChecked())
        super().accept()


class SettingsDialog(QDialog):
    def __init__(self, prefs, parent):
        super().__init__(parent)
        self.setWindowTitle("Beállítások")
        self.setMinimumWidth(525)
        self.prefs = prefs
        form = QFormLayout(self)
        self.detect = QCheckBox("Automatikus telefonfelismerés")
        self.detect.setChecked(prefs.value("auto_detect", True, type=bool))
        form.addRow(self.detect)
        self.fields = {}
        for key, label in (("photo_dir", "Fényképek"), ("backup_dir", "Biztonsági mentések")):
            field = QLineEdit(prefs.value(key, str(Path.home()), type=str))
            self.fields[key] = field
            browse = QPushButton("Tallózás…")
            browse.clicked.connect(lambda _, f=field: self.browse(f))
            row = QHBoxLayout()
            row.addWidget(field)
            row.addWidget(browse)
            form.addRow(label, row)
        form.addRow(buttons(self, "Mentés"))

    def browse(self, field):
        path = QFileDialog.getExistingDirectory(self, "Könyvtár kiválasztása", field.text())
        if path:
            field.setText(path)

    def accept(self):
        self.prefs.setValue("auto_detect", self.detect.isChecked())
        for key, field in self.fields.items():
            self.prefs.setValue(key, field.text())
        super().accept()
