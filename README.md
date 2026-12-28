# judge-reality-check

[Español](README.es.md)

**Your LLM judge agrees with you 94% of the time. A judge that always says PASS would get 98%.**

That happened to me. I built an [AI shopping assistant](https://github.com/hsmarinbaixauli/tefra-asistente-demo) and calibrated a judge to grade it. On 14 new cases it matched my labels in 92 of 98 cells. It looked good until I counted the failures: only 2 of the 14 cases had one, and the judge caught 1.

This is an agent skill, plus a plain Python script, that catches that before you publish the number.

```text
CLEAN CASES: 14. Never used to tune the judge. This is the result to quote.
                agreement       failures caught   false alarms
  WHOLE CASE    10/14 (71%)     1/2 (50%)         3/12 (25%)

  All criteria together: 92/98 (94%) agreement. A judge that always gives the same answer would get 96/98 (98%).
  WARNING: this agreement is no better than not judging at all. Do not quote it as proof.

VERDICT: NOT PROVEN. Needs 8 more cases that a person marked FAIL.
```

## What it looks for

| Trap | What it does |
|---|---|
| Measuring on cases you tuned the judge with | Keeps a ledger of spent cases and reports them apart |
| Hardly any real failures in the sample | Counts failures caught, and compares with a judge that always answers the same |
| Labels that drift towards the judge | Compares your first labels with the current ones, against the same judge |
| Trying judges until one scores well | Warns when other verdicts were already measured on the same clean cases |

It ends with one of four verdicts: **RELIABLE**, **DOUBTFUL**, **NOT PROVEN** or **DO NOT USE**. The rule is fixed in the code, so nobody picks it after seeing the result.

## Use it

**As a skill** in Claude Code, Codex, Cursor and others:

```bash
npx skills add hsmarinbaixauli/judge-reality-check
```

Or copy the inner `judge-reality-check/` folder into `~/.claude/skills/`. Then ask: *"Can I trust this judge? My labels are in human.csv and its verdicts in judge.json."*

**On its own** (Python 3.9+, no dependencies, no API key, works offline):

```bash
cd judge-reality-check
python scripts/check_judge.py spend --ledger ledger.json --cases tuning.csv --reason "tuned the prompt"
python scripts/check_judge.py check --ledger ledger.json --labels human.csv --judge judge.json
```

Add `--gate` to fail a CI job unless the judge is reliable. There is real data to try in [`examples/tefra`](judge-reality-check/examples/tefra).

## What it doesn't do

It doesn't run or write the judge, handle 1-5 scores or compare several annotators. For those, see [judge-checker](https://github.com/Boulea7/judge-checker) and Hamel Husain's [evals-skills](https://github.com/hamelsmu/evals-skills). This covers one thing: whether the number you are about to quote means what it seems to.

The thresholds (90%, at least 10 failures and 10 passes) are a reasonable starting point, not a standard.

## Tests

```bash
python -m unittest discover tests
```

Built with Claude. MIT license.
