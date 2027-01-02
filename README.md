# StateSync

Ask a question in plain English and get an answer from your company's database, its documents, or both, with the
source of each part.

![An answer that used the database and a document. Small numbers in the text match the list of sources below it.](docs/screenshot.png)

To answer the question in the picture, StateSync

1. decides that it needs both the database and the documents,
2. writes a read-only SQL query, which gives Walmart,
3. searches Walmart's annual reports for the second half of the question, and
4. writes one answer with numbered sources, and looks up each figure in the query's result or on the cited pages.

Every answer can be opened step by step in the app: what was searched, what was found, the SQL, and the time each
step took.

## Run it

You need Docker, a key for a [language model host](https://cheaperinference.com) and, better, one for
[Jev](https://opencode.ai/zen), the small model that picks the source of each question.

```bash
cp .env.example .env          # then fill in the first three lines
docker compose up --build     # a few minutes the first time
```

Open http://localhost:3000 and sign in with the password you chose. The demo is already there: yearly figures of ten US
companies in a database, and 19 of their annual reports. [Questions to try, and how to add your own data](docs/GUIDE.md).

## How well it works

40 questions with known answers, asked through the running app and checked by code:

| Answers right | Expected page cited | Source chosen right | Median wait |
|---|---|---|---|
| 39 of 40 | 19 of 21 | 40 of 40 | 3 to 4 s |

Questions that need both sources take about 8 seconds. Forty questions show that a change broke something, not that it
made things slightly better. What was wrong, earlier scores and how to run it: [evals](evals/README.md).

## How it is built

| | |
|---|---|
| `web/` | The app: React and TypeScript |
| `backend/` | Everything that happens to a question: Python and FastAPI. Start at [`pipeline/run.py`](backend/statesync/pipeline/run.py) |
| `parser/` | Turns uploaded files into text. It runs on its own, because an uploaded PDF is the riskiest input there is |
| `demo/`, `evals/` | The demo data, and the 40 questions |

StateSync keeps its own data in Postgres, with the pgvector extension for searching documents by meaning. The choices
behind it, and what each one costs, are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```bash
cd backend && uv run pytest                          # needs Docker, for a real Postgres
cd web && npm install && npm run test:unit           # and: npm run test:e2e
```

**Limits:** Postgres databases only. PDF, text and Markdown files, without reading scanned pages. English. One company
per installation: everyone who has the password sees the same workspaces and conversations.

## The paper

An earlier version of StateSync was the test bed for:

> N. P. Jaiswal, R. D. Ramanathan, E. J. Joy, H. D. Vankayalapati. *Evaluating a Typed Decision Model on the Decisions
> of a Database-and-Documents AI Assistant.* Accepted, to appear.

It tests whether Jev can take over four of the assistant's decisions from a language model:

- **Finding the right page:** Jev put it first 53.3% of the time, against 43.7% for the order it was given.
- **Choosing the source:** right for 88.3% of questions, against 84.4% for a language model, which is not a significant
  difference.
- **Noticing missing data:** it told complete databases from ones that lack the needed columns with an AUROC of 0.969.
- **Spotting wrong SQL:** about as good as existing methods, not better.

That is why Jev chooses the source and ranks passages here, and does not judge SQL. The version the paper describes,
with the paper's source, is at the tag
[`pre-rebuild-2027-01-02`](https://github.com/Neel-Ronak-Org/StateSync/tree/pre-rebuild-2027-01-02), and the experiments
are at [`research-archive`](https://github.com/Neel-Ronak-Org/StateSync/tree/research-archive/research).
