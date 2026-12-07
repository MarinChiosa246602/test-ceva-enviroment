# How to run it yourself

> **In this repository.** The package's `code` folder is the top folder of the repository: run the commands there, and read `code\src\ceva_helper` as `src\ceva_helper`. Two lines differ from the package. `uv run pytest -q` also runs the tests of our research code and of the repository checks, so it ends with a higher count than 327. And `ceva-check-setup` shows the `uv.lock` code of the repository, not `f7c9bcf08a97`.

This guide takes you from an empty Windows machine to the helper running on made-up data and then, read-only, on your TOPdesk test environment. It works best if you follow it from the top. Each grey block holds one command: paste it into PowerShell, press Enter, and then go on to the next one.

We ran every command of sections 3 to 7 ourselves on 26 Nov 2026, on made-up data, in a fresh copy of the `code` folder, in PowerShell on Windows 11. We did a few things differently from what you will do. Instead of your TOPdesk we used the made-up fake TOPdesk of section 5, and for its login prompt we let a small script type the made-up login. We added the warehouse row of section 6 with a script instead of Notepad, and we checked the clicks of section 5c with Streamlit's own test tool instead of a browser. The uv installer we did not run, because uv was already installed.

Four things to know before you start:

- Run every command in the `code` folder (the one with `pyproject.toml`), unless the text says otherwise.
- Text in `<angle brackets>` is a placeholder. Replace it, brackets included.
- A setting made with `$env:...` only holds for that PowerShell window. A new window starts without it.
- In the PDF a long command can break over two lines, but it is still one command. Copy the commands from this page as a text file (`docs\3_How_to_run_it_yourself.md` in the folder we share), or type them as one line.

## 1. The commands, in one table

