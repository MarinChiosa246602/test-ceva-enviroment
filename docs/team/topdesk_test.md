# The read-only TOPdesk test: how we run it

These are our team notes for testing the helper on CEVA's TOPdesk test environment. The tools read CEVA's test tickets through the TOPdesk API (read requests only), run the helper on each ticket in memory, and show what the helper proposes next to what TOPdesk saved.

Until the move to `src/ceva_helper`, these tools lived on the branch `test/79-topdesk-system-test`, which was never merged. Now they are part of the helper on `dev`, with their own commands, so that branch is not needed any more. The version of these steps for CEVA is section 5 of [3_How_to_run_it_yourself.md](../handover/3_How_to_run_it_yourself.md#5-run-it-against-your-topdesk-test-environment-read-only-api).

Everything below runs on your own laptop, in a plain PowerShell window.

## 1. What is in the repository, and what is not

In the repository:
- `src/ceva_helper/topdesk/readonly_test.py` (`ceva-topdesk-test`): counts for all tickets, a table per field;
- `src/ceva_helper/apps/topdesk_page.py` (`ceva-topdesk-page`): a TOPdesk-style page, one ticket at a time;
- `src/ceva_helper/topdesk/fake_server.py` (`ceva-fake-topdesk`): a made-up TOPdesk, to practise without CEVA;
- `src/ceva_helper/lists/supplier_names.py`: turns a supplier number into the name TOPdesk uses;
- `src/ceva_helper/core/rules/learned_rules.json`: the learned rules (label to label only), so the tools run without the data folder;
- `src/ceva_helper/commands/export_rules.py` (`ceva-export-rules`): makes that rules file from the data folder; one of us runs it, after a team OK;
- `src/ceva_helper/commands/check_setup.py` (`ceva-check-setup`): prints your set-up, so we can check that we all run the same thing;
- the tests in `tests/`, all on made-up data.

NOT in the repository (never put it there; it is CEVA data):
- the data folder (`10 Simulated TOPdesk (Plan B)`, `11 First message to colleague`);
- CEVA's supplier list (`Suppliers V2.xlsx`), and a filled `src/ceva_helper/lists/suppliers.py`;
- the API address, the login name and the token.

If you need the data, it is in our team folder on Teams or OneDrive. The API login comes in a private message from the teammate who holds the API account, never in the group chat.

## 2. Set up (once)

1. Get the code. With a new clone:

```powershell
git clone https://github.com/BredaUniversityADSAI/2026-27s1-fai3-adsai-CEVA-Support-Stream-Analytics.git D:\ceva-ssa-test
```

```powershell
cd D:\ceva-ssa-test
```

   A clone already holds `dev`. If you use an older clone, close the helper pages first, then run `git switch dev` and `git pull`.

2. Install the packages (needs internet, takes a few minutes the first time):

```powershell
uv sync --locked
```

3. Save CEVA's supplier list. CEVA sent us `Suppliers V2.xlsx` by email. Save it with exactly this name in this folder inside your repository folder (make the folder first):

```powershell
New-Item -ItemType Directory -Force "data\03 Reference"
```

   Then save the attachment as `D:\ceva-ssa-test\data\03 Reference\Suppliers V2.xlsx`. Git ignores the `data` folder, so the file can never be pushed, and the tools find it there by themselves. For this test we keep the list in the data folder, so `src/ceva_helper/lists/suppliers.py` stays empty in our clones. If you did fill it, `git restore src/ceva_helper/lists/suppliers.py` puts the empty file back.

4. Check that everything works (made-up data, about two minutes; all tests must pass):

```powershell
uv run pytest -q
```

5. Optional, only for the field models and the draft: Ollama with two models, cloud features off.

```powershell
ollama pull bge-m3
```

```powershell
ollama pull hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M
```

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_NO_CLOUD", "1", "User")
```

Then quit Ollama (tray icon, Quit) and start it again from the Start menu. Check that it runs (it prints a version number):

```powershell
Invoke-RestMethod http://127.0.0.1:11434/api/version
```

## 3. With or without the data folder

| Part | Without the data folder | With the data folder |
|---|---|---|
| Fixed rules (all five fields) | yes, from `src/ceva_helper/core/rules/learned_rules.json` | yes |
| The two field models | off | yes (tick or flag them) |
| Draft message | yes, but without agent examples | yes, with 3 agent examples |
| Supplier as the TOPdesk name | yes, with `data\03 Reference\Suppliers V2.xlsx` (set-up step 3) | yes |

For the review, set nothing: the tools use the rules file and the supplier list in your `data\03 Reference` folder.

Only if you have the full data folder (for the field models or the draft examples), set this in every new PowerShell window. Then also copy `Suppliers V2.xlsx` into that data folder's `03 Reference` folder, or point to it with `$env:CEVA_SUPPLIER_FILE`:

```powershell
$env:CEVA_DATA_DIR = 'D:\<your data folder that holds folder 10>'
```

## 4. Everyone uses the same set-up

Our review tables can only be compared if we all run exactly the same thing:

| What | Everyone uses |
|---|---|
| Code | `dev`, the same commit (do not change files; `git pull` only when we agree on it in the team chat) |
| Packages | `uv sync --locked` from `uv.lock` (never `uv add`, never an upgrade) |
| Rules | the rules file in the repository: do NOT set `CEVA_DATA_DIR` for the review |
| Supplier list | CEVA's `Suppliers V2.xlsx`, saved in `data\03 Reference` inside the repository folder |
| Text mode | `live` |
| Dates | created from `2026-10-01` to `2026-11-30` (so ticket 1, 2, 3 ... is the same ticket for everyone) |
| Field models, draft | off |

Check it, and post the result in our group (it holds no CEVA data):

```powershell
uv run ceva-check-setup
```

The lines `code files`, `branch / commit`, `uv.lock`, `Python`, the package versions, `rules from` and `CEVA supplier list` must be the same for all of us. `changed code files` must say `none`.

## 5. Practise first (no login, made-up tickets)

Set this once in the window, so Python saves no compiled copies of the code and the TOPdesk tools write no file at all:

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
```

```powershell
uv run ceva-topdesk-test --dry-run --dry-run-shape live --text-mode live --no-id
```

It starts a fake TOPdesk on your laptop with invented tickets and prints the same tables as the real run. To practise the login prompt as well, use `ceva-fake-topdesk` in a second window, as in section 5a of [3_How_to_run_it_yourself.md](../handover/3_How_to_run_it_yourself.md#5a-practise-on-the-made-up-fake-topdesk).

## 6. Counts for all test tickets (the command)

Replace `<host>` with the address you got in the private message. The command asks for the login name and the token (the token is not shown while you type).

First the shape check (what the tickets look like):

```powershell
uv run ceva-topdesk-test --base-url https://<host>/tas/api --shape-only --labels --no-id --text-mode live --from 2026-10-01 --to 2026-11-30
```

Then the full run (a table per field: proposed, right, wrong, empty):

```powershell
uv run ceva-topdesk-test --base-url https://<host>/tas/api --no-id --text-mode live --from 2026-10-01 --to 2026-11-30
```

Useful options (`--help` shows all of them):

| Option | What it does |
|---|---|
| `--shape-only` | only describe the tickets, do not run the helper |
| `--labels` | check that our labels exist in this TOPdesk (never the supplier list) |
| `--text-mode live` | for text as it sits in TOPdesk (13-digit product numbers and written names); use it for the test environment |
| `--no-id` | ask exactly the nine fields we promised CEVA |
| `--from`, `--to` | creation dates of the tickets to read (UTC days) |
| `--max-tickets 5` | read only a few tickets, for a first look |
| `--field-models` | also run the two field models (only with the data folder and Ollama, and only if CEVA agreed) |
| `--supplier-file "<file>"` | use this supplier list file instead of the usual places |

Exit codes: 0 done; 2 login or permission problem (wrong token, or the account has no rights); 3 another problem with TOPdesk or the run; 4 something on your side is missing or an option is wrong; 130 stopped with Ctrl+C.

## 7. Ticket by ticket (the TOPdesk-style page)

```powershell
uv run ceva-topdesk-page
```

The command starts the page on this laptop only (127.0.0.1), with Streamlit's usage statistics off. Open the address it prints after `URL:` in a PRIVATE browser window (Edge: Ctrl+Shift+N). In the sidebar: the `API address`, the `Login name of the API account`, the `Application token`, `Created from (optional)` 2026-10-01 and `Created to (optional)` 2026-11-30, `Text mode` live, then `Read the tickets`. Leave `Field models (only if CEVA agreed)` and `Draft message (only with CEVA's OK)` off unless we agreed otherwise.

Each ticket shows the first email (left), the five fields as the helper would fill them, each with its source or the reason it stayed empty (right), the template check and the number of products found (bottom). The page writes nothing and changes nothing in TOPdesk. When you are done: `Forget login and tickets`, close the browser window, and Ctrl+C in PowerShell.

## 8. The review task (from 16 Nov 2026)

Go through your tickets on the page, by their position on the page (ticket 1, 2, 3 ...), not by the TOPdesk number. For each ticket and each field, note in our shared table: OK, empty plus the reason the page shows, or looks wrong (our guess). Short reasons only, never text from the email.

## 9. Rules we promised CEVA (keep them)

- Read only (GET). Never the caller's name or contact details. Nothing saved on the laptop.
- Counts only in notes and reports: no ticket text, no ticket numbers, no screenshots. Do not send the output to a file.
- No AI assistants or online AI tools on the test tickets or their output.
- The token is typed only into the hidden prompt or the password box. Never in a command, a file or a chat.
- Draft and field models only with CEVA's OK.
- Each of us confirmed to CEVA by email that we do not download their data. If you have not sent that confirmation yet, send it before you run anything.

## 10. If something goes wrong

| What you see | What to do |
|---|---|
| Login refused (401) | Check the login name and the token; type the token again |
| No permission (403) | The account lacks read rights: tell the teammate who holds the API account |
| No connection | Check the address (it ends with `/tas/api`) and your network |
| Tickets read: 0 | Widen `--from` and `--to` |
| `This window cannot hide the token while you type` (exit code 4) | Use a plain PowerShell window, not Git Bash, a notebook or an editor, and pipe nothing into the command |
| Step 1 of the output does not show `Rules read from the rules file learned_rules.json` | `CEVA_DATA_DIR` is still set: run `Remove-Item Env:\CEVA_DATA_DIR` and start again |
| `CEVA's supplier list was not found` | `Suppliers V2.xlsx` is not in `data\03 Reference`, or its name is spelled differently (set-up step 3) |
| `failed to remove file ... Access is denied` during `uv sync` | A page or the fake TOPdesk still runs. Close them all, then run `uv sync --locked --reinstall-package ceva-ticket-helper` |
| Ollama not running | Quit Ollama and start it again; check with the version command above |
