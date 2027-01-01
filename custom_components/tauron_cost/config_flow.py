"""Config flow for the Tauron Cost integration."""
from __future__ import annotations

from typing import Any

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
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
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
    DEFAULT_PRICE_T3,
    DOMAIN,
)
from .rates import parse_rates

PRICE_FIELDS = (
    (CONF_PRICE_T1, DEFAULT_PRICE_T1),
    (CONF_PRICE_T2, DEFAULT_PRICE_T2),
    (CONF_PRICE_T3, DEFAULT_PRICE_T3),
    (CONF_CREDIT_T1, DEFAULT_CREDIT_T1),
    (CONF_CREDIT_T2, DEFAULT_CREDIT_T2),
    (CONF_CREDIT_T3, DEFAULT_CREDIT_T3),
)


def _price_schema(current: dict[str, Any]) -> vol.Schema:
    price = NumberSelector(
        NumberSelectorConfig(min=0, step="any", mode=NumberSelectorMode.BOX)
    )
    fields = {
            vol.Required(key, default=current.get(key, default)): price
            for key, default in PRICE_FIELDS
        }
    for key in (CONF_SOURCE_T1, CONF_SOURCE_T2, CONF_SOURCE_T3, CONF_GENERATION_SOURCE_T1, CONF_GENERATION_SOURCE_T2, CONF_GENERATION_SOURCE_T3):
        fields[vol.Optional(key, description={"suggested_value": current.get(key, "")})] = TextSelector()
    for key in (CONF_RATES_T1, CONF_RATES_T2, CONF_RATES_T3):
        fields[vol.Optional(key, description={"suggested_value": current.get(key, "")})] = TextSelector()
    return vol.Schema(fields)


def _validate(user_input: dict[str, Any]) -> dict[str, str]:
    try:
        for key in (CONF_RATES_T1, CONF_RATES_T2, CONF_RATES_T3):
            parse_rates(user_input.get(key) or "")
    except (ValueError, TypeError):
        return {"base": "invalid_rates"}
    for key in (CONF_SOURCE_T1, CONF_SOURCE_T2, CONF_SOURCE_T3, CONF_GENERATION_SOURCE_T1, CONF_GENERATION_SOURCE_T2, CONF_GENERATION_SOURCE_T3):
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
            errors = _validate(user_input)
            if not errors:
                ids = await async_source_ids(self.hass)
                sources = (CONF_SOURCE_T1, CONF_SOURCE_T2, CONF_SOURCE_T3,
                           CONF_GENERATION_SOURCE_T1, CONF_GENERATION_SOURCE_T2, CONF_GENERATION_SOURCE_T3)
                if any(value.strip() not in ids for key in sources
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
            errors = _validate(user_input)
            if not errors:
                ids = await async_source_ids(self.hass)
                sources = (CONF_SOURCE_T1, CONF_SOURCE_T2, CONF_SOURCE_T3,
                           CONF_GENERATION_SOURCE_T1, CONF_GENERATION_SOURCE_T2, CONF_GENERATION_SOURCE_T3)
                if any(value.strip() not in ids for key in sources
                       if (value := user_input.get(key) or "").strip()):
                    errors = {"base": "source_not_found"}
            if errors:
                return self.async_show_form(step_id="init", data_schema=_price_schema(user_input), errors=errors)
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_price_schema(dict(self.config_entry.options))
        )
