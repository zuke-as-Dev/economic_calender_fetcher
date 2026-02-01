# Investing.com Economic Calendar Fetcher

Small script to extract economic calendar events from Investing.com.

Features
- Extracts server-rendered calendar data embedded in the page's `pageProps` JSON
- Filters by currency (defaults to USD, INR, GBP, JPY)
- Prints date/time (GMT), currency, title and impact (Low/Medium/High)

Requirements
- Python 3.8+
- Install dependencies:

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

Usage

```bash
# default (USD,INR,GBP,JPY)
python economic_data_fetcher.py

# explicit currencies
python economic_data_fetcher.py -c USD,INR,GBP,JPY

# enable debug output to see response headers on 403 (helps diagnose server/IP blocks)
python economic_data_fetcher.py -d

# use Playwright renderer if the site blocks direct requests
# Requires `playwright` and browser binaries
# install:
#   pip install playwright
#   python -m playwright install
python economic_data_fetcher.py --playwright
```

Notes
- The site often loads additional future dates via client-side JavaScript; for guaranteed multi-day coverage use a renderer such as Playwright. Contact the maintainer if you want Playwright added.
- Respect the site's Terms of Service when automating requests.
