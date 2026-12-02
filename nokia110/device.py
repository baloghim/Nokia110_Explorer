from dataclasses import dataclass
from datetime import datetime
import errno
from pathlib import Path
import re
import shutil
import stat
import sys
from uuid import uuid4

EXPORT = re.compile(r"VCARD_(\d{8}_\d{6})\.vcf", re.IGNORECASE)


def fingerprint(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def directory_id(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or path.resolve(strict=True) != path:
        raise OSError("A készülék könyvtára nem érhető el vagy átirányított.")
    return info.st_dev, info.st_ino


@dataclass(frozen=True)
class Device:
    root: Path
    root_id: tuple
    folders: dict
    manual: bool
    mount_device: bytes = b""
    name: str = "Nokia 110 4G (TA-1543)"

    @classmethod
    def open(cls, root, manual=False, mount_device=b"", name=None):
        root = Path(root).resolve(strict=True)
        root_id = directory_id(root)
        names = {p.name.casefold(): p for p in root.iterdir()
                 if p.name.casefold() in {"photos", "vcard"}}
        folders = {}
        for key, path in names.items():
            folders[key] = (path, directory_id(path))
        if not folders:
            raise OSError("A kiválasztott helyen nincs Photos vagy vCard könyvtár.")
        kwargs = {"name": name} if name else {}
        return cls(root, root_id, folders, manual, mount_device, **kwargs)

    def alive(self):
        try:
            self.check_root()
        except OSError:
            return False
        return True

    def check_root(self):
        if directory_id(self.root) != self.root_id:
            raise OSError("A meghajtó megváltozott.")
        if self.mount_device:
            from PyQt5.QtCore import QStorageInfo
            storage = QStorageInfo(str(self.root))
            storage.refresh()
            if not storage.isReady() or bytes(storage.device()) != self.mount_device:
                raise OSError("A készüléket leválasztották.")

    def folder(self, name):
        self.check_root()
        if name not in self.folders:
            raise FileNotFoundError(f"A {name} könyvtár hiányzik.")
        path, identity = self.folders[name]
        if directory_id(path) != identity:
            raise OSError(f"A {name} könyvtár megváltozott.")
        return path


def linux_usb_match(device):
    if not sys.platform.startswith("linux") or not device.startswith(b"/dev/"):
        return False
    try:
        block = Path("/sys/class/block") / Path(device.decode()).resolve().name
        physical = block.resolve(strict=True)
        for parent in physical.parents:
            vendor = parent / "idVendor"
            product = parent / "idProduct"
            if vendor.is_file() and product.is_file():
                return (vendor.read_text().strip().casefold(), product.read_text().strip().casefold()) == ("1782", "4d01")
    except (OSError, UnicodeError):
        return False
    return False


def mount_matches():
    from PyQt5.QtCore import QStorageInfo

    devices = []
    for volume in QStorageInfo.mountedVolumes():
        if not volume.isValid() or not volume.isReady() or volume.isRoot():
            continue
        label = " ".join((volume.name(), volume.displayName()))
        device = bytes(volume.device())
        if "nokia1104g" not in re.sub(r"[^a-z0-9]", "", label.casefold()) and not linux_usb_match(device):
            continue
        try:
            devices.append(Device.open(volume.rootPath(), mount_device=device))
        except OSError:
            continue
    return devices


def exports(device):
    if "vcard" not in device.folders:
        return []
    found = []
    for path in device.folder("vcard").iterdir():
        match = EXPORT.fullmatch(path.name)
        if match and not path.is_symlink() and path.is_file():
            try:
                found.append((datetime.strptime(match[1], "%Y%m%d_%H%M%S"), path))
            except ValueError:
                continue
    return sorted(found, reverse=True)


def unique_file(folder, stem, suffix):
    for index in range(10000):
        path = folder / (f"{stem}_{index + 1}{suffix}" if index else f"{stem}{suffix}")
        try:
            return path, path.open("xb")
        except FileExistsError:
            continue
    raise FileExistsError(errno.EEXIST, "Túl sok azonos fájlnév.", str(folder))


def write_new(folder, stem, suffix, data, validate=None):
    if shutil.disk_usage(folder).free < len(data):
        raise OSError("Nincs elegendő szabad tárhely.")
    path, stream = unique_file(folder, stem, suffix)
    identity = fingerprint(path.lstat())[:2]
    try:
        with stream:
            stream.write(data)
            stream.flush()
            if validate:
                validate()
        return path
    except Exception:
        try:
            if validate:
                validate()
            if fingerprint(path.lstat())[:2] == identity:
                path.unlink()
        except OSError:
            pass
        raise


def stage_contacts(device, data):
    folder = device.folder("vcard")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return write_new(folder, f"N110_IMPORT_{stamp}_{uuid4().hex[:8]}", ".vcf", data,
                     lambda: device.folder("vcard"))
