# Using StateSync

## Questions to try on the demo

Sign in and open **Ask**. The demo's workspace, *SEC filings*, is already chosen.

| Ask | What to look at |
|---|---|
| Show Walmart and Amazon revenue for each year from 2018 to 2023. | The chart. **How I got this** explains the query in words |
| What does Boeing's 2022 10-K say about its pension plans? | The small numbers. Click one to read the page |
| Which company had the highest revenue in fiscal 2022, and how does that company describe its e-commerce strategy in its 10-K? | The documents were searched for Walmart because the database said Walmart |
| What was Netflix's revenue in fiscal 2021? *then* And in 2022? | The second question was completed from the first |
| What was Tesla's revenue in fiscal 2022? | Tesla is in neither source, and the answer says so instead of guessing |

Under each answer, **Inspect pipeline** opens every step behind it: the probability of each source, the SQL and failed
attempts, each passage found and where Jev moved it, and the time and tokens each step took.

## What the marks mean

| | |
|---|---|
| Dotted underline | This figure was found in the query's result or on a cited page. Point at it to see where |
| Red | This figure was not found in the sources. Check it |
| **New query** | The model wrote the SQL for this question |
| **Verified** | Someone approved this SQL for this question before, with a thumbs-up |

## Your own data

1. **Data sources → Databases → Add database.** Use a login that can only read; *How to create a read-only login* on that
   page has the SQL. A login that can change anything is refused. For a database on the same computer as StateSync, the
   host is `host.docker.internal`.
2. **Data sources → Documents.** Make a folder and add PDF, text or Markdown files, up to 20 MB each.
3. **Workspaces → New workspace.** Choose the database, then the folders under **Documents**.
4. **Knowledge → Draft with AI.** A model writes a note for each table and column. Correct them, then approve: only
   approved notes are used. Add the terms your business uses, such as "active customer".
5. **Ask**, and give correct database answers a thumbs-up.

Notes matter more than anything else here. A column called `amt_2` is a guess for a model and for a new colleague alike.

## Later

| | |
|---|---|
| New rows in the database | Used at once. The summary of what the tables hold is at most ten minutes old |
| New tables or columns | Noticed within ten minutes. Draft and approve their notes under **Knowledge** |
| Starting empty, without the demo | See the top of [`docker-compose.yml`](../docker-compose.yml) |
| Stopping | `docker compose down`. With `-v` it also deletes all workspaces, documents and conversations |
