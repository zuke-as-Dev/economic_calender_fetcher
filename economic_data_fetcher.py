import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
import pytz

URL = "https://www.investing.com/economic-calendar/"
HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept-Language": "en-US,en;q=0.9"
}

try:
    response = requests.get(URL, headers=HEADERS, timeout=10)
    response.raise_for_status()
except Exception as e:
    raise SystemExit(f"Failed to fetch {URL}: {e}")

soup = BeautifulSoup(response.text, "html.parser")

# use timezone-aware UTC datetimes to avoid deprecation warnings
import argparse
import sys

# Configurable defaults (change these variables or pass CLI args)
# Default currencies to fetch when no --currencies provided
DEFAULT_CURRENCIES = ['USD','INR','GBP','JPY']

parser = argparse.ArgumentParser(description="Fetch economic calendar events with optional currency filter (no date filtering)")
parser.add_argument('--currencies', '-c', help='Comma-separated currency codes or country names (e.g. USD,KRW,India). Defaults to USD,INR,GBP,JPY', default=None)
args = parser.parse_args()

# parse currency filters (default to DEFAULT_CURRENCIES)
if args.currencies:
    currency_filters = [c.strip().upper() for c in args.currencies.split(',') if c.strip()]
else:
    currency_filters = [c.strip().upper() for c in DEFAULT_CURRENCIES]

print(f"Filtering currencies: {currency_filters if currency_filters else 'ALL'}")
print("Fetching all available dates from the page (no date filtering).")

import json

matches = []

# First try: extract embedded Next.js pageProps JSON which contains calendar events
json_script = None
for s in soup.find_all("script"):
    t = s.get_text() or ""
    if t.strip().startswith('{"props":'):
        json_script = t.strip()
        break

if json_script:
    try:
        data = json.loads(json_script)
        cal = data.get('props', {}).get('pageProps', {}).get('state', {}).get('economicCalendarStore', {}).get('calendarEventsByDate', {})
        for d, events_on_date in cal.items():
            # accept all dates provided by the page
            for ev in events_on_date:
                try:
                    # event time is ISO8601 with Z (UTC)
                    tstr = ev.get('time') or ev.get('actual_time') or ev.get('date')
                    if not tstr:
                        continue
                    event_time = datetime.fromisoformat(tstr.replace('Z', '+00:00'))
                    event_time = event_time.astimezone(pytz.UTC)

                    time_gmt = event_time.strftime("%H:%M GMT")
                    date_fmt = event_time.strftime("%d %b %Y")

                    currency = ev.get('currency') or ev.get('country') or 'N/A'
                    # apply currency filter
                    cur_text = (currency or '').upper()
                    if currency_filters:
                        allowed = set(currency_filters)
                        if not (cur_text in allowed or any(f in cur_text for f in allowed)):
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

                    matches.append((date_fmt, time_gmt, currency, title, impact))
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
                if not (cur_text in allowed or any(f in cur_text for f in allowed)):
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
        sample_dates = [e.get("data-event-datetime") for e in events if e.get("data-event-datetime")][:10]
        if sample_dates:
            print("Sample date attributes (up to 10):")
            for sd in sample_dates:
                print(f"  - {sd}")
        else:
            print("No date attributes found on any event elements. The page may be JS-driven or class names changed.")
