import quopri
import re

from .contacts import Contact


def read(data):
    lines = []
    for line in data.removeprefix(b"\xef\xbb\xbf").splitlines():
        if lines and b"ENCODING=QUOTED-PRINTABLE" in lines[-1].split(b":", 1)[0].upper() and lines[-1].endswith(b"="):
            lines[-1] = lines[-1][:-1] + line.lstrip(b" \t")
        elif line.startswith((b" ", b"\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    contacts, warnings = [], []
    fields = None
    for line in lines:
        if line.upper() == b"BEGIN:VCARD":
            if fields is not None:
                warnings.append("Hiányos vCard rekord.")
            fields = {}
            continue
        if fields is None:
            continue
        if line.upper() == b"END:VCARD":
            contact = Contact(fields.get("FN") or fields.get("N", ""),
                              fields.get("CELL", ""), fields.get("HOME", ""))
            if contact.valid:
                contacts.append(contact)
            else:
                warnings.append("Hiányzó név vagy telefonszám.")
            fields = None
            continue
        if not line:
            continue
        try:
            head, raw = line.split(b":", 1)
            key, *params = head.decode("ascii").split(";")
            key = key.rsplit(".", 1)[-1].upper()
            options = {}
            types = set()
            for item in params:
                option, sep, value = item.partition("=")
                if sep:
                    options[option.upper()] = value.strip('"')
                else:
                    types.add(option.upper())
            types.update(options.get("TYPE", "").upper().split(","))
            if key == "VERSION":
                if raw not in (b"2.1", b"3.0"):
                    warnings.append("Ismeretlen vCard-verzió.")
                continue
            if key not in {"N", "FN", "TEL"}:
                warnings.append(f"Kihagyott vCard-mező: {key}")
                continue
            if options.get("ENCODING", "").upper() == "QUOTED-PRINTABLE":
                raw = quopri.decodestring(raw)
            value = raw.decode(options.get("CHARSET", "utf-8"))
            if key == "N":
                value = " ".join(re.findall(r"(?:\\.|[^;\\])+", value))
            value = re.sub(r"\\([nN,;\\])", lambda m: "\n" if m[1].lower() == "n" else m[1], value)
            if key == "TEL":
                key = "CELL" if "CELL" in types or "HOME" not in types else "HOME"
                if types - {"", "CELL", "HOME", "VOICE", "PREF"}:
                    warnings.append("Egy további telefonszámtípus át lett sorolva.")
            if key in fields:
                warnings.append(f"További {key} mező kihagyva.")
            else:
                fields[key] = value
        except (ValueError, LookupError):
            warnings.append("Olvashatatlan vCard-mező.")
    if fields is not None:
        warnings.append("Lezáratlan vCard rekord.")
    if not contacts and not warnings and data.strip():
        warnings.append("A fájl nem tartalmaz vCard rekordot.")
    return contacts, warnings


def escape(value):
    return (value.replace("\\", "\\\\").replace("\r\n", "\n").replace("\r", "\n")
            .replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,"))


def fold(line):
    chunks = [bytearray()]
    for char in line:
        encoded = char.encode("utf-8")
        if len(chunks[-1]) + len(encoded) > 75:
            chunks.append(bytearray(b" "))
        chunks[-1].extend(encoded)
    return b"\r\n".join(chunks)


def write(contacts, version="2.1"):
    lines = []
    for contact in contacts:
        lines.extend((b"BEGIN:VCARD", f"VERSION:{version}".encode()))
        name = escape(contact.name)
        for key, value in (("N", f";{name};;;"), ("FN", name)):
            if version == "2.1":
                prefix = f"{key};CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:".encode()
                encoded = quopri.encodestring(value.encode(), quotetabs=True).replace(b"=\n", b"")
                result = [bytearray(prefix)]
                for atom in re.findall(rb"=[0-9A-F]{2}|.", encoded):
                    if len(result[-1]) + len(atom) > 74:
                        result[-1].extend(b"=")
                        result.append(bytearray())
                    result[-1].extend(atom)
                lines.extend(result)
            else:
                lines.append(fold(f"{key}:{value}"))
        for key, value in (("CELL", contact.mobile), ("HOME", contact.home)):
            if value:
                param = key if version == "2.1" else f"TYPE={key}"
                lines.append(fold(f"TEL;{param}:{escape(value)}"))
        lines.append(b"END:VCARD")
    return b"\r\n".join(lines) + (b"\r\n" if lines else b"")
