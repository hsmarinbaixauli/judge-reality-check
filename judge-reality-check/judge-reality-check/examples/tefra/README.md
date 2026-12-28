# Real data: Tefra

Labels and verdicts from [tefra-asistente-demo](https://github.com/hsmarinbaixauli/tefra-asistente-demo), an AI shopping assistant for a fictional winery. Only the case id and the PASS/FAIL values are kept.

- `tuning_*`: 30 cases used to tune the judge. `tuning_labels_first.csv` is the first pass; `tuning_labels_final.csv`, the labels after the reviews.
- `new_*`: 14 new cases, labelled blind, with the judge frozen.

From this folder:

```bash
python ../../scripts/check_judge.py spend --ledger ledger.json --cases tuning_labels_final.csv --reason "tuned the judge"
python ../../scripts/check_judge.py check --ledger ledger.json --labels new_labels.csv --judge new_judge.csv
python ../../scripts/check_judge.py check --ledger ledger.json --labels tuning_labels_final.csv --judge tuning_judge.csv --labels-before tuning_labels_first.csv
```
