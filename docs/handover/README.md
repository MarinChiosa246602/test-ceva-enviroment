# CEVA ticket helper: start here

> **In this repository.** These are the handover documents of the package we give CEVA. In the package they sit next to a `code` folder; here that `code` folder is the top folder of the repository. So run the commands in the top folder, and read `code\src\ceva_helper` as `src\ceva_helper`. The page of the `code` folder is [code_README.md](code_README.md), and the one PDF of the documents is not in the repository. The repository also holds our own research code and checks, so `uv run pytest -q` runs more tests here than in the package, and `ceva-check-setup` shows the `uv.lock` code of the repository.

## What this is

We built this helper for the Account Support team. For each ticket it reads the first email and proposes five TOPdesk fields: Category, Subcategory, Call Type, Operator Group and Supplier. It also checks the email against the bol template and lists earlier tickets about the same product from the last 60 days. It can also draft the first message to the warehouse colleague. That draft is a prototype and only runs when someone asks for it.

The idea behind all of it: a model proposes, an agent confirms. Every proposal shows where it came from, and the agent can change it.

Everything runs on one Windows laptop: Python, plus two local models in Ollama on the same laptop. If Ollama is not there, the rules and the words model still work.

We tested the helper on 5,174 tickets of your anonymised export that it never learned from (created 1 Jul to 25 Sep 2026; run of 8 Nov 2026). On 93.1% of all those tickets it proposed the right Category, and on 2.9% a wrong one. On the rest it proposed nothing, and the agent chose as today.

One thing to know up front: nothing in this package is ready yet for daily use on text as it sits in TOPdesk.

## What is in the package

This is the folder we share with you through Teams:

```
For_CEVA\
  README.md                              this page
  CEVA_SSA_Helper_Documents_2026-11-26.pdf   this page and documents 1 to 3 in one PDF
  docs\
    1_How_the_helper_works.md            the steps from email to proposal, and how the three sources decide
    2_Environment_and_requirements.md    Python, packages, Ollama, the models, the machine it needs
    3_How_to_run_it_yourself.md          the run guide: the commands, made-up data, your TOPdesk test
                                         environment (read-only), the supplier and warehouse lists,
                                         your own export
    4_Monitoring.md                      the weekly check of categories and volumes: what it
                                         tracks, the limits and why, who acts on a flag
  code\                                  the helper as a project you can run (start with code\README.md)
    src\ceva_helper\                     the helper itself, one Python package
      core\                              the engine: reads the email and proposes the fields
      lists\                             your supplier list and your warehouse list
      fields\                            the two field models (words and meaning)
      commands\                          the commands you run, one file each
      topdesk\                           the read-only TOPdesk test and the made-up fake TOPdesk
      apps\                              the two pages
    tests\                               the tests, on made-up data only
    notebook\                            Pipeline_walkthrough.ipynb: the helper step by step, on made-up emails
```

You will also find this page and the three documents in `docs` together in one PDF. Keep `docs` and `code` next to each other, otherwise the links between them stop working. When you copy a command, take it from the `.md` files rather than from the PDF, because in the PDF a long command can break over two lines.

## Who reads what

Not everyone needs every document. This is where we would start:

| Reader | Read |
|---|---|
| Account Support managers | this page, then [1_How_the_helper_works.md](1_How_the_helper_works.md) |
| IT | this page, then [2_Environment_and_requirements.md](2_Environment_and_requirements.md) and [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md) |
| Data & Analytics team | this page, then documents 1 to 4 in order |
| Account Support team lead | [4_Monitoring.md](4_Monitoring.md), sections 3 and 5: the weekly flags and what you do with them |
| Whoever runs the helper | this page, then [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md) |

## Try it in ten minutes, with made-up data

