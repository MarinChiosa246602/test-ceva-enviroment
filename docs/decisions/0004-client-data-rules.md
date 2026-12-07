# 0004 - Client data never reaches GitHub, and a check that stops it

Date: 27 November 2026
Status: proposed. Accepted when this pull request is merged.

## Context

We work with CEVA's ticket export, its email text and its supplier list. All of it stays on our own laptops. Until now only `.gitignore` and our own care kept it out of the repository, and `.gitignore` does not stop `git add --force`, a renamed file or a filled list inside the code.

The package layout of decision 0002 adds a real risk. The helper keeps CEVA's supplier list in `src/ceva_helper/lists/suppliers.py`, and `uv run ceva-import-suppliers` fills that tracked file on the laptop that runs it. One `git add -A` would then put CEVA's list on GitHub.

## Decision

The rules:

1. **The supplier list is always empty on GitHub.** The file `src/ceva_helper/lists/suppliers.py` on GitHub holds `SUPPLIERS = {}`. A filled list is made on a laptop with `uv run ceva-import-suppliers` and is never staged. In the repository, `git restore` puts the empty file back. A filled list under another name is not allowed either: no other tracked Python file sets a `SUPPLIERS` dictionary with entries, and no other tracked file has a name that starts with `suppliers` (for example `suppliers.json`).
2. **No data files in git.** Files with a data extension are not tracked: tables (`.xlsx`, `.xls`, `.xlsm`, `.ods`, `.csv`, `.tsv`, `.parquet`, `.feather`), databases (`.sqlite`, `.sqlite3`, `.db`), saved emails (`.msg`, `.eml`, `.mbox`, `.pst`), drafts and vectors (`.jsonl`, `.npz`, `.npy`, `.h5`, `.hdf5`) and models (`.joblib`, `.pkl`, `.pickle`, `.pt`, `.pth`, `.ckpt`, `.onnx`, `.safetensors`, `.gguf`). Archives (`.zip`, `.7z`, `.tar`, `.gz` and the like) count as data files too, because the check cannot look inside them. The only exceptions are on an allow-list of exact paths in `tools/check_client_data.py`, each with a reason. Only our own files or made-up files can go on it. Today it holds one file: our risk log in `docs/deliverables/`.
3. **Notebooks without outputs.** A tracked notebook has no outputs, no execution counts and no pasted attachments. Clear them before you stage the notebook.
4. **Real data lives in the data folder.** That is `data/` in the repository folder or the folder in `CEVA_DATA_DIR`. It is git-ignored and stays on the laptop.
5. **Results on GitHub are counts only.** A results file may hold counts and percentages. It never holds ticket text, drafts, Call Numbers, case numbers, EANs, supplier numbers or names.
6. **No published code pages.** Today the Docs Publish job publishes the template's pages from `main`. Pull request 2 switches it off, in the same pull request that makes Docs Build document `ceva_helper`, and it stays off. pdoc prints module values, so the pages would show tables that come from CEVA.

The check:

- `tools/check_client_data.py` checks rules 1 to 3. It looks at what git tracks (the next commit) and at the working copy of the supplier list. For rule 1 it also reads every other tracked Python file that names `SUPPLIERS`.
- It runs in CI as the step "Check for client data" in the existing Test job, so the required check names stay the same.
- It also runs as the local pre-commit hook `check-client-data`, before a commit leaves the laptop.
- It reads the supplier list with Python's `ast` module, so the file never runs. It prints counts and file paths only, never a value.
- Exit code 0 means clean, 1 means a problem was found, 2 means the check could not run.

## Alternatives we considered

- **Only `.gitignore`.** It does not stop a forced add, and it cannot see inside a tracked `.py` file.
- **Leave `suppliers.py` out of git.** Then a fresh clone has no file and the helper breaks. The empty file plus the check is simpler. Moving the lists into the data folder (a json file there) is the better end state, and it is a later step.
- **A general secret scanner.** Useful, but it does not know what our client data looks like. Our check is small, and its rules are written down here.

## Consequences

- A commit with a filled supplier list, a new data file or a notebook with outputs fails locally and in CI.
- Adding a made-up data file (for example a test fixture) means adding its exact path and a reason to the allow-list, in the same pull request, so the reviewer sees both.
- Apart from a `SUPPLIERS` dictionary, the check does not read text inside `.py`, `.md` or `.json` files. A pasted email or a real Call Number in a document is still the reviewer's job.
- The warehouse table in `src/ceva_helper/lists/warehouses.py` holds CEVA's warehouse and site names. It holds no personal or ticket data, and it is needed to run the helper. It stays in the repository only while the repository stays private. The team confirms this before pull request 2 is merged.
- The rules file `src/ceva_helper/core/rules/learned_rules.json`, which pull request 2 brings in, is learned from CEVA's export. It holds labels, site spellings as they appear in the emails, and the zero code of the anonymised export (one product token). It holds no ticket text and no person, seller or supplier. The same file is already on the test branch on GitHub. Like the warehouse table, it stays only while the repository stays private, and the team gives its OK on the zero code before pull request 2 is merged.
