"""Config flow for the Tauron Cost integration."""
from __future__ import annotations

from typing import Any

# Home Assistant's newer releases use probatio in place of voluptuous.
try:
    import probatio as vol
except ImportError:
    import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from .statistics import async_source_ids

from .const import (
    CONF_CREDIT_T1,
    CONF_CREDIT_T2,
    CONF_CREDIT_T3,
    CONF_GENERATION_SOURCE_T1,
    CONF_GENERATION_SOURCE_T2,
    CONF_GENERATION_SOURCE_T3,
    CONF_PRICE_T1,
    CONF_PRICE_T2,
    CONF_PRICE_T3,
    CONF_SOURCE_T1,
    CONF_SOURCE_T2,
    CONF_SOURCE_T3,
    CONF_RATES_T1,
    CONF_RATES_T2,
    CONF_RATES_T3,
    DEFAULT_CREDIT_T1,
    DEFAULT_CREDIT_T2,
    DEFAULT_CREDIT_T3,
    DEFAULT_PRICE_T1,
    DEFAULT_PRICE_T2,
    DOMAIN,
)
from .rates import parse_rates

SOURCE_FIELDS = (
    CONF_SOURCE_T1, CONF_SOURCE_T2, CONF_SOURCE_T3,
    CONF_GENERATION_SOURCE_T1, CONF_GENERATION_SOURCE_T2, CONF_GENERATION_SOURCE_T3,
)
RATE_FIELDS = (CONF_RATES_T1, CONF_RATES_T2, CONF_RATES_T3)

# Sections are only a presentation detail; keep existing flat options on disk.
FORM_SECTIONS = {
    "import_prices": (CONF_PRICE_T1, CONF_PRICE_T2, CONF_PRICE_T3),
    "generation_credits": (CONF_CREDIT_T1, CONF_CREDIT_T2, CONF_CREDIT_T3),
    "consumption_sources": (CONF_SOURCE_T1, CONF_SOURCE_T2, CONF_SOURCE_T3),
    "generation_sources": (
        CONF_GENERATION_SOURCE_T1, CONF_GENERATION_SOURCE_T2, CONF_GENERATION_SOURCE_T3,
    ),
    "price_history": RATE_FIELDS,
}


def _flatten_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Convert section dictionaries to the existing flat options format."""
    result = {}
    for section_name, keys in FORM_SECTIONS.items():
        values = user_input.get(section_name, user_input)
        for key in keys:
            if key in values:
                value = values[key]
                result[key] = value.strip() if isinstance(value, str) else value
    return result


def _price_schema(current: dict[str, Any]) -> vol.Schema:
    price = NumberSelector(
        NumberSelectorConfig(min=0, step="any", mode=NumberSelectorMode.BOX)
    )
    defaults = {
        CONF_PRICE_T1: DEFAULT_PRICE_T1, CONF_PRICE_T2: DEFAULT_PRICE_T2,
        CONF_PRICE_T3: 0.0, CONF_CREDIT_T1: DEFAULT_CREDIT_T1,
        CONF_CREDIT_T2: DEFAULT_CREDIT_T2, CONF_CREDIT_T3: DEFAULT_CREDIT_T3,
    }
    fields = {}
    for name, keys in FORM_SECTIONS.items():
        section_fields = {}
        for key in keys:
            if name == "generation_credits":
                section_fields[vol.Optional(
                    key,
                    default=defaults[key],
                    description={"suggested_value": current.get(key, defaults[key])},
                )] = price
            elif key in defaults:
                marker = vol.Optional if key == CONF_PRICE_T3 else vol.Required
                section_fields[marker(key, default=current.get(key, defaults[key]))] = price
            else:
                # Suggested values allow clearing a previously configured source/history.
                marker = vol.Optional(key, description={"suggested_value": current.get(key, "")})
                section_fields[marker] = TextSelector(
                    TextSelectorConfig(multiline=key in RATE_FIELDS)
                )
        if name == "generation_credits":
            section_marker = vol.Optional(name)
        else:
            section_marker = vol.Required(name, default=dict)
        fields[section_marker] = section(
            vol.Schema(section_fields),
            {"collapsed": name in ("generation_sources", "price_history")},
        )
    return vol.Schema(fields)


def _validate(user_input: dict[str, Any]) -> dict[str, str]:
    try:
        for key in RATE_FIELDS:
            parse_rates(user_input.get(key) or "")
    except (ValueError, TypeError):
        return {"base": "invalid_rates"}
    for key in SOURCE_FIELDS:
        value = user_input.get(key) or ""
        if value and not value.strip().startswith("tauron_importer:"):
            return {"base": "invalid_source"}
    return {}


class TauronCostConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Tauron Cost config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TauronCostOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect the zone prices. The Tauron importer is found at setup time."""
        if user_input is not None:
            user_input = _flatten_input(user_input)
            errors = _validate(user_input)
            if not errors:
                ids = await async_source_ids(self.hass)
                if any(value.strip() not in ids for key in SOURCE_FIELDS
                       if (value := user_input.get(key) or "").strip()):
                    errors = {"base": "source_not_found"}
            if errors:
                return self.async_show_form(step_id="user", data_schema=_price_schema(user_input), errors=errors)
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title="Tauron Cost", data={}, options=dict(user_input)
            )

        return self.async_show_form(step_id="user", data_schema=_price_schema({}))


class TauronCostOptionsFlow(OptionsFlow):
    """Edit the zone prices (rebuilds cost statistics on save)."""

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            user_input = _flatten_input(user_input)
            errors = _validate(user_input)
            if not errors:
                ids = await async_source_ids(self.hass)
                if any(value.strip() not in ids for key in SOURCE_FIELDS
                       if (value := user_input.get(key) or "").strip()):
                    errors = {"base": "source_not_found"}
            if errors:
                return self.async_show_form(step_id="init", data_schema=_price_schema(user_input), errors=errors)
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_price_schema(dict(self.config_entry.options))
        )
