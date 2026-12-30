# ADR-010: OpenStreetMap services for maps, Open-Meteo for weather

Status: accepted. Date: 2026-12-30. Terms checked the same day.

## Decision

| Need | Service | Conditions we must keep |
|---|---|---|
| Find places | Nominatim | 1 request per second, cache results, identify the app, attribution, no autocomplete |
| Driving routes | OSRM demo server | Non-commercial, 1 request per second, attribution |
| Forecast and past weather | Open-Meteo | Non-commercial, under 10,000 calls a day, CC BY 4.0 attribution |

No keys or accounts are needed. Google Maps was not chosen: it needs a billing account.

## Consequences

- **Non-commercial only.** A public or paid product needs other providers or paid plans.
- The OSRM demo server has no uptime guarantee. A failure gives a warning, not an invented travel time.
- Routes are for cars without traffic, so durations are estimates.
- Place matches can be wrong; the matched address is shown. Coverage in Vietnam is to be judged with use.
- Attribution text is part of each source's title and must be shown in the interface (T2.12).
- Forecasts cover 16 days. Later trips get an average of five past years, labelled `typical`.
- Responses are cached in `.cache/`, which git ignores.
