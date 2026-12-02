from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import stat

from .device import fingerprint, unique_file

EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp"}


@dataclass(frozen=True)
class Photo:
    name: str
    token: tuple

    @property
    def size(self):
        return self.token[2]

    @property
    def modified(self):
        return self.token[3] / 1e9


def list_photos(device):
    if "photos" not in device.folders:
        return []
    result = []
    for path in device.folder("photos").iterdir():
        info = path.lstat()
        if path.suffix.casefold() in EXTENSIONS and stat.S_ISREG(info.st_mode):
            result.append(Photo(path.name, fingerprint(info)))
    return sorted(result, key=lambda photo: photo.name.casefold())


def source(device, photo):
    folder = device.folder("photos")
    if Path(photo.name).name != photo.name or Path(photo.name).suffix.casefold() not in EXTENSIONS:
        raise OSError("Érvénytelen fényképnév.")
    path = folder / photo.name
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or fingerprint(info) != photo.token:
        raise OSError(f"A kép megváltozott: {photo.name}")
    return path


def _digest(stream, target=None):
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
        if target is not None:
            target.write(chunk)
    return digest.digest()


def copy_photo(device, photo, destination):
    destination = Path(destination).resolve(strict=True)
    if destination == device.root or device.root in destination.parents:
        raise OSError("Válassz helyi, telefonon kívüli mentési könyvtárat.")
    origin = source(device, photo)
    if shutil.disk_usage(destination).free < photo.size:
        raise OSError("Nincs elegendő szabad tárhely.")
    path, output = unique_file(destination, origin.stem, origin.suffix)
    identity = fingerprint(path.lstat())[:2]
    try:
        with output, origin.open("rb") as stream:
            if fingerprint(os.fstat(stream.fileno())) != photo.token:
                raise OSError("A kép megváltozott a megnyitáskor.")
            expected = _digest(stream, output)
        with path.open("rb") as copied:
            if fingerprint(os.fstat(copied.fileno()))[:2] != identity or _digest(copied) != expected:
                raise OSError("A letöltött kép tartalmi ellenőrzése sikertelen.")
        source(device, photo)
        return path
    except Exception:
        try:
            if fingerprint(path.lstat())[:2] == identity:
                path.unlink()
        except OSError:
            pass
        raise


def delete_photo(device, photo):
    if not device.manual:
        raise PermissionError("Törléshez kézzel kell kiválasztani a telefon meghajtóját.")
    path = source(device, photo)
    if os.unlink not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        path.unlink()
        return
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if (info.st_dev, info.st_ino) != device.folders["photos"][1]:
            raise OSError("A fényképmappa megváltozott.")
        device.check_root()
        current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISREG(current.st_mode) or fingerprint(current) != photo.token:
            raise OSError(f"A kép megváltozott: {photo.name}")
        os.unlink(path.name, dir_fd=directory)
    finally:
        os.close(directory)
