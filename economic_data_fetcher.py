import requests
from bs4 import BeautifulSoup
from datetime import datetime
import pytz
import logging
import time
import argparse
import sys
import json

URL = "https://www.investing.com/economic-calendar/"

# Network fetch is performed after CLI parsing so `--debug` can alter behavior.
# Use a requests.Session and a small prefetch step
# to pick up cookies/redirects.
# This often prevents 403 responses from the site.

# use timezone-aware UTC datetimes to avoid deprecation warnings

# Configurable defaults (change these variables or pass CLI args)
# Default currencies to fetch when no --currencies provided
DEFAULT_CURRENCIES = ['USD', 'INR', 'GBP', 'JPY']

parser = argparse.ArgumentParser(
    description=(
        "Fetch economic calendar events with optional currency filter "
        "(no date filtering)"
    ),
)
parser.add_argument(
    '--currencies', '-c',
    help=(
        'Comma-separated currency codes or country names '
        '(e.g. USD,KRW,India). Defaults to USD,INR,GBP,JPY'
    ),
    default=None,
)
parser.add_argument(
    '--debug', '-d',
    action='store_true',
    help='Enable debug output (prints headers on 403, etc.)',
)
parser.add_argument(
    '--playwright',
    action='store_true',
    help=(
        'Use Playwright to render the page in a real browser. '
        'Requires `playwright` and browser install.'
    ),
)
args = parser.parse_args()

_level = logging.DEBUG if args.debug else logging.INFO
logging.basicConfig(level=_level)

# Setup a session with realistic headers
# and a prefetch step that often fixes 403s
SESSION = requests.Session()
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.investing.com/",
    "Connection": "keep-alive",
}
SESSION.headers.update(HEADERS)


def fetch_with_prefetch(url, max_attempts=3):
    try:
        # visit the site root first to pick up cookies / redirects
        SESSION.get("https://www.investing.com/", timeout=10)
    except Exception as e:
        if args.debug:
            print(f"Prefetch root request failed: {e}")
    for attempt in range(1, max_attempts+1):
        try:
            resp = SESSION.get(url, timeout=10)
            if resp.status_code == 403 and args.debug:
                headers = dict(resp.headers)
                print(f"Attempt {attempt}: 403 received.")
                print(f"Response headers: {headers}")
            resp.raise_for_status()
            return resp.text
        except requests.HTTPError as e:
            if attempt == max_attempts:
                status = getattr(e.response, "status_code", "N/A")
                raise SystemExit(
                    f"Failed to fetch {url}: {e} (status={status})"
                )
            time.sleep(1 + attempt)
        except Exception as e:
            if attempt == max_attempts:
                raise SystemExit(f"Failed to fetch {url}: {e}")
            time.sleep(1 + attempt)


def fetch_with_playwright(url, timeout=15):
    """Render the page with Playwright and return the HTML.

    Raises SystemExit with a helpful message if Playwright is not
    installed or if navigation fails.
    """
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # pragma: no cover - optional dependency
        raise SystemExit(
            "Playwright not installed. Install with: `pip install playwright` "
            "then run `python -m playwright install`"
        ) from exc

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=SESSION.headers.get("User-Agent")
            )
            page = context.new_page()
            page.goto(url, wait_until="networkidle", timeout=timeout * 1000)
            html = page.content()
            browser.close()
            return html
    except Exception as exc:  # pragma: no cover - external network
        raise SystemExit(f"Playwright failed to fetch {url}: {exc}") from exc


# Primary fetch flow: respect --playwright, otherwise try prefetch and
# fall back to Playwright if that fails and Playwright is available.
try:
    if args.playwright:
        html = fetch_with_playwright(URL)
    else:
        html = fetch_with_prefetch(URL)
except SystemExit as e:
    # If prefetch failed and Playwright wasn't explicitly disabled,
    # try Playwright as a fallback.
    if not args.playwright:
        try:
            html = fetch_with_playwright(URL)
        except SystemExit as e2:
            print(e)
            print(e2)
            sys.exit(1)
    else:
        print(e)
        sys.exit(1)

soup = BeautifulSoup(html, "html.parser")

# parse currency filters (default to DEFAULT_CURRENCIES)
if args.currencies:
    currency_filters = [
        c.strip().upper()
        for c in args.currencies.split(',')
        if c.strip()
    ]
else:
    currency_filters = [
        c.strip().upper() for c in DEFAULT_CURRENCIES
    ]

filter_text = currency_filters if currency_filters else 'ALL'
print(f"Filtering currencies: {filter_text}")
print("Fetching all available dates from the page (no date filtering).")

