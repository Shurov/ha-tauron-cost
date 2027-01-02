# Tauron Cost (zone pricing) — Home Assistant

## Configurable zones (development version)

The three consumption inputs can be mapped to exact `tauron_importer:` statistic
IDs. For G13 enter the three **consumption** zone IDs, not the overall total;
match each ID to the price for that zone. Leave the third ID empty for two
zones. Empty zone 1 and 2 IDs retain the original G12 balanced-source defaults.
Generation sources are independently configurable for all three zones. Blank
zones 1 and 2 use the legacy balanced generation sources. If the Zone 3
generation field is blank, the integration looks for the matching export
statistic for the same meter and zone, using the same raw or balanced data as
the Zone 3 consumption statistic. An explicit generation ID overrides this
lookup.

Each zone's configured price is applied to **all** historical hours; changing
a price rebuilds the history using that price. Enter all applicable variable
charges and taxes to get a useful bill estimate.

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
  Zone 3 generation credit requires an imported Zone 3 export statistic.

## Setup

1. Install via HACS (custom repository, category "Integration"), restart.
2. Settings → Devices & Services → Add Integration → **Tauron Cost**.
   Enter the PLN/kWh import prices and generation credit rates for your zones
   (defaults are placeholders — use your own from the invoice). For G13, provide
   the three consumption statistic IDs. If the matching Zone 3 export statistic
   uses a different ID pattern, enter its ID explicitly.

The cost and credit statistics (`tauron_cost:cost_zone_1/2/3` and
`tauron_cost:credit_zone_1/2/3`) are updated every few hours. Zone 3 statistics
appear when their sources have hourly data. Wire them in the Energy dashboard
as the grid source's cost / compensation.

Change prices anytime via **Configure** — the cost history is rebuilt. The
`tauron_cost.recalculate` service forces an immediate catch-up.

## Notes

- Prices are fixed values you enter; this does not fetch live prices.
- Only reads statistics and writes derived ones; it never touches your meter or
  the Tauron account.
- Not affiliated with Tauron or the Tauron AMIplus integration.
