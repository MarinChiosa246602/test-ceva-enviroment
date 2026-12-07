# CEVA ticket helper: the code

> **In this repository.** In the handover package this page is `code\README.md`. Here the code folder is the top folder of the repository, and the other handover documents are next to this file.

This folder holds the code of the ticket helper we built for the Account Support team. For each ticket, the helper reads the first email and proposes five TOPdesk fields (Category, Subcategory, Call Type, Operator Group, Supplier). It also checks the email against the bol template, lists earlier tickets about the same product, and can draft the first message to the warehouse colleague. That draft is a prototype and stays off unless you ask for it.

A model proposes, an agent confirms. The helper never sends an email. Towards TOPdesk it only reads (GET requests), so it writes nothing into TOPdesk.

This page is the short version; the full run guide is [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md).

## What is where

The helper is a single Python package, `ceva_helper`, in `src\ceva_helper\`. `uv sync` installs it together with the packages it needs, and makes the 13 commands below.

```
code\
  README.md                     this page
  pyproject.toml                the project: Python 3.12, exact package versions, the 13 commands,
                                test and lint settings
  uv.lock                       the exact version of every package; uv sync installs these
  .python-version               3.12
  .gitignore                    keeps data, trained models and caches out of git
  src\ceva_helper\              the helper itself
    draft.py                    the draft message to the warehouse colleague (prototype)
    core\                       the engine: everything a proposal depends on
      pipeline.py               clean the email, read the form lines, propose the fields,
                                template check, product history
      settings.py               where the data folder and Ollama are (environment variables)
      registry.yaml             the bol templates and label spellings (from your guidelines)
      rules\learned_rules.json  the learned rules, so the read-only test runs without a data folder
    lists\                      your two lists
      supplier_names.py         finds your supplier list and looks up supplier number -> TOPdesk name
      suppliers.py              your supplier list as a dictionary (filled with ceva-import-suppliers;
                                your data once filled, keep it on your own machines)
      warehouses.py             your warehouse list (compound name, city, site name), looked at first
                                for the Operator Group; add a row here; ceva-warehouse checks a spelling
    fields\                     Category and Subcategory from the two models
      field_model.py            the trained models, checked against the rules
      ensemble.py               the meaning model (bge-m3 in Ollama) and the average with the words model
      words_toolkit.py          the words toolkit: TF-IDF word scores + calibrated logistic regression
                                (used as a library; do not run it directly, see below)
    commands\                   one file per command
      check_setup.py            ceva-check-setup: a short fingerprint of the set-up, to compare machines
      make_made_up_data.py      ceva-made-up-data: made-up data in the shape of your export
      build.py                  ceva-build: the simulated TOPdesk and the rules, learned from an export
      train.py                  ceva-train: trains the two models and scores them on unseen tickets
      export_rules.py           ceva-export-rules: writes core\rules\learned_rules.json (no ticket text)
      import_suppliers.py       ceva-import-suppliers: fills lists\suppliers.py from your list file
      measure_speed.py          ceva-measure-speed: times each step on made-up emails
    topdesk\                    the only code that talks to TOPdesk (GET only) or fakes it
      readonly_test.py          ceva-topdesk-test: the read-only test on a TOPdesk test environment
      fake_server.py            ceva-fake-topdesk: a made-up TOPdesk on 127.0.0.1, to practise
    apps\                       the two pages (on 127.0.0.1)
      launch.py                 starts the pages with the safe Streamlit options built in
      agent_card.py             ceva-app: the agent card on the simulated TOPdesk
      topdesk_page.py           ceva-topdesk-page: the read-only test as a page, one ticket at a time
  tests\                        the tests; they use made-up data only
  notebook\
    Pipeline_walkthrough.ipynb  the helper step by step, on made-up emails
