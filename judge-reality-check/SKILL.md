---
name: judge-reality-check
description: Check whether an LLM judge (LLM-as-a-judge, autograder) can be trusted, by comparing its PASS/FAIL verdicts with labels made by a person. Finds the ways a good-looking agreement number misleads - cases already used to tune the judge, almost no real failures in the sample, labels changed after seeing the judge. Use it whenever someone wants to calibrate or validate a judge, asks if "94% agreement" is good, shares human labels next to judge verdicts, or is about to report, publish or gate a release on judge scores, even if they never say "calibration".
---

# Judge reality check

A judge with 94% agreement can be useless. If people marked 96 of 98 answers PASS, a judge that always says PASS scores 98%. This skill answers a narrower and more useful question: **does this judge catch real failures, on cases it has never been tuned on?**

The numbers come from `scripts/check_judge.py` (Python 3.9+, no dependencies, no model calls, nothing leaves the machine). Don't work them out by hand, and don't move its thresholds after seeing a result: a rule chosen afterwards proves nothing.

## 1. Find out where the cases come from

You need two files about the **same answers**:

- **A person's labels**: CSV or JSON, one row per case, an id, one PASS/FAIL column per criterion.
- **The judge's verdicts**: the same shape. JSON where each criterion holds an object with a `verdict` also works.

PASS/FAIL, PASA/FALLA, P/F, 1/0 and true/false are all understood. For scores from 1 to 5, ask the person which scores count as a pass; don't pick the cut-off yourself, because it changes the result.

Then ask these two things, unless the files or the conversation already answer them. The script can't see them:

1. **Which cases were used to improve the judge?** Rewriting the prompt or rubric after reading a disagreement counts. So does using a case as an example in the prompt.
2. **Were any labels changed after seeing the judge's answer?** If so, ask for the first version too.

If nobody knows, carry on. The script reports the origin as unknown and won't call the judge reliable.

## 2. Record the spent cases

```bash
python scripts/check_judge.py spend --ledger judge_ledger.json --cases tuning_labels.csv --reason "rewrote criterion 4"
```

Use `--ids G01 G07` for a few cases, or `--none` if the judge was never tuned. Keep the ledger in the project's repository: it is what stops someone, months later, from measuring on the same cases and calling it a fresh result. Record only what the person confirms.

## 3. Check

```bash
python scripts/check_judge.py check --labels human.csv --judge judge.json \
    --labels-before first_labels.csv --ledger judge_ledger.json
```

`--labels-before` and `--ledger` are optional. Read the list of criteria on the first line: if an unrelated 1/0 column slipped in, name the right ones with `--criteria`. Use `--id` if the id column has another name, `--json out.json` for the full result and `--gate` to fail a CI job unless the verdict is RELIABLE.

## 4. Explain it

Answer in the person's language, in this order:

1. **The verdict and its reason**, in one sentence.
2. **Failures caught**, as a count: "it caught 1 of 2 real failures". With small samples, a percentage alone sounds more certain than it is.
3. **What can't be claimed**, if the person has a number in a README, report or CV that this result doesn't support. Give them wording that is true.
4. **The next step**, only one.

| Verdict | Meaning | Usual next step |
|---|---|---|
| RELIABLE | On clean cases, right on at least 90% of failures and 90% of passes, with enough cases to say so | Use it. Freeze the prompt and the model version |
| DOUBTFUL | Enough cases, results not good enough | Read the missed failures, fix the wording, then measure on new cases |
| NOT PROVEN | Too few failures, or no clean cases. It is **not** a bad mark for the judge | Label new cases, looking for ones likely to fail |
| DO NOT USE | It clearly misses failures or rejects good answers | Rewrite the criterion, or check it with code if a rule can decide it |

Start with the **missed failures**. A false alarm costs someone a second look; a missed failure reaches a user.

## 5. If they fix the judge

As soon as the prompt or rubric changes because of a disagreement, run `spend` on **all the cases they looked at**, not just the one that failed. Then measure on new ones.

To find failures without labelling hundreds of answers, look where they are likely: a weaker model, hard or adversarial questions, complaints from users. Tell the person that a sample built this way measures the judge, not how often the product fails.

Have the person label **before** they see the judge's verdict. Never fill in their labels, even as a draft to confirm: the check would then compare one model with another.

## Limits

- It assumes the person is right. If two people would disagree on a case, the judge can't do better than that.
- One case gives one result per criterion, and those results are related. That is why the verdict uses whole cases and not the total number of cells.
- The thresholds (90%, at least 10 failures and 10 passes, 95% interval above 70%) are a reasonable starting point, not a standard. For medical, legal or financial uses, agree on stricter ones before measuring.

`examples/tefra/` holds real labels and verdicts to try it on.
