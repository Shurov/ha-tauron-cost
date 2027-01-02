"""Exercise source mapping and price attribution without a running HA server."""
import importlib.util
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).parents[1] / "custom_components" / "tauron_cost"
package = types.ModuleType("tauron_cost_test")
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
for name in ("homeassistant", "homeassistant.components", "homeassistant.components.recorder",
             "homeassistant.components.recorder.models", "homeassistant.components.recorder.statistics",
             "homeassistant.core", "homeassistant.util", "homeassistant.util.dt"):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.modules["homeassistant.components.recorder"].get_instance = lambda hass: None
models = sys.modules["homeassistant.components.recorder.models"]
models.StatisticData = lambda **kwargs: kwargs
models.StatisticMetaData = lambda **kwargs: kwargs
models.StatisticMeanType = types.SimpleNamespace(NONE=None)
recorder_stats = sys.modules["homeassistant.components.recorder.statistics"]
for name in ("async_add_external_statistics", "get_last_statistics", "list_statistic_ids", "statistics_during_period"):
    setattr(recorder_stats, name, lambda *args: None)
sys.modules["homeassistant.core"].HomeAssistant = object
dt = sys.modules["homeassistant.util.dt"]
dt.as_local = lambda value: value
dt.utc_from_timestamp = lambda value: datetime.fromtimestamp(value, timezone.utc)
dt.as_utc = lambda value: value.astimezone(timezone.utc)

spec = importlib.util.spec_from_file_location("tauron_cost_test.statistics", ROOT / "statistics.py")
stats = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stats)