The whole helper is one Python package in `code\src\ceva_helper\`. `uv sync` (section 3) installs it and makes its 13 commands. You run each command as `uv run <command>` in the code folder. To see a command's options, add `--help`; with `--help` the command starts nothing. The files in the tables below are all in `code\src\ceva_helper\`.

These are the commands you run yourself:

| Command | What it does | File | The same command with `python -m` |
|---|---|---|---|
| `ceva-check-setup` | Prints a short fingerprint of the set-up (code, packages, settings, the two lists). Reads only. | `commands\check_setup.py` | `uv run python -m ceva_helper.commands.check_setup` |
| `ceva-made-up-data` | Writes 2,000 made-up tickets in the shape of your export, to `made_up_data`. | `commands\make_made_up_data.py` | `uv run python -m ceva_helper.commands.make_made_up_data` |
| `ceva-build` | Builds the simulated TOPdesk from an export and learns the rules. Prints the scores of the rules. | `commands\build.py` | `uv run python -m ceva_helper.commands.build` |
| `ceva-train` | Trains the words model (and, with Ollama, the meaning model) and prints the scores. `--words-only` needs no Ollama. | `commands\train.py` | `uv run python -m ceva_helper.commands.train` |
| `ceva-app` | The agent card on the simulated TOPdesk: a page on this machine only (section 4). | `apps\agent_card.py`, started by `apps\launch.py` | `uv run python -m ceva_helper.apps.launch app` |
| `ceva-fake-topdesk` | A made-up TOPdesk on this machine (127.0.0.1), to practise (section 5). | `topdesk\fake_server.py` | `uv run python -m ceva_helper.topdesk.fake_server` |
| `ceva-topdesk-test` | Reads tickets from your TOPdesk test environment (read requests only), runs the helper in memory and prints counts only (section 5). | `topdesk\readonly_test.py` | `uv run python -m ceva_helper.topdesk.readonly_test` |
| `ceva-topdesk-page` | The same reading as a TOPdesk-style page, one ticket at a time (section 5). | `apps\topdesk_page.py`, started by `apps\launch.py` | `uv run python -m ceva_helper.apps.launch topdesk-page` |
| `ceva-import-suppliers "<file>"` | Turns your supplier list file into `lists\suppliers.py` (section 6). | `commands\import_suppliers.py` | `uv run python -m ceva_helper.commands.import_suppliers "<file>"` |
| `ceva-warehouse "<text>"` | Prints the Operator Group your warehouse list gives for a Locatie text (section 6). | `lists\warehouses.py` | `uv run python -m ceva_helper.lists.warehouses "<text>"` |
| `ceva-export-rules` | Optional. Writes `core\rules\learned_rules.json` from your own build, so the TOPdesk tools can use your rules without the data folder. It replaces the rules file of this package: never run it while `CEVA_DATA_DIR` points at the made-up data. | `commands\export_rules.py` | `uv run python -m ceva_helper.commands.export_rules` |
| `ceva-measure-speed` | Optional. Times each step on made-up emails. | `commands\measure_speed.py` | `uv run python -m ceva_helper.commands.measure_speed` |
| `ceva-monitor` | Weekly check of the ticket stream: volume, Category mix and the helper's confidence against a reference period. It flags a crossed limit with who acts, and ends with exit code 2 on an alert ([4_Monitoring.md](4_Monitoring.md)). | `commands\monitor.py` | `uv run python -m ceva_helper.commands.monitor` |

Options go after either form in the same way, for example `uv run ceva-train --words-only` or `uv run python -m ceva_helper.commands.train --words-only`.

The last column is there in case your IT blocks the command files. `uv sync` writes each command as a small program file in `.venv\Scripts` (`ceva-build.exe` and so on), and each one only starts the Python in `.venv` with one part of the helper. If your IT blocks such program files, use the form in the last column instead. It does the same thing and uses only that Python.

**Close the pages and the fake TOPdesk before `uv sync` or an update**, because Windows does not let uv replace a command file while it runs. If one is still running, the install stops with `failed to remove file ... Access is denied`, and afterwards some commands are missing. To repair it, close every page and the fake TOPdesk (Ctrl+C in their windows), then run the command below; we checked that all 12 commands are back (before `ceva-monitor` was added; we have not repeated it with 13) after it. The same happens when `pyproject.toml` changes while a page or command runs, because the next `uv run` then installs the commands again. So do not edit that file while one of them runs.

```powershell
uv sync --locked --reinstall-package ceva-ticket-helper
```

And these are the other files, which the commands use:

| File | What it is |
|---|---|
| `core\settings.py` | Where the data folder and Ollama are. Changed with environment variables, never in the code. |
| `core\pipeline.py` | The engine: cleans the email, reads the form lines, proposes the five fields, checks the template, looks up the product history. |
| `core\registry.yaml` | The bol templates, label spellings, mailbox list and history window. A text file. |
| `core\rules\learned_rules.json` | The rules learned from the export (Type text -> Category and Subcategory, site spelling -> Operator Group). Used when there is no data folder. No ticket text. |
| `fields\field_model.py` | Category and Subcategory from the two models, checked against the rules. |
| `fields\ensemble.py` | The meaning model (bge-m3 in Ollama) and the average with the words model. |
| `fields\words_toolkit.py` | The words toolkit (word scores and logistic regression). A library: do not run it directly. |
| `draft.py` | The draft message to the warehouse colleague. A prototype, off unless you switch it on. |
| `lists\supplier_names.py` | Finds your supplier list and looks up the TOPdesk name of a supplier number. |
| `lists\suppliers.py` | Your supplier list as a Python dictionary (number -> TOPdesk name). Filled from your supplier list file with `ceva-import-suppliers` (section 6). |
| `lists\warehouses.py` | Your warehouse list (compound name, city, site name), used first for the Operator Group. You can add or change rows, and check a spelling with `ceva-warehouse` (section 6). |
| `apps\launch.py` | Starts the two pages with the safe Streamlit options built in. |

The `code` folder also holds:

- `tests\`: 327 tests on made-up data only. You run them with `uv run pytest -q` (section 3).
- `notebook\Pipeline_walkthrough.ipynb`: the helper step by step on made-up emails. `code\README.md` explains how to open it.

## 2. What you need

- A Windows 11 machine with PowerShell (the one that comes with Windows), 16 GB of memory and about 8 GB of free disk, plus room for the data. The details are in [2_Environment_and_requirements.md](2_Environment_and_requirements.md).
- Internet once, for the install.
- uv, the tool that installs Python and the packages. You install it with this command, which is uv's own installer:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.11.17/install.ps1 | iex"
```

Then close PowerShell and open a new window. Check that uv answers; it prints `uv 0.11.17` and a date:

