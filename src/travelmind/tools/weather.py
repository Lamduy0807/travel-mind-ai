"""Weather from Open-Meteo: a forecast when the dates are near, past years when they are not."""

from datetime import date, timedelta
from enum import StrEnum
from typing import Any, Protocol

from pydantic import Field, ValidationError

from travelmind.contracts import Source, SourceType
from travelmind.contracts.base import Contract
from travelmind.tools.http import JsonClient, ProviderError

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_DAYS = 16  # today and the 15 days after it
PAST_YEARS = 5
RAINY_DAY_MM = 1.0
FORECAST_AGE = timedelta(hours=3)
ARCHIVE_AGE = timedelta(days=30)


class WeatherKind(StrEnum):
    FORECAST = "forecast"
    TYPICAL = "typical"  # an average of past years; says nothing about the actual day


class DayWeather(Contract):
    day: date
    max_c: float | None = Field(ge=-90, le=60)
    min_c: float | None = Field(ge=-90, le=60)
    rain_mm: float | None = Field(ge=0)
    # Forecast: chance of rain. Typical: share of past years in which it rained.
    rain_chance: int | None = Field(ge=0, le=100)


class WeatherReport(Contract):
    kind: WeatherKind
    days: tuple[DayWeather, ...]
    years: tuple[int, ...] = ()  # the past years behind a typical report
    source: Source


class WeatherProvider(Protocol):
    async def weather(
        self, latitude: float, longitude: float, *, start: date, days: int, today: date
    ) -> WeatherReport: ...


def _same_day(day: date, year: int) -> date:
    try:
        return day.replace(year=year)
    except ValueError:  # 29 February
        return date(year, 2, 28)


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


class OpenMeteoWeather:
    def __init__(self, http: JsonClient) -> None:
        self._http = http

    async def weather(
        self, latitude: float, longitude: float, *, start: date, days: int, today: date
    ) -> WeatherReport:
        if not 1 <= days <= 30 or start < today:
            raise ProviderError("weather needs 1 to 30 days, starting today or later")
        wanted = [start + timedelta(days=n) for n in range(days)]
        place = {"latitude": f"{latitude:.4f}", "longitude": f"{longitude:.4f}", "timezone": "auto"}
        try:
            if wanted[-1] <= today + timedelta(days=FORECAST_DAYS - 1):
                return await self._forecast(place, wanted)
            return await self._typical(place, wanted, today)
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as error:
            raise ProviderError("the weather service returned incomplete data") from error

    async def _daily(
        self, url: str, place: dict[str, str], days: list[date], variables: str, age: timedelta
    ) -> tuple[dict[date, dict[str, Any]], Any]:
        params = place | {
            "daily": variables,
            "start_date": days[0].isoformat(),
            "end_date": days[-1].isoformat(),
        }
        data, retrieved = await self._http.get(url, params, max_age=age)
        daily = data["daily"]
        rows = {
            date.fromisoformat(day): {name: daily[name][i] for name in variables.split(",")}
            for i, day in enumerate(daily["time"])
        }
        return rows, retrieved

    async def _forecast(self, place: dict[str, str], wanted: list[date]) -> WeatherReport:
        rows, retrieved = await self._daily(
            FORECAST_URL,
            place,
            wanted,
            "temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max",
            FORECAST_AGE,
        )
        return WeatherReport(
            kind=WeatherKind.FORECAST,
            days=tuple(
                DayWeather(
                    day=day,
                    max_c=rows[day]["temperature_2m_max"],
                    min_c=rows[day]["temperature_2m_min"],
                    rain_mm=rows[day]["precipitation_sum"],
                    rain_chance=rows[day]["precipitation_probability_max"],
                )
                for day in wanted
            ),
            source=_source(retrieved, "forecast"),
        )

    async def _typical(
        self, place: dict[str, str], wanted: list[date], today: date
    ) -> WeatherReport:
        # The archive lags a few days, so only use periods that ended over a week ago.
        years: list[int] = []
        year = wanted[0].year - 1
        while len(years) < PAST_YEARS:
            offset = wanted[0].year - year
            if _same_day(wanted[-1], wanted[-1].year - offset) < today - timedelta(days=7):
                years.append(year)
            year -= 1

        history: list[list[dict[str, Any]]] = [[] for _ in wanted]
        retrieved = None
        for year in years:
            first = _same_day(wanted[0], year)
            period = [first + timedelta(days=n) for n in range(len(wanted))]
            rows, retrieved = await self._daily(
                ARCHIVE_URL,
                place,
                period,
                "temperature_2m_max,temperature_2m_min,precipitation_sum",
                ARCHIVE_AGE,
            )
            for index, day in enumerate(period):
                history[index].append(rows[day])

        def column(rows: list[dict[str, Any]], name: str) -> list[float]:
            return [float(row[name]) for row in rows if row[name] is not None]

        days = []
        for day, rows_ in zip(wanted, history, strict=True):
            rain = column(rows_, "precipitation_sum")
            days.append(
                DayWeather(
                    day=day,
                    max_c=_mean(column(rows_, "temperature_2m_max")),
                    min_c=_mean(column(rows_, "temperature_2m_min")),
                    rain_mm=_mean(rain),
                    rain_chance=(
                        round(100 * sum(mm >= RAINY_DAY_MM for mm in rain) / len(rain))
                        if rain
                        else None
                    ),
                )
            )
        return WeatherReport(
            kind=WeatherKind.TYPICAL,
            days=tuple(days),
            years=tuple(sorted(years)),
            source=_source(retrieved, "historical weather"),
        )


def _source(retrieved: Any, what: str) -> Source:
    return Source(
        id="open-meteo",
        type=SourceType.PROVIDER,
        title=f"Weather data by Open-Meteo.com (CC BY 4.0), {what}",
        url="https://open-meteo.com/",
        retrieved_at=retrieved,
    )
