"""MCP Server for Israeli weather forecasts.

Instead of calling an API, this server drives a real browser (Playwright)
against https://www.weather2day.co.il/forecast, the same way a person would:
open the site -> type a city -> pick it from the dropdown -> read the page.
"""

import os
import re
import sys
from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP
from playwright.async_api import Browser, BrowserContext, Page, Playwright
from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

FORECAST_URL = "https://www.weather2day.co.il/forecast"

SEARCH_INPUT = "#city_search_forecast"
AUTOCOMPLETE_ITEMS = "#city_search_forecastautocomplete-list > div"

# Set HEADLESS=1 in .env to run without a visible browser window.
HEADLESS = os.getenv("HEADLESS", "0") == "1"
TIMEOUT_MS = 30_000


class BrowserState:
    """Keeps one browser + page alive across tool calls."""

    def __init__(self):
        self.playwright: Playwright | None = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self.last_city: str | None = None

    async def get_page(self) -> Page:
        if self.page is None or self.page.is_closed():
            if self.browser is None or not self.browser.is_connected():
                self.playwright = self.playwright or await async_playwright().start()
                self.browser = await self.playwright.chromium.launch(headless=HEADLESS)
            # ignore_https_errors: required behind filtering proxies (e.g. Netfree)
            self.context = await self.browser.new_context(
                ignore_https_errors=True, locale="he-IL"
            )
            self.context.set_default_timeout(TIMEOUT_MS)
            self.page = await self.context.new_page()
        return self.page

    async def close(self):
        if self.browser is not None:
            await self.browser.close()
        if self.playwright is not None:
            await self.playwright.stop()
        self.browser = self.context = self.page = self.playwright = None


state = BrowserState()


@asynccontextmanager
async def lifespan(_server: FastMCP):
    try:
        yield
    finally:
        await state.close()


mcp = FastMCP("weather-Israel", lifespan=lifespan)


def log(msg: str) -> None:
    # stdout is the MCP channel, so diagnostics must go to stderr.
    print(f"[weather-Israel] {msg}", file=sys.stderr)


# --------------------------------------------------------------------------- #
# Stage A - browser automation tools
# --------------------------------------------------------------------------- #


@mcp.tool()
async def open_weather_forecast_israel() -> str:
    """Open a browser and navigate to the Israeli weather forecast site (weather2day).

    This is step 1 of 3 for getting a forecast for a city in Israel.
    Next: call enter_weather_forecast_city_israel with the city name.
    """
    try:
        page = await state.get_page()
        await page.goto(FORECAST_URL, wait_until="domcontentloaded")
        await page.locator(SEARCH_INPUT).wait_for(state="visible")
        return f"Opened {FORECAST_URL}. The city search box is ready."
    except Exception as e:
        log(f"open failed: {e!r}")
        return f"Failed to open the forecast site: {e}"


@mcp.tool()
async def enter_weather_forecast_city_israel(city: str) -> str:
    """Type a city name into the search box of the Israeli weather forecast site.

    This is step 2 of 3. Call open_weather_forecast_israel first.
    Next: call select_weather_forecast_city_israel.

    Args:
        city: City name in Israel, preferably in Hebrew (e.g. "ירושלים", "בני ברק").
    """
    try:
        page = await state.get_page()
        if not page.url.startswith(FORECAST_URL):
            await page.goto(FORECAST_URL, wait_until="domcontentloaded")

        search = page.locator(SEARCH_INPUT)
        await search.click()
        await search.fill("")
        # Typing key by key triggers the site's autocomplete (fill() alone does not).
        await search.press_sequentially(city, delay=80)

        items = page.locator(AUTOCOMPLETE_ITEMS)
        try:
            await items.first.wait_for(state="visible", timeout=10_000)
        except PlaywrightTimeout:
            return (
                f"Typed '{city}', but no matching cities appeared. "
                "Try another spelling, preferably in Hebrew."
            )

        state.last_city = city.strip()
        options = [t.strip() for t in await items.all_inner_texts()]
        return f"Typed '{city}'. Matching cities: {', '.join(options)}"
    except Exception as e:
        log(f"enter failed: {e!r}")
        return f"Failed to enter the city: {e}"


