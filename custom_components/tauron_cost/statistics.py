"""Derive and extend Tauron cost statistics from the importer's zone data."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
    list_statistic_ids,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    CURRENCY,
    DETECT_SUFFIX,
    DOMAIN,
    IMPORTER_SOURCE,
    SERIES,
    CostSeries,
    CONF_SOURCE_T1,
    CONF_SOURCE_T2,
    CONF_SOURCE_T3,
    CONF_PRICE_T3,
    CONF_CREDIT_T3,
    CONF_GENERATION_SOURCE_T3,
    CONF_RATES_T1, CONF_RATES_T2, CONF_RATES_T3,
)

from .rates import parse_rates, price_on

_LOGGER = logging.getLogger(__name__)
RATE_KEYS = {"price_t1": CONF_RATES_T1, "price_t2": CONF_RATES_T2, "price_t3": CONF_RATES_T3}


async def async_detect_prefix(hass: HomeAssistant) -> str | None:
    """Find the Tauron AMIplus importer prefix, e.g. 'tauron_importer:123_..._'."""
    ids = await get_instance(hass).async_add_executor_job(
        list_statistic_ids, hass, None, "sum"
    )
    for item in ids:
        sid = item["statistic_id"]
        if sid.startswith(f"{IMPORTER_SOURCE}:") and sid.endswith(DETECT_SUFFIX):
            return sid[: -len(DETECT_SUFFIX)]
    return None


async def async_source_ids(hass: HomeAssistant) -> set[str]:
    """List available cumulative statistics from the recorder."""
    items = await get_instance(hass).async_add_executor_job(
        list_statistic_ids, hass, None, "sum"
    )
    return {item["statistic_id"] for item in items}


def _to_dt(start) -> datetime:
    """Recorder 'start' may be a float timestamp or a datetime; normalise to UTC."""
    if isinstance(start, (int, float)):
        return dt_util.utc_from_timestamp(start)
    return dt_util.as_utc(start)


async def _last_cost(hass: HomeAssistant, statistic_id: str) -> tuple[datetime | None, float]:
    """Return (last point start, cumulative sum) for a cost statistic, or (None, 0)."""
    last = await get_instance(hass).async_add_executor_job(
        get_last_statistics, hass, 1, statistic_id, True, {"sum"}
    )
    rows = last.get(statistic_id)
    if not rows:
        return None, 0.0
    row = rows[0]
    return _to_dt(row["start"]), float(row.get("sum") or 0.0)


async def _importer_changes(
    hass: HomeAssistant, statistic_id: str, start: datetime
) -> list[tuple[datetime, float]]:
    """Hourly (start, change) for an importer statistic from `start` onward."""
    result = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        None,
        {statistic_id},
        "hour",
        None,
        {"change"},
    )
    out: list[tuple[datetime, float]] = []
    for row in result.get(statistic_id, []):
        change = row.get("change")
        if change is None:
            continue
        out.append((_to_dt(row["start"]), float(change)))
    return out


async def async_update_series(
    hass: HomeAssistant, prefix: str, series: CostSeries, price: float,
    source_id: str | None = None, rates=None,
) -> int:
    """Extend one cost statistic with new hours of importer data x price."""
    cost_id = f"{DOMAIN}:{series.cost_key}"
    importer_id = source_id or f"{prefix}{series.importer_suffix}"

    last_start, running = await _last_cost(hass, cost_id)
    # Read importer data strictly after the last cost hour (or from the start).
    read_from = (last_start + timedelta(hours=1)) if last_start else dt_util.utc_from_timestamp(0)

    changes = await _importer_changes(hass, importer_id, read_from)
    if not changes:
        return 0

    metadata, points = _build_statistics(series, changes, price, rates, running)
    async_add_external_statistics(hass, metadata, points)
    return len(points)


def _build_statistics(series, changes, price, rates=None, running=0):
    """Prepare all calculated points before changing the recorder."""
    points = []
    for start, change in changes:
        value = change * price_on(rates or [], dt_util.as_local(start).date(), price)
        running += value
        points.append(StatisticData(start=start, state=round(value, 4), sum=round(running, 4)))
    metadata = StatisticMetaData(
        mean_type=StatisticMeanType.NONE, has_sum=True, name=series.name,
        source=DOMAIN, statistic_id=f"{DOMAIN}:{series.cost_key}",
        unit_of_measurement=CURRENCY, unit_class=None,
    )
    return metadata, points


def _replace_statistics(instance, prepared):
    """Replace prepared statistics together in one recorder transaction.

    HA has no public atomic replace API. These recorder internals are shared by
    HA's clear and import operations; recheck them when raising the minimum HA version.
    """
    from homeassistant.components.recorder.db_schema import Statistics
    from homeassistant.components.recorder.statistics import _import_statistics_with_session
    from homeassistant.helpers.recorder import session_scope

    try:
        with session_scope(session=instance.get_session()) as session:
            ids = [metadata["statistic_id"] for metadata, _ in prepared]
            instance.statistics_meta_manager.delete(session, ids)
            for metadata, points in prepared:
                if not _import_statistics_with_session(instance, session, metadata, points, Statistics):
                    raise RuntimeError(f"Failed importing {metadata['statistic_id']}")
    except Exception:
        # The manager's cache is changed before commit; a rollback invalidates it.
        instance.statistics_meta_manager.reset()
        raise


async def async_rebuild_all(hass, prefix, options):
    """Read and calculate all available source data before an atomic replacement."""
    ids = await async_source_ids(hass)
    prepared = []
    for series, explicit in configured_series(options):
        source = explicit or (f"{prefix}{series.importer_suffix}" if prefix else "")
        if source not in ids:
            if explicit:
                raise ValueError(f"Source statistic not found: {source}")
            _LOGGER.warning("Skipping unavailable legacy source %s", source or series.importer_suffix)
            continue
        changes = await _importer_changes(hass, source, dt_util.utc_from_timestamp(0))
        if not changes:
            _LOGGER.warning("No hourly changes for source %s; preserving existing statistic", source)
            continue
        rate_key = RATE_KEYS.get(series.price_option)
        rates = parse_rates(options.get(rate_key, "")) if rate_key else []
        prepared.append(_build_statistics(series, changes,
                                        options.get(series.price_option, series.default_price), rates))
    if prepared:
        from homeassistant.components.recorder.tasks import RecorderTask

        loop = asyncio.get_running_loop()
        done = loop.create_future()

        class ReplaceStatisticsTask(RecorderTask):
            """Run the transaction on the recorder thread."""

            def run(self, instance):
                try:
                    _replace_statistics(instance, prepared)
                except Exception as error:
                    loop.call_soon_threadsafe(_complete, error)
                else:
                    loop.call_soon_threadsafe(_complete, None)

        def _complete(error):
            if done.done():
                return
            if error is not None:
                done.set_exception(error)
            else:
                done.set_result(None)

        get_instance(hass).queue_task(ReplaceStatisticsTask())
        await done



def configured_series(options: dict) -> list[tuple[CostSeries, str | None]]:
    """Use explicit consumption statistics when supplied; preserve G12 defaults."""
    result = []
    for series in SERIES:
        source = (options.get(series.source_option) or "").strip()
        if source or series.importer_suffix:
            result.append((series, source or None))
    return result


async def async_update_all(hass: HomeAssistant, prefix: str, prices: dict) -> int:
    """Extend all four cost statistics. Returns total points written."""
    total = 0
    for series, source in configured_series(prices):
        price = prices.get(series.price_option, series.default_price)
        try:
            if not source and not prefix:
                continue
            rate_key = RATE_KEYS.get(series.price_option)
            rates = parse_rates(prices.get(rate_key, "")) if rate_key else []
            total += await async_update_series(hass, prefix, series, price, source, rates)
        except Exception:  # noqa: BLE001 - one bad series must not stop the rest
            _LOGGER.exception("Failed updating cost series %s", series.cost_key)
    if total:
        _LOGGER.info("Tauron cost: wrote %s new hourly points", total)
    return total
