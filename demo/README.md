# The demo data

Ten US companies, chosen because the same facts can be asked of a database and of a document: Amazon, AMD, Best Buy,
Boeing, Coca-Cola, Microsoft, Netflix, Nike, PepsiCo and Walmart. It loads by itself the first time StateSync starts.

| | What | From |
|---|---|---|
| `database/` | 11,713 figures from their annual reports (revenue, profit, debt and so on, 2006 to 2026), and the script that makes a database of them | The SEC's public [XBRL company facts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), fetched October 2026 |
| `filings.jsonl.gz` | 19 of their annual reports (10-K, 2015 to 2023) as 9,869 passages of text with page numbers | The filings at [SEC EDGAR](https://www.sec.gov/edgar/search/), by way of the [FinanceBench](https://github.com/patronus-ai/financebench) collection |

The reports come already embedded, which would otherwise take minutes: each passage has the 384 numbers that
`backend/statesync/embeddings.py` would give it. A document you upload goes the whole way.

To load the demo again from scratch, `docker compose down -v` and start StateSync again. This also deletes your own
workspaces and conversations.
