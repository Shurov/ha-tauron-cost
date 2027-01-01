"""The Tauron Cost integration — keeps zone cost statistics current."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN, SERIES, SERVICE_RECALCULATE, CONF_PRICE_T3, CONF_CREDIT_T3, CONF_GENERATION_SOURCE_T3, CONF_SOURCE_T1, CONF_SOURCE_T2, CONF_SOURCE_T3, CONF_RATES_T1, CONF_RATES_T2, CONF_RATES_T3
from .statistics import async_detect_prefix, async_update_all, configured_series, _importer_changes
from .rates import parse_rates, price_on

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(hours=6)

TauronCostEntry = ConfigEntry


def _prices(entry: TauronCostEntry) -> dict[str, float]:
    """Current unit prices, options overriding the per-series defaults."""
    prices = {s.price_option: s.default_price for s in SERIES}
    for key in prices:
        if key in entry.options:
            prices[key] = float(entry.options[key])
    prices[CONF_PRICE_T3] = float(entry.options.get(CONF_PRICE_T3, 0))
    prices[CONF_CREDIT_T3] = float(entry.options.get(CONF_CREDIT_T3, 0))
    for key in (CONF_SOURCE_T1, CONF_SOURCE_T2, CONF_SOURCE_T3, CONF_GENERATION_SOURCE_T3):
        prices[key] = (entry.options.get(key) or "").strip()
    for key in (CONF_RATES_T1, CONF_RATES_T2, CONF_RATES_T3):
        prices[key] = (entry.options.get(key) or "").strip()
    return prices


async def async_setup_entry(hass: HomeAssistant, entry: TauronCostEntry) -> bool:
    """Set up Tauron Cost from a config entry."""
    prefix = await async_detect_prefix(hass)
    if prefix is None and not all((entry.options.get(k) or "").strip() for k in (CONF_SOURCE_T1, CONF_SOURCE_T2)):
        raise ConfigEntryNotReady(
            "No Tauron AMIplus zone statistics found yet; will retry."
        )
    entry.runtime_data = prefix or ""

    async def _refresh(_now=None) -> None:
        try:
            await async_update_all(hass, entry.runtime_data, _prices(entry))
        except Exception:  # noqa: BLE001 - scheduled task must not die silently
            _LOGGER.exception("Tauron cost refresh failed")

    await _refresh()
    entry.async_on_unload(async_track_time_interval(hass, _refresh, UPDATE_INTERVAL))
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    _register_service(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TauronCostEntry) -> bool:
    """Unload a config entry."""
    return True


async def _async_options_updated(hass: HomeAssistant, entry: TauronCostEntry) -> None:
    """Rewrite cost statistics after a price change, then catch up to now."""
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import clear_statistics

    instance = get_instance(hass)
    from homeassistant.util import dt as dt_util
    options = _prices(entry)
    rate_keys = {"price_t1": CONF_RATES_T1, "price_t2": CONF_RATES_T2, "price_t3": CONF_RATES_T3}
    # Never clear existing costs if a configured history fails to cover source data.
    for series, source in configured_series(options):
        rate_key = rate_keys.get(series.price_option)
        rates = parse_rates(options.get(rate_key, "")) if rate_key else []
        if not rates:
            continue
        source_id = source or f"{entry.runtime_data}{series.importer_suffix}"
        changes = await _importer_changes(hass, source_id, dt_util.utc_from_timestamp(0))
        for start, _ in changes:
            price_on(rates, dt_util.as_local(start).date(), 0)
    ids = [f"{DOMAIN}:{s.cost_key}" for s in SERIES] + [f"{DOMAIN}:cost_zone_3", f"{DOMAIN}:credit_zone_3"]
    await instance.async_add_executor_job(clear_statistics, instance, ids)
    await async_update_all(hass, entry.runtime_data, _prices(entry))


def _register_service(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_RECALCULATE):
        return

    async def _handle(call: ServiceCall) -> None:
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            await async_update_all(hass, entry.runtime_data, _prices(entry))

    hass.services.async_register(DOMAIN, SERVICE_RECALCULATE, _handle)