This first run does not touch your data: the command makes up every ticket, name and number itself. All you need is a Windows laptop with PowerShell, internet for the first install, and uv. Section 2 of [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#2-what-you-need) shows how to install uv; open a new PowerShell window after the install. You do not need Ollama for this. Section 4 of that document walks through the same steps with more explanation, and [section 1 of that document](3_How_to_run_it_yourself.md#1-the-commands-in-one-table) has all 13 commands of the helper in one table, with a second form for when your IT blocks program files.

Open PowerShell in the `code` folder (the one with `pyproject.toml`) and run the commands below one at a time.

1. Install the helper and the exact package versions it needs. This also creates the helper's commands, such as `ceva-build`. The first time, uv has to download the packages, so give it a few minutes.

```powershell
uv sync --locked
```

2. Make 2,000 made-up tickets. They are written to `code\made_up_data`.

```powershell
uv run ceva-made-up-data
```

3. Tell the helper where to find that data. This setting only holds for this PowerShell window.

```powershell
$env:CEVA_DATA_DIR = "$PWD\made_up_data"
```

4. Build the simulated TOPdesk and let the helper learn its rules. When it is done, it prints the scores of the rules.

```powershell
uv run ceva-build
```

5. Train the words model, which prints its own scores.

```powershell
uv run ceva-train --words-only
```

6. Start the helper page. Only this laptop can reach it. Once PowerShell shows `URL: http://127.0.0.1:8501`, open that address in your browser. To stop the page, press Ctrl+C in PowerShell.

```powershell
uv run ceva-app
```

We built three safe options into `ceva-app`: the page answers on this laptop only (127.0.0.1), Streamlit sends no usage statistics, and Streamlit does not ask for an email address the first time it runs. If port 8501 is already in use, Streamlit takes the next free port and shows it after `URL:`. In that case, open the address it shows.

When we ran this on our laptop on 26 Nov 2026, steps 2 to 5 each took under 10 seconds. The page showed its first ticket within about 15 seconds; until then it can look empty.

What you then see is a TOPdesk-style page with one made-up email at a time. Next to each field are the helper's proposal, the line of the email it came from, and the value the made-up agent chose.

The scores these steps print are made-up results. They say nothing about real tickets.

If you want, you can run two more checks in the same folder. The first one runs all tests, on made-up data only (327 tests, under two minutes on our laptop):

```powershell
uv run pytest -q
```

The second one is the read-only TOPdesk test, against a made-up TOPdesk that runs on this laptop (127.0.0.1). It needs no login and prints counts only:

```powershell
uv run ceva-topdesk-test --dry-run --no-id
```

Run in the window of step 3, this test uses the made-up rules. As long as `src\ceva_helper\lists\suppliers.py` is empty, it also uses the made-up supplier list of step 2: the file `Suppliers V2.xlsx` in `made_up_data` is written by step 2 and is not your file. You will see the command call that list "CEVA's supplier list" and find none of the proposed supplier numbers in it. Both are expected, because the made-up TOPdesk uses other numbers. Nothing of yours is read. When you want to run the helper read-only on your TOPdesk test environment, follow section 5 of [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#5-run-it-against-your-topdesk-test-environment-read-only-api).

One Windows detail to watch: a command that is still running cannot be replaced. So stop the page (Ctrl+C) before you run `uv sync` again, and do not change `pyproject.toml` while a page runs. If it happens anyway, section 1 of document 3 explains how to repair it.

## What it does not do

The helper does not write into TOPdesk. Towards TOPdesk the code only reads (GET requests): it fills no field and adds no note. Before it could ever write, we would need your written OK and a check by your D&A team.

It also sends nothing. No email or message goes out without an agent, and the agent checks every field and writes or edits every message.

And no data leaves the laptop. While the helper runs, its only network calls go to Ollama on the same laptop (127.0.0.1) and, in the read-only test, to your TOPdesk. No ticket text goes to any other service or AI provider. Internet is only needed to install the packages and the models. Ollama itself also checks online for its own updates, but without ticket text.

## What we need from you

To take the helper further, we need a few things from you:

1. Your written OK on the AI use, meaning models on your ticket text and their output shown to agents. We need it for the two field models and, if you want the draft, for the draft model too.
2. A Windows 11 machine inside your network to run it on. That can be a laptop, as we tested, or a virtual machine, which we have not tested; there is no Docker image. We also need to know who looks after it after January.
3. Better test tickets in the test environment: tickets with the five fields filled in, your real operator groups, and a few closed tickets about the same products. We would also like the names of the warehouse and system mailboxes that send to Account Support.
4. Your choice of where the API token should be kept on your machine, what we may log, and what we should delete at the end of the project.
5. One or two sessions with an agent, so we can measure the time per ticket.
6. Your next export, which we would use as the sealed test of the field numbers.
7. Which Mistral model you had in mind, or whether you meant Mistral models in general.
8. Only if you want the helper to fill in the ticket inside TOPdesk: your written OK after a check by your D&A team, and edit rights for our API account, in the test environment only.
9. The terms for our own code (see the next section), agreed between you, the university and our team.

## Who wrote the code, and what you may do with it

We are a student team, and we wrote the code in `code\src\ceva_helper`, `code\tests` and the notebook for this project. You get it as it is, and we will not maintain it after mid-January 2027. The packages, Ollama and the two models keep their own licences, which we list in [2_Environment_and_requirements.md](2_Environment_and_requirements.md).

What you may do with our own code (use it, change it, pass it on) is not written down yet. This folder holds no licence file for it, because we did not want to make up terms ourselves. Please tell us what you need, so that it can be settled with the university before the project ends.