```

## The 13 commands

You run each one in PowerShell, in this folder (or a folder inside it), as `uv run <command>`, for example `uv run ceva-build`. Adding `--help` shows its options; `--help` starts nothing. The tree above names each command next to its file, and the twelfth, `ceva-warehouse "<text>"`, is in `lists\warehouses.py`. The thirteenth, `ceva-monitor`, is in `commands\monitor.py` (see [4_Monitoring.md](4_Monitoring.md)). Section 1 of [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#1-the-commands-in-one-table) has all 13 in one table, with what each one does.

If your IT blocks the `ceva-*.exe` files in `.venv\Scripts`, every command also runs as `uv run python -m <module>`, for example `uv run python -m ceva_helper.commands.build`. You find the module of each command in `[project.scripts]` of `pyproject.toml` and in that table. For the two pages the forms are `uv run python -m ceva_helper.apps.launch app` and `uv run python -m ceva_helper.apps.launch topdesk-page`.

Before you run `uv sync` again, close the pages and the fake TOPdesk, because Windows does not let uv replace a command file that is running. For the same reason, do not change `pyproject.toml` while a page or command runs. If an install did stop with `Access is denied`, close them and run `uv sync --locked --reinstall-package ceva-ticket-helper`.

## Try it with made-up data (6 commands)

You need uv, which finds or installs Python 3.12. Run these in PowerShell, in this folder. None of this uses your data: the command invents every ticket, name and number.

```powershell
uv sync --locked
uv run ceva-made-up-data
$env:CEVA_DATA_DIR = "$PWD\made_up_data"
uv run ceva-build
uv run ceva-train --words-only
uv run ceva-app
```

What each line does:

1. Installs the helper and the exact packages from uv.lock into `.venv`, and makes the commands.
2. Writes 2,000 made-up tickets to `made_up_data\` (in .gitignore).
3. Tells the helper where the data is (only for this PowerShell window).
4. Builds the simulated TOPdesk and the rules, and prints the scores of the rules.
5. Trains the words model and prints the scores. Without `--words-only` it also trains the meaning model, which needs Ollama on this machine with bge-m3.
6. Starts the agent card, on this machine only. `ceva-app` starts Streamlit with `--server.address 127.0.0.1 --browser.gatherUsageStats false --server.headless true` built in. When PowerShell shows `URL: http://127.0.0.1:8501`, open that address in your browser, and stop it with Ctrl+C when you are done. If port 8501 is in use, Streamlit takes the next free port; then open the address it shows after `URL:`.

The numbers these steps print are made-up results. They say nothing about real tickets.

## Checks

To check the code and the set-up:

```powershell
uv run pytest -q                             # all tests, made-up data only
uv run ruff check .                          # code checks
uv run ruff format --check .                 # code layout
uv run ceva-topdesk-test --dry-run --no-id   # the read-only test on the made-up TOPdesk
uv run ceva-check-setup                      # the set-up fingerprint
```

The walkthrough notebook needs some extra tools. Install them with `uv sync --locked --group notebook`, then open the notebook with `uv run --group notebook jupyter lab notebook\Pipeline_walkthrough.ipynb`. It comes without outputs, so run it to see them.

## The words toolkit is a library

The helper imports `src\ceva_helper\fields\words_toolkit.py` for the training and prediction functions. The file also has commands of its own (check, train, audit, labels, apply), but they are not part of this handover. They expect a data file that is not in this package, and they write files with ticket text into the folder you run them from. So do not run `words_toolkit.py` directly.

## Who wrote it

We are a student team and wrote this code for the project. It comes as it is, and we will not maintain it after mid-January 2027. The terms for using and changing it still have to be agreed (see the start page, [README.md](README.md)). The packages keep their own licences, which are listed in [2_Environment_and_requirements.md](2_Environment_and_requirements.md).

## The other documents

You find them all next to this file:

- [1_How_the_helper_works.md](1_How_the_helper_works.md): the steps of the helper, from email to proposal
- [2_Environment_and_requirements.md](2_Environment_and_requirements.md): Python, packages, Ollama, the laptop
- [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md): the run guide: made-up data, the TOPdesk test environment (read-only), the supplier and warehouse lists, your own export
