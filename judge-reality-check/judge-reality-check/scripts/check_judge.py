#!/usr/bin/env python3
"""Check whether an LLM judge can be trusted, using PASS/FAIL labels made by a person.

  check_judge.py check --labels human.csv --judge judge.json [--labels-before first_pass.csv] [--ledger ledger.json]
  check_judge.py spend --ledger ledger.json --cases human.csv --reason "tuned prompt v2"

Files: CSV with an id column and one column per criterion (PASS/FAIL, PASA/FALLA, P/F, 1/0, true/false),
or JSON: a list of cases, or an object holding one, where each case has an id and, per criterion, a verdict
or an object with one ("verdict", "veredicto", "label", "result").
No dependencies, no model calls, no network. Python 3.9+.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import sys
from datetime import date
from pathlib import Path

PASS_WORDS = {"PASS", "PASA", "P", "1", "TRUE", "YES", "OK", "GOOD"}
FAIL_WORDS = {"FAIL", "FALLA", "F", "0", "FALSE", "NO", "BAD"}
VERDICT_KEYS = ("verdict", "veredicto", "label", "result")
MIN_CASES = 10       # real failures (and real passes) needed before a rate means anything
MIN_TO_REJECT = 5    # one or two cases are not enough to condemn a judge either
TARGET = 0.90        # share of each that the judge must get right
FLOOR = 0.70         # the 95 % interval must stay above this


class InputError(Exception):
    pass


def norm(value) -> str | None:
    if isinstance(value, dict):
        value = next((value[k] for k in VERDICT_KEYS if k in value), None)
    if value is None or isinstance(value, (list, dict)):
        return None
    word = str(value).strip().upper()
    return "PASS" if word in PASS_WORDS else "FAIL" if word in FAIL_WORDS else None


def load(path: Path, id_col: str) -> dict[str, dict]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise InputError(f"{path.name} is not valid JSON: {e}")
        if isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict) and id_col in v[0]), None)
        if not isinstance(data, list):
            raise InputError(f"{path.name}: no list of cases with an '{id_col}' field")
        rows = data
    else:
        first = text.splitlines()[0] if text.strip() else ""
        sep = ";" if first.count(";") > first.count(",") else ","
        rows = list(csv.DictReader(io.StringIO(text), delimiter=sep))
    out: dict[str, dict] = {}
    for n, row in enumerate(rows, 1):
        cid = str(row.get(id_col) or "").strip() if isinstance(row, dict) else ""
        if not cid:
            raise InputError(f"{path.name}: row {n} has no '{id_col}' (use --id to name the column)")
        if cid in out:
            raise InputError(f"{path.name}: case {cid} appears twice; keep one row per case")
        out[cid] = row
    if not out:
        raise InputError(f"{path.name} has no cases")
    return out


def find_criteria(labels: dict, judge: dict) -> list[str]:
    """Columns holding verdicts in both files. A column with any other text (question, notes) is left out."""
    def verdict_cols(rows: dict) -> list[str]:
        cols = list(dict.fromkeys(k for r in rows.values() for k in r))
        ok = []
        for c in cols:
            vals = [r.get(c) for r in rows.values() if r.get(c) not in (None, "")]
            if vals and all(norm(v) for v in vals):
                ok.append(c)
        return ok
    in_judge = set(verdict_cols(judge))
    return [c for c in verdict_cols(labels) if c in in_judge]


def wilson(k: int, n: int) -> tuple[float, float]:
    if not n:
        return 0.0, 1.0
    z, p = 1.96, k / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    d = 1 + z * z / n
    return max(0.0, (mid - half) / d), min(1.0, (mid + half) / d)


def stats(pairs: list[tuple[str, str]]) -> dict:
    """pairs = (human, judge)."""
    n = len(pairs)
    fails = sum(h == "FAIL" for h, _ in pairs)
    caught = sum(h == j == "FAIL" for h, j in pairs)
    passes = n - fails
    cleared = sum(h == j == "PASS" for h, j in pairs)
    return {
        "n": n, "agree": caught + cleared, "human_fails": fails, "caught": caught, "missed": fails - caught,
        "human_passes": passes, "cleared": cleared, "false_alarms": passes - cleared,
        "caught_ci": wilson(caught, fails), "cleared_ci": wilson(cleared, passes),
        "lazy_agree": max(fails, passes),
    }


def verdict(s: dict) -> tuple[str, str]:
    """The rule is fixed here so nobody picks the threshold after seeing the numbers."""
    problems = []
    for name, k, n, ci in (("real failures", s["caught"], s["human_fails"], s["caught_ci"]),
                           ("good answers", s["cleared"], s["human_passes"], s["cleared_ci"])):
        # Enough evidence of a bad judge can come before enough evidence of a good one.
        if n >= MIN_TO_REJECT and ci[1] < TARGET:
            problems.append(f"gets only {k} of {n} {name} right")
    if problems:
        return "DO NOT USE", "; ".join(problems)
    short = [f"{MIN_CASES - n} more {name}" for name, n in
             (("cases that a person marked FAIL", s["human_fails"]), ("cases that a person marked PASS", s["human_passes"])) if n < MIN_CASES]
    if short:
        return "NOT PROVEN", "needs " + " and ".join(short)
    if min(s["caught"] / s["human_fails"], s["cleared"] / s["human_passes"]) >= TARGET and min(s["caught_ci"][0], s["cleared_ci"][0]) >= FLOOR:
        return "RELIABLE", f"at least {TARGET:.0%} right on both failures and passes"
    return "DOUBTFUL", f"below {TARGET:.0%} on failures or passes, or too few cases to be sure"


def pct(k: int, n: int) -> str:
    return f"{k}/{n} ({k / n:.0%})" if n else "none"


def read_ledger(path: Path | None) -> dict:
    if path and path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise InputError(f"cannot read ledger {path}: {e}")
        if not isinstance(data, dict):
            raise InputError(f"{path} is not a ledger")
        return {"spent": data.get("spent", {}), "none_spent": data.get("none_spent", ""), "checks": data.get("checks", [])}
    return {"spent": {}, "none_spent": "", "checks": []}


def write_ledger(path: Path, ledger: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def case_pairs(ids, labels, judge, criteria):
    """A case passes when every criterion passes. Only cases labelled in full by both sides count."""
    out = []
    for i in ids:
        h = [norm(labels[i].get(c)) for c in criteria]
        j = [norm(judge[i].get(c)) for c in criteria]
        if all(h) and all(j):
            out.append(("FAIL" if "FAIL" in h else "PASS", "FAIL" if "FAIL" in j else "PASS"))
    return out


def cell_pairs(ids, labels, judge, c):
    return [(h, j) for i in ids if (h := norm(labels[i].get(c))) and (j := norm(judge[i].get(c)))]


def block(ids, labels, judge, criteria) -> dict:
    per = {c: stats(cell_pairs(ids, labels, judge, c)) for c in criteria}
    cells = stats([p for c in criteria for p in cell_pairs(ids, labels, judge, c)])
    return {"cases": stats(case_pairs(ids, labels, judge, criteria)), "cells": cells, "criteria": per}


def label_drift(before, labels, judge, criteria) -> dict:
    changes, b_ok, a_ok, n = [], 0, 0, 0
    for i in labels:
        if i not in before or i not in judge:
            continue
        for c in criteria:
            b, a, j = norm(before[i].get(c)), norm(labels[i].get(c)), norm(judge[i].get(c))
            if not (b and a and j):
                continue
            n += 1
            b_ok += b == j
            a_ok += a == j
            if a != b:
                changes.append({"id": i, "criterion": c, "before": b, "after": a, "toward_judge": a == j})
    return {"n": n, "agree_before": b_ok, "agree_after": a_ok, "changes": changes}


def print_block(b: dict, with_verdict: bool) -> None:
    rows = [("WHOLE CASE", b["cases"])] + list(b["criteria"].items())
    w = max(len(r[0]) for r in rows) + 2
    print(f"  {'':<{w}}{'agreement':<16}{'failures caught':<18}{'false alarms':<15}" + ("verdict" if with_verdict else ""))
    for name, s in rows:
        line = f"  {name:<{w}}{pct(s['agree'], s['n']):<16}{pct(s['caught'], s['human_fails']):<18}{pct(s['false_alarms'], s['human_passes']):<15}"
        print(line + (f"{verdict(s)[0]}: {verdict(s)[1]}" if with_verdict else ""))
    c = b["cells"]
    if c["n"]:
        print(f"\n  All criteria together: {pct(c['agree'], c['n'])} agreement. "
              f"A judge that always gives the same answer would get {pct(c['lazy_agree'], c['n'])}.")
        if c["agree"] <= c["lazy_agree"]:
            print("  WARNING: this agreement is no better than not judging at all. Do not quote it as proof.")


def cmd_check(a) -> int:
    labels, judge = load(a.labels, a.id), load(a.judge, a.id)
    criteria = a.criteria or find_criteria(labels, judge)
    if not criteria:
        raise InputError("no shared PASS/FAIL columns; name them with --criteria")
    for c in criteria:
        for name, rows in ((a.labels.name, labels), (a.judge.name, judge)):
            bad = [i for i, r in rows.items() if r.get(c) not in (None, "") and not norm(r.get(c))]
            if bad:
                raise InputError(f"{name}: '{c}' is not PASS or FAIL in {', '.join(bad[:5])}")
            if not any(c in r for r in rows.values()):
                raise InputError(f"{name} has no '{c}' column")
    dropped = []
    if not a.criteria:  # a typo must not make a criterion disappear without a word
        for c in dict.fromkeys(k for r in labels.values() for k in r):
            vals = [r.get(c) for rows in (labels, judge) for r in rows.values() if r.get(c) not in (None, "")]
            if c not in criteria and c != a.id and any(c in r for r in judge.values()) and any(norm(v) for v in vals):
                dropped.append((c, next(v for v in vals if not norm(v)) if not all(norm(v) for v in vals) else ""))
    shared = [i for i in labels if i in judge]
    if not shared:
        raise InputError("the two files have no case ids in common")

    ledger = read_ledger(a.ledger)
    spent = [i for i in shared if i in ledger["spent"]]
    known = bool(ledger["spent"] or ledger["none_spent"])  # an empty ledger says nothing about these cases
    clean = [i for i in shared if i not in ledger["spent"]] if known else []
    digest = hashlib.sha256(a.judge.read_bytes()).hexdigest()[:12]
    earlier = {c["judge"] for c in ledger["checks"] if set(c["cases"]) & set(clean)} - {digest}

    result = {"criteria": criteria, "cases": len(shared), "clean": len(clean), "spent": len(spent), "provenance_known": known,
              "earlier_judges_on_clean_cases": len(earlier)}
    print(f"{len(shared)} cases, {len(criteria)} criteria: {', '.join(criteria)}")
    for c, v in dropped:
        print(f"  WARNING: column '{c}' left out, {'it holds ' + repr(v) + ', which is not PASS or FAIL' if v else 'one of the files has no labels for it'}.")
    for name, only in (("person", [i for i in judge if i not in labels]), ("judge", [i for i in labels if i not in judge])):
        if only:
            print(f"  Not counted, no {name} label: {', '.join(only)}")

    if not known:
        print("\nWHERE THESE CASES COME FROM: UNKNOWN. No ledger says whether they were used to tune the judge, so read this as an upper limit.")
        result["all"] = block(shared, labels, judge, criteria)
        print_block(result["all"], True)
        main = result["all"]
    else:
        main = None
        if clean:
            print(f"\nCLEAN CASES: {len(clean)}. Never used to tune the judge. This is the result to quote.")
            if earlier:
                print(f"  WARNING: {len(earlier)} other set(s) of verdicts were already measured on them. If you kept the best judge, they are no longer clean.")
            main = result["clean_cases"] = block(clean, labels, judge, criteria)
            print_block(main, True)
        if spent:
            print(f"\nSPENT CASES: {len(spent)}. Used to tune the judge, so a high score here is expected and proves nothing.")
            result["spent_cases"] = block(spent, labels, judge, criteria)
            print_block(result["spent_cases"], False)

    if a.labels_before:
        d = result["label_drift"] = label_drift(load(a.labels_before, a.id), labels, judge, criteria)
        toward = [c for c in d["changes"] if c["toward_judge"]]
        print(f"\nLABELS CHANGED SINCE THE FIRST PASS: {len(d['changes'])}, of which {len(toward)} now match the judge.")
        if d["n"]:
            print(f"  Agreement with the first labels: {pct(d['agree_before'], d['n'])}. With the current ones: {pct(d['agree_after'], d['n'])}.")
        for c in d["changes"][:15]:
            print(f"    {c['id']} · {c['criterion']}: {c['before']} -> {c['after']}{' (now matches the judge)' if c['toward_judge'] else ''}")
        if len(d["changes"]) > 15:
            print(f"    ... and {len(d['changes']) - 15} more (use --json for the full list)")
        if d["agree_after"] > d["agree_before"]:
            print("  A changed label can be a real correction, but both numbers use the same judge: this gain comes from the labels. Quote both.")

    print("\nDISAGREEMENTS")
    dis = [(i, c, h, j) for i in shared for c in criteria
           if (h := norm(labels[i].get(c))) and (j := norm(judge[i].get(c))) and h != j]
    for i, c, h, j in sorted(dis, key=lambda x: x[2] != "FAIL"):
        print(f"  {'MISSED FAILURE' if h == 'FAIL' else 'false alarm   '}  {i} · {c}")
    if not dis:
        print("  none")
    result["disagreements"] = [{"id": i, "criterion": c, "person": h, "judge": j} for i, c, h, j in dis]

    if main is None:
        final, why = "NOT PROVEN", "every case was used to tune the judge; label new ones"
    else:
        final, why = verdict(main["cases"])
        if final == "RELIABLE" and not known:
            final, why = "NOT PROVEN", "the numbers are good, but nothing shows these cases were not used to tune the judge"
        elif final == "RELIABLE" and earlier:
            final, why = "NOT PROVEN", "the numbers are good, but other verdicts were already measured on these cases"
    result["verdict"], result["why"] = final, why
    print(f"\nVERDICT: {final}. {why[0].upper() + why[1:]}.")

    if known and not a.no_log:
        entry = {"date": date.today().isoformat(), "judge": digest, "file": a.judge.name, "cases": shared, "verdict": final}
        if not any(c["judge"] == digest and set(c["cases"]) == set(shared) for c in ledger["checks"]):
            ledger["checks"].append(entry)
            write_ledger(a.ledger, ledger)
    if a.json:
        a.json.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if a.gate and final != "RELIABLE" else 0


def cmd_spend(a) -> int:
    ledger = read_ledger(a.ledger)
    if a.none:
        ledger["none_spent"] = f"{date.today().isoformat()}: {a.reason}"
        write_ledger(a.ledger, ledger)
        print("Recorded: no case has been used to tune the judge.")
        return 0
    ids = list(load(a.cases, a.id)) if a.cases else a.ids
    new = [i for i in ids if i not in ledger["spent"]]
    for i in new:
        ledger["spent"][i] = {"date": date.today().isoformat(), "reason": a.reason}
    write_ledger(a.ledger, ledger)
    print(f"{len(new)} cases marked as spent, {len(ids) - len(new)} already were. Total spent: {len(ledger['spent'])}.")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="compare the judge with a person's labels")
    c.add_argument("--labels", type=Path, required=True, help="the person's labels (current version)")
    c.add_argument("--judge", type=Path, required=True, help="the judge's verdicts on the same answers")
    c.add_argument("--labels-before", type=Path, help="the person's labels before seeing the judge")
    c.add_argument("--ledger", type=Path, help="JSON file recording which cases were used to tune the judge")
    c.add_argument("--criteria", nargs="+", help="columns to compare (default: every PASS/FAIL column in both files)")
    c.add_argument("--id", default="id", help="name of the case id column")
    c.add_argument("--json", type=Path, help="also write the result here")
    c.add_argument("--gate", action="store_true", help="exit 1 unless the verdict is RELIABLE (for CI)")
    c.add_argument("--no-log", action="store_true", help="do not record this check in the ledger")
    c.set_defaults(fn=cmd_check)
    s = sub.add_parser("spend", help="record cases used to tune the judge")
    s.add_argument("--ledger", type=Path, required=True)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--cases", type=Path, help="file whose cases were used")
    g.add_argument("--ids", nargs="+")
    g.add_argument("--none", action="store_true", help="state that the judge was never tuned on any case")
    s.add_argument("--reason", required=True)
    s.add_argument("--id", default="id")
    s.set_defaults(fn=cmd_spend)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
