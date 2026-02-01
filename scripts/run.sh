#!/usr/bin/env bash
set -e
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python economic_data_fetcher.py -c USD,INR,GBP,JPY
