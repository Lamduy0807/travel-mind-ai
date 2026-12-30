"""Live route and weather for Da Lat. Free services; please do not run it in a loop.

uv run python scripts/maps_weather.py
"""

import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from travelmind.tools.http import JsonClient, ProviderError
from travelmind.tools.maps import OsmMaps
from travelmind.tools.weather import OpenMeteoWeather, WeatherReport

VIETNAM = timezone(timedelta(hours=7))
CACHE = Path(__file__).resolve().parent.parent / ".cache" / "http"


def show(title: str, report: WeatherReport) -> None:
    years = f" from {', '.join(map(str, report.years))}" if report.years else ""
    print(f"\n{title}: {report.kind}{years}")
    for d in report.days:
        print(f"  {d.day}  {d.min_c} to {d.max_c} °C  rain {d.rain_mm} mm ({d.rain_chance}%)")
    print(f"  {report.source.title}")


async def main() -> int:
    http = JsonClient(cache_dir=CACHE)
    maps, weather = OsmMaps(http), OpenMeteoWeather(http)
    today = datetime.now(VIETNAM).date()
    try:
        market = await maps.find_place("Chợ Đà Lạt")
        lake = await maps.find_place("Hồ Tuyền Lâm, Đà Lạt")
        if market is None or lake is None:
            print("A place was not found.")
            return 1
        for place in (market, lake):
            print(f"{place.name}: {place.address}\n  {place.latitude}, {place.longitude}")
        route = await maps.route(market, lake)
        if route is None:
            print("No road route found.")
        else:
            print(f"\nRoute: {route.distance_km} km, about {route.duration_minutes} min by car")
            print(f"  {route.source.title}")
        for title, start in (
            ("Next days", today + timedelta(days=1)),
            ("Trip of 15 January 2027", max(date(2027, 1, 15), today)),
        ):
            show(
                title,
                await weather.weather(
                    market.latitude, market.longitude, start=start, days=4, today=today
                ),
            )
    except ProviderError as error:
        print(f"Failed: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
