"""Tests for effective-date tariff histories."""
import importlib.util
import unittest
from datetime import date
from pathlib import Path

path = Path(__file__).parents[1] / "custom_components" / "tauron_cost" / "rates.py"
spec = importlib.util.spec_from_file_location("rates", path)
rates = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rates)


class RateTests(unittest.TestCase):
    def test_selects_rate_for_consumption_date(self):
        history = rates.parse_rates('{"2025-01-01":1.2,"2023-01-01":0.8}')
        self.assertEqual(rates.price_on(history, date(2024, 12, 31), 9), 0.8)
        self.assertEqual(rates.price_on(history, date(2025, 1, 1), 9), 1.2)
        self.assertEqual(rates.price_on(history, date(2027, 1, 1), 9), 1.2)

    def test_missing_coverage_is_not_silently_priced(self):
        with self.assertRaises(ValueError):
            rates.price_on(rates.parse_rates('{"2025-01-01":1}'), date(2024, 1, 1), 5)

    def test_empty_history_uses_fixed_rate(self):
        self.assertEqual(rates.price_on(rates.parse_rates(""), date(2024, 1, 1), 1.5), 1.5)

    def test_rejects_bad_rates(self):
        for raw in ('[]', '{}', '{"2025-01-01":-1}', '{"2025-01-01":true}',
                    '{"2025-01-01":NaN}', '{"2025-1-1":1}', 'not json'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                rates.parse_rates(raw)


if __name__ == "__main__":
    unittest.main()