@mcp.tool()
async def select_weather_forecast_city_israel() -> str:
    """Select a city from the autocomplete list and open its forecast page.

    Picks the item that exactly matches the typed city if there is one,
    otherwise the first item in the list.

    This is step 3 of 3. Call enter_weather_forecast_city_israel first.
    Next: call get_weather_forecast_content_israel to read the forecast.
    """
    try:
        page = await state.get_page()
        items = page.locator(AUTOCOMPLETE_ITEMS)
        if await items.count() == 0:
            return "No city list is open. Call enter_weather_forecast_city_israel first."

        texts = [t.strip() for t in await items.all_inner_texts()]
        index = texts.index(state.last_city) if state.last_city in texts else 0
        async with page.expect_navigation(wait_until="domcontentloaded"):
            await items.nth(index).click()
        selected = texts[index]
        return f"Selected '{selected}'. Forecast page: {page.url} ({await page.title()})"
    except Exception as e:
        log(f"select failed: {e!r}")
        return f"Failed to select the city: {e}"


# --------------------------------------------------------------------------- #
# Stage B - give the page content to the LLM (RAG)
# --------------------------------------------------------------------------- #

# Daily charts on the page are Highcharts; read their data directly instead of
# scraping the chart's garbled accessibility text.
CHARTS_JS = """
() => (window.Highcharts?.charts || []).filter(Boolean).map(c => ({
    categories: c.xAxis[0].categories || [],
    series: c.series.map(s => ({ name: s.name, data: s.data.map(p => p.y) })),
}))
"""

CHART_NAMES = ["מודל אירופאי", "השירות המטאורולוגי"]


def format_charts(charts: list[dict]) -> str:
    blocks = []
    for i, chart in enumerate(charts):
        cats = chart["categories"]
        if not cats:
            continue
        series = chart["series"]
        name = CHART_NAMES[i] if i < len(CHART_NAMES) else f"גרף {i + 1}"
        header = " | ".join(["יום"] + [s["name"] for s in series])
        # The site lists days newest-first; reverse to chronological order.
        rows = [
            " | ".join([cats[j]] + [str(s["data"][j]) for s in series])
            for j in reversed(range(len(cats)))
        ]
        blocks.append(f"תחזית יומית ({name}):\n{header}\n" + "\n".join(rows))
    return "\n\n".join(blocks)


def clean_text(text: str) -> str:
    # Drop the chart's accessibility text (it is replaced by format_charts).
    text = re.sub(r"Chart\n.*?End of interactive chart\.", "", text, flags=re.S)
    # Drop promo lines.
    text = "\n".join(
        line for line in text.splitlines() if "טלגרם" not in line
    )
    # Drop hourly-forecast headings whose rows are collapsed (no data under them).
    text = re.sub(r"^תחזית שעתית ליום [^\n]*\n(?=תחזית שעתית|\Z)", "", text + "\n", flags=re.M)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


@mcp.tool()
async def get_weather_forecast_content_israel() -> str:
    """Read the forecast page currently open in the browser and return its
    cleaned content: current conditions, hourly forecast for today and a
    daily forecast (max/min temperature, rain) for the coming days.

    Call this after select_weather_forecast_city_israel, then answer the
    user's question from the returned content.
    """
    try:
        page = await state.get_page()
        if page.url.startswith(FORECAST_URL) or page.url == "about:blank":
            return "No city forecast page is open. Select a city first."

        await page.wait_for_load_state("load")
        main = page.locator("main").first
        raw = await main.inner_text() if await main.count() else await page.inner_text("body")

        try:
            await page.wait_for_function("() => window.Highcharts?.charts?.some(Boolean)", timeout=5_000)
            charts = await page.evaluate(CHARTS_JS)
        except PlaywrightTimeout:
            charts = []

        parts = [f"מקור: {page.url}", clean_text(raw)]
        if charts:
            parts.append(format_charts(charts))
        return "\n\n".join(parts)
    except Exception as e:
        log(f"content failed: {e!r}")
        return f"Failed to read the forecast page: {e}"


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
