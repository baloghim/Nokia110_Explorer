"""Verify the standalone Windows build before uploading it."""
from pathlib import Path
import sys

import pefile
from PyInstaller.archive.readers import CArchiveReader


def check(path):
    with pefile.PE(str(path)) as executable:
        if executable.FILE_HEADER.Machine != 0x8664 or executable.OPTIONAL_HEADER.Subsystem != 2:
            raise ValueError("Expected a Windows x86-64 GUI executable.")
        types = {entry.id for entry in executable.DIRECTORY_ENTRY_RESOURCE.entries}
        if not {3, 14} <= types:
            raise ValueError("Missing embedded Windows application icon.")

    embedded = {name.replace("\\", "/") for name in CArchiveReader(str(path)).toc}
    resources = Path(__file__).resolve().parents[1] / "resources"
    expected = {f"resources/{path.relative_to(resources).as_posix()}"
                for path in resources.rglob("*") if path.is_file()}
    expected.update({
        "PyQt5/Qt5/bin/Qt5Core.dll", "PyQt5/Qt5/bin/Qt5Gui.dll",
        "PyQt5/Qt5/bin/Qt5Widgets.dll", "PyQt5/Qt5/plugins/platforms/qwindows.dll",
        "PyQt5/Qt5/plugins/platforms/qoffscreen.dll",
        "PyQt5/Qt5/plugins/imageformats/qjpeg.dll",
        "PyQt5/Qt5/plugins/iconengines/qsvgicon.dll",
    })
    missing = expected - embedded
    if missing:
        raise ValueError("Missing from executable: " + ", ".join(sorted(missing)))


if __name__ == "__main__":
    check(Path(sys.argv[1]))
