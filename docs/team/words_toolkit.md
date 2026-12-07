# Marin's pre-fill toolkit (`words_toolkit.py`, earlier `ssa_all.py`)

By Marin Chiosa. A text model that proposes the TOPdesk Category and Subcategory from the first email of a ticket:
TF-IDF word scores + calibrated logistic regression, one model for the Category and one per Category for the
Subcategory, with a threshold so that at least 97% of what it fills in is right on a validation slice.
The file is now `src/ceva_helper/fields/words_toolkit.py`. The helper uses its functions through
`src/ceva_helper/fields/field_model.py` ("B with C", see [helper_results.md](helper_results.md)).

In this repository the file only had style changes for the repository checks (imports at the top, docstrings,
one statement per line), plus new wording in its help text and messages. Its behaviour is the same: the same
scores on the same tickets.

## Commands (run them from a folder inside the data folder, never in the repository)

The commands write files with ticket text into the folder you run them from. So go to a folder inside the data
folder first, for example the folder that holds `data+mail.parquet`, and name the repository with `--project`:

```powershell
cd "<the folder of the data file>"
uv run --project "<path to the repository>" python -m ceva_helper.fields.words_toolkit check --data data+mail.parquet
```

All commands, where `<run>` stands for `uv run --project "<path to the repository>" python -m
ceva_helper.fields.words_toolkit` and each one also takes `--data <file>` as above:

```text
<run> check               # leak check: real EANs or email addresses left in the ticket text
<run> train               # extract fields, train, pick thresholds on validation, report on test
<run> train --groups      # the same, with confusable subcategory pairs as one suggestion
<run> audit               # per-subcategory table (after train)
<run> labels              # tickets where the model and the saved label differ -> label_review.csv
<run> apply               # apply the domain lead's decisions -> data_mail_fixed.parquet
<run> all                 # check + train + audit + train --groups + audit --groups + labels
```

Options: `--data <file>` (default `data_mail.parquet`; our cleaned table is `data+mail.parquet` in data folder
09) and `--review <csv>` for `apply`. The handover package for CEVA does not use these commands.

## Keep these local, never in git

- `label_review.csv` holds ticket text and Call Numbers. Anonymise it before it goes to anyone.
- `prefill_predictions*.pkl` holds Call Numbers.
- `prefill_models*.joblib` is learned from ticket words.

The repository's `.gitignore` blocks `*.csv`, `*.pkl`, `*.parquet` and `*.joblib`, and
`tools/check_client_data.py` stops these file types in a commit.
