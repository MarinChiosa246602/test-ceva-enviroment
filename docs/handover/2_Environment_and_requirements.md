# Environment and requirements

> **In this repository.** The package's `code` folder is the top folder of the repository, so read `code\src\ceva_helper` as `src\ceva_helper`. [README.md](README.md) in this folder says what else differs from the package.

We wrote this page for the IT team that sets up the helper. It covers what we tested on, what the machine needs, every package and setting, and what talks to what. Unless a line says otherwise, we checked everything here on our test laptop, in the `code` folder, on 20 Nov 2026. The commands, the files and folders, the package counts, the supplier and warehouse lists and the test count were checked on 26 Nov 2026. For the install and run steps, see [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md); all commands are in one table in [its section 1](3_How_to_run_it_yourself.md#1-the-commands-in-one-table).

## In short

- The helper needs one Windows 11 machine, with Python 3.12 through uv, and Ollama with two local models.
- A graphics card is optional. Without one, only the draft message gets slow.
- While it runs, the helper sends nothing to the internet. It talks to Ollama on the same machine (127.0.0.1) and, only in the read-only test, to your TOPdesk over HTTPS with read requests (GET).
- Internet is only needed to install uv, the packages, Ollama and the two models.

## The laptop we tested on

| Item | Value |
|---|---|
| Processor | AMD Ryzen 9 8945H (8 cores, 16 logical cores) |
| Memory | 16 GB |
| Graphics card | NVIDIA RTX 4070 Laptop GPU, 8 GB |
| System | Windows 11 |
| Python | 3.12.5, used through uv 0.11.17 |
| Ollama | 0.40.15 (11 Nov 2026), 0.40.16 (19 and 20 Nov 2026, the speed runs) |

## What the machine needs

You can think of the helper as four parts that stack: each row of the table adds to the row above it. We measured the memory and the speed per ticket ourselves with `ceva-measure-speed` (made-up emails, 19 and 20 Nov 2026).

| What runs | Needs Ollama | Memory while running | Disk | Graphics card |
|---|---|---|---|---|
| Rules only | no | the Python program: 170 MB at its peak (measured with both field models loaded; a shorter run on 20 Nov showed 191 MB, so read it as 170 to 190 MB) | 0.49 GB (the `.venv` folder right after `uv sync`) | no |
| + words model | no | the same | + the trained model file (14 MB on your export) | no |
| + meaning model (bge-m3 as measured; Qwen3-Embedding 4B is about 2.5 GB and not measured) | yes | + 0.7 GB | + 3.4 GB Ollama + 1.2 GB bge-m3 | no: about 0.2 s per ticket without one |
| + draft model (Ministral 3 14B) | yes | about + 9 GB (estimate from the file size; not measured on a laptop) | + about 9 GB (estimate) | advised; the timings we have are for the old Qwen3-4B draft model (371 ms per draft with our card, 8,040 ms without): measure the 14B on your card |

With all four parts together, that comes to about 4.2 GB of memory on top of Windows and the browser, and about 7.5 GB of disk plus the data.

Based on what we measured, we advise:

- 16 GB of memory, as tested. We did not test 8 GB; with all four parts it would leave little room next to Windows and a browser (estimate).
- A graphics card is optional. We tested one NVIDIA card with 8 GB, of which the draft model used 3.3 GB and bge-m3 0.7 GB. AMD, Intel and smaller NVIDIA cards were not tested.
- Ours is a fast laptop processor, so a standard office laptop will be slower (estimate, not measured).
- About 8 GB of free disk, plus room for the data.

### Disk, measured on 20 Nov 2026

| Part | Size |
|---|---|
| The `code` folder without `.venv` | 0.8 MB (46 files, as handed over; counted on 26 Nov 2026) |
| `.venv` right after `uv sync` (runtime and test tools, 57 packages, plus the helper itself) | 0.49 GB (485,675,446 bytes; measured on 26 Nov 2026); it grows a little once the code has run |
| `.venv` with the notebook tools as well (126 packages, plus the helper itself) | 0.63 GB (633,975,339 bytes, right after `uv sync --locked --group notebook`; measured on 26 Nov 2026); it grows once the notebook has run |
| The Ollama program for Windows (with its graphics card libraries) | 3.4 GB (3,384,844,420 bytes) |
| bge-m3 | 1.2 GB (1,157,672,605 bytes) |
| qwen3-embedding:4b | about 2.5 GB (from the Ollama library, not measured on this machine) |
| Ministral 3 14B Instruct 2512, Q4_K_M | about 9.1 GB (estimate from the model files, not measured on this machine; Qwen3-4B, the old draft model, was 2.5 GB) |
| Total without data | about 7.5 GB (about 7.7 GB with the notebook tools) |

Our model description of 11 Nov 2026 gave about 7.7 GB of disk; the table above is our count of 20 Nov 2026.

The table leaves out Python 3.12 itself, uv, and the download cache uv keeps in the user profile. The data folder grows with the export. On your export the trained model file was 14 MB, and the bge-m3 vector cache takes about 4 KB per email (made-up: 8.8 MB for 2,000 emails).

## Operating system

We tested on Windows 11 only, with the commands run in PowerShell. We did not test Windows 10, Windows Server, Linux, macOS, Docker or any other container, or a virtual machine. The paths and addresses come from environment variables, so a container is an option for later, but we have not built or run one.

A few details are Windows-only. `ceva-measure-speed` reads the memory sizes through Windows; elsewhere it prints "memory unknown". And for the hidden token prompt of the read-only test, the command asks for PowerShell or Windows Terminal.

## Python and uv

- The helper needs Python 3.12: `pyproject.toml` asks for 3.12 (`>=3.12,<3.13`), and `.python-version` says 3.12. We tested 3.12.5.
- uv installs the Python packages, and when no Python 3.12 is on the machine, it can download one as well. We used uv 0.11.17.
- `uv sync` installs the exact versions in `uv.lock` into `.venv` inside the `code` folder. `uv.lock` names only two download hosts: `pypi.org` and `files.pythonhosted.org`.
- The same `uv sync` also installs the helper itself, the package `ceva_helper` in `src\ceva_helper` (project name `ceva-ticket-helper`). It is linked rather than copied: the code stays in the `code` folder, so a change to a file there counts straight away, without a new install. uv builds it with its own build tool (`uv_build`), which uv 0.11.17 has built in.
- `uv sync` also makes the 13 commands of the helper, as small program files in `.venv\Scripts` (`ceva-build.exe` and so on). Each one only starts the Python in `.venv` with one part of the helper. If your IT blocks program files in that folder, every command also runs as `uv run python -m <module>`; both forms are in the table in [section 1 of document 3](3_How_to_run_it_yourself.md#1-the-commands-in-one-table).
- Windows does not let uv replace a program file while it runs. So close the pages and the fake TOPdesk before `uv sync` or an update, and do not change `pyproject.toml` while one of them runs, because the next `uv run` would then install the commands again. If an install stopped with `Access is denied`, close them and run `uv sync --locked --reinstall-package ceva-ticket-helper`.

To install uv 0.11.17, use its own installer. It needs internet. We did not run it on 20 Nov, because uv was already installed:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.11.17/install.ps1 | iex"
```

Then install the packages, in the `code` folder. With `--locked`, uv stops when `uv.lock` and `pyproject.toml` do not match, instead of changing the lock:

```powershell
uv sync --locked
```

If you do not want the test tools, this installs the runtime packages only (we checked this one and the next one as a dry run):

```powershell
uv sync --locked --no-dev
```

The notebook tools are only needed for the walkthrough notebook:

```powershell
uv sync --locked --group notebook
```

Please do not upgrade single packages by hand. When a package needs a newer version, follow the section "Updating" below. The trained model file is refused when it was made with another scikit-learn version than the installed one; then `ceva-train` has to run again. After any change, run the tests (`uv run pytest -q`). To compare two machines, use `ceva-check-setup`: it prints the short hash of `uv.lock` and the installed versions. For the copy we hand over, the `uv.lock` hash is `f7c9bcf08a97`.

## Packages

`uv.lock` holds 130 entries: our own project and 129 packages, for every group and platform. On Windows the runtime needs 51 of them. `uv sync` adds 6 for the tests (57 in all) and installs the helper itself, which is why uv reports 58 (52 with `--no-dev`). The notebook group adds 69 more, for 126 packages in all (127 with the helper).

These are the packages our code uses directly. All of them are pinned in `pyproject.toml`:

| Package | Version | Licence (as the package states it) | What it is for |
|---|---|---|---|
| pandas | 2.3.3 | BSD 3-Clause | tables: the exports and the stores |
| numpy | 2.2.6 | BSD | numbers and the bge-m3 vectors |
| scikit-learn | 1.7.2 | BSD 3-Clause | the words model and the logistic regressions |
| joblib | 1.6.0 | BSD 3-Clause | saving and loading the trained model file |
| pyarrow | 25.0.1 | Apache 2.0 | reading parquet files (draft examples, words toolkit) |
| openpyxl | 3.1.5 | MIT | reading xlsx files (ticket export, supplier list) |
| pyyaml | 6.0.3 | MIT | reading `registry.yaml` (templates and label spellings) |
| streamlit | 1.65.0 | Apache 2.0 | the two pages (`apps\agent_card.py`, `apps\topdesk_page.py`) |
| matplotlib | 3.10.9 | matplotlib licence (PSF style) | pinned to match our development set-up; no file in this folder imports it |

The tools below are not needed to run the helper:

| Group | Package | Version | Licence |
|---|---|---|---|
| dev (installed by `uv sync`) | pytest | 9.1.1 | MIT |
| dev | ruff | 0.17.1 | MIT |
| notebook | ipykernel | 7.4.0 | BSD 3-Clause |
| notebook | jupyterlab | 4.6.6 | BSD |
| notebook | nbconvert | 7.17.2 | BSD 3-Clause |

All 51 runtime packages with their exact versions, as `uv` installs them on Windows (their licences are in the table after the next command):

```text
altair==6.3.0 anyio==4.16.0 attrs==26.1.0 certifi==2026.10.23 charset-normalizer==3.5.2
click==8.5.1 cloudpickle==3.1.3 contourpy==1.4.0 cycler==0.12.1 et-xmlfile==2.0.0
fonttools==4.68.0 h11==0.16.0 httptools==0.9.0 idna==3.20 itsdangerous==2.2.0 jinja2==3.1.6
joblib==1.6.0 jsonschema==4.26.0 jsonschema-specifications==2025.9.1 kiwisolver==1.5.1
markupsafe==3.0.4 matplotlib==3.10.9 narwhals==2.29.0 numpy==2.2.6 openpyxl==3.1.5
packaging==26.3 pandas==2.3.3 pillow==12.3.0 protobuf==7.36.2 pyarrow==25.0.1 pydeck==0.9.3
pyparsing==3.3.3 python-dateutil==4.0.0 python-multipart==0.0.34 pytz==2026.6 pyyaml==6.0.3
referencing==0.37.0 requests==2.34.2 rpds-py==2026.9.1 scikit-learn==1.7.2 scipy==1.18.1
starlette==1.10.0 streamlit==1.65.0 threadpoolctl==3.8.0 toml==0.10.2 typing-extensions==4.16.0
tzdata==2026.6 urllib3==2.8.0 uvicorn==0.54.0 watchdog==6.0.0 websockets==17.4
```

You can print this list yourself with the command below; for the notebook tools, use `--only-group notebook` instead of `--no-dev`. The option `--no-emit-project` leaves out the helper itself; without it, the first line is `-e .`:

```powershell
uv export --frozen --no-dev --no-hashes --no-header --no-annotate --no-emit-project
```

Your IT can also give this list to its own scanner for known security problems. We did not run a vulnerability scan ourselves.

### Licences of the 51 runtime packages

We listed these on 20 Nov 2026 with the tool pip-licenses, in the `code` folder. Each licence is shown the way the package itself states it. Two of them are not MIT, BSD, Apache 2.0 or PSF: certifi (Mozilla Public License 2.0) and pillow (MIT-CMU, a permissive licence). We are students, not lawyers, so please let your own licence check decide.

| Package | Version | Licence (as the package states it) |
|---|---|---|
| altair | 6.3.0 | BSD License |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| certifi | 2026.10.23 | Mozilla Public License 2.0 (MPL 2.0) |
| charset-normalizer | 3.5.2 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| cloudpickle | 3.1.3 | BSD-3-Clause |
| contourpy | 1.4.0 | BSD-3-Clause |
| cycler | 0.12.1 | BSD License |
| et-xmlfile | 2.0.0 | MIT License |
| fonttools | 4.68.0 | MIT |
| h11 | 0.16.0 | MIT License |
| httptools | 0.9.0 | MIT |
| idna | 3.20 | BSD-3-Clause |
| itsdangerous | 2.2.0 | BSD License |
| jinja2 | 3.1.6 | BSD License |
| joblib | 1.6.0 | BSD-3-Clause |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| kiwisolver | 1.5.1 | BSD License |
| markupsafe | 3.0.4 | BSD-3-Clause |
| matplotlib | 3.10.9 | Python Software Foundation License |
| narwhals | 2.29.0 | MIT |
| numpy | 2.2.6 | BSD License |
| openpyxl | 3.1.5 | MIT License |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause |
| pandas | 2.3.3 | BSD License |
| pillow | 12.3.0 | MIT-CMU |
| protobuf | 7.36.2 | 3-Clause BSD License |
| pyarrow | 25.0.1 | Apache-2.0 |
| pydeck | 0.9.3 | Apache License 2.0 |
| pyparsing | 3.3.3 | MIT |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| python-multipart | 0.0.34 | Apache-2.0 |
| pytz | 2026.6 | MIT License |
| pyyaml | 6.0.3 | MIT License |
| referencing | 0.37.0 | MIT |
| requests | 2.34.2 | Apache Software License |
| rpds-py | 2026.9.1 | MIT |
| scikit-learn | 1.7.2 | BSD-3-Clause |
| scipy | 1.18.1 | BSD License |
| starlette | 1.10.0 | BSD-3-Clause |
| streamlit | 1.65.0 | Apache-2.0 |
| threadpoolctl | 3.8.0 | BSD-3-Clause |
| toml | 0.10.2 | MIT License |
| typing-extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| urllib3 | 2.8.0 | MIT |
| uvicorn | 0.54.0 | BSD-3-Clause |
| watchdog | 6.0.0 | Apache Software License |
| websockets | 17.4 | BSD-3-Clause |

To list them yourself, run the command below. The first time, it downloads pip-licenses from pypi.org. Its list then also shows the test tools, pip-licenses' own packages and our helper itself, `ceva-ticket-helper`. The helper shows up with the licence `UNKNOWN`, because the terms for our own code are not agreed yet (see the start page):

```powershell
uv run --with pip-licenses pip-licenses --format=markdown --with-urls
```

## Ollama and the two models

Ollama (MIT licence) is the program that runs the two local models on the same machine. Install the Windows version from ollama.com; we tested 0.40.15 and 0.40.16. The words model does not need Ollama, because it runs inside Python with scikit-learn. So without Ollama the rules and the words model still work; only bge-m3 and the draft are then off.

| | Meaning model | Draft model (prototype) |
|---|---|---|
| Ollama tag | `bge-m3` (installed as `bge-m3:latest`) | `hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M` |
| ID in `ollama list` on our laptop | 790764642607 | (check with `ollama list` after the pull) |
| Made by | BAAI (China) | Mistral AI (France); the 4-bit file is from Mistral AI's own GGUF repository |
| Licence | MIT | Apache 2.0 |
| Parameters | 567 million | 14 billion |
| File | 1.2 GB, 16-bit | about 9.1 GB, 4-bit (Q4_K_M), with the image part |
| In memory while it runs | 0.7 GB | about 9 GB (estimate) |
| Comes from | the Ollama library | Hugging Face |
| Used for | Category and Subcategory, together with the words model | the first message to the warehouse colleague, only when someone asks for it |
| What our code sends with each call | text cut at 2,000 characters, `num_ctx` 2048 | temperature 0, seed 42, `num_ctx` 8192, at most 300 answer tokens, thinking off, JSON answer |

bge-m3 comes from its page in the Ollama library (ollama.com/library/bge-m3), and the draft model from the Hugging Face repository mistralai/Ministral-3-14B-Instruct-2512-GGUF, file Q4_K_M. The model cards on those pages are the makers' own description.

We did not train or change either model. The meaning model's tag comes from `CEVA_EMBED_MODEL` (default `qwen3-embedding:4b`, see the settings below), and the training accepts only Qwen3-Embedding or bge-m3 (decision 0012; the scores in this document are bge-m3's). The draft model's tag comes from `CEVA_DRAFT_MODEL` (default `hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M`, see the settings below).

Install the two models once. This needs internet; we did not run it on 20 Nov, because both were already installed:

```powershell
ollama pull qwen3-embedding:4b
```

```powershell
ollama pull hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M
```

Then compare the IDs with the table above:

```powershell
ollama list
```

If an ID is different, the model file has changed since we tested, and our results were not made with that file.

Ollama checks online for its own updates. Between 11 and 19 Nov 2026 ours moved from 0.40.15 to 0.40.16 by itself. Your IT may want to control updates. What we know about that, and what to check after an update, is in the section "Updating" below.

### Ollama settings

These settings belong to Ollama, not to our code. We took the column "on our laptop" from the start-up line in Ollama's log (started 19 Nov 2026, 17:56), so it shows what the speed runs of 19 and 20 Nov used.

| Ollama setting | On our laptop | Our advice |
|---|---|---|
| `OLLAMA_NO_CLOUD` | 1 | Must be 1: it switches off Ollama's cloud features (remote inference and web search). |
| `OLLAMA_HOST` | 127.0.0.1:11434 (Ollama's default) | Leave it. Never 0.0.0.0, which would open Ollama to the network. |
| `OLLAMA_DEBUG` | not set (normal log level) | Leave it unset, so Ollama's log stays short. |
| `OLLAMA_MAX_LOADED_MODELS` | 1 | Set 2, so bge-m3 and the draft model can both stay loaded. With 1, Ollama unloads one to load the other, and every switch costs seconds. We have not measured the helper with 2. |
| `OLLAMA_KEEP_ALIVE` | 30m | As tested. Ollama's default is 5m; after that the next call loads the model again. |
| `OLLAMA_FLASH_ATTENTION` | 1 | As tested. |
| `OLLAMA_KV_CACHE_TYPE` | q8_0 | As tested. The 3.3 GB of the draft model was measured with it. |
| `OLLAMA_NUM_PARALLEL` | 1 | As tested: Ollama answers one request at a time. |
| `OLLAMA_CONTEXT_LENGTH` | 8192 | Not needed: our code sends its own `num_ctx` with every call. |
| `OLLAMA_MODELS` | a folder on a second drive | Any local folder with room for 3.7 GB. |

On Windows these are user environment variables. You set one like this; afterwards, quit Ollama from the tray and start it again:

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_NO_CLOUD", "1", "User")
```

### Check Ollama

First the version:

```powershell
ollama --version
```

Next, check that Ollama listens on 127.0.0.1 only. `LocalAddress` must be `127.0.0.1`; if it shows `0.0.0.0` or `::`, Ollama is open to the network:

```powershell
Get-NetTCPConnection -LocalPort 11434 -State Listen
```

Then check that Ollama itself started with the cloud features off. This prints `True` when they are off:

```powershell
(Select-String -Path "$env:LOCALAPPDATA\Ollama\server.log" -Pattern "server config" | Select-Object -Last 1).Line -match "OLLAMA_NO_CLOUD:true"
```

Last, the whole set-up in one go. The command below prints the code hash, the `uv.lock` hash, Python, the 9 pinned packages, our settings, the rules, and where the supplier list came from. It also prints the count and a short code of the list in `src\ceva_helper\lists\suppliers.py` (that list is left out of the code hash, because it holds your data), the model file, and whether Ollama has both models. Its `OLLAMA_NO_CLOUD` line shows the PowerShell window, not the running Ollama, so use the check above for that:

```powershell
uv run ceva-check-setup
```

## Network: what talks to what

| From | To | What goes over it | When |
|---|---|---|---|
| The helper | Ollama, `http://127.0.0.1:11434` | the email text for bge-m3; the masked email for the draft model | the field models and the draft |
| The browser on the same machine | the Streamlit page, `http://127.0.0.1:8501` | the page | `ceva-app` or `ceva-topdesk-page` |
| `ceva-topdesk-test` and `ceva-topdesk-page` | your TOPdesk API, `https://<host>/tas/api` | read requests (GET): a login check, the ticket list with nine fields (with `--no-id`), and the label lists of Category, Subcategory, Call Type and Operator Group (the command only with `--labels`, the page always; never the supplier list). Never the caller. | the read-only test only |
| The Ollama program | the internet | a check for its own updates, without ticket text | while Ollama runs |
| The installers, uv and `ollama pull` | `ollama.com` and `astral.sh` (the installers), `pypi.org` and `files.pythonhosted.org` (packages), uv's own Python download (only when no Python 3.12 is installed), the Ollama library and Hugging Face (the models) | programs, packages and model files | install only |

Apart from these, nothing leaves the machine at run time. No ticket text goes to any other service or AI provider.

We also put a guard around Ollama. Every call to Ollama skips the proxy settings of the machine, so a company or guest proxy never gets the email text. When `OLLAMA_URL` points at another computer than 127.0.0.1, localhost or ::1, the training and the TOPdesk tools stop, and the agent card (`ceva-app`) switches the meaning model and the draft off. This is done by `settings.local_ollama_only()` and by the TOPdesk tools' own check, and both are covered by tests.

For TOPdesk there are rules too. The address must start with `https://`; plain `http://` is only accepted for 127.0.0.1, the made-up fake TOPdesk. Redirects are refused, so the login can never be sent to another address. The calls to your TOPdesk do use the machine's normal proxy settings; only the local fake TOPdesk skips the proxy.

For the firewall: nothing listens on the network. Streamlit (started by the two page commands, see "Ports" below), Ollama and the fake TOPdesk all bind to 127.0.0.1. Outgoing, the run needs only HTTPS to your TOPdesk host, and only for the read-only test.

### Install behind a proxy or without internet

Our own install was on a laptop with open internet. We did not test a company proxy, a machine where scripts from the internet are blocked, or a machine without internet. This is what we can tell you:

- For the install only, these hosts need to be allowed: `astral.sh` (the uv installer, which fetches uv from `github.com`), `pypi.org` and `files.pythonhosted.org` (packages), `ollama.com` (the Ollama installer), and the Ollama library and Hugging Face (the models). We did not list the download hosts behind the last two, because they can change. uv downloads a Python only when the machine has no Python 3.12.
- The uv install line runs a script straight from the web, so it may be blocked. In that case, uv 0.11.17 is also available as a zip on its GitHub releases page (`uv-x86_64-pc-windows-msvc.zip`, with a checksum file next to it). Your IT can check the checksum and put `uv.exe` on the PATH. We did not try this route.
- To get the packages through a proxy, set your proxy for the PowerShell window with `$env:HTTPS_PROXY = "http://<proxy address>:<port>"`. If your network inspects HTTPS, add `--system-certs` to `uv sync --locked`, so uv trusts the Windows certificate store.
- The models work differently: `ollama pull` downloads through the Ollama program, not through PowerShell. Ollama's own documentation says to set `HTTPS_PROXY` as an environment variable for Ollama and to start Ollama again. We did not try this. Never set `HTTP_PROXY` for Ollama, because the helper talks to it over plain HTTP on 127.0.0.1.
- A machine with no internet at all we did not test. Two things would have to be copied from a machine that has them: the packages (uv's cache folder, or a folder of package files your IT builds from the list on this page), and Ollama's model folder with the two models.

## Ports

| Port | What | Bound to |
|---|---|---|
| 8501 | the Streamlit page (`ceva-app` or `ceva-topdesk-page`), Streamlit's default | 127.0.0.1, with `--server.address 127.0.0.1` (built into both commands) |
| 11434 | Ollama | 127.0.0.1 (Ollama's default) |
| a free port, picked at start | the made-up fake TOPdesk (only `--dry-run`, the rehearsal tick box on the page, and `ceva-fake-topdesk` run alone as in section 5a of the run guide) | 127.0.0.1 |
| 443, outgoing (unless the API address names another port) | your TOPdesk API over HTTPS | not applicable |

The two page commands, `ceva-app` and `ceva-topdesk-page` (`src\ceva_helper\apps\launch.py`), always start Streamlit with three options. `--server.address 127.0.0.1` keeps it on this machine. `--browser.gatherUsageStats false` stops Streamlit's own usage statistics from going out. And `--server.headless true` stops Streamlit from asking for an email address the first time it runs, since an address typed there would go to Streamlit. Because of that last option the browser does not open by itself, so open `http://127.0.0.1:8501` yourself. Other Streamlit options are passed on. An option `--server.address` is refused (exit code 4), so a page cannot be opened to the network by mistake. To run both pages at once, give the second one `--server.port 8502`:

```powershell
uv run ceva-topdesk-page --server.port 8502
```

**On a server (a container on a cluster).** There `127.0.0.1` means "only inside this container", so nothing outside could open the page. For that case, and only that case, the address comes from an environment variable: `CEVA_SERVER_ADDRESS` (for example `0.0.0.0`). Without it the address stays `127.0.0.1`, so a laptop needs no setting and is safe. The page shows CEVA ticket text, so any address that is not a loopback address needs a password in `CEVA_APP_PASSWORD`: the launcher refuses to start without it (exit code 5), and the page shows only a password box until the right password is typed (`src\ceva_helper\apps\login.py`). Set the password in the platform (for example the stack's environment variables in Portainer), never in the repository. It is one shared password, compared in constant time; wrong tries are slowed down and locked after five in a minute; it is not a user system, and it travels as plain HTTP unless the platform puts HTTPS in front of the page. An option `--server.address` on the command line is still refused. Whether a page with CEVA ticket text may run on a shared platform is for CEVA to decide, not the code.

## Our settings

Our settings below are environment variables, so you never need to edit the code for them. This includes the draft model: the draft and `ceva-check-setup` both read it from `CEVA_DRAFT_MODEL`. Only one thing is set in a file instead: the templates, label spellings, mailboxes and history window (`src\ceva_helper\core\registry.yaml`). In PowerShell, `$env:CEVA_DATA_DIR = "<data folder>"` sets a variable for that window only. In the table, `<data>` means the data folder.

| Variable | Default | Read by | What it does |
|---|---|---|---|
| `CEVA_DATA_DIR` | the folder `data` in the `code` folder | `settings.py`, so every command | The data folder: your files (01, 02, 03) and our folders (10, 11). |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | `settings.py` | Where Ollama is. Only 127.0.0.1, localhost or ::1 are accepted. |
| `CEVA_SERVER_ADDRESS` | `127.0.0.1` | `launch.py` (`ceva-app`, `ceva-topdesk-page`) | Where the page listens. Only for a server: `0.0.0.0`. Any address that is not a loopback address needs `CEVA_APP_PASSWORD`. |
| `CEVA_APP_PASSWORD` | not set | `launch.py`, `login.py` | The password of the page. Not set on a laptop: no password box. Needed when `CEVA_SERVER_ADDRESS` is not a loopback address. Set it in the platform, never in the repository. |
| `CEVA_EMBED_MODEL` | `qwen3-embedding:4b` | `settings.py` (meaning model, training) | The Ollama tag of the meaning model. Training accepts only Qwen3-Embedding tags (`qwen3-embedding:0.6b`, `:4b`, `:8b`) and `bge-m3` (or `bge-m3:latest`); decision 0012, not measured yet. |
| `CEVA_DRAFT_MODEL` | `hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M` | `settings.py` (the draft, `ceva-check-setup`) | The Ollama tag of the draft model. `ceva-check-setup` prints it and says whether Ollama has it. All our draft results were measured with the default, so please change it only together with us. |
| `CEVA_DRAFT_BACKEND` | `ollama` | `settings.py` (the draft, `ceva-check-setup`, the benchmark) | Which local server writes the draft: `ollama` (what all our results used) or `vllm` (a local vLLM server, decision 0008, not benchmarked). With `vllm`, `CEVA_DRAFT_MODEL` is a model id of that server (default `Qwen/Qwen3-8B`) and the meaning model still runs in Ollama. |
| `VLLM_URL` | `http://127.0.0.1:8000` | `settings.py` (the draft) | Where vLLM is, only used with `CEVA_DRAFT_BACKEND=vllm`. Only 127.0.0.1, localhost or ::1 are accepted, like `OLLAMA_URL`, unless `CEVA_VLLM_TRUSTED_HOSTS` names the host. |
| `CEVA_VLLM_SERVERS` | empty | `settings.py` (the draft) | Only with `CEVA_DRAFT_BACKEND=vllm`: one vLLM server per draft button, as `model@address` pairs separated by commas (decision 0011). Every address must be this laptop or listed in `CEVA_VLLM_TRUSTED_HOSTS`. Empty: the one server `VLLM_URL`. |
| `CEVA_VLLM_TRUSTED_HOSTS` | empty | `settings.py` (the draft) | Only for the platform (decision 0011): the one plain service name (for example `ceva-vllm`) that `VLLM_URL` may use besides this laptop. No dots, no address; never applies to `OLLAMA_URL`. |
| `CEVA_DRAFT_TIMEOUT` | `180` | `settings.py` (the draft) | Seconds the draft waits for the model (at most 86400). The stack file does not set it (the GPU service answers well within 180 s); the earlier CPU setup of decision 0010 set 900 because the first draft also loaded the model. |
| `CEVA_HIDE_EANS` | empty | `settings.py` (the agent card) | Set to `1` to hide every 13-digit number on the agent card ("[13-digit number hidden]"). By default the real EANs are shown, in the email text and in the draft. |
| `CEVA_TICKETS_FILE` | `<data>\01 Tickets\2026-10-05 Logged tickets 2025-2026 (with Site).xlsx` | `settings.py` (build) | The ticket list export. |
| `CEVA_TEXT_FILE` | `<data>\02 Request and Action text\2026-10-03 Requests-actions 2025-2026 (anonymized, UTF-8).csv` | `settings.py` (build) | The export with the first email and the trail. |
| `CEVA_TEST_START` | `2026-07-01` | `settings.py` (build) | The build learns from tickets before this day and tests on the ones from it. A model file trained with another test start is refused. After a new export, train again: an old file with the same test start still loads. |
| `CEVA_TEXT_MODE` | `export` | `pipeline.py` | `export` = text like your anonymised export (ITEM and PERSON codes); `live` = text as it sits in TOPdesk. The build and the training refuse `live`. The TOPdesk tools ignore this variable and use `--text-mode` (or the switch on the page). |
| `CEVA_SUPPLIER_FILE` | not set: then the dictionary in `src\ceva_helper\lists\suppliers.py` when it is filled, else `<data>\03 Reference\Suppliers V2.xlsx` | `supplier_names.py` | A supplier list file (supplier number to TOPdesk name) that wins over `suppliers.py`. Leave it unset once `suppliers.py` is filled. Without any list the Supplier stays a number. |
| `CEVA_RULES_FILE` | `src\ceva_helper\core\rules\learned_rules.json` | the TOPdesk tools, `ceva-measure-speed`, `ceva-check-setup` | The learned rules (rule tables, no ticket text), used when the data folder has no store in folder 10. |

### Options of the read-only test

`ceva-topdesk-test` reads no other environment variables of ours than the ones above. These are its options; the page `ceva-topdesk-page` asks the same things in its sidebar:

| Option | Default | What it does |
|---|---|---|
| `--base-url` | none (needed unless `--dry-run`) | The API address, like `https://<host>/tas/api`. |
| `--from`, `--to` | 30 days ago, today | Creation days to read, as UTC days. |
| `--max-tickets` | 500 | Never read more tickets than this. |
| `--page-size` | 100 | Tickets per request (1 to 10000). |
| `--no-id` | off | Ask nine fields instead of ten (no internal TOPdesk id). Our advice: use it. |
| `--text-mode` | `export` | `export` or `live`; the shape check advises which one fits. |
| `--entry` | `oldest` | Which email to use when one request text holds several: `oldest`, `newest` or `whole`. |
| `--labels` | off | Also read the label lists of Category, Subcategory, Call Type and Operator Group (never the supplier list). |
| `--field-models` | off | Also run the two field models. Only with your agreement. |
| `--shape-only` | off | Stop after the shape check. |
| `--drop-extra-fields` | off | Go on without fields that were not asked for. A caller field always stops the run. |
| `--supplier-file` | `CEVA_SUPPLIER_FILE`, else `src\ceva_helper\lists\suppliers.py` when it is filled, else `<data>\03 Reference\Suppliers V2.xlsx` | A supplier list file to use instead. |
| `--dry-run`, `--dry-run-shape` | off, `export` | Practise on the made-up fake TOPdesk on 127.0.0.1; no login. |

Two things are fixed in the code: it waits at most 60 s for one answer, and it pauses 0.2 s between two pages.

## Where data and model files live

| What | Where | Made by |
|---|---|---|
| Your exports and your supplier list | `<data>\01 Tickets`, `<data>\02 Request and Action text`, `<data>\03 Reference` | you |
| The simulated TOPdesk and the helper store (`simulated_topdesk.sqlite`, `helper_store.sqlite`) | `<data>\10 Simulated TOPdesk (Plan B)` | `ceva-build` |
| The trained model file (`field_model.joblib`) and the vector cache (`embeddings_bge_m3_c.npz`) | `<data>\10 Simulated TOPdesk (Plan B)` | `ceva-train` |
| Example messages for the draft (`first_message_to_colleague.parquet`), optional: without it the draft runs without examples | `<data>\11 First message to colleague` | made from the export by our team (not in this package); a made-up one by `ceva-made-up-data` |
| Made-up data | `code\made_up_data` (default) | `ceva-made-up-data` |
| The learned rules: the Type texts and site spellings from emails with their labels, plus the zero code of the anonymised export. No ticket text, no person, seller or supplier | `code\src\ceva_helper\core\rules\learned_rules.json` | `ceva-export-rules` |
| Your supplier list as a dictionary (filled from your supplier list file) | `code\src\ceva_helper\lists\suppliers.py` | `ceva-import-suppliers`, from your supplier list file |
| Your warehouse list (compound name, city, site name), used first for the Operator Group | `code\src\ceva_helper\lists\warehouses.py` | typed by hand; you can add or change rows |
| The Python packages, the helper's link to its code and the 13 command files (`.venv\Scripts\ceva-*.exe`) | `code\.venv` | `uv sync` |
| The two models | Ollama's model folder (`OLLAMA_MODELS`) | `ollama pull` |

Data and model files never go into git. If you keep the code in git, `.gitignore` already leaves out `data/`, `made_up_data/`, `.venv/`, `dist/` and every `*.sqlite`, `*.joblib`, `*.npz`, `*.jsonl`, `*.csv`, `*.parquet`, `*.xlsx` and `*.pkl` file. The one it does not leave out is `src\ceva_helper\lists\suppliers.py`. Once filled, that file holds your supplier list, so keep it on your own machines and never in a shared or public place. A wheel or source archive of the helper made with `uv build` leaves that file out on purpose (`source-exclude` in `pyproject.toml`).

The trained model file and the vector cache are made from ticket text, so treat them like the data. The build and the training both write only into folder 10, and the pages and the TOPdesk tools write no data. There is one exception, by Python and the test tools: they save compiled copies of code and small caches in the `code` folder. The first time a command runs, Python saves compiled copies of the helper's code in `__pycache__` folders under `src\ceva_helper`. The tests and the code checks add `tests\__pycache__`, `.pytest_cache` and `.ruff_cache`. They hold code only, no data. In the window of the TOPdesk tools the run guide sets `PYTHONDONTWRITEBYTECODE`, so there Python saves none of them.

One file is different: `src\ceva_helper\fields\words_toolkit.py`, the words toolkit. The helper uses it as a library. Its own commands (check, train, audit, labels, apply) are not part of this handover. They expect a data file that is not in this package, and they write files with ticket text into the folder you run them from. So do not run it directly.

## Remove it again

When a trial is over, this table lists everything the helper and its tools leave on the machine, and how to remove it. Stop the pages and Jupyter first (Ctrl+C). The paths are the ones from [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md). We tried the two folder commands on a made-up copy on 20 Nov 2026. The others we did not run, because we still use Ollama, the models and uv on our laptop; they are the programs' own commands.

| What | Where | How to remove it |
|---|---|---|
| Your data and everything made from it: the exports, folder 10 (store, trained file, vector cache), and any score or fingerprint files you saved | `C:\ceva-helper\data`, and where you saved those files | `Remove-Item -Recurse -Force C:\ceva-helper\data`, and delete the saved files |
| The code, the packages and the 13 commands (`.venv`), made-up data, notebook checkpoints, a filled `src\ceva_helper\lists\suppliers.py` | `C:\ceva-helper\code` | `Remove-Item -Recurse -Force C:\ceva-helper\code` |
| The two models | Ollama's model folder (`OLLAMA_MODELS`, else `.ollama\models` in the user profile) | `ollama rm bge-m3` and `ollama rm hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M` |
| Ollama and its log | the Ollama program; `%LOCALAPPDATA%\Ollama` (logs); `.ollama` in the user profile | uninstall Ollama in Windows Settings, then delete the two folders |
| The Ollama setting | user environment variable | `[Environment]::SetEnvironmentVariable("OLLAMA_NO_CLOUD", $null, "User")` |
| uv's download cache | the folder that `uv cache dir` prints | `uv cache clean` |
| A Python that uv downloaded (only when the machine had no Python 3.12) | the folder that `uv python dir` prints | `uv python uninstall 3.12` |
| uv itself | `.local\bin` in the user profile (on our laptop) | delete `uv.exe`, `uvx.exe` and `uvw.exe` there |
| Small settings files of Streamlit and Jupyter | `.streamlit`, `.jupyter` and `.ipython` in the user profile, `%APPDATA%\jupyter` | delete the folders, if nothing else on the machine uses them |

We searched the code for every place that writes a file. Our own code writes only into the data folder, into `code\made_up_data` for made-up data, into `code\src\ceva_helper\core\rules\learned_rules.json` when you run `ceva-export-rules`, and into `code\src\ceva_helper\lists\suppliers.py` when you run `ceva-import-suppliers`. Besides that, Python and the test tools add `__pycache__`, `.pytest_cache` and `.ruff_cache` in the `code` folder (compiled code and caches, no data). `uv sync` writes `.venv`, with the 13 command files in `.venv\Scripts`. It makes no registry keys, no Windows services and no scheduled tasks. The installers of uv and Ollama are not ours; what they add (for example the folder on the PATH and Ollama's start with Windows) is removed by their own uninstall steps.

## Updating

Apart from Ollama's own move from 0.40.15 to 0.40.16, we have not done a package or Ollama update on this copy ourselves. These are the steps we would follow.

Before any update, close the pages and the fake TOPdesk, because Windows does not let uv replace a command file while it runs. Section 1 of [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#1-the-commands-in-one-table) has the repair, in case it happens.

**When a package needs a newer version** (for example for a security fix):

1. Change the pinned version in `pyproject.toml`.
2. Run `uv lock`, then `uv sync --locked`.
3. Run `uv run pytest -q`; all 327 tests must pass.
4. Build and train again. A trained file made with another scikit-learn version is refused, so after a scikit-learn change this is needed anyway.
5. Compare the printed scores with those of the run before the update. For that, save the output of the build and the training before you update, for example by adding `| Tee-Object C:\ceva-helper\scores_before.txt` to the commands of section 7 of [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#7-your-own-export-optional). They print counts and shares only, no ticket text. The scores should be the same; if they are not, the update changed the helper's answers.
6. Note the new `uv.lock` hash that `ceva-check-setup` prints.

**When Ollama updated itself, or your IT updated it:**

1. Run `ollama --version` and `ollama list`: the two model IDs must still be the ones in the table above.
2. Run the check that the cloud features are off (section "Check Ollama").
3. Run `uv run ceva-check-setup` and `uv run pytest -q`.
4. Do one training run on the same data; the tables should be the same as before.

**Stopping Ollama's own updates.** We do not know of a setting for this that we have tested. We also did not test the helper with Ollama's outgoing internet blocked in the firewall. The helper itself only calls Ollama on 127.0.0.1, so we expect it to keep working, but we have not measured that. If your IT blocks it, please run section 4 of [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#4-try-it-with-made-up-data) again, with `ceva-train` without `--words-only` (that uses bge-m3 in Ollama), and tell us the result.

## Security notes

- The helper is meant for one user at a time. The pages and Ollama have no sign-in of their own: they trust everyone on the same machine. On a laptop with one user that is fine. On a shared machine with several signed-in users (for example a server with several remote desktop users), every one of them can open the page on port 8501 and call Ollama on port 11434, and so read ticket text. So run the helper where only one person is signed in. Several agents on one machine is not built.
- Keep the data folder on an encrypted disk (BitLocker), and limit the folder to the Windows user who runs the helper.
- On install rights: on our laptop uv and Ollama both sit in the user profile (`.local\bin` and `AppData\Local\Programs\Ollama`). We did not test an install on a machine with restricted rights, or one where IT blocks scripts from the internet; see [Install behind a proxy or without internet](#install-behind-a-proxy-or-without-internet).
- Only load a model file trained on the same machine, because a joblib file can run code when it is loaded. We do not hand over a trained file; you train it on your machine with `ceva-train`.
- The token is typed, never stored. `ceva-topdesk-test` asks for the login name and the application token at the start, and the token goes into a hidden prompt. If the window cannot hide it, the command stops instead of asking. Use PowerShell or Windows Terminal, not Git Bash, a notebook or the run window of an editor. The token lives in memory only and is never printed or saved. Where the token is kept on your side is your IT's choice; our code never stores it.
- The page `ceva-topdesk-page` asks for the token in a password field. It stays in the page's memory until you press "Forget login and tickets" (which empties the login boxes and removes the tickets) or stop the page. When you are done, do all three: press the button, close the browser window and stop the page with Ctrl+C. Open the page in a private browser window.
- Towards TOPdesk everything is read only. All calls go through one function that sends GET requests only, and there is no code for any other kind of request. The tools never ask for the caller, and they stop when TOPdesk sends a caller field anyway. Read rights are enough for the API account.
- The TOPdesk tools (the command and the page) write no file: no log, no table, no cache, no bytecode. The run guide sets `PYTHONDONTWRITEBYTECODE=1` in their window, so Python writes no compiled copy of the code either. They print counts only. Do not send their output to a file (no `>` and no `Tee-Object`).
- Ollama stays local and quiet: `OLLAMA_NO_CLOUD=1`, `OLLAMA_HOST` left at 127.0.0.1, and `OLLAMA_DEBUG` not set.
- The draft is off by default. It masks numbers, codes, EANs, dates, email addresses and the export's name codes, but it does not detect real names yet. So it should only run on anonymised text, and only with your OK.
