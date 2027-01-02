# How StateSync works, and why

## A question's path

```
complete the question ─► choose the source ─┬─ database ──► write SQL, run it, correct it if it fails ──┐
("and in 2022?")                            ├─ documents ─► find the files, then the passages ──────────┼─► write the
                                            ├─ both ──────► split the question, then do both of these ──┘   answer
                                            └─ neither ───► a fixed reply, no model
```

The order is ordinary Python in [`pipeline/run.py`](../backend/statesync/pipeline/run.py), 87 lines. Each step is one
module in the same folder. It reads what it needs from one object (`state.py`) and writes there what it found. The top of
each module says what it does and why.

1. **Complete the question** (`follow_up.py`). "And in 2022?" is written out in full by a small model, from the earlier
   turns. Every later step reads one complete question.
2. **Choose the source** (`router.py`). Jev sees the question, the tables with what they hold ("companies: Boeing, Nike,
   …; years: 2006 to 2026") and the best-matching documents, and gives a probability for each of: database, documents,
   both, neither. What the tables hold is what lets it turn down a question about Tesla.
3. **Ask the database** (`write_sql.py`). A large model writes one query from the tables' descriptions. If it fails, the
   model is told what kind of failure it was, gets a fixed hint and a few rows of the tables, and tries again, at most
   four times in all. A question whose answer was approved before runs the approved SQL instead. If the tables turn out
   not to hold the data, the documents are searched.
4. **Search the documents** (`documents.py`). First which files, then which passages inside them, by meaning and by
   shared words. Jev then says for each of about 25 passages whether it holds the answer, and the best 8 are read.
5. **Write the answer** (`write_answer.py`). A large model writes the text, with the number of a source after each
   statement. Code does everything that could be wrong without anyone noticing: it removes numbers of sources that do
   not exist (`cite.py`), looks up each figure (`numbers.py`), draws the chart from the rows (`chart.py`) and explains
   the SQL in words (`explain.py`).

The page shows each step as it happens and the text as it is written. The work does not stop if the page is closed.

## The choices, and what they cost

| Choice | For | Against |
|---|---|---|
| **Code decides the order, models fill in the steps.** No agent framework, no model choosing tools | Easy to follow, test and explain. A question usually takes three to nine seconds | A new kind of question needs new code |
| **Jev for two decisions**: a small model that returns probabilities instead of text | Fast, about half a second a call, and the probabilities can be shown | One more supplier. If it is down, both sources are searched and passages keep the search's order |
| **One backend** that calls the models and the database | One program to read, run and debug. It used to be two services that each repeated the other's data types | The code that talks to models can also reach the database password. What protects the data is that the login itself can only read |
| **The parser on its own** | A hostile PDF can crash only its own process, in a container with no network, no secrets and no writable disk | One more container |
| **A small search model inside the backend** (bge-small) | Nothing extra to install or run, and a question is ready to search at once | It misses pages that a larger one finds. [One test question](../evals/README.md) fails because of it |
| **Comparing a question with every passage**, no index | Exact, nothing to tune, and fast enough for tens of thousands of passages | Too slow for millions |
| **Charts chosen by code** | Always correct. The model had added two companies' revenue into one bar | Only bars and lines, and no chart when the result is unclear |
| **Approved answers**: a thumbs-up keeps the SQL | The same question gets the same answer, labelled Verified | Only for a question worded the same way. For a similar one it is shown to the model as an example |
| **One password for the company** | Nothing to administer | No separate users. Everyone sees every conversation |

## What keeps the data safe

A query written by a model passes three checks that do not depend on each other:

1. **The SQL is parsed** with PostgreSQL's own parser, and must be one SELECT that reads the workspace's tables and calls
   only functions on a list of allowed ones (`sql_gate.py`).
2. **The transaction is read-only**, limited to 15 seconds, and always rolled back.
3. **The login can only read.** StateSync tests this when a database is connected and refuses a login that can write.

So text in a document or a table that says "ignore your instructions" can at worst cause a wrong answer.

- Database passwords are encrypted with a key kept outside the database, and never sent to the browser.
- Model output and documents are shown as text, never as HTML. The page runs under a policy that allows no script but
  its own, and a chart is checked before it is drawn.
- Questions, table descriptions, result rows and passages are sent to the model hosts set in `.env`. For private data,
  choose hosts you may send it to.

## The models

| Model | Does |
|---|---|
| gpt-oss-120b | Writes the SQL and the answer |
| qwen-3-8-27b | Completes follow-ups, splits a question that needs both sources, drafts notes about tables |
| Jev 1.13 | Chooses the source, ranks passages |
| bge-small-en-v1.5 | Turns text into numbers for the search, inside the backend |

The first two can be replaced in `.env` by any models on a host with an OpenAI-compatible API.

## What a workspace knows

A workspace is one database, the document folders it may search, and what its owner has written down: a few lines about
the business, a note for each table and column, and business terms ("free cash flow: cash from operations minus capital
spending"). A model can draft the notes. Only approved ones are used.

## Known weaknesses

- **A cited page may not say what the answer says.** Code checks that the page was read and that the figures are on it,
  not the meaning of the sentence.
- **A query can be valid and still wrong.** The SQL, its explanation in words and the rows are shown for that reason.
- **Tables in PDFs become lines of text**, so a figure can lose its column heading.
- **The word search ignores word order**, and both searches are made for English.
- **The limits on sign-ins and questions are counted in memory**, so they start again with the backend and assume there
  is only one.
