# Evaluation

40 questions about the demo data, asked through the running app and scored by code ([score.py](score.py)), with no
model judging another model. Every expected answer was read from the SEC figures in the database or from the filing
page named in [questions.json](questions.json).

```bash
python3 evals/run.py --workspace <id>
```

About three minutes and a few cents of model use.

| | Answers right | Right source shown | Route right | Median wait |
|---|---|---|---|---|
| Before the rebuild | 37 / 40 | 18 / 21 | 39 / 40 | 8.6 s |

**How much to trust it.** One question is 2.5 points, so this catches a broken change, not a small improvement. The
models are not deterministic and the wait depends on the model host: the same system took 20 to 40 seconds on other
days. Answers from the run above are in [results/](results/).
