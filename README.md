# Tauron Cost (zone pricing) — Home Assistant

## Configurable zones and dated prices (development version)

The three consumption inputs can be mapped to exact `tauron_importer:` statistic
IDs. For G13 enter the three **consumption** zone IDs, not the overall total;
match each ID to the price for that zone. Leave the third ID empty for two
zones. Empty zone 1 and 2 IDs retain the original G12 balanced-source defaults.
Generation sources are independently configurable for all three zones. Blank
zones 1 and 2 use legacy balanced generation sources; blank zone 3 disables its
credit. Select each source to match its tariff zone and energy direction.

Each zone optionally accepts a dated price history as a JSON object, for example
`{"2023-01-01": 0.85, "2025-01-01": 1.10}`. Dates are inclusive and use
Home Assistant's local time zone. The earliest date must cover the earliest
imported hour. Include the currently effective price in the history. To change
a price, keep the earlier entries and add the new price with its effective date.
A filled history supplies every price for that zone. The required Zone 1 and
Zone 2 prices in **Electricity import prices** apply when their respective
histories are blank. In that case the single price covers **all** hours.
Enter variable charges and taxes from your bill when calculating each rate.

This development version has not yet been validated against a live HA instance.
Back up Home Assistant before trying it. Corrections to already imported source
statistics are not automatically reflected; changing options triggers a rebuild.

Keeps **electricity cost statistics** for the Energy dashboard current when your
consumption comes from the [Tauron AMIplus](https://github.com/PiotrMachowski/Home-Assistant-custom-components-Tauron-AMIplus)
integration.

## Why this exists

Tauron AMIplus publishes consumption as **external statistics**. Home Assistant
does **not** allow a fixed per-kWh price on an external-statistic grid source —
it requires a pre-computed **cost statistic**. Such a statistic, built once by
hand, never gets extended, so after a few days the Energy dashboard stops showing
electricity cost. This integration computes `consumption × zone price` hourly and
appends it to `tauron_cost:*` statistics on a timer, so the cost never freezes.

It supports **G12** (two tariff zones) and **G13** (three zones) with separate
import prices and generation credit rates for each configured zone.

## Requirements

- Home Assistant 2025.8.0+
- The **Tauron AMIplus** integration set up and having imported zone statistics
  (the legacy balanced zone 1/2 sources or explicit consumption zone IDs).
  Zone 3 generation credit also requires an explicit generation statistic ID.

## Setup

1. Install via HACS (custom repository, category "Integration"), restart.
2. Settings → Devices & Services → Add Integration → **Tauron Cost**.
   Enter your import prices in PLN/kWh. For G13, provide the three consumption
   statistic IDs. Generation credits are optional and default to zero. If you
   receive compensation for exported electricity, enter the rate in PLN/kWh
   for each export zone and provide a generation statistic ID for Zone 3 if used.

The cost and credit statistics (`tauron_cost:cost_zone_1/2/3` and
`tauron_cost:credit_zone_1/2/3`) are updated every few hours. Zone 3 statistics
are created only when their respective source IDs are configured. Wire them in
the Energy dashboard as the grid source's cost / compensation.

Change prices anytime via **Configure** — the cost history is rebuilt. The
`tauron_cost.recalculate` service forces an immediate catch-up.

## Notes

- Prices are fixed values you enter; this does not fetch live prices.
- Only reads statistics and writes derived ones; it never touches your meter or
  the Tauron account.
- Not affiliated with Tauron or the Tauron AMIplus integration.

## Fork CI and releases

CI checks the integration against the minimum supported and latest Home Assistant
versions, Hassfest, HACS and package metadata. When tests are present, CI runs
them before the compatibility checks.

To publish a fork release, update the manifest version on main and run the
**Publish HACS release** workflow with the same version. The fourth version
component identifies a fork release; use a prerelease for unverified builds.