class StatisticsTests(unittest.IsolatedAsyncioTestCase):
    def test_explicit_third_zone_and_legacy_sources(self):
        series = stats.configured_series({"source_t1": "tauron_importer:meter_consumption_zone_1",
                                           "source_t3": "tauron_importer:meter_consumption_zone_3"})
        self.assertEqual(series[0][1], "tauron_importer:meter_consumption_zone_1")
        self.assertIsNone(series[1][1])
        mapped = {item.cost_key: source for item, source in series}
        self.assertEqual(mapped["cost_zone_3"], "tauron_importer:meter_consumption_zone_3")

    async def test_consumption_is_priced_and_accumulated(self):
        starts = [datetime(2024, 12, 31, 12, tzinfo=timezone.utc),
                  datetime(2025, 1, 1, 12, tzinfo=timezone.utc)]
        series = stats.CostSeries("cost_zone_3", "", "price_t3", 0, "T3")
        saved = []
        with patch.object(stats, "_last_cost", AsyncMock(return_value=(None, 0))), \
             patch.object(stats, "_importer_changes", AsyncMock(return_value=[(starts[0], 2), (starts[1], 3)])), \
             patch.object(stats, "async_add_external_statistics", side_effect=lambda h, m, p: saved.extend(p)):
            count = await stats.async_update_series(object(), "", series, 2,
                "tauron_importer:meter_consumption_zone_3")
        self.assertEqual(count, 2)
        self.assertEqual([point["sum"] for point in saved], [4, 10])

    async def test_third_zone_generation_credit(self):
        source = "tauron_importer:meter_generation_zone_3"
        options = {"generation_source_t3": source, "credit_t3": 0.75}
        configured = dict((item.cost_key, sid) for item, sid in stats.configured_series(options))
        self.assertEqual(configured["credit_zone_3"], source)
        self.assertNotIn("cost_zone_3", configured)
        self.assertNotIn("credit_zone_3", dict((item.cost_key, sid) for item, sid in stats.configured_series({})))
        saved = []
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        with patch.object(stats, "_last_cost", AsyncMock(return_value=(None, 0))), \
             patch.object(stats, "_importer_changes", AsyncMock(return_value=[(start, 4)])), \
             patch.object(stats, "async_add_external_statistics", side_effect=lambda h, m, p: saved.extend(p)):
            count = await stats.async_update_all(object(), "", options)
        self.assertEqual(count, 1)
        self.assertEqual(saved[0]["sum"], 3)

    async def test_third_zone_credit_uses_matching_importer_generation(self):
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        for prefix in ("tauron_importer:meter_", "tauron_importer:meter_balanced_"):
            for has_generation in (False, True):
                with self.subTest(prefix=prefix, has_generation=has_generation):
                    consumption = f"{prefix}consumption_zone_3"
                    generation = f"{prefix}generation_zone_3"
                    changes_by_id = {consumption: [(start, 2)]}
                    if has_generation:
                        changes_by_id[generation] = [(start, 4)]
                    options = {"source_t3": consumption, "price_t3": 2, "credit_t3": 0.75}
                    written = {}

                    async def changes(hass, source, start):
                        return changes_by_id.get(source, [])

                    def save(hass, metadata, points):
                        written[metadata["statistic_id"]] = points[0]["sum"]

                    with patch.object(stats, "_last_cost", AsyncMock(return_value=(None, 0))), \
                         patch.object(stats, "_importer_changes", side_effect=changes), \
                         patch.object(stats, "async_add_external_statistics", side_effect=save):
                        count = await stats.async_update_all(object(), "", options)
                    self.assertEqual(count, 2 if has_generation else 1)
                    self.assertEqual(written["tauron_cost:cost_zone_3"], 4)
                    if has_generation:
                        self.assertEqual(written["tauron_cost:credit_zone_3"], 3)
                    else:
                        self.assertNotIn("tauron_cost:credit_zone_3", written)

    def test_explicit_third_zone_generation_overrides_matching_source(self):
        source = "tauron_importer:other_meter_generation_zone_3"
        options = {
            "source_t3": "tauron_importer:meter_consumption_zone_3",
            "generation_source_t3": source,
        }
        sources = {series.cost_key: value for series, value in stats.configured_series(options)}
        self.assertEqual(sources["credit_zone_3"], source)
        options = {"source_t3": "tauron_importer:custom_peak_consumption"}
        self.assertNotIn("credit_zone_3", {series.cost_key for series, _ in stats.configured_series(options)})

    async def test_rebuild_uses_matching_generation_only_when_available(self):
        consumption = "tauron_importer:meter_consumption_zone_3"
        generation = "tauron_importer:meter_generation_zone_3"
        options = {"source_t3": consumption, "price_t3": 2, "credit_t3": 0.75}
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        for has_generation in (False, True):
            with self.subTest(has_generation=has_generation):
                ids = {consumption, "tauron_importer:other_meter_generation_zone_3",
                       "tauron_importer:meter_balanced_generation_zone_3"}
                if has_generation:
                    ids.add(generation)
                instance = types.SimpleNamespace(queue_task=lambda task: task.run(instance))
                tasks = {"homeassistant.components.recorder.tasks": types.SimpleNamespace(RecorderTask=object)}
                with patch.dict(sys.modules, tasks), \
                     patch.object(stats, "async_source_ids", AsyncMock(return_value=ids)), \
                     patch.object(stats, "_importer_changes", AsyncMock(return_value=[(start, 4)])), \
                     patch.object(stats, "get_instance", return_value=instance), \
                     patch.object(stats, "_replace_statistics") as replace:
                    await stats.async_rebuild_all(object(), "", options)
                written = {
                    metadata["statistic_id"]: points[0]["sum"]
                    for metadata, points in replace.call_args.args[1]
                }
                expected = {"tauron_cost:cost_zone_3": 8}
                if has_generation:
                    expected["tauron_cost:credit_zone_3"] = 3
                self.assertEqual(written, expected)

    async def test_all_six_sources_and_rates(self):
        options = {}
        for zone in (1, 2, 3):
            options[f"source_t{zone}"] = f"tauron_importer:consumption_{zone}"
            options[f"generation_source_t{zone}"] = f"tauron_importer:generation_{zone}"
            options[f"price_t{zone}"] = zone
            options[f"credit_t{zone}"] = zone / 10
        written = {}
        async def changes(hass, source, start):
            return [(datetime(2025, 1, 1, tzinfo=timezone.utc), 10)]
        def save(hass, metadata, points):
            written[metadata["statistic_id"]] = points[0]["sum"]
        with patch.object(stats, "_last_cost", AsyncMock(return_value=(None, 0))), \
             patch.object(stats, "_importer_changes", side_effect=changes), \
             patch.object(stats, "async_add_external_statistics", side_effect=save):
            self.assertEqual(await stats.async_update_all(object(), "", options), 6)
        for zone in (1, 2, 3):
            self.assertEqual(written[f"tauron_cost:cost_zone_{zone}"], zone * 10)
            self.assertEqual(written[f"tauron_cost:credit_zone_{zone}"], zone)

    async def test_rebuild_never_writes_if_any_explicit_source_missing(self):
        with patch.object(stats, "async_source_ids", AsyncMock(return_value={"tauron_importer:ok"})), \
             patch.object(stats, "_importer_changes", AsyncMock(return_value=[(datetime(2025, 1, 1, tzinfo=timezone.utc), 1)])), \
             patch.object(stats, "get_instance") as recorder:
            with self.assertRaises(ValueError):
                await stats.async_rebuild_all(object(), "", {"source_t1":"tauron_importer:ok", "source_t3":"tauron_importer:missing"})
            recorder.assert_not_called()
