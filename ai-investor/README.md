# Stock search

Search NSE-listed equities by company name or symbol. The selected listing shows its latest available share price, a growth table through five years, charts from one day to the full available history, company headlines, and optional Ollama guidance.

## Run

```sh
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

Open the home page or `/india` to search. The app uses the NSE mainboard and SME equity directories when available.

**Top stocks** shows buy and sell-or-avoid research cases with a reason for each stock. Buy cases require growing annual profit, a P/E of 30 or less, and positive headline tone. Sell-or-avoid cases require shrinking annual profit or a P/E over 30, along with negative headline tone. The lists cover the app’s tracked NSE companies.

Both tabs have price and sector filters. Stock search also supports daily movement from the NSE closing report. Top stocks supports a P/E cap and a choice of buy cases, sell-or-avoid cases, or both.

**Why it moved** compares the latest completed daily close with the previous session, the same-session NIFTY 50 move and recent volume. The evidence window ends at the close, so later headlines do not appear as possible drivers.

**News** can summarize headline and NSE filing excerpts and label their tone. **Financial reports** explains available quarterly or annual statement figures and links to NSE filings. **AI guidance** supports company questions, a fundamentals comparison, a screener that previews interpreted filters before applying them to tracked NSE stocks, and RBI, FII/DII and sector context. These local AI tools use Ollama with `qwen3:4b-instruct` by default.
