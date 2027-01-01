"""Validate sections against real Home Assistant (run separately from stub tests)."""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, PropertyMock, patch

try:
    from probatio import to_field_list as serialize_schema
except ImportError:
    from voluptuous_serialize import convert as serialize_schema
from homeassistant.helpers.config_validation import custom_serializer

from custom_components.tauron_cost import _prices, _async_options_updated
from custom_components.tauron_cost import config_flow as flow


class ConfigFlowTests(unittest.IsolatedAsyncioTestCase):
    def test_sections_serialize_with_translated_labels_and_descriptions(self):
        schema = flow._price_schema({})
        serialized = serialize_schema(schema, custom_serializer=custom_serializer)
        self.assertEqual([item["name"] for item in serialized], list(flow.FORM_SECTIONS))
        root = Path(__file__).parents[2] / "custom_components" / "tauron_cost"
        for path in (root / "strings.json", *sorted((root / "translations").glob("*.json"))):
            doc = json.loads(path.read_text(encoding="utf-8"))
            for kind, step in (("config", "user"), ("options", "init")):
                sections = doc[kind]["step"][step]["sections"]
                for item in serialized:
                    with self.subTest(path=path, kind=kind, section=item["name"]):
                        self.assertEqual(item["type"], "expandable")
                        self.assertEqual(item["expanded"], item["name"] not in ("generation_sources", "price_history"))
                        self.assertTrue(sections[item["name"]]["description"])
                        self.assertEqual(set(sections[item["name"]]["data"]),
                                         {field["name"] for field in item["schema"]})

    def test_generation_credits_are_optional_with_zero_defaults(self):
        for saved in ({}, {"credit_t1": 0.7}):
            with self.subTest(saved=saved):
                schema = flow._price_schema(saved)
                serialized = serialize_schema(schema, custom_serializer=custom_serializer)
                section = next(item for item in serialized if item["name"] == "generation_credits")
                self.assertFalse(section.get("required"))
                self.assertNotIn("default", section)
                for field in section["schema"]:
                    self.assertFalse(field.get("required"))
                    self.assertEqual(field["default"], 0)
                    self.assertEqual(field["description"]["suggested_value"], saved.get(field["name"], 0))
                for values in ({}, {"generation_credits": {}}):
                    flat = flow._flatten_input(schema(values))
                    prices = _prices(SimpleNamespace(options=flat))
                    self.assertEqual([prices[f"credit_t{zone}"] for zone in (1, 2, 3)], [0, 0, 0])
                effective_prices = _prices(SimpleNamespace(options=saved))
                self.assertEqual(effective_prices["credit_t1"], saved.get("credit_t1", 0))
                self.assertEqual(effective_prices["credit_t2"], 0)
                self.assertEqual(effective_prices["credit_t3"], 0)

    def test_legacy_flat_options_prefill_and_round_trip(self):
        current = {"price_t1": 1.2, "price_t2": 0.6, "credit_t1": 0.8,
                   "credit_t2": 0.4, "price_t3": 0.9,
                   "source_t3": "tauron_importer:meter_consumption_zone_3"}
        schema = flow._price_schema(current)
        values = {name: {key: current[key] for key in keys if key in current}
                  for name, keys in flow.FORM_SECTIONS.items()}
        flat = flow._flatten_input(schema(values))
        for key, value in current.items():
            self.assertEqual(flat[key], value)
        self.assertEqual(flat["credit_t3"], 0)
        self.assertEqual(flow._validate(flat), {})

    def test_optional_source_and_history_can_be_cleared(self):
        current = {"source_t3": "tauron_importer:meter_consumption_zone_3",
                   "generation_source_t3": "tauron_importer:meter_generation_zone_3"}
        schema = flow._price_schema(current)
        for input_values in ({}, {"consumption_sources": {"source_t3": ""},
                                 "generation_sources": {"generation_source_t3": " "}}):
            flat = flow._flatten_input(schema(input_values))
            for key in current:
                self.assertFalse(flat.get(key))

    def test_generation_sources_are_validated(self):
        self.assertEqual(flow._validate({"generation_source_t3": "sensor.production"}),
                         {"base": "invalid_source"})
        self.assertEqual(flow._validate({"generation_source_t3": "tauron_importer:meter_generation_zone_3"}), {})

    async def test_config_and_options_save_flat_values(self):
        values = flow._price_schema({})({
            "generation_credits": {"credit_t3": 0.7},
            "generation_sources": {"generation_source_t3": "tauron_importer:meter_generation_zone_3"},
        })
        config = flow.TauronCostConfigFlow()
        with patch("custom_components.tauron_cost.config_flow.async_source_ids", AsyncMock(return_value={"tauron_importer:meter_generation_zone_3"})), \
             patch.object(config, "async_set_unique_id", AsyncMock()), \
             patch.object(config, "_abort_if_unique_id_configured"), \
             patch.object(config, "async_create_entry", side_effect=lambda **kw: kw):
            result = await config.async_step_user(values)
        self.assertEqual(result["data"], {})
        self.assertEqual(result["options"]["credit_t3"], 0.7)
        self.assertNotIn("generation_credits", result["options"])

        options = flow.TauronCostOptionsFlow()
        with patch("custom_components.tauron_cost.config_flow.async_source_ids", AsyncMock(return_value={"tauron_importer:meter_generation_zone_3"})), \
             patch.object(options, "async_create_entry", side_effect=lambda **kw: kw):
            result = await options.async_step_init(values)
        self.assertEqual(result["data"]["credit_t3"], 0.7)
        self.assertNotIn("generation_sources", result["data"])

    async def test_invalid_input_retains_values_and_options_prefill(self):
        options = flow.TauronCostOptionsFlow()
        values = {"generation_credits": {"credit_t3": 0.7},
                  "generation_sources": {"generation_source_t3": "sensor.wrong"}}
        with patch.object(options, "async_show_form", side_effect=lambda **kw: kw):
            result = await options.async_step_init(values)
            self.assertEqual(result["errors"], {"base": "invalid_source"})
            schema = serialize_schema(result["data_schema"], custom_serializer=custom_serializer)
            credits = next(item["schema"] for item in schema if item["name"] == "generation_credits")
            self.assertEqual(credits[2]["description"]["suggested_value"], 0.7)
            with patch.object(type(options), "config_entry", new_callable=PropertyMock,
                              return_value=SimpleNamespace(options={"credit_t3": 0.9})):
                result = await options.async_step_init()
                schema = serialize_schema(result["data_schema"], custom_serializer=custom_serializer)
                credits = next(item["schema"] for item in schema if item["name"] == "generation_credits")
                self.assertEqual(credits[2]["description"]["suggested_value"], 0.9)

    async def test_runtime_keeps_credit_and_rebuild_clears_third_zone(self):
        entry = SimpleNamespace(options={"credit_t3": 0.7,
            "generation_source_t3": " tauron_importer:meter_generation_zone_3 "}, runtime_data="")
        prices = _prices(entry)
        self.assertEqual(prices["credit_t3"], 0.7)
        self.assertEqual(prices["generation_source_t3"], "tauron_importer:meter_generation_zone_3")
        with patch("custom_components.tauron_cost.async_rebuild_all", AsyncMock()) as rebuild:
            await _async_options_updated(object(), entry)
        self.assertEqual(rebuild.await_args.args[2]["credit_t3"], 0.7)

    async def test_dated_history_round_trip_and_invalid_history(self):
        options = flow.TauronCostOptionsFlow()
        values = flow._price_schema({})({
            "price_history": {"rates_t3": '{"2024-01-01":1.25}'},
        })
        with patch("custom_components.tauron_cost.config_flow.async_source_ids", AsyncMock(return_value=set())), \
             patch.object(options, "async_create_entry", side_effect=lambda **kw: kw):
            result = await options.async_step_init(values)
        self.assertEqual(result["data"]["rates_t3"], '{"2024-01-01":1.25}')
        with patch.object(options, "async_show_form", side_effect=lambda **kw: kw):
            result = await options.async_step_init({"price_history": {"rates_t3": "invalid"}})
        self.assertEqual(result["errors"], {"base": "invalid_rates"})

    def test_existing_history_can_be_cleared(self):
        schema = flow._price_schema({"rates_t3": '{"2024-01-01":1.25}'})
        flat = flow._flatten_input(schema({"price_history": {"rates_t3": ""}}))
        self.assertFalse(flat.get("rates_t3"))

    async def test_missing_source_is_rejected(self):
        options = flow.TauronCostOptionsFlow()
        values = {"generation_sources": {"generation_source_t1": "tauron_importer:missing"}}
        with patch("custom_components.tauron_cost.config_flow.async_source_ids", AsyncMock(return_value=set())), \
             patch.object(options, "async_show_form", side_effect=lambda **kw: kw):
            result = await options.async_step_init(values)
        self.assertEqual(result["errors"], {"base": "source_not_found"})



if __name__ == "__main__":
    unittest.main()

class RebuildTransactionTests(unittest.TestCase):
    def test_import_failure_rolls_back_and_resets_metadata_cache(self):
        from contextlib import contextmanager
        from unittest.mock import Mock
        from custom_components.tauron_cost.statistics import _replace_statistics
        events = []
        @contextmanager
        def transaction(**kwargs):
            try:
                yield object()
                events.append("commit")
            except Exception:
                events.append("rollback")
                raise
        manager = SimpleNamespace(delete=Mock(), reset=Mock())
        instance = SimpleNamespace(get_session=Mock(return_value=object()), statistics_meta_manager=manager)
        prepared = [({"statistic_id": "tauron_cost:cost_zone_1"}, [{"sum": 1}])]
        with patch("homeassistant.helpers.recorder.session_scope", transaction), \
             patch("homeassistant.components.recorder.statistics._import_statistics_with_session", side_effect=RuntimeError("failure")):
            with self.assertRaises(RuntimeError):
                _replace_statistics(instance, prepared)
        self.assertEqual(events, ["rollback"])
        manager.reset.assert_called_once()
