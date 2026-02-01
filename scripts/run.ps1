# PowerShell run helper
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python economic_data_fetcher.py -c USD,INR,GBP,JPY
