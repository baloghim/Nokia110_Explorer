from dataclasses import dataclass
from itertools import combinations
import re
import unicodedata


@dataclass(frozen=True)
class Contact:
    name: str
    mobile: str = ""
    home: str = ""

    @property
    def valid(self):
        return bool(self.name.strip() and (self.mobile.strip() or self.home.strip()))


def normalize(value):
    return unicodedata.normalize("NFKC", value).casefold().strip()


def phone_key(value):
    return re.sub(r"[\s().-]", "", normalize(value))


def duplicates(contacts):
    by_name, by_number = {}, {}
    for index, contact in enumerate(contacts):
        by_name.setdefault(normalize(contact.name), []).append(index)
        for number in {phone_key(contact.mobile), phone_key(contact.home)} - {""}:
            by_number.setdefault(number, []).append(index)
    return sorted({
        pair for group in (*by_name.values(), *by_number.values())
        for pair in combinations(group, 2)
    })