matches = []

# First try: extract embedded Next.js pageProps JSON
# which contains calendar events
json_script = None
for s in soup.find_all("script"):
    t = s.get_text() or ""
    if t.strip().startswith('{"props":'):
        json_script = t.strip()
        break

if json_script:
    try:
        data = json.loads(json_script)
        page_props = data.get('props', {}).get('pageProps', {})
        state = page_props.get('state', {}) if page_props else {}
        cal = state.get('economicCalendarStore', {})
        cal = cal.get('calendarEventsByDate', {})
        for d, events_on_date in cal.items():
            # accept all dates provided by the page
            for ev in events_on_date:
                try:
                    # event time is ISO8601 with Z (UTC)
                    tstr = (
                        ev.get('time')
                        or ev.get('actual_time')
                        or ev.get('date')
                    )
                    if not tstr:
                        continue
                    iso = tstr.replace('Z', '+00:00')
                    event_time = datetime.fromisoformat(iso)
                    event_time = event_time.astimezone(pytz.UTC)

                    time_gmt = event_time.strftime("%H:%M GMT")
                    date_fmt = event_time.strftime("%d %b %Y")

                    currency = ev.get('currency') or ev.get('country') or 'N/A'
                    # apply currency filter
                    cur_text = (currency or '').upper()
                    if currency_filters:
                        allowed = set(currency_filters)
                        matches_allowed = (
                            cur_text in allowed or any(
                                f in cur_text for f in allowed
                            )
                        )
                        if not matches_allowed:
                            continue

                    title = ev.get('event') or ev.get('title') or '(no title)'
                    importance = ev.get('importance')
                    impact = 'Unknown'
                    if importance in ("1", 1):
                        impact = 'Low'
                    elif importance in ("2", 2):
                        impact = 'Medium'
                    elif importance in ("3", 3):
                        impact = 'High'

                    item = (date_fmt, time_gmt, currency, title, impact)
                    matches.append(item)
                except Exception:
                    continue
    except Exception:
        json_script = None

# Fallback: try to parse static DOM rows if JSON not available
if not matches:
    events = soup.select("tr.js-event-item")
    total = len(events)
    had_date = 0
    parsed = 0

    for event in events:
        try:
            date_str = event.get("data-event-datetime")
            if not date_str:
                continue
            had_date += 1

            # parse the timestamp and ensure it's timezone-aware (UTC)
            try:
                event_time = datetime.strptime(date_str, "%Y/%m/%d %H:%M:%S")
                event_time = pytz.UTC.localize(event_time)
                parsed += 1
            except Exception:
                # skip events with unexpected date formats
                continue

            # accept all dates from DOM (no date filtering)
            time_gmt = event_time.strftime("%H:%M GMT")
            date_fmt = event_time.strftime("%d %b %Y")

            currency_el = event.select_one(".left.flagCur")
            currency = currency_el.text.strip() if currency_el else "N/A"
            # apply currency filter if provided
            cur_text = (currency or '').upper()
            if currency_filters:
                allowed = set(currency_filters)
                matches_allowed = (
                    cur_text in allowed or any(
                        f in cur_text for f in allowed
                    )
                )
                if not matches_allowed:
                    continue

            title_el = event.select_one(".event")
            title = title_el.text.strip() if title_el else "(no title)"

            impact_icons = event.select(".grayFullBullishIcon")
            count = len(impact_icons)
            if count == 0:
                impact = "Unknown"
            elif count == 1:
                impact = "Low"
            elif count == 2:
                impact = "Medium"
            else:
                impact = "High"

            matches.append((date_fmt, time_gmt, currency, title, impact))

        except Exception:
            continue

# Print results or diagnostics
if matches:
    for date_fmt, time_gmt, currency, title, impact in matches:
        print(f"{date_fmt} {time_gmt}")
        print(f"{currency} : {title} : {impact}")
        print()
else:
    print("No events matched the date range.")
    if json_script is not None:
        print("Embedded JSON found but no events in the date range.")
    else:
        print("No embedded JSON found; falling back to DOM parsing.")
        print(f"Total event elements found: {total}")
        print(f"Elements with a date attribute: {had_date}")
        print(f"Elements with parseable dates: {parsed}")
        # show sample date attributes to help debugging
        sample_dates = [
            e.get("data-event-datetime")
            for e in events
            if e.get("data-event-datetime")
        ][:10]
        if sample_dates:
            print("Sample date attributes (up to 10):")
            for sd in sample_dates:
                print(f"  - {sd}")
        else:
            print("No date attributes found on any event elements.")
            print("The page may be JS-driven or class names changed.")
