from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
from pathlib import Path
import shutil
import stat

from PyQt5.QtCore import QEvent, QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QImageReader, QPixmap
from PyQt5.QtWidgets import (
    QAction, QAbstractItemView, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QListView, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QTabWidget, QTableWidget,
    QStyle, QStyledItemDelegate, QTableWidgetItem, QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from . import contact_formats as formats, photos, vcard
from .contacts import duplicates, normalize, phone_key
from .device import Device, exports, fingerprint, mount_matches, stage_contacts, write_new
from .dialogs import ContactDialog, ImportDialog, SettingsDialog, buttons
from .settings import settings
from .version import VERSION

RESOURCES = Path(__file__).resolve().parents[1] / "resources"
IMPORT_FILTER = "Névjegyek (*.vcf *.csv *.xlsx *.json)"
EXPORT_FILTERS = ";;".join((
    "Nokia vCard 2.1 (*.vcf)", "vCard 3.0 (*.vcf)", "Excel (*.xlsx)", "CSV (*.csv)",
    "JSON (*.json)", "Szöveg (*.txt)", "HTML (*.html)",
))
IMPORT_HELP = (
    "A VCF-fájl a telefon vCard könyvtárába került. Az operációs rendszerben válaszd le "
    "biztonságosan az USB-meghajtót, majd húzd ki a kábelt. A telefon névjegyzékének "
    "Importálás/Exportálás menüjében válaszd ki a most létrehozott fájlt. "
    "A telefon hozzáfűzi a rekordokat. Az ismételt importálás duplikációt okozhat."
)


def icon(name):
    return QIcon(str(RESOURCES / "icons" / f"{name}.svg"))


def size_text(value):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}".replace(".", ",")
        value /= 1024


def confirmed(parent, title, text):
    box = QMessageBox(QMessageBox.Warning, title, text, parent=parent)
    box.setTextFormat(Qt.PlainText)
    yes = box.addButton("Folytatás", QMessageBox.AcceptRole)
    no = box.addButton("Mégse", QMessageBox.RejectRole)
    box.setDefaultButton(no)
    box.exec_()
    return box.clickedButton() is yes


class Completion(QObject):
    finished = pyqtSignal(object, object)


class PhotoDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        box = option.rect.adjusted(0, 0, -1, -1)
        selected = bool(option.state & QStyle.State_Selected)
        painter.save()
        painter.fillRect(box, QColor("#d2e5fb" if selected else "#eef3f8"))
        painter.setPen(QColor("#3b7dc0" if selected else "#afc0d3"))
        painter.drawRect(box)
        image = index.data(Qt.DecorationRole)
        if isinstance(image, QIcon) and not image.isNull():
            pixmap = image.pixmap(320, 240)
            painter.drawPixmap(box.x() + (box.width() - pixmap.width()) // 2,
                               box.y() + 4 + (240 - pixmap.height()) // 2, pixmap)
        name, *details = index.data(Qt.DisplayRole).split("\n")
        painter.setPen(QColor("#23384e"))
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(box.x() + 8, box.y() + 261,
                         painter.fontMetrics().elidedText(name, Qt.ElideMiddle, box.width() - 16))
        font.setBold(False)
        font.setPointSizeF(max(7, font.pointSizeF() - 1))
        painter.setFont(font)
        for i, detail in enumerate(details):
            painter.drawText(box.x() + 8, box.y() + 278 + 15 * i, detail)
        painter.restore()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.prefs = settings()
        self.device = None
        self.contacts = []
        self.images = []
        self.dirty = False
        self.file = None
        self.source_text = "Új lista"
        self.phone_exports = []
        self.busy = False
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.completion = Completion(self)
        self.completion.finished.connect(self.finish_work, Qt.QueuedConnection)
        self.setWindowIcon(icon("phone"))
        self.setStyleSheet((RESOURCES / "classic.qss").read_text(encoding="utf-8"))
        self.resize(1080, 720)
        self.setMinimumSize(740, 490)
        toolbar = QToolBar("Telefon")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toolbar.setIconSize(QSize(22, 22))
        self.addToolBar(toolbar)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(11, 8, 11, 9)
        self.banner = QFrame(objectName="deviceBanner")
        banner_layout = QHBoxLayout(self.banner)
        self.device_label = QLabel()
        self.drive_label = QLabel()
        self.drive_label.setTextFormat(Qt.PlainText)
        banner_layout.addWidget(self.device_label, 1)
        banner_layout.addWidget(self.drive_label)
        layout.addWidget(self.banner)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.setCentralWidget(central)
        self.make_actions(toolbar)
        self.make_contacts()
        self.make_gallery()
        self.tabs.currentChanged.connect(self.update_state)
        geometry = self.prefs.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        columns = self.prefs.value("columns", [])
        for i, width in enumerate(columns or []):
            if i < 2:
                self.table.setColumnWidth(i, int(width))
        self.monitor = QTimer(self)
        self.monitor.timeout.connect(self.poll)
        self.monitor.start(2500)
        self.sync_contacts()
        self.update_device_label()
        QTimer.singleShot(0, self.poll)

    def action(self, text, callback, image=None, shortcut=None):
        action = QAction(icon(image), text, self) if image else QAction(text, self)
        action.triggered.connect(lambda: callback())
        if shortcut:
            action.setShortcut(shortcut)
        return action

    def make_actions(self, toolbar):
        f = self.menuBar().addMenu("&Fájl")
        p = self.menuBar().addMenu("&Telefon")
        e = self.menuBar().addMenu("&Szerkesztés")
        t = self.menuBar().addMenu("&Eszközök")
        h = self.menuBar().addMenu("S&úgó")
        self.open_action = self.action("Megnyitás…", lambda: self.import_contacts(True), "folder", "Ctrl+O")
        self.save_action = self.action("Mentés", self.save, "save", "Ctrl+S")
        self.import_action = self.action("Importálás…", self.import_contacts, "folder")
        self.export_action = self.action("Exportálás…", self.export_contacts, "upload")
        for action in (self.open_action, self.save_action, self.import_action, self.export_action):
            f.addAction(action)
        f.addSeparator()
        f.addAction(self.action("Kilépés", self.close, shortcut="Ctrl+Q"))
        self.find_action = self.action("Telefon keresése", lambda: self.detect(True), "phone")
        self.choose_action = self.action("Meghajtó kiválasztása…", self.choose_device, "usb")
        self.refresh_action = self.action("Frissítés", self.refresh, "refresh", "F5")
        for action in (self.find_action, self.choose_action, self.refresh_action):
            p.addAction(action)
        self.new_action = self.action("Új névjegy", self.edit_contact, "add", "Ctrl+N")
        self.edit_action = self.action("Szerkesztés", lambda: self.edit_contact(True), "edit")
        self.delete_action = self.action("Törlés…", self.delete_selected, "delete", "Delete")
        for action in (self.new_action, self.edit_action, self.delete_action,
                       self.action("Összes kijelölése", self.select_all, shortcut="Ctrl+A")):
            e.addAction(action)
        self.duplicate_action = self.action("Duplikációk keresése", self.find_duplicates, "search")
        self.backup_action = self.action("Biztonsági mentés…", self.manual_backup, "save")
        self.settings_action = self.action("Beállítások", self.show_settings, "settings")
        for action in (self.duplicate_action, self.backup_action, self.settings_action):
            t.addAction(action)
        self.about_action = self.action("Névjegy", self.about, "info")
        h.addAction(self.action("Használati útmutató", self.help, "info"))
        h.addAction(self.about_action)
        for action in (self.find_action, self.refresh_action, self.settings_action, self.about_action):
            toolbar.addAction(action)

    def button_row(self, layout, actions):
        row = QHBoxLayout()
        row.setSpacing(6)
        for action in actions:
            button = QToolButton()
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            button.setIconSize(QSize(16, 16))
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)

    def make_contacts(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.stage_action = self.action("Telefonra másolás…", self.stage, "upload")
        self.read_phone_action = self.action("Telefonexport…", self.read_phone, "contacts")
        self.button_row(layout, (self.new_action, self.edit_action, self.delete_action,
                                 self.import_action, self.export_action, self.stage_action,
                                 self.read_phone_action))
        self.contact_source = QLabel()
        self.contact_source.setTextFormat(Qt.PlainText)
        layout.addWidget(self.contact_source)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Keresés név vagy telefonszám alapján…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_contacts)
        layout.addWidget(self.search)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(formats.HEADERS)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(29)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 305)
        self.table.setColumnWidth(1, 200)
        self.table.setSortingEnabled(True)
        self.table.sortItems(0, Qt.AscendingOrder)
        self.table.itemSelectionChanged.connect(self.update_state)
        self.table.cellDoubleClicked.connect(lambda *_: self.edit_contact(True))
        layout.addWidget(self.table, 1)
        footer = QHBoxLayout()
        self.contact_count = QLabel()
        footer.addWidget(self.contact_count, 1)
        duplicate = QPushButton("Duplikációk keresése")
        duplicate.setIcon(icon("search"))
        duplicate.clicked.connect(self.find_duplicates)
        self.duplicate_action.changed.connect(lambda: duplicate.setEnabled(self.duplicate_action.isEnabled()))
        footer.addWidget(duplicate)
        layout.addLayout(footer)
        self.tabs.addTab(page, icon("contacts"), "Névjegyek")

    def make_gallery(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.download_action = self.action("Letöltés…", self.download, "download")
        self.download_all_action = self.action("Összes letöltése…", lambda: self.download(True), "download")
        self.delete_photos_action = self.action("Törlés…", self.delete_selected, "delete")
        self.delete_all_action = self.action("Összes törlése…", lambda: self.delete_selected(True), "delete")
        self.button_row(layout, (self.download_action, self.download_all_action, self.delete_photos_action,
                                 self.delete_all_action, self.refresh_action))
        self.gallery_info = QLabel()
        layout.addWidget(self.gallery_info)
        self.gallery = QListWidget()
        self.gallery.setViewMode(QListView.IconMode)
        self.gallery.setMovement(QListView.Static)
        self.gallery.setResizeMode(QListView.Adjust)
        self.gallery.setLayoutMode(QListView.Batched)
        self.gallery.setGridSize(QSize(340, 311))
        self.gallery.setItemDelegate(PhotoDelegate(self.gallery))
        self.gallery.setIconSize(QSize(320, 240))
        self.gallery.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.gallery.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.gallery.setWordWrap(True)
        self.gallery.itemSelectionChanged.connect(self.update_state)
        self.gallery.viewport().installEventFilter(self)
        self.gallery.verticalScrollBar().valueChanged.connect(lambda _: self.queue_images())
        layout.addWidget(self.gallery, 1)
        self.photo_count = QLabel()
        layout.addWidget(self.photo_count)
        self.tabs.addTab(page, icon("photos"), "Fényképek")

    def eventFilter(self, target, event):
        if hasattr(self, "gallery") and target is self.gallery.viewport() and event.type() in (QEvent.Show, QEvent.Resize, QEvent.Paint):
            self.queue_images()
        return super().eventFilter(target, event)

    def queue_images(self):
        if hasattr(self, "gallery") and self.gallery.isVisible() and not getattr(self, "images_queued", False):
            self.images_queued = True
            QTimer.singleShot(0, self.load_visible_images)

    def load_visible_images(self):
        self.images_queued = False
        if not self.device or not self.gallery.isVisible() or not self.monitor.isActive():
            return
        viewport = self.gallery.viewport().rect()
        # Keep decoded Qt pixmaps near the viewport and discard off-screen pixmaps.
        viewport.adjust(0, -311, 0, 311)
        pending = []
        cached = getattr(self, "cached_images", set())
        intersections = set()
        for row in range(self.gallery.count()):
            item = self.gallery.item(row)
            rect = self.gallery.visualItemRect(item)
            if rect.isValid() and viewport.intersects(rect):
                intersections.add(row)
                if row not in cached:
                    pending.append(row)
        for row in cached - intersections:
            self.gallery.item(row).setIcon(QIcon())
        cached.intersection_update(intersections)
        if not pending or getattr(self, "thumbnail_loading", False) or self.busy:
            return
        self.thumbnail_loading = True
        snapshot = self.images
        device = self.device

        def decode():
            result = []
            for row in pending:
                photo = snapshot[row]
                try:
                    path = photos.source(device, photo)
                    reader = QImageReader(str(path))
                    size = reader.size()
                    if size.width() > 320 or size.height() > 240:
                        reader.setScaledSize(size.scaled(320, 240, Qt.KeepAspectRatio))
                    image = reader.read()
                    result.append((row, size, image))
                except OSError:
                    result.append((row, QSize(), None))
            return result

        def display(result):
            self.thumbnail_loading = False
            if isinstance(result, Exception):
                result = [(row, QSize(), None) for row in pending]
            if self.images is not snapshot:
                self.queue_images()
                return
            for row, size, image in result:
                item = self.gallery.item(row)
                photo = snapshot[row]
                readable = image is not None and not image.isNull()
                resolution = f"{size.width()} × {size.height()}" if readable else "Olvashatatlan kép"
                name = photo.name.replace("\n", " ")
                item.setText(f"{name}\n{resolution}  ·  {size_text(photo.size)}\n"
                             f"{datetime.fromtimestamp(photo.modified):%Y.%m.%d. %H:%M}")
                item.setIcon(QIcon(QPixmap.fromImage(image)) if readable else icon("photos"))
                cached.add(row)

        # Thumbnails share the worker but do not disable controls or report stale-device errors.
        future = self.executor.submit(decode)
        future.add_done_callback(lambda future: self.completion.finished.emit(display, future))

    def submit(self, label, work, done):
        if self.busy:
            return
        self.busy = True
        self.update_state()
        self.statusBar().showMessage(label)

        def finish(result):
            self.busy = False
            self.update_state()
            self.update_device_label()
            if isinstance(result, Exception):
                QMessageBox.warning(self, "A művelet sikertelen", str(result))
                return
            done(result)

        future = self.executor.submit(work)
        future.add_done_callback(lambda future: self.completion.finished.emit(finish, future))

    def finish_work(self, callback, future):
        try:
            result = future.result()
        except Exception as error:
            result = error
        callback(result)

    def selected_contacts(self):
        return sorted(self.table.item(index.row(), 0).data(Qt.UserRole)
                      for index in self.table.selectionModel().selectedRows())

    def update_state(self):
        if not hasattr(self, "gallery"):
            return
        contact_tab = self.tabs.currentIndex() == 0
        selected = self.selected_contacts()
        count = len(self.gallery.selectedItems())
        idle = not self.busy
        device = self.device
        has_vcard = device is not None and "vcard" in device.folders
        self.contact_count.setText(f"{len(self.contacts)} névjegy  •  {len(selected)} kijelölve")
        self.photo_count.setText(f"{count} kép kijelölve  •  A kisebb képek eredeti méretben jelennek meg.")
        self.setWindowTitle(f"Nokia110 Explorer – v{VERSION}" + (" *" if self.dirty else ""))
        for action in (self.find_action, self.refresh_action, self.choose_action, self.settings_action):
            action.setEnabled(idle)
        for action in (self.open_action, self.import_action, self.new_action):
            action.setEnabled(idle and contact_tab)
        self.edit_action.setEnabled(idle and contact_tab and len(selected) == 1)
        self.delete_action.setEnabled(idle and (bool(selected) if contact_tab else bool(count and device and device.manual)))
        for action in (self.export_action, self.duplicate_action, self.backup_action, self.save_action):
            action.setEnabled(idle and contact_tab and bool(self.contacts or self.dirty))
        self.stage_action.setEnabled(idle and has_vcard and bool(self.contacts))
        self.read_phone_action.setEnabled(idle and bool(self.phone_exports))
        self.download_action.setEnabled(idle and device is not None and count > 0)
        self.download_all_action.setEnabled(idle and device is not None and bool(self.images))
        self.delete_photos_action.setEnabled(idle and device is not None and device.manual and count > 0)
        self.delete_all_action.setEnabled(idle and device is not None and device.manual and bool(self.images))

    def update_device_label(self):
        if self.device:
            device = self.device
            self.device_label.setText(f"●  {device.name}  •  Csatlakoztatva")
            self.device_label.setProperty("connected", True)
            try:
                capacity = shutil.disk_usage(device.root)
                space = f"{size_text(capacity.free)} szabad / {size_text(capacity.total)}"
            except OSError:
                space = "Tárhelyadat nem érhető el"
            self.drive_label.setText(space)
            self.statusBar().showMessage(f"Csatlakoztatva  |  {device.root}  |  {device.name}")
        else:
            self.device_label.setText("○  Nincs csatlakoztatott telefon")
            self.device_label.setProperty("connected", False)
            self.drive_label.setText("USB üzemmód: U lemez")
            self.statusBar().showMessage("Névjegyek szerkesztése helyi listában")
        self.device_label.style().unpolish(self.device_label)
        self.device_label.style().polish(self.device_label)

    def poll(self):
        if self.busy:
            return
        if self.device and not self.device.alive():
            self.attach(None)
        if not self.device and self.prefs.value("auto_detect", True, type=bool):
            self.detect(False)

    def detect(self, notify=False):
        candidates = mount_matches()
        if len(candidates) == 1:
            if not self.device or self.device.root != candidates[0].root:
                self.attach(candidates[0])
            else:
                self.refresh_device()
        elif notify:
            QMessageBox.information(self, "Telefon keresése",
                                    "Válaszd az U lemez módot, majd szükség esetén válaszd ki a meghajtót kézzel.")
            self.choose_device()

    def choose_device(self):
        selected = QFileDialog.getExistingDirectory(self, "A telefon meghajtójának kiválasztása",
                                                    str(self.device.root) if self.device else "")
        if not selected:
            return
        try:
            device = Device.open(selected, manual=True, name="Nokia 110 4G • kézi kiválasztás")
        except OSError as error:
            QMessageBox.warning(self, "Meghajtó kiválasztása", str(error))
            return
        self.attach(device)

    def attach(self, device):
        self.device = device
        self.phone_exports = []
        self.set_gallery([])
        self.update_device_label()
        self.update_state()
        if device:
            self.refresh_device()

    def refresh(self):
        if self.device and self.device.alive():
            self.refresh_device()
        else:
            self.attach(None)
            self.detect(True)

    def refresh_device(self):
        device = self.device

        def read_contents():
            device.check_root()
            refreshed = Device.open(device.root, device.manual, device.mount_device, device.name)
            if refreshed.root_id != device.root_id:
                raise OSError("A meghajtó megváltozott. Válaszd ki újra.")
            if any(key in device.folders and device.folders[key] != value
                   for key, value in refreshed.folders.items()):
                refreshed = Device(refreshed.root, refreshed.root_id, refreshed.folders,
                                   False, refreshed.mount_device, refreshed.name)
            return refreshed, exports(refreshed), photos.list_photos(refreshed)

        self.submit("Telefon tartalmának beolvasása…", read_contents, self.apply_device_contents)

    def apply_device_contents(self, result):
        self.device, self.phone_exports, images = result
        self.set_gallery(images)
        self.update_state()

    def set_gallery(self, images):
        self.images = images
        self.cached_images = set()
        self.gallery.clear()
        for index, photo in enumerate(images):
            item = QListWidgetItem(photo.name.replace("\n", " "))
            item.setToolTip(photo.name.replace("<", "&lt;"))
            item.setData(Qt.UserRole, index)
            item.setSizeHint(QSize(329, 304))
            self.gallery.addItem(item)
        self.gallery_info.setText(f"Photos  •  Eredeti képméret: 320 × 240  •  {len(images)} kép")
        self.queue_images()

    def select_all(self):
        if self.tabs.currentIndex():
            self.gallery.selectAll()
        elif not self.search.hasFocus():
            self.table.selectAll()
        else:
            self.search.selectAll()

    def sync_contacts(self):
        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.table.clearContents()
        self.table.setRowCount(len(self.contacts))
        for row, contact in enumerate(self.contacts):
            for column, value in enumerate((contact.name, contact.mobile, contact.home)):
                item = QTableWidgetItem(value)
                item.setData(Qt.UserRole, row)
                self.table.setItem(row, column, item)
        self.table.setSortingEnabled(True)
        self.table.blockSignals(False)
        self.filter_contacts()
        self.contact_source.setText(f"Forrás: {self.source_text}" + ("  •  Mentetlen változtatások" if self.dirty else ""))

    def filter_contacts(self):
        query = normalize(self.search.text())
        number = phone_key(query)
        for row in range(self.table.rowCount()):
            matches = any(query in normalize(self.table.item(row, col).text()) for col in range(3))
            matches = matches or bool(number and any(
                number in phone_key(self.table.item(row, col).text()) for col in (1, 2)))
            self.table.setRowHidden(row, not matches)
            if not matches:
                for column in range(3):
                    self.table.item(row, column).setSelected(False)
        self.update_state()

    def edit_contact(self, existing=False):
        selected = self.selected_contacts() if existing else []
        item = self.contacts[selected[0]] if selected else None
        dialog = ContactDialog(item, self)
        if dialog.exec_():
            if selected:
                self.contacts[selected[0]] = dialog.contact
            else:
                self.contacts.append(dialog.contact)
            self.dirty = True
            self.sync_contacts()

    def delete_selected(self, all_photos=False):
        if self.tabs.currentIndex() == 0:
            selected = self.selected_contacts()
            if selected and confirmed(self, "Névjegyek törlése", f"Törlöd a helyi listából ezt a(z) {len(selected)} névjegyet?"):
                remove = set(selected)
                self.contacts = [c for i, c in enumerate(self.contacts) if i not in remove]
                self.dirty = True
                self.sync_contacts()
            return
        images = self.chosen_photos(all_photos)
        device = self.device
        if device and device.manual and self.confirm_photo_delete(images):
            self.photo_operation(images, lambda image: photos.delete_photo(device, image), "Törlés")

    def confirm_photo_delete(self, images):
        return bool(images) and confirmed(self, "Fényképek törlése",
                                          f"{len(images)} fénykép törlése a telefonról. A művelet nem vonható vissza.")

    def chosen_photos(self, all_photos):
        return list(self.images) if all_photos else [self.images[item.data(Qt.UserRole)]
                                                    for item in self.gallery.selectedItems()]

    def download(self, all_photos=False):
        images = self.chosen_photos(all_photos)
        device = self.device
        if not images or not device:
            return
        folder = QFileDialog.getExistingDirectory(self, "Fényképek mentési könyvtára",
                                                   self.prefs.value("photo_dir", str(Path.home()), type=str))
        if not folder:
            return
        self.prefs.setValue("photo_dir", folder)
        remove = False
        if device.manual:
            dialog = QDialog(self)
            dialog.setWindowTitle("Letöltés")
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel(f"{len(images)} fénykép mentése ide: {folder}"))
            check = QCheckBox("Törlés a telefonról az ellenőrzött letöltés után")
            layout.addWidget(check)
            layout.addWidget(buttons(dialog, "Letöltés"))
            if not dialog.exec_():
                return
            remove = check.isChecked()
            if remove and not self.confirm_photo_delete(images):
                return

        def copy(image):
            saved = photos.copy_photo(device, image, folder)
            if remove:
                try:
                    photos.delete_photo(device, image)
                except OSError as error:
                    raise OSError(f"Mentve ({saved.name}), de a törlés sikertelen: {error}") from error

        self.photo_operation(images, copy, "Letöltés")

    def photo_operation(self, images, operation, label):
        def work():
            success, errors = 0, []
            for image in images:
                try:
                    operation(image)
                    success += 1
                except OSError as error:
                    errors.append(f"{image.name}: {error}")
            return success, errors

        def done(result):
            success, errors = result
            self.report(label, f"{success}/{len(images)} fénykép feldolgozva.", errors)
            if self.device and self.device.alive():
                self.refresh_device()
            else:
                self.attach(None)

        self.submit(f"{label} folyamatban…", work, done)

    def report(self, title, summary, warnings):
        box = QMessageBox(QMessageBox.Warning if warnings else QMessageBox.Information,
                          title, summary, parent=self)
        if warnings:
            box.setInformativeText(f"{len(warnings)} figyelmeztetés. Részletek az alábbi gombbal.")
            box.setDetailedText("\n".join(warnings))
        box.exec_()

    def import_contacts(self, replacing=False):
        filename, _ = QFileDialog.getOpenFileName(self, "Névjegyek megnyitása" if replacing else "Importálás",
                                                  self.prefs.value("import_dir", str(Path.home()), type=str), IMPORT_FILTER)
        if not filename:
            return
        path = Path(filename)
        self.prefs.setValue("import_dir", str(path.parent))

        def load():
            suffix = path.suffix.casefold()
            if suffix == ".xlsx":
                book = formats.workbook(path)
                try:
                    return {sheet.title: list(sheet.values) for sheet in book.worksheets}
                finally:
                    book.close()
            if suffix == ".csv":
                return formats.table(path)
            return formats.load(path)

        def loaded(payload):
            replace = replacing
            if path.suffix.casefold() in {".xlsx", ".csv"}:
                dialog = ImportDialog(path, self, payload)
                dialog.mode.setCurrentIndex(int(replacing))
                if not dialog.exec_():
                    return
                replace = bool(dialog.mode.currentIndex())
                result = dialog.result_data
            else:
                result = payload
                if not replacing:
                    modes = ["Hozzáfűzés a meglévő listához", "Új lista létrehozása"]
                    choice, accepted = QInputDialog.getItem(self, "Importálás", "Művelet", modes, editable=False)
                    if not accepted:
                        return
                    replace = choice == modes[1]
            self.apply_import(result, path.name, replace,
                              path if replace and path.suffix.casefold() == ".json" and not result[1] else None)

        self.submit("Névjegyfájl beolvasása…", load, loaded)

    def apply_import(self, result, source, replace, path=None):
        imported, warnings = result
        if not imported and warnings:
            self.report("Importálás", "Egyetlen érvényes rekord sem olvasható.", warnings)
            return
        if replace and not self.allow_discard():
            return
        if replace:
            self.contacts = imported
            self.file = path
            self.source_text = source
        else:
            self.contacts.extend(imported)
        self.dirty = path is None if replace else self.dirty or bool(imported)
        self.sync_contacts()
        self.report("Importálás", f"{len(imported)} névjegy beolvasva.", warnings)

    def read_phone(self):
        device = self.device
        snapshots = self.phone_exports
        items = [f"{date:%Y.%m.%d. %H:%M:%S} — {path.name}" for date, path in snapshots]
        if not items:
            return
        item, ok = QInputDialog.getItem(self, "Telefonexport", "Exportált pillanatkép", items, editable=False)
        if ok:
            date, path = snapshots[items.index(item)]

            def load():
                return vcard.read(self.read_snapshot(device, path))
            self.submit("Telefonexport beolvasása…", load, lambda result: self.apply_import(
                result, f"{path.name}  •  Export: {date:%Y.%m.%d. %H:%M} (pillanatkép)", True))

    @staticmethod
    def read_snapshot(device, path):
        if path.parent != device.folder("vcard") or not stat.S_ISREG(path.lstat().st_mode):
            raise OSError("A telefonexport nem érhető el.")
        with path.open("rb") as stream:
            if fingerprint(os.fstat(stream.fileno())) != fingerprint(path.lstat()):
                raise OSError("A telefonexport időközben megváltozott.")
            raw = stream.read()
        device.folder("vcard")
        return raw

    def choose_scope(self, title):
        labels = ["Teljes lista"]
        selected = self.selected_contacts()
        if selected:
            labels.insert(0, f"Kijelölt névjegyek ({len(selected)})")
        choice, accepted = QInputDialog.getItem(self, title, "Mely névjegyeket használod?", labels, editable=False)
        if not accepted:
            return None
        full = choice == "Teljes lista"
        return (list(self.contacts) if full else [self.contacts[i] for i in selected]), full

    def export_contacts(self):
        scope = self.choose_scope("Exportálás")
        if scope is None:
            return
        records, _ = scope
        default = Path(self.prefs.value("export_dir", str(Path.home()), type=str)) / "nevjegyek"
        filename, selected = QFileDialog.getSaveFileName(self, "Exportálás", str(default), EXPORT_FILTERS)
        if not filename:
            return
        path = Path(filename)
        suffix = selected.rsplit("*", 1)[-1].rstrip(")")
        if path.suffix.casefold() != suffix:
            path = path.with_suffix(suffix)
            if path.exists() and not confirmed(self, "Exportálás", f"Felülírod ezt a fájlt?\n{path}"):
                return
        version = "3.0" if "3.0" in selected else "2.1"
        self.prefs.setValue("export_dir", str(path.parent))
        self.submit("Exportálás…", lambda: self.write_local(path, formats.serialize(records, suffix, version)),
                    lambda _: self.statusBar().showMessage(f"Exportálva: {path.name}", 6000))

    def write_local(self, path, data):
        from PyQt5.QtCore import QIODevice, QSaveFile

        device = self.device
        if device and (path.resolve() == device.root or device.root in path.resolve().parents):
            raise OSError("Válassz helyi célfájlt a telefonon kívül.")
        stream = QSaveFile(str(path))
        if not stream.open(QIODevice.WriteOnly) or stream.write(data) != len(data) or not stream.commit():
            raise OSError(stream.errorString())

    def save(self):
        path = self.file
        if not path:
            filename, _ = QFileDialog.getSaveFileName(self, "Névjegylista mentése", str(Path.home() / "nevjegyek.json"),
                                                       "Névjegylista (*.json)")
            if not filename:
                return False
            path = Path(filename)
            if path.suffix.casefold() != ".json":
                path = path.with_suffix(".json")
                if path.exists() and not confirmed(self, "Mentés", f"Felülírod ezt a fájlt?\n{path}"):
                    return False
        try:
            self.write_local(path, formats.serialize(self.contacts, ".json"))
        except OSError as error:
            QMessageBox.warning(self, "Mentés", str(error))
            return False
        self.file = path
        self.source_text = path.name
        self.dirty = False
        self.sync_contacts()
        return True

    def allow_discard(self):
        if not self.dirty:
            return True
        box = QMessageBox(QMessageBox.Warning, "Mentetlen változtatások", "Mented a szerkesztett listát?", parent=self)
        save = box.addButton("Mentés", QMessageBox.AcceptRole)
        discard = box.addButton("Elvetés", QMessageBox.DestructiveRole)
        cancel = box.addButton("Mégse", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec_()
        return box.clickedButton() is discard or (box.clickedButton() is save and self.save())

    def stage(self):
        device = self.device
        if not device:
            return
        scope = self.choose_scope("Telefonra másolás")
        if not scope:
            return
        records, full = scope
        backup_dir = None
        if full:
            if not confirmed(self, "Teljes telefonkönyv másolása",
                             "A telefonon készíts friss exportot, majd csatlakozz újra U lemez módban. "
                             "Folytatáskor a legfrissebb export helyi biztonsági másolata készül. "
                             "A csere előtt ellenőrizd a mentést. Az USB leválasztása után a telefonon "
                             "válaszd a tömeges törlést, majd importáld az új fájlt. "
                             "Törlés nélkül az import duplikációt okozhat. A csoportok, ikonok és egyéni "
                             "csengőhangok elveszhetnek. A tömeges törlés visszavonhatatlan."):
                return
            backup_dir = QFileDialog.getExistingDirectory(self, "Helyi biztonsági mentés helye",
                                                           self.prefs.value("backup_dir", str(Path.home()), type=str))
            if not backup_dir:
                return
            self.prefs.setValue("backup_dir", backup_dir)
        elif not confirmed(self, "Telefonra másolás",
                           "A névjegyeket a telefon importáláskor hozzáfűzi. Az ismételt importálás duplikációt okozhat."):
            return

        def work():
            backup = None
            if backup_dir:
                latest = exports(device)
                if not latest:
                    raise OSError("A telefonon nincs dátumozott VCF-export. Készíts friss exportot a telefonon.")
                _, source = latest[0]
                data = self.read_snapshot(device, source)
                if not vcard.read(data)[0]:
                    raise OSError("Az exportban nincs beolvasható névjegy. Ellenőrizd a biztonsági mentést.")
                destination = Path(backup_dir).resolve()
                if destination == device.root or device.root in destination.parents:
                    raise OSError("A biztonsági mentéshez válassz helyi könyvtárat.")
                backup = write_new(destination, f"N110_BACKUP_{source.stem}", ".vcf", data)
                if backup.read_bytes() != data:
                    raise OSError("A biztonsági mentés ellenőrzése sikertelen.")
            return stage_contacts(device, vcard.write(records)), backup

        def done(result):
            path, backup = result
            message = f"Fájl: {path.name}\n\n{IMPORT_HELP}"
            if backup:
                message += f"\n\nBiztonsági mentés: {backup}"
            QMessageBox.information(self, "Másolás kész", message)

        self.submit("VCF másolása a telefonra…", work, done)

    def manual_backup(self):
        folder = QFileDialog.getExistingDirectory(self, "Biztonsági mentés helye",
                                                   self.prefs.value("backup_dir", str(Path.home()), type=str))
        if not folder:
            return
        self.prefs.setValue("backup_dir", folder)
        path = Path(folder).resolve()
        records = list(self.contacts)
        device = self.device

        def work():
            if device and (path == device.root or device.root in path.parents):
                raise OSError("A biztonsági mentéshez válassz helyi könyvtárat.")
            return write_new(path, datetime.now().strftime("N110_BACKUP_%Y%m%d_%H%M%S"), ".json",
                             formats.serialize(records, ".json"))

        self.submit("Biztonsági mentés készítése…", work,
                    lambda saved: QMessageBox.information(self, "Biztonsági mentés", str(saved)))

    def find_duplicates(self):
        pairs = duplicates(self.contacts)
        self.report("Duplikációk keresése",
                    f"{len(pairs)} lehetséges egyezés név vagy telefonszám alapján.",
                    [f"{a + 1}. {self.contacts[a].name}  ↔  {b + 1}. {self.contacts[b].name}" for a, b in pairs])

    def show_settings(self):
        if SettingsDialog(self.prefs, self).exec_():
            self.poll()

    def help(self):
        QMessageBox.information(self, "Használati útmutató",
                                "Csatlakoztasd a telefont USB-n, majd válaszd az U lemez módot. "
                                "Névjegyek olvasásához előbb exportálj a telefon saját menüjében. "
                                "A Telefonexport gombbal válaszd ki a pillanatképet. "
                                "A fotók törléséhez kézzel válaszd ki a telefon meghajtóját.\n\n" + IMPORT_HELP)

    def about(self):
        box = QMessageBox(self)
        box.setWindowTitle("Névjegy")
        box.setIconPixmap(icon("phone").pixmap(56, 56))
        box.setTextFormat(Qt.RichText)
        box.setText(f"<b>Nokia110 Explorer {VERSION}</b><br>Offline névjegy- és fényképkezelő.<br>"
                    "Független segédprogram, nem hivatalos Nokia-termék.<br><br>"
                    "<a href='https://github.com/baloghim/Nokia110_Explorer'>GitHub-tároló</a><br>"
                    "Alkalmazás és saját SVG-ikonok: GPL-3.0-only<br>"
                    "PyQt5: GPL v3 · Qt: LGPL v3 · openpyxl: MIT<br>"
                    "PyInstaller: GPL v2, csomagolási kivétellel")
        box.exec_()

    def closeEvent(self, event):
        if self.busy or not self.allow_discard():
            event.ignore()
            return
        self.prefs.setValue("geometry", self.saveGeometry())
        self.prefs.setValue("columns", [self.table.columnWidth(i) for i in range(2)])
        self.monitor.stop()
        self.executor.shutdown(wait=False, cancel_futures=True)
        event.accept()
