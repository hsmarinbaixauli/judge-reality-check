import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "judge-reality-check"
sys.path.insert(0, str(SKILL / "scripts"))
import check_judge as cj  # noqa: E402

TEFRA = SKILL / "examples" / "tefra"


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cj.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def csv(self, name, values, prefix="c"):
        p = self.d / name
        p.write_text("id,ok\n" + "".join(f"{prefix}{i},{v}\n" for i, v in enumerate(values)))
        return p

    def check(self, human, judge, *extra):
        out = self.d / "r.json"
        code, text, err = self.run_cli("check", "--labels", human, "--judge", judge, "--json", out, *extra)
        return code, json.loads(out.read_text()) if out.exists() else None, text + err

    def clean_ledger(self):
        led = self.d / "led.json"
        self.run_cli("spend", "--ledger", led, "--none", "--reason", "never tuned")
        return led


class Verdicts(Base):
    def test_reliable_needs_known_origin(self):
        v = ["PASS"] * 20 + ["FAIL"] * 20
        h, j = self.csv("h.csv", v), self.csv("j.csv", v)
        self.assertEqual(self.check(h, j)[1]["verdict"], "NOT PROVEN")
        code, r, _ = self.check(h, j, "--ledger", self.clean_ledger(), "--gate")
        self.assertEqual((code, r["verdict"]), (0, "RELIABLE"))

    def test_always_pass_judge_is_rejected(self):
        h, j = self.csv("h.csv", ["PASS"] * 90 + ["FAIL"] * 10), self.csv("j.csv", ["PASS"] * 100)
        code, r, text = self.check(h, j, "--ledger", self.clean_ledger(), "--gate")
        self.assertEqual((code, r["verdict"]), (1, "DO NOT USE"))
        self.assertIn("no better than not judging", text)

    def test_one_miss_is_not_enough_to_condemn(self):
        self.assertEqual(cj.verdict(cj.stats([("FAIL", "PASS")] + [("PASS", "PASS")] * 20))[0], "NOT PROVEN")

    def test_doubtful(self):
        pairs = [("FAIL", "FAIL")] * 17 + [("FAIL", "PASS")] * 3 + [("PASS", "PASS")] * 20
        self.assertEqual(cj.verdict(cj.stats(pairs))[0], "DOUBTFUL")

    def test_wilson_known_value(self):
        lo, hi = cj.wilson(8, 10)
        self.assertAlmostEqual(lo, 0.490, places=3)
        self.assertAlmostEqual(hi, 0.943, places=3)


class Ledger(Base):
    def test_spent_and_clean_are_separated(self):
        v = ["PASS", "FAIL"] * 10
        h, j, led = self.csv("h.csv", v), self.csv("j.csv", v), self.d / "led.json"
        self.run_cli("spend", "--ledger", led, "--ids", "c0", "c1", "--reason", "x")
        r = self.check(h, j, "--ledger", led)[1]
        self.assertEqual((r["clean"], r["spent"]), (18, 2))

    def test_check_does_not_turn_unknown_into_clean(self):
        v = ["PASS", "FAIL"] * 20
        h, j, led = self.csv("h.csv", v), self.csv("j.csv", v), self.d / "led.json"
        for _ in range(2):
            self.assertFalse(self.check(h, j, "--ledger", led)[1]["provenance_known"])

    def test_second_judge_on_clean_cases_warns(self):
        v = ["PASS", "FAIL"] * 20
        led, h = self.clean_ledger(), self.csv("h.csv", v)
        self.check(h, self.csv("j1.csv", ["FAIL"] + v[1:]), "--ledger", led)
        j2 = self.csv("j2.csv", v)
        for _ in range(2):  # repeating the same check must not change the answer
            r = self.check(h, j2, "--ledger", led)[1]
            self.assertEqual((r["earlier_judges_on_clean_cases"], r["verdict"]), (1, "NOT PROVEN"))


class Inputs(Base):
    def test_formats(self):
        h = self.d / "h.csv"
        h.write_text("\ufeffid;tono;nota\na;PASA;bien\nb;f;mal\n", encoding="utf-8")
        j = self.d / "j.json"
        j.write_text(json.dumps({"model": "x", "casos": [{"id": "a", "tono": {"veredicto": "PASA"}}, {"id": "b", "tono": False}]}))
        r = self.check(h, j)[1]
        self.assertEqual((r["criteria"], r["disagreements"]), (["tono"], []))

    def test_errors_are_clear(self):
        good = self.csv("h.csv", ["PASS"])
        dup = self.d / "dup.csv"
        dup.write_text("id,ok\na,PASS\na,FAIL\n")
        bad = self.d / "bad.json"
        bad.write_text("{")
        for judge, msg in ((dup, "twice"), (bad, "not valid JSON"), (self.d / "no.csv", "cannot read"),
                           (self.csv("o.csv", ["PASS"], "z"), "no case ids in common")):
            code, _, text = self.check(good, judge)
            self.assertEqual(code, 2)
            self.assertIn(msg, text)

    def test_typo_in_named_criterion_is_an_error(self):
        code, _, text = self.check(self.csv("h.csv", ["PASS", "PAS"]), self.csv("j.csv", ["PASS", "PASS"]), "--criteria", "ok")
        self.assertEqual(code, 2)
        self.assertIn("c1", text)


    def test_typo_without_naming_criteria_warns(self):
        h, j = self.d / "h.csv", self.d / "j.csv"
        h.write_text("id,ok,tone\na,PASS,PAS\nb,FAIL,PASS\n")
        j.write_text("id,ok,tone\na,PASS,PASS\nb,FAIL,PASS\n")
        self.assertIn("'tone' left out, it holds 'PAS'", self.check(h, j)[2])


class RealData(Base):
    def test_tefra(self):
        led = self.d / "led.json"
        self.run_cli("spend", "--ledger", led, "--cases", TEFRA / "tuning_labels_final.csv", "--reason", "tuning")
        r = self.check(TEFRA / "new_labels.csv", TEFRA / "new_judge.csv", "--ledger", led)[1]
        c = r["clean_cases"]
        self.assertEqual((c["cells"]["agree"], c["cells"]["n"], c["cells"]["lazy_agree"]), (92, 98, 96))
        self.assertEqual((c["cases"]["caught"], c["cases"]["human_fails"], r["verdict"]), (1, 2, "NOT PROVEN"))
        d = self.check(TEFRA / "tuning_labels_final.csv", TEFRA / "tuning_judge.csv", "--ledger", led,
                       "--labels-before", TEFRA / "tuning_labels_first.csv")[1]
        self.assertEqual(d["clean"], 0)
        self.assertEqual((d["label_drift"]["agree_before"], d["label_drift"]["agree_after"]), (168, 209))


if __name__ == "__main__":
    unittest.main()
