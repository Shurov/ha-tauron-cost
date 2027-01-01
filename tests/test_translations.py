"""Check Home Assistant translation placeholders before running Hassfest."""
import json
from pathlib import Path
from string import Formatter
import unittest

ROOT = Path(__file__).parents[1] / "custom_components" / "tauron_cost"


def strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, str):
        yield value


class TranslationTests(unittest.TestCase):
    def test_placeholders_are_valid_identifiers(self):
        for path in (ROOT / "strings.json", *sorted((ROOT / "translations").glob("*.json"))):
            content = json.loads(path.read_text(encoding="utf-8"))
            for value in strings(content):
                with self.subTest(path=path.name, value=value):
                    for _, field, _, _ in Formatter().parse(value):
                        if field is not None:
                            self.assertTrue(field.isascii() and field.isidentifier(), field)