```powershell
uv --version
```

- Ollama is optional. You only need it for the meaning model and the draft message, and everything on this page works without it. Document 2 explains how to install it, in the section [Ollama and the two models](2_Environment_and_requirements.md#ollama-and-the-two-models).
- If you are behind a company proxy, see document 2, section [Install behind a proxy or without internet](2_Environment_and_requirements.md#install-behind-a-proxy-or-without-internet).
- For section 5 you also need the address of your TOPdesk API, the login name of an API account with read permission, and its application token. TOPdesk calls the token an application password, and your TOPdesk admin can make one for the API account.

## 3. Install

Copy the folder we share with you through Teams to a folder with a short path that OneDrive or another sync tool does not copy. In this guide we use `C:\ceva-helper`, so the code is at `C:\ceva-helper\code` and the documents at `C:\ceva-helper\docs`. Open PowerShell and check that the code is in the right place; this prints `True`:

```powershell
Test-Path C:\ceva-helper\code\pyproject.toml
```

Go to the code folder:

```powershell
cd C:\ceva-helper\code
```

Now install the helper and the exact package versions from `uv.lock` into the folder `.venv`. This also makes the 13 commands of section 1. The first time, it has to download the packages, which can take a few minutes:

```powershell
uv sync --locked
```

Next, check the set-up. This command only reads and writes no data:

```powershell
uv run ceva-check-setup
```

The line `uv.lock` shows `f7c9bcf08a97`, and the line `code files` shows a short code for the code (28 files in `src/ceva_helper`). When you compare two machines, these two lines must be the same on both. On a fresh install, these lines are normal: `data folder ... not found` and `field model file : no`, and, as long as `src\ceva_helper\lists\suppliers.py` is empty, `CEVA's supplier list was not found ...`. The command also asks Ollama on this machine (127.0.0.1) which models it has; without Ollama it says `Ollama : not answering`. If you report a problem to us, please add this output. It holds no ticket data.

If you like, you can also run all tests. They use made-up data only, and the run ends with `327 passed` (under two minutes on our laptop):

```powershell
uv run pytest -q
```

## 4. Try it with made-up data

This section does not use your data. The command invents every ticket, name and number, and every score it prints is a made-up result.

First write 2,000 made-up tickets to the folder `made_up_data` in the code folder. It prints `2000 tickets from 04 Feb 2025 to 30 Sep 2026`:

```powershell
uv run ceva-made-up-data
```

Then tell the helper where that data is (this window only):

```powershell
$env:CEVA_DATA_DIR = "$PWD\made_up_data"
```

Build the simulated TOPdesk and learn the rules. This takes under 5 seconds on our laptop. It prints the scores of the rules on 288 made-up test tickets as a block of JSON text, where `right_when_proposed` is the share of proposals that were right:

```powershell
uv run ceva-build
```

Train the words model. After a few seconds it prints a table per field:

```powershell
uv run ceva-train --words-only
```

The rows named `B with C` show the way the helper decides. B means that the rules and the models check each other; C means that the models also read five words that our engine takes from the email. Document 1 explains both.

Now start the agent card. The page runs on this machine only:

```powershell
uv run ceva-app
```

We built three safe options into `ceva-app`: it answers on this machine only (127.0.0.1), Streamlit sends no usage statistics, and Streamlit does not ask for an email address the first time it runs. When PowerShell shows `URL: http://127.0.0.1:8501`, open that address in your browser. If port 8501 is already in use, Streamlit takes the next free port; then open the address it shows. The first view can take about 15 seconds, and until the first ticket shows, the page can look empty. In the sidebar you pick the page (`TOPdesk view (simulated)`, `Agent card (steps 1 to 7)` or `Results on unseen tickets`) and which emails to replay. The box `Show what the agent really chose` is ticked, so next to each proposal you see the value the made-up agent saved.

When you are done, stop the page with Ctrl+C in PowerShell. Then close this window, so that `CEVA_DATA_DIR` is gone before you start section 5.

## 5. Run it against your TOPdesk test environment (read-only API)

In this section the tools read tickets from your TOPdesk test environment, run the helper on them in memory, and show the five proposals next to the values saved in TOPdesk.

What the tools never do is write. They only read: every call is a read request (GET), through one function that cannot send anything else. Nothing changes in TOPdesk: the tools fill no field and add no note. They never ask for the caller, write no file, print no ticket text in PowerShell and keep the token in memory only. A read-only API account is enough.

You need three things:

- The API address: `https://<your TOPdesk address>/tas/api`.
- The login name of the API account, with read permission on first line incidents and permission to use the REST API.
- Its application token (not the password of the web page). You type it into a hidden prompt, so it does not show while you type, and it is never stored.

Use a PowerShell window, not Git Bash, a notebook or the terminal of an editor, because only there can the token be typed hidden. Do not send the output to a file. Open a new PowerShell window and go to the code folder:

```powershell
cd C:\ceva-helper\code
```

If this window still has `CEVA_DATA_DIR` from section 4, remove it. Otherwise the test uses the made-up rules on your tickets:

```powershell
Remove-Item Env:\CEVA_DATA_DIR -ErrorAction SilentlyContinue
```

Then tell Python not to save compiled copies of the code in this window, so the TOPdesk tools write no file at all:

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
```

### 5a. Practise on the made-up fake TOPdesk

Start the fake TOPdesk in this window. It runs on this machine only (127.0.0.1), and every ticket in it is made up:

```powershell
uv run ceva-fake-topdesk
```

It prints its `Address` (`http://127.0.0.1:<port>/tas/api`, with a new port number each time), a made-up `Login name` (`made-up-reader`) and a made-up `Token`. Leave this window open.

Open a second PowerShell window and go to the code folder:

```powershell
cd C:\ceva-helper\code
```

Now run the read-only test against the fake address; the first window shows the same command. Replace `<port>` with the number the first window shows. The dates are in January 2030, because that is when the made-up tickets were created:

```powershell
uv run ceva-topdesk-test --base-url http://127.0.0.1:<port>/tas/api --no-id --from 2030-01-01 --to 2030-01-31
```

It asks `TOPdesk login name of the API account:`. Type `made-up-reader` and press Enter. Next it asks `Application token (not shown while you type):`. Type the made-up token from the first window: only the 16 letters and digits after `Token :`, not the text in brackets after them. Nothing shows while you type. Press Enter. You then see `Login works: yes`, `Tickets read: 120 in 2 page(s)`, the table `FIXED RULES ONLY` and `Errors: 0`. The counts are made up too. Step 1 of the output names the supplier list it uses. If it says `CEVA's supplier list was not found ...`, then `src\ceva_helper\lists\suppliers.py` is still empty (section 6).

Stop the fake TOPdesk with Ctrl+C in the first window, or close that window.

There is also a shorter practice, in one window and without a login, because the test starts its own fake TOPdesk:

```powershell
uv run ceva-topdesk-test --dry-run --dry-run-shape live --text-mode live --no-id
```

### 5b. The read-only test on your TOPdesk

If `src\ceva_helper\lists\suppliers.py` is still empty, do section 6 first (it is one command) and then come back here. The test does run without it, but then the Supplier row compares numbers, not the names TOPdesk saves.

Run the rest of this section in the first window of section 5 (the one with `PYTHONDONTWRITEBYTECODE`), once you have stopped the fake TOPdesk there. If you use a new window, first run the `cd` and the two settings from the start of section 5 again.

Start with a look at the tickets, without running the helper. Change the two dates to the days your test tickets were created (year-month-day, as UTC days, which are one hour behind Dutch winter time):

```powershell
uv run ceva-topdesk-test --base-url https://<your TOPdesk address>/tas/api --shape-only --labels --no-id --from 2026-11-01 --to 2026-11-30
```

It asks for the login name and the token, as in the practice. Then look at three things: `Tickets read`, the label check (how many of our labels your TOPdesk has) and the line `Advice: --text-mode ...`.

Next comes the full run, with the text mode the advice names. For text as it sits in TOPdesk (products as 13-digit numbers, senders as written names) that is `live`. For a careful first try, add `--max-tickets 5` at the end:

```powershell
uv run ceva-topdesk-test --base-url https://<your TOPdesk address>/tas/api --no-id --text-mode live --from 2026-11-01 --to 2026-11-30
```

Per field, the table `FIXED RULES ONLY` shows proposed, right, wrong, empty and no saved value. Right and wrong can only be counted on tickets where the fields are saved. Below the table, the command explains each column and counts why a field stayed empty. It prints counts only, so note them down by hand. Two lines tell you that your lists are used: `Supplier numbers found in CEVA's supplier list: <n> of <m> proposals`, and `site in CEVA's warehouse list` in the counts of the Locatie lines.

The options you are most likely to need:

| Option | What it does |
|---|---|
| `--no-id` | Ask nine fields (no internal TOPdesk id). We advise it. |
| `--text-mode live` | Text as it sits in TOPdesk. `export` is for text like your anonymised export. |
| `--max-tickets 5` | Read only five tickets, for a careful first try (default 500). |
| `--labels` | Also count how many of our labels exist in your TOPdesk (never the supplier list). |
| `--field-models` | Also run the two field models. Leave it off until your D&A team agrees. It needs a trained model file (section 7), and Ollama when that file holds the meaning model. |
| `--supplier-file "<file>"` | Use this supplier list file instead of `src\ceva_helper\lists\suppliers.py`. |
| `--help` | All options. |

When the run ends, `$LASTEXITCODE` tells you how it went: 0 finished, 2 a login or permission problem, 3 another problem with TOPdesk or the run, 4 a problem on this machine or a wrong option, and 130 stopped with Ctrl+C.

### 5c. The TOPdesk-style page

The page does the same reading, one ticket at a time. It shows the email on the left and, on the right, the five fields as the helper proposes them, each with its source or the reason it stayed empty, and the value saved in TOPdesk. Start it:

```powershell
uv run ceva-topdesk-page
```

Like `ceva-app`, it starts the page with the safe options built in, so it answers on this machine only. Open the address PowerShell shows after `URL:` (normally `http://127.0.0.1:8501`) in a private browser window (in Edge: Ctrl+Shift+N). If another page of the helper is still running, stop it first.

To practise, tick `Use the made-up fake TOPdesk (rehearsal)` and press `Read the tickets`. On our laptop it showed `Tickets read: 120. Read requests: 7 (all GET).` and `Errors: 0.`

For your test environment, fill in the sidebar: the `API address` (`https://<your TOPdesk address>/tas/api`), the `Login name of the API account`, the `Application token` (a password box), the creation dates (optional; empty means the last 30 days) and the `Text mode` (`live`). Press `Read the tickets`, and then use `Next` and `Previous`.

Leave `Field models (only if CEVA agreed)` and `Draft message (only with CEVA's OK)` off until your D&A team has agreed. The draft stays off unless you tick it, and then it needs Ollama. It hides numbers, codes and the sender's name, but it does not detect other real names yet.

When you are done, press `Forget login and tickets`: it empties the login boxes and removes the tickets from the page. Then close the browser window and stop the page with Ctrl+C in PowerShell. The page writes nothing to disk and changes nothing in TOPdesk.

## 6. The supplier list and the warehouse list

Both lists are files of the helper package, in `code\src\ceva_helper\lists\`. The helper reads them straight from this folder, so after a change you do not need `uv sync`. You do need to start the pages and the read-only test again, because they read the lists when they start.

### The supplier list: `src\ceva_helper\lists\suppliers.py`

The helper reads a supplier number from the email, but TOPdesk stores the supplier as a name. Your supplier list links the two, so the helper can show the name an agent would pick. As long as `suppliers.py` is empty, and no other supplier list file is set or in the data folder, the Supplier stays a number.

Fill it once from your supplier list file, and again after every new list. The file is an xlsx or a csv (comma or semicolon). It needs one column whose header holds "number" or ends with "id", and one whose header holds "name". You can keep the numbers as they are in your list, because the helper finds a number with or without `-r` at the end. First make sure no other supplier file is set in this window, because a file named there wins over `suppliers.py`:

```powershell
Remove-Item Env:\CEVA_SUPPLIER_FILE -ErrorAction SilentlyContinue
```

Then make the dictionary. The command reads your file read-only, writes `src\ceva_helper\lists\suppliers.py` again from scratch and prints only counts, like `Done: 3 suppliers written to suppliers.py.`:

```powershell
uv run ceva-import-suppliers "<path to your supplier list file>"
```

Check the result with the tests of the two lists (`50 passed`):

```powershell
uv run pytest -q tests/test_suppliers_dict_and_warehouses.py
```

In `ceva-check-setup` the line `CEVA supplier list` now says `CEVA's supplier list from src/ceva_helper/lists/suppliers.py: <number> suppliers`, and the line `lists/suppliers.py` shows the count and a short code of your list. Two machines with the same list show the same code. The `code files` line does not change, because the list is data, not code.

A filled `suppliers.py` is your data. Keep it on your machines, never in a public place. Changes you make by hand in it are lost when the command runs again.

### The warehouse list: `src\ceva_helper\lists\warehouses.py`

The Operator Group comes from the `Locatie` line of the email, and the helper looks that line up in your warehouse list first. Each row holds the compound name (the Operator Group in TOPdesk), the city and the site name:

```text
    "BFC XL": ("Nieuwegein", "BFC XL"),
```

A spelling is matched like this:

- Capitals, spaces, hyphens and other signs do not count: `BFC XL`, `bfc-xl` and `BFCXL` are the same.
- Every compound name finds itself.
- A city or a site name finds its compound only when it belongs to one compound. Four warehouses are in Waalwijk, so `Waalwijk` alone finds nothing.
- When the spelling is not in the list, the helper still uses the spellings learned from earlier tickets (for example a site code). So `Locatie: BFC1` still gets the learned Operator Group.

To add or change a row, open the file:

```powershell
notepad src\ceva_helper\lists\warehouses.py
```

Put the new row on its own line anywhere between `WAREHOUSES = {` and the closing `}`, in the same shape as the others: four spaces in front, the compound name, a colon, the city and the site name in brackets, and a comma at the end. For example `"BFC 3": ("Waalwijk", "BFC 3"),`. That row is made up, so remove it again after trying. Save the file, then run the tests of the two lists (`50 passed`):

```powershell
uv run pytest -q tests/test_suppliers_dict_and_warehouses.py
```

You can also check a spelling. The command prints the Operator Group the list gives, like `Locatie "BFC 3" -> Operator Group BFC 3 (CEVA warehouse list)`. Without the new row it prints `Locatie "BFC 3" -> not in the warehouse list (...)`; try `"BFC XL"` to see a row that is there:

```powershell
uv run ceva-warehouse "BFC 3"
```

If a row has a wrong shape, or two compound names have the same spelling, the check command and the helper stop with several lines of Python error, and the tests report errors. Look for the line that starts with `ValueError: warehouses.py:`. It names the row, like `ValueError: warehouses.py: the row of 'BFC 3' must be (city, site name), two texts in brackets`. Unlike the supplier list, a change to this file does change the `code files` line of `ceva-check-setup`, because this file is code.

## 7. Your own export (optional)

The helper can also learn its rules and train its models on your own anonymised export. The build reads two files:

- the ticket list: an xlsx with the sheet `first line call` and the columns `Call Number`, `Date/time of creation`, `Completion Date`, `Category`, `Subcategory`, `Call Type`, `Operator Group`, `Suppliers.SupplierID` and `Closure Code`;
- the Request and Action text: a csv (comma separated, UTF-8) with the columns `naam` (the Call Number), `verzoek` (the first email) and `actie` (the trail), one row per ticket.

Both must be anonymised like the export you sent us on 3 Oct 2026 (products as ITEM codes, people as PERSON, OPERATOR and NAME codes). The data folder will hold ticket text, so keep it on the machine's own disk, outside the code folder and outside any synced folder. Make it:

```powershell
New-Item -ItemType Directory -Force C:\ceva-helper\data
```

Save the two files in it as `tickets.xlsx` and `requests_actions.csv`. Then, in every new PowerShell window, set these four before you build, train or start a page:

```powershell
$env:CEVA_DATA_DIR = "C:\ceva-helper\data"
```

```powershell
$env:CEVA_TICKETS_FILE = "C:\ceva-helper\data\tickets.xlsx"
```

```powershell
$env:CEVA_TEXT_FILE = "C:\ceva-helper\data\requests_actions.csv"
```

The fourth is the test start. The build learns from the tickets before this day and scores on the ones from it (year-month-day):

```powershell
$env:CEVA_TEST_START = "2026-07-01"
```

Build the simulated TOPdesk and the rules. On our laptop this took 27 seconds for 41,255 tickets:

```powershell
uv run ceva-build
```

Then train the words model:

```powershell
uv run ceva-train --words-only
```

If you have Ollama with bge-m3, you can leave out `--words-only` to train the meaning model too. The first time, that took 18 to 20 minutes on our graphics card; later runs read a cache. After a new export, always build first and train after, in this order. The agent card of section 4 then runs on your data with the same command, `uv run ceva-app`, in a window with these settings. And with `CEVA_DATA_DIR` set to this folder, the read-only test of section 5 uses the rules learned here.

Everything the build and the training write goes into `C:\ceva-helper\data\10 Simulated TOPdesk (Plan B)`. Those files are made from ticket text, so treat them like the export.

## 8. If something goes wrong

These are the messages you may see, and what to do about them:

| What you see | What to do |
|---|---|
| `uv` is not recognized | Open a new PowerShell window after installing uv. |
| `Failed to spawn: ceva-...` with `program not found` | You are not in the code folder. Run `cd C:\ceva-helper\code` first. If you are in it, a command file is missing after an install that stopped: see the next row. |
| `failed to remove file ...ceva-....exe: Access is denied` during `uv sync` | A page or the fake TOPdesk still runs. Close them all, then run `uv sync --locked --reinstall-package ceva-ticket-helper` (section 1). Do not edit `pyproject.toml` while a page or command runs. |
| `Export file not found: ...` from `ceva-build`, or `... not found: run ceva-build first` from `ceva-train` | `CEVA_DATA_DIR` is not set in this window, or the build has not run yet. Set it as in section 4 (or the four settings of section 7), run `ceva-build`, then `ceva-train`. |
| Your IT blocks the `ceva-...exe` files | Use the `python -m` form of the command from the table in section 1. |
| `This window cannot hide the token while you type` (exit code 4) | Start the test in a PowerShell window, not in Git Bash, a notebook or an editor, and do not pipe anything into it. |
| `unrecognized arguments: TOPdesk address>/tas/api` | The placeholder is still in the command. Replace `<your TOPdesk address>`, brackets included. |
| `--base-url must look like https://<host>/tas/api` (exit code 4) | The placeholder `<port>` is still in the practice command. Replace it with the number the first window shows. |
| `unrecognized arguments` with a part of an option, like `id` | The command was pasted from the PDF and broke over two lines. Copy it from `docs\3_How_to_run_it_yourself.md`, or type it as one line. |
| `ModuleNotFoundError: No module named 'sklearn...'` after `uv sync` | The folder path is too long for Windows. Copy the code to `C:\ceva-helper\code` as in section 3, delete the folder `.venv` and run `uv sync --locked` again. |
| `Login refused (401)` | Check the login name and type the application token again. Use the token, not the web password. With the fake TOPdesk, type only the 16 letters and digits after `Token :`. |
| `No permission (403)` | The API account needs read permission on first line incidents and permission to use the REST API. |
| `Tickets read: 0` | Widen `--from` and `--to`. The dates are UTC days. |
| Step 1 of the read-only test does not show `Rules read from the rules file learned_rules.json`, or the TOPdesk-style page proposes labels like `Stock` | `CEVA_DATA_DIR` still points at the made-up folder (or, on purpose, at your own data of section 7). Run `Remove-Item Env:\CEVA_DATA_DIR` and start again. |
| `Supplier stays a number`, or `CEVA's supplier list was not found` | `src\ceva_helper\lists\suppliers.py` is empty and no supplier file is set. Fill it as in section 6. |
| `Stopped: ... Nothing was written.` from `ceva-import-suppliers` | The file is missing, or it has no "number" and "name" columns, or no supplier in it has both. Your `suppliers.py` is left as it was. |
| Several lines of Python error with `ValueError: warehouses.py: ...` | A row of `src\ceva_helper\lists\warehouses.py` has a wrong shape, or two rows have the same spelling. Fix the row that this line names (section 6). |
| `OperationalError: unable to open database file` on the agent card | `CEVA_DATA_DIR` is not set in this window, or the build has not run. Set it as in section 4 or 7, run the build, start the page again. |
| `warning: Failed to hardlink files; falling back to full copy` | Harmless. Nothing to do. |
