# Tauron Cost (zone pricing) — Home Assistant

[![CI](https://github.com/Shurov/ha-tauron-cost/actions/workflows/ci.yml/badge.svg)](https://github.com/Shurov/ha-tauron-cost/actions/workflows/ci.yml)

## Configurable zones and dated prices (development version)

The three consumption inputs can be mapped to exact `tauron_importer:` statistic
IDs. For G13 enter the three **consumption** zone IDs, not the overall total;
match each ID to the price for that zone. Leave the third ID empty for two
zones. Empty zone 1 and 2 IDs retain the original G12 balanced-source defaults.
Generation sources are independently configurable for all three zones. Blank
zones 1 and 2 use legacy balanced generation sources; blank zone 3 disables its
credit. Select each source to match its tariff zone and energy direction.

The configuration dialog groups import prices, generation credits,
consumption sources, generation sources and import price histories into sections.
Each section explains its fields. Generation credit is a separate positive
statistic; its fixed rate applies to every date, and import price histories do
not affect it. Home Assistant's standard configuration flow displays zone
fields vertically within each section.

Each zone optionally accepts a dated price history as a JSON object, for example
`{"2023-01-01": 0.85, "2025-01-01": 1.10}`. Dates are inclusive and use
Home Assistant's local time zone. The earliest date must cover the earliest
imported hour. To change a price, retain the earlier entries and add a new date;
changing configuration rebuilds the cost history. If the history is blank,
the single configured price is applied to **all** historical hours. Enter all
applicable variable charges and taxes to get a useful bill estimate.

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

1. In HACS, add `https://github.com/Shurov/ha-tauron-cost` as a custom repository
   in the **Integration** category. Select a [fork release](https://github.com/Shurov/ha-tauron-cost/releases),
   download it, and restart Home Assistant. For a prerelease, use **Redownload**
   in HACS and select its version explicitly if it is not offered by default.
2. Settings → Devices & Services → Add Integration → **Tauron Cost**.
   Enter the PLN/kWh import prices and generation credit rates for your zones
   (defaults are placeholders — use your own from the invoice). For G13, provide
   the three consumption statistic IDs and, if applicable, the zone 3 generation ID.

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

## Development and releases

This fork tracks [davo22/ha-tauron-cost](https://github.com/davo22/ha-tauron-cost).
Review upstream changes before merging them into the fork. The fourth version
component identifies a fork release, for example `1.0.7.1` on upstream `1.0.7`.

To publish, update the version in `custom_components/tauron_cost/manifest.json`
and merge the change to `main`. Run **Publish HACS release** from Actions and
enter the same version without the `v` prefix. The workflow runs CI on that
commit, creates the matching tag, and publishes a GitHub release. HACS uses
GitHub's source archive. Leave **Publish as a prerelease** enabled for builds
that still need testing on a live Home Assistant instance.

Run the unit tests locally with `python -m unittest discover -s tests -v`.
CI also checks integration imports against Home Assistant 2025.8.0 and the
latest release, plus Hassfest and HACS validation.
