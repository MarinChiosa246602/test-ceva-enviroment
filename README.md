# CEVA Support Stream Analytics (SSA)

Our helper reads the first email of a ticket for CEVA's Account Support team and prepares the ticket for the agent. This repository holds the helper and the benchmarks that measure it.

BUas Applied Data Science and AI, year 3, semester 1 (September 2026 to January 2027). Client: CEVA Logistics, Account Support for the bol fulfilment operation.

## Contents

1. [The project in short](#the-project-in-short)
2. [Results at a glance](#results-at-a-glance)
3. [Team](#team)
4. [Quick start](#quick-start)
5. [How the helper works: one email through the code](#how-the-helper-works-one-email-through-the-code)
6. [Benchmark 1: Category, Subcategory and the other fields](#benchmark-1-category-subcategory-and-the-other-fields)
7. [Benchmark 2: the draft message (local LLM)](#benchmark-2-the-draft-message-local-llm)
8. [Benchmark 3: closure code, a first test](#benchmark-3-closure-code-a-first-test)
9. [Speed and hardware](#speed-and-hardware)
10. [The read-only TOPdesk test](#the-read-only-topdesk-test)
11. [Evaluation: run history and dashboard](#evaluation-run-history-and-dashboard)
12. [The data we work with](#the-data-we-work-with)
13. [What is in each folder](#what-is-in-each-folder)
14. [The helper package, file by file](#the-helper-package-file-by-file)
15. [Settings](#settings)
16. [The 13 commands](#the-13-commands)
17. [Tests](#tests)
18. [Checks on every pull request](#checks-on-every-pull-request)
19. [The client-data rule](#the-client-data-rule)
20. [How we work](#how-we-work)
21. [Known limits and next steps](#known-limits-and-next-steps)
22. [Where the long documents are](#where-the-long-documents-are)

## The project in short

We are a team of three students (see [Team](#team)). Our client is CEVA Logistics, and within CEVA the Account Support team that handles the exceptions in CEVA's fulfilment work for bol, for both streams (LVB and Own). The project brief puts that team at about 10 agents and about 25,000 tickets a year, all in TOPdesk.

### The problem

bol sends its requests by email, mostly on one of bol's templates, and TOPdesk makes each request a ticket. For each ticket an agent reads the first email and fills in five fields by hand: Category, Subcategory, Call Type (LVB or Own), Operator Group (the site queue) and Supplier. Much of what these fields need is already written in the email. Often the agent then asks a warehouse colleague to check something, for example a count, a measurement or a search on a location. In the one-day sample of 14 Jul 2026, 73 of the 110 tickets needed such a check.

The history of a product is not visible at intake. TOPdesk's similar-ticket suggestion often fails, because the bol form makes the descriptions almost the same, so earlier tickets are searched product by product. CEVA measures success as the time an agent spends per ticket: 1,041 seconds on average, without waiting time.

### What we built

The helper reads the first email of a ticket and prepares the ticket for the agent:

- it proposes the five fields, each with its source, and leaves a field empty when it has no safe answer;
- it checks the email against the bol template (advice only);
- it lists earlier tickets about the same product from the 60 days before, and tickets about it that are still open;
- it can draft the first message to the warehouse colleague. This is a prototype, and it stays off unless someone asks for it.

A model proposes, an agent confirms. The helper only reads: it sends nothing, refuses no email and writes nothing into TOPdesk. It runs on one laptop, and its two local models run in Ollama on that same laptop. We have no access to CEVA's live TOPdesk, so the helper runs on a simulated TOPdesk that we build from CEVA's export, with the emails replayed in time order. Since November we also run it read-only against CEVA's TOPdesk test environment (see [The read-only TOPdesk test](#the-read-only-topdesk-test)).

### The seven needs and where we stand

Account Support named seven needs in a session on 23 Sep 2026, and CEVA set their priority on 16 Oct 2026. The BRD is our scope agreement with CEVA and is built on these needs. We build the Musts first; the Shoulds are cut first when time runs short.

| Need | CEVA's priority | BRD requirements | Status on 19 Nov 2026 |
|---|---|---|---|
| 2. Pre-filled fields | Must | FR6 | In the helper. Still open: the score per language, F1 and a confusion matrix per field, and which number the 85 to 90% target means |
| 6. History check | Must | FR10, FR11 | The 60-day product history is in the helper. Still open: the 90-day view and the report on products that come back |
| 7. Result and reason of a check | Must | FR7, FR8 | Not in the helper. The origin of the discrepancy (FR8) waits for CEVA's list of reasons |
| 1. Template check | Should | FR5 | In the helper |
| 3. Stream and supplier number | Should | FR2, FR3 | In the helper: Call Type and Supplier come from rules (FR2). The supplier lookup (FR3) is partly done |
| 4. Dutch and English | Should | FR15 | Not started |
| 5. Reply suggestions | Should | FR16 | The draft prototype uses a local model, while FR16 asks for a template without one; no model passed our bars yet |

The status column comes from our roadmap of 19 Nov 2026. Results from after that date (26 to 28 Nov) are in the benchmark sections below; other work is in the standup notes. For need 7, the first closure code test of 28 Nov is in [Benchmark 3](#benchmark-3-closure-code-a-first-test).

### Dates

| Date | What |
|---|---|
| Fri 11 Dec 2026 | Feature freeze: the last change of scope. Most BRD deliverables are final on this day (D2 to D4, D6, D8, D9), among them the helper prototype (D6) |
| Fri 15 Jan 2027 | Hand-in, with a final check against the BRD together with CEVA and our mentor |
| 15 to 19 Feb 2027 | Final presentation (third week of February) |

## Results at a glance

Every field score below compares the helper's proposal with the value the agent saved in TOPdesk, on test tickets the helper never learned from. Right and wrong are both counted over all test tickets. The rest of the tickets stay empty, and there the agent fills in the field as today. An empty field costs the agent nothing extra; a wrong one has to be noticed and fixed. [How we test](#how-we-test-the-exam) explains the split and the numbers.

| What | Result | Measured on | Details |
|---|---|---|---|
| Category | 93.1% right, 2.9% wrong (rules alone: 76.0% right, 1.7% wrong) | 5,174 test tickets created 1 Jul to 25 Sep 2026, run of 8 Nov 2026 | [Benchmark 1](#benchmark-1-category-subcategory-and-the-other-fields) |
| Subcategory, together with its Category | 72.4% right, 4.6% wrong, 23.0% Subcategory empty (rules alone: 68.0% right, 5.9% wrong) | the same 5,174 tickets | [Benchmark 1](#benchmark-1-category-subcategory-and-the-other-fields) |
| Call Type | 82.6% right, about 3.3% wrong | 5,189 test tickets, rules only, build of 8 Nov 2026 | [The final numbers per field](#the-final-numbers-per-field) |
| Operator Group | 77.7% right, about 4.0% wrong (before CEVA's warehouse list) | 5,189 test tickets, rules only, build of 8 Nov 2026 | [The final numbers per field](#the-final-numbers-per-field) |
| Supplier | 73.9% right, about 5.4% wrong | 5,189 test tickets, rules only, build of 8 Nov 2026 | [The final numbers per field](#the-final-numbers-per-field) |
| Draft message, the helper's model (Qwen3-4B) | right question on 36.5% of the 200, 90.5% safe drafts, no invented value got through (a draft with one counts as unsafe); misses the 65% bar | 200 real test tickets, 9 Nov 2026, on our laptop; best case | [Results of 9 Nov](#results-of-9-nov-on-our-laptop) |
| Draft message, no model | fixed sentence per Subcategory: right question 55.0%; typical agent message from an older ticket: 62.0% | the same 200 tickets | [Results of 9 Nov](#results-of-9-nov-on-our-laptop) |
| Draft message, bigger models | Ministral 3 14B scores highest of the models run with the same prompt: 57.0% (79.5% safe), and 53.5% (95.5% safe) with the safety fix; both under the 65% bar | the same 200 tickets, university workspace, 26 and 27 Nov 2026 | [Results of 26 and 27 Nov](#results-of-26-and-27-nov-bigger-models-and-a-safety-fix) |
| Draft message, kind-first test | Qwen3-4B with a hint: 63.5% right question, 93.5% safe; 3 tickets under the bar. Test only: not in the helper and not agreed by the team | the same 200 tickets, on our laptop, 26 Nov 2026 | [The kind-first test](#the-kind-first-test-of-26-nov) |
| Closure code, first test | counting (no model): first code right 52.5%, right code among 3 78.0%; Ministral 3 14B 44.0% and 53.5%; Qwen3-4B 38.0% and 55.0% | 200 of 5,094 test tickets, university workspace, 28 Nov 2026 | [Benchmark 3](#benchmark-3-closure-code-a-first-test) |
| Speed per ticket | 0.47 s with the graphics card, 8.25 s on the processor only; without the draft about 0.1 s and 0.2 s | made-up emails, medians, 20 Nov 2026 | [Speed and hardware](#speed-and-hardware) |
| Read-only TOPdesk test | 106 tickets read, 0 errors; right and wrong cannot be scored there yet | CEVA's TOPdesk test environment, rules only, counts as of 16 Nov 2026 | [The read-only TOPdesk test](#the-read-only-topdesk-test) |

How to read the table:

- For Category and Subcategory, "the helper" is our rule plus two models (a words model and the meaning model, Qwen3-Embedding since [decision 0012](docs/decisions/0012-qwen3-embedding-replaces-bge-m3-as-the-meaning-model.md); the measured results below are bge-m3's) that check each other. Call Type, Operator Group and Supplier come from rules only.
- When the helper does fill a field, it matches the agent's value on 93.1% (Supplier) to 97.0% (Category) of those tickets.
- The wrong shares of the three rule fields are worked out as filled minus right, so each one can be 0.1 off.
- The draft numbers are a best case: every contestant got the agent's saved Subcategory. The right question is a keyword check that we have not yet checked by hand, and on 200 tickets one share has a margin of about 7 points. The four bars are in [Benchmark 2](#the-four-bars-set-on-8-nov-before-any-real-run).

## Team

| Name | GitHub |
|---|---|
| Mohammadali Jaberi (MoAli) | @MohammadaliJaberi244437 |
| Marin Chiosa | @MarinChiosa246602 |
| Patrick Bom | @PatrickBom233029 |

Mentor: Mohsen Davarynejad.

## Quick start

Install uv once, in PowerShell:

```powershell
winget install --id=astral-sh.uv -e
```

Then, in the top folder of the repository:

```powershell
uv sync --locked
uv run pre-commit install
uv run ceva-check-setup
uv run pytest -q
```

`uv sync` installs the exact package versions of `uv.lock`, the helper itself and its 13 commands. `pytest` should end with `498 passed`. Close the helper pages before you run `uv sync` again, because on Windows a command that is still running cannot be replaced.

### Try it on made-up data

This needs no CEVA data and no Ollama. The first command makes up 2,000 tickets in `made_up_data`, a folder git ignores.

```powershell
uv run ceva-made-up-data
$env:CEVA_DATA_DIR = "$PWD\made_up_data"
uv run ceva-build
uv run ceva-train --words-only
uv run ceva-app
```

`ceva-app` starts the agent card on this laptop only. Open the address it prints after `URL:` (normally `http://127.0.0.1:8501`), and stop it with Ctrl+C. The scores these commands print are made-up results. `CEVA_DATA_DIR` only lasts in that PowerShell window.

### With Ollama: the meaning model and the draft

Ollama is optional. Everything above works without it. With it:

- `ceva-train` without `--words-only` also trains the meaning model (Qwen3-Embedding 4B by default; bge-m3 with `CEVA_EMBED_MODEL=bge-m3`);
- the "Write the draft" button on the agent card works (Ministral 3 14B).

Install Ollama for Windows from ollama.com. Then set `OLLAMA_NO_CLOUD=1` as a user environment variable, so its cloud features stay off, as on our test laptop. Quit Ollama from the tray and start it again, then pull the two models. All the Ollama settings we use are in [Ollama settings](docs/handover/2_Environment_and_requirements.md#ollama-settings).

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_NO_CLOUD", "1", "User")
ollama pull qwen3-embedding:4b
ollama pull hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M
```

Start Ollama before the page, then refresh the page. The first draft after Ollama starts takes longer, because Ollama first loads the model ([Speed and hardware](#speed-and-hardware) has the timings).

The helper only talks to an Ollama on this laptop (127.0.0.1, localhost or ::1), never through a proxy. With any other `OLLAMA_URL`, the commands that need Ollama stop (`ceva-train` without `--words-only`, `ceva-measure-speed` with the models or the draft, `ceva-topdesk-test --field-models`), and the agent card keeps working with the rules and the words model, without the draft.

## How the helper works: one email through the code

`run()` in `src/ceva_helper/core/pipeline.py` takes one ticket, runs steps 2 to 6 below in order and returns one dictionary. The card (step 7) shows that dictionary. The draft (step 8) runs only behind its button, outside `run()`. Every step is a plain function: text in, a small dictionary out. Nothing in this chain sends, refuses or writes into TOPdesk.

| Step | Function | File | What it does |
|---|---|---|---|
| 2 | `clean_email()` | `core/pipeline.py` | Splits the email into header parts (sender, subject) and a clean body, without signature and footer. |
| 4a | `read_form()` | `core/pipeline.py` | Reads every `Label: value` line of the bol form and maps it to a field of `core/registry.yaml` (for example Locatie, Type verzoek, supplier). |
| 4a | `product_codes()` | `core/pipeline.py` | The products, in order, each once, without the zero code. In `export` mode the ITEM tokens only; in `live` mode also 13-digit numbers, without bol's own item numbers (starting with 29500) and numbers of only zeros. |
| 3 | `classify()` | `core/pipeline.py` | The kind of email (bol template LVB or Own, carrier message, mailbox, reply, free text) and which bol template it uses. |
| 4b | `propose_fields()` | `core/pipeline.py` | Our rules propose Category, Subcategory, Call Type, Operator Group and Supplier, each with its source. Category and Subcategory come from the Type line, looked up in rules learned by `ceva-build`. For the Operator Group CEVA's warehouse list is tried first, then the site spellings learned by `ceva-build`. Call Type and Supplier come from fixed rules on the Owner, Seller ID and Leverancier lines. |
| 4b+ | `FieldModel.apply()` | `fields/field_model.py` | The words model and the meaning model vote on Category and Subcategory, and `check_each_other()` compares them with the rule (see below). |
| 4c | `check_supplier()` | `core/pipeline.py` | Looks the supplier number up in CEVA's supplier list (number to TOPdesk name). |
| 5 | `template_check()` | `core/pipeline.py` | Which required fields of the template are there. Advice only: it never refuses an email. |
| 6 | `history_for()` | `core/pipeline.py` | For each product: earlier tickets in the 60 days before this one, answered or still open. |
| 7 | the card | `apps/agent_card.py` | Shows all of the above to the agent, who checks and saves. In the simulation "Save" does nothing. |
| 8 | `first_message()` | `draft.py` | Only when the agent clicks "Write the draft": the local model writes the first message to the warehouse colleague (see below). |

### How Category and Subcategory get one answer

1. **The rule.** `propose_fields()` reads the Type line of the bol form and looks it up in the rules learned by `ceva-build`. A rule is kept when at least 60% of at least 5 earlier tickets agree.
2. **The words model** (`fields/words_toolkit.py`). TF-IDF word scores of the email, then a calibrated logistic regression.
3. **The meaning model** (`fields/ensemble.py`). Qwen3-Embedding 4B (bge-m3 until 10 Dec 2026), local in Ollama, turns the email into a vector, and a calibrated logistic regression learns from it.
4. **The ensemble.** The two models are calibrated (when they say 90% sure, they are right about 90% of the time), so we average their chances.
5. **The 97% line.** On held-out validation tickets we pick the lowest confidence at which at least 97% of the filled values were right. Below it the field stays empty.
6. **Check each other** (`check_each_other()` in `fields/field_model.py`):
   - the rule and the models agree: keep it;
   - there is no rule: the models fill in only above the 97% line;
   - they disagree: the field where they differ is not filled, and the agent picks from the rule's and the models' values (see [the table in Benchmark 1](#the-three-sources-and-how-they-vote)).

If the model file cannot be used, the helper falls back to the rules alone and says why on the page. How well this works, and the details of each source, are in [Benchmark 1](#benchmark-1-category-subcategory-and-the-other-fields).

### How the draft stays safe

`draft.py` is a prototype, behind a button.

1. `mask()` replaces numbers, dates and codes with markers, so the model never sees the real values.
2. The local model (Ministral 3 14B by default) writes only the question, in English, with the markers.
3. `safety_problems()` rejects a draft with invented markers, digits or blocked words.
4. `fill()` puts the real values back, and `form_block()` adds the location, supplier and product lines exactly as they are in the email.

With no safe draft, the page says so and the agent writes the message as today. `mask()` does not detect real names, which is why the draft stays off on live data unless someone switches it on. How good the drafts are is in [Benchmark 2](#benchmark-2-the-draft-message-local-llm).

## Benchmark 1: Category, Subcategory and the other fields

This benchmark answers one question. When the helper fills a TOPdesk field from the first email, how often is it the value the agent saved, and how often is it a different one? Every score below was measured on our laptops on CEVA's ticket export (anonymised by CEVA, products and people as tokens).

The main run is of 8 Nov 2026. The per-Category and per-Subcategory check of 26 Nov 2026 rebuilt the same answers and got the same totals. The long version, with every command, is [docs/team/helper_results.md](docs/team/helper_results.md) (its ticket counts are worked back from the percentages, so they can differ by a few from the counts here).

### How we test (the exam)

We split the export by date, never at random. The helper has to learn from the past and fill in the future, so the test does the same.

| Tickets | Created | Used for |
|---|---|---|
| 2,878 | before 4 Feb 2025 | left out: CEVA switched to the current Category and closure code lists on 4 Feb 2025 |
| 33,188 | 4 Feb 2025 to 30 Jun 2026 | learning. The rule learns from all of them. The two models learn from the older 27,330 and set their 97% line on the newest 5,857 (the validation tickets). |
| 5,189 | 1 Jul to 25 Sep 2026 | the test. No method saw these tickets while learning. |

- 2,878 + 33,188 + 5,189 = 41,255, every ticket in the export.
- 27,330 + 5,857 = 33,187, one less than 33,188, because the models need a ticket with both labels and text.
- Category and Subcategory are scored on 5,174 of the 5,189 test tickets, because the exam keeps only tickets where the agent filled in both. Call Type, Operator Group and Supplier are scored on all 5,189.

The answer key is the value the agent saved in TOPdesk, as it stands in the export. For every test ticket a method either fills the agent's value (right), fills another value (wrong) or leaves the field empty. We report four numbers per field:

| Number | What it means |
|---|---|
| Filled | the share of test tickets where the helper filled the field |
| Right when filled | of the filled ones, the share equal to the agent's value (the precision) |
| Right of all | the right ones counted over all test tickets (filled times right when filled) |
| Wrong of all | filled with another value than the agent's, counted over all test tickets |

Right of all, wrong of all and empty add up to 100%. Per 100 test tickets, "93 right, 3 wrong" means 93 tickets are already correct when the agent opens them, 3 must be noticed and fixed, and the rest are empty for the agent to fill.

We watch wrong of all most closely. An empty field costs the agent nothing extra, because they choose the value as they do today. A wrong field has to be spotted and changed, and if nobody spots it, it stays wrong in TOPdesk. So the models only fill a field when they are sure enough, and our decision rule is strict: a new method replaces the old one only when right of all goes up and wrong of all does not go up, and a later export confirms it.

**The 97% line.** Each model gives a chance per Category. On the 5,857 validation tickets we pick the lowest chance at which at least 97% of the fills above it were right, with at least 50 tickets above it. On the test, a model fills only above that line. A (Category, Subcategory) pair with fewer than 20 fills on validation, or under 95% right there, stays manual and is never filled by the models.

Because the line comes from validation, the test shows whether it holds. On the test of 8 Nov it did: the ensemble's own Category fills were right 97.1% of the time and its Subcategory fills 99.1%. The helper as a whole, with the rule's fills, was right on 97.0% of its Category fills and 94.0% of its Subcategory fills.

### The three sources and how they vote

[How Category and Subcategory get one answer](#how-category-and-subcategory-get-one-answer) gives the short version. Here is what matters for the scores.

**Our rule.** For each text after "Type verzoek:" in the email, it learns the Category and Subcategory the agents chose most often. A rule is kept only when at least 60% of at least 5 learning tickets agree (`learn()` in [src/ceva_helper/commands/build.py](src/ceva_helper/commands/build.py)). The rule reads nothing else in the email. When it proposes a Category it is right 97.8% of the time, but it fills the Category on only 77.7% of the 5,174 exam tickets, because it is blind on emails without a Type line or with a type it has no rule for.

**The words model.** TF-IDF on words and word pairs, then a balanced logistic regression whose chances are calibrated (scikit-learn, the learning tickets split in 3 parts), so that "80% sure" is right about 80 times in 100. One model picks the Category, then a model for that Category picks the Subcategory. The Subcategory chance is multiplied by the Category chance, because the Subcategory can only be right if the Category above it is. The toolkit is explained in [docs/team/words_toolkit.md](docs/team/words_toolkit.md).

**The meaning model.** Qwen3-Embedding 4B, a multilingual embedding model, turns the subject and body (cut at 2,000 characters) into 2,560 numbers. It runs in Ollama on the same laptop. The same calibrated logistic regression then learns Category and Subcategory from those numbers. The model itself is pretrained and we did not change it; only the regression learned from CEVA's tickets. Until 10 Dec 2026 this was bge-m3 (1,024 numbers), and every score and timing in this README was measured with bge-m3: they have to be measured again after `ceva-train` with the new model ([decision 0012](docs/decisions/0012-qwen3-embedding-replaces-bge-m3-as-the-meaning-model.md)).

Both models also read five extra words that our engine takes from the email: the Type text, the template it recognised, LVB or Own, the kind of email and the site (`our_words()` in [src/ceva_helper/fields/field_model.py](src/ceva_helper/fields/field_model.py)). In the tables below this is called "C".

**The ensemble** averages the two models' calibrated chances, class by class, and gets its own 97% line on validation. In the 8 Nov run that line was 0.567 for the Category and 0.628 for the Subcategory, with 8 pairs kept manual ([src/ceva_helper/fields/ensemble.py](src/ceva_helper/fields/ensemble.py)).

**The rule and the models check each other** (`check_each_other()` in `field_model.py`). We call this "B":

| The rule | The models | What the agent sees |
|---|---|---|
| proposes a pair | best guess is the same Category and Subcategory | both filled in |
| proposes a pair | best guess has another Category | nothing filled; both pairs offered as two choices |
| proposes a pair | same Category, other Subcategory | the Category filled; the agent picks the Subcategory from the rule's and the models' choice |
| proposes nothing | above their line | the models' value |
| proposes nothing | below their line | empty; the agent fills it |

Without Ollama the words model works alone with its own line. Without a trained model only the rules run.

### Every method we compared

The exam of 8 Nov 2026: the same learning tickets and the same 5,174 test tickets for every row, and both models read our five words. "Pair" is Category and Subcategory together. Pair right means both are filled and both equal the agent's values. Pair wrong means both are filled and at least one differs. A ticket with only the Category filled counts as empty for the pair. All values are percent of the 5,174 tickets.

| Method | Category right of all | Category wrong of all | Pair right of all | Pair wrong of all | Category macro F1 | Two choices (right one among them) |
|---|---|---|---|---|---|---|
| Our rules alone | 76.0 | 1.7 | 68.0 | 5.9 | 55.2 | |
| Words model alone | 91.4 | 2.9 | 52.6 | 0.5 | 62.3 | |
| Meaning model alone | 91.0 | 2.7 | 54.0 | 0.6 | 61.7 | |
| Ensemble (words + meaning) | 92.6 | 2.7 | 57.2 | 0.5 | 62.7 | |
| Rules + words model (B with C, the helper from 20 Oct to 8 Nov) | 92.3 | 3.2 | 70.2 | 4.3 | 62.4 | 39 (39) |
| Rules + meaning model | 92.2 | 2.9 | 70.3 | 4.8 | 62.2 | 51 (50) |
| **Rules + ensemble (the helper now, 8 Nov)** | **93.1** | **2.9** | **72.4** | **4.6** | **62.8** | **32 (32)** |

How to read it:

- The models alone fill the Category far more often than the rule, but they get few pairs right (52.6 to 57.2% of all tickets). The Subcategory confidence is the Category chance times the Subcategory chance, so it passes its line less often. The rule gets more pairs right (68.0%), but 5.9% of all test tickets get a wrong pair from it.
- Together they get more right than either alone. They also make more Category mistakes than the rule alone (2.9% against 1.7%) and than the ensemble alone (2.9% against 2.7%). On the pair they make fewer mistakes than the rule alone (4.6% against 5.9%), but more than the models alone (0.5 to 0.6%).
- Against the helper of 20 Oct (B with C), the helper now gets about 41 more Categories right and about 16 fewer wrong out of 5,174. So for the Category it meets the first two parts of our decision rule; the check on a later export is still open. We still switched the helper to the ensemble on 8 Nov, on this Category result. On the pair it is a trade: about 114 more tickets with both fields right and about 16 more with a wrong field. That trade is a team and CEVA decision. `uv run ceva-train --words-only` goes back to the words-only helper (B with C).
- Macro F1 gives each Category the same weight, and the exam counts an empty field as a miss. It stays near 62 while right of all is 93 mainly because two of the six Categories are never proposed (see the per-Category table below). Their F1 is 0, so the average over six cannot go above about 67.
- "Two choices" only exists where our rule takes part. It counts tickets where the rule and the models disagreed on the Category. Those tickets count as empty in the other columns.

Earlier rounds, 20 Oct 2026, the same 5,174 test tickets. Here the words model reads our five words only in the rows marked "with C":

| Method | Category right of all | Category wrong of all | Pair right of all | Pair wrong of all |
|---|---|---|---|---|
| Words model, without our five words | 90.9 | 2.7 | 50.5 | 0.4 |
| A: rules first, the words model only where the rule is empty | 92.5 | 3.4 | 73.4 | 6.0 |
| A with C | 92.7 | 3.6 | 73.4 | 6.1 |
| B without C | 91.9 | 3.0 | 69.6 | 4.0 |

We dropped A. It gets the most pairs right (73.4%), but about 6 in 100 of all test tickets get a wrong pair (6.0 and 6.1%), about as many as with the rule alone (5.9%).

B without C gave two choices on 52 tickets, with the right one among them on all 52. Our five words (C) added a little: the words model alone went from 90.9 to 91.4 right of all on the Category, and from 2.7 to 2.9 wrong of all. The runs of 4 and 5 Nov tried the meaning model and the ensemble before both models read our five words in the same way. The 8 Nov run replaces them, because there both models read our words, as they do in the helper.

### The final numbers per field

| Field | Test tickets | Filled % | Right when filled % | Right of all % | Wrong of all % |
|---|---|---|---|---|---|
| Category | 5,174 | 95.9 | 97.0 | 93.1 | 2.9 |
| Subcategory | 5,174 | 77.0 | 94.0 | 72.4 | 4.6 |
| Call Type | 5,189 | 85.9 | 96.1 | 82.6 | about 3.3 |
| Operator Group (site) | 5,189 | 81.7 | 95.1 | 77.7 | about 4.0 |
| Supplier | 5,189 | 79.3 | 93.1 | 73.9 | about 5.4 |

- Category and Subcategory come from the rule and the ensemble checking each other, run of 8 Nov 2026.
- Call Type, Operator Group and Supplier come from rules only, written from CEVA's guidelines and read from the template lines (Owner, Seller ID, Leverancier, Locatie). The site uses a table learned like the Category rule. These scores come from the build of 8 Nov 2026 (then the script `build_simulated_topdesk.py`, now `ceva-build`), equal to the runs of 11 Oct and 2 Nov.
- `ceva-build` does not print wrong of all for these three fields. We worked it out as filled minus right of all, so it is give or take 0.1.
- The Operator Group score is from before we added CEVA's warehouse list ([src/ceva_helper/lists/warehouses.py](src/ceva_helper/lists/warehouses.py)), which the engine now reads first. We have not measured it again with the list.
- `ceva-build` also scores the Category with the rule alone on all 5,189 tickets: 77.6% filled, 97.6% right when filled, 75.8% right of all. The 76.0 in the exam is on 5,174 tickets, so the two differ a little.
- The BRD target for FR6 is 85 to 90%. We still have to agree with CEVA which of our numbers that target means (for example right when filled or right of all).

### Emails with and without a Type line

Of the 5,174 test tickets, 4,197 have a "Type verzoek" line and 977 do not. Without a Type line our rule proposes nothing, so on those 977 emails the models decide alone.

Category on the two groups, run of 8 Nov 2026, the models alone (right of all / wrong of all, percent of the group):

| Model | With a Type line (4,197) | Without a Type line (977) |
|---|---|---|
| Words model | 95.6 / 1.6 | 73.4 / 8.4 |
| Meaning model | 94.7 / 1.8 | 75.0 / 7.0 |
| Ensemble | 96.2 / 1.8 | 77.0 / 6.9 |

On the emails without a Type line the ensemble gets about 35 more Categories right and about 15 fewer wrong than the words model alone. This is still the hardest group. It also holds most of the helper's empty Subcategories (check of 26 Nov, below): the helper leaves the Subcategory empty on 722 of the 977 emails without a Type line (73.9%), against 468 of the 4,197 with one (11.2%).

**Two choices.** When the rule and the models disagree on the Category, the helper fills nothing and shows both pairs. That happened on 32 test tickets, and on all 32 the agent's value was one of the two. `ceva-train` also prints a count of tickets where only the Subcategory is left to choose. Some of those cards may show a single option (when the models have no Subcategory for that Category, only the rule's option is shown), so we do not quote that count as two choices.

### Per Category and per Subcategory

On 26 Nov 2026 we rebuilt the helper's answer for every validation and test ticket from the trained model of 8 Nov, and scored it per label. The check trains nothing and needs no Ollama. Its totals equal the 8 Nov run exactly. The script (`subcategory_check.py`) ran from a local working copy and is not in this repository yet.

Totals on the test (5,174 tickets):

| Field | Right | Wrong | Empty |
|---|---|---|---|
| Category | 4,815 (93.1%) | 149 (2.9%) | 210 (4.1%) |
| Subcategory | 3,745 (72.4%) | 239 (4.6%) | 1,190 (23.0%) |

On the 5,857 validation tickets the Subcategory scored 71.2% right, 6.1% wrong and 22.7% empty, close to the test. This is not a fully held-out score: the models did not learn from these tickets, but the rule did (it learns from all 33,188 learning tickets). Of the 239 wrong Subcategories, 229 (95.8%) are tickets where the rule and the models agreed and were both wrong. The checking step cannot catch those.

How to read the per-label tables: a row holds the test tickets where the agent saved that label. Right, wrong and empty are shares of those tickets. Precision looks the other way: of all tickets where the helper proposed this label, the share where the agent saved it too.

**Per Category (test)**

| Category | Tickets | Right % | Wrong % | Empty % | Precision % |
|---|---|---|---|---|---|
| 3. Dimensiescanner | 929 | 98.7 | 0.5 | 0.8 | 99.7 |
| 2. Receiving | 2,400 | 95.2 | 2.0 | 2.7 | 97.6 |
| 1. Voorraadcheck | 1,416 | 90.6 | 3.5 | 5.9 | 94.8 |
| 5. Retouren | 392 | 83.9 | 7.4 | 8.7 | 94.3 |
| 6. Algemeen | 30 | 0.0 | 46.7 | 53.3 | never proposed |
| 4. Outbound | 7 | 0.0 | 42.9 | 57.1 | never proposed |

Algemeen and Outbound have too few tickets to learn, so the helper never proposes them. Retouren is the weakest of the large Categories.

**Per Subcategory (test), in three groups.** A row is good when the lower end of the 95% interval of its right % is at or above the overall 72.4%.

Two Subcategories are good, and one is borderline. The 95% intervals of right % are 97.6 to 99.2 for Hermetingsverzoek and 92.5 to 94.7 for Missende items. Omstickerverzoek is borderline: its interval is 71.1 to 84.7.

| Subcategory | Tickets | Right % | Wrong % | Empty % | Precision % |
|---|---|---|---|---|---|
| Hermetingsverzoek | 929 | 98.6 | 0.2 | 1.2 | 99.7 |
| Missende items | 1,911 | 93.7 | 1.6 | 4.7 | 99.0 |
| Omstickerverzoek | 136 | 78.7 | 5.9 | 15.4 | 98.2 |

Five are in the middle: about half right, most of the rest empty and few wrong, except Surplus (6.3% wrong) and Owner omzetten (23.3% wrong).

| Subcategory | Tickets | Right % | Wrong % | Empty % | Precision % |
|---|---|---|---|---|---|
| Owner omzetten | 30 | 60.0 | 23.3 | 16.7 | 100.0 |
| Informatievoorziening | 969 | 59.3 | 1.2 | 39.4 | 76.7 |
| Surplus | 237 | 58.2 | 6.3 | 35.4 | 79.8 |
| NCO | 223 | 54.3 | 1.8 | 43.9 | 97.6 |
| Rode/gele kaart | 71 | 53.5 | 2.8 | 43.7 | 95.0 |

Seven are weak: never or almost never right.

| Subcategory | Tickets | Right % | Wrong % | Empty % |
|---|---|---|---|---|
| Diverse vragen bol. | 278 | 14.7 | 13.3 | 71.9 |
| Correctie verzoek | 164 | 0.0 | 67.7 | 32.3 |
| Interne vragen | 94 | 0.0 | 2.1 | 97.9 |
| Fraudeverdenking | 62 | 0.0 | 0.0 | 100.0 |
| URO | 43 | 0.0 | 0.0 | 100.0 |
| Ombundelverzoek | 16 (too few to judge) | 0.0 | 50.0 | 50.0 |
| DHL | 11 (too few to judge) | 0.0 | 0.0 | 100.0 |

Right % per Subcategory compares the name only. Diverse vragen bol., Interne vragen and Informatievoorziening are saved under more than one Category. The precision of Informatievoorziening is low because tickets of other Subcategories get proposed as Informatievoorziening, mostly Correctie verzoek (106 tickets).

**Why the weak ones are weak**

- **Correctie verzoek** is never right and 111 of its tickets get a wrong value. That is 46% of all wrong Subcategories. In 106 of the 111 the rule and the models agree on Informatievoorziening. 99.0% of its tickets with a Type line carry a Type value that agents mostly save as another Subcategory, and on its empty tickets the models' best guess is right on only 2 of 53. So the first email and its Type line do not show it. Our guess is that agents choose it after the warehouse answers, but CEVA has not confirmed that.
- **Fraudeverdenking, Interne vragen and DHL** stay empty although the models' best guess would often be right: on 57 of 62, 75 of 92 and 8 of 11 of their empty tickets. Three safety steps keep them empty (table below). All Fraudeverdenking tickets and 92 of the 94 Interne vragen tickets have no Type line. A best guess that is right on these tickets says nothing about how often the models would propose the same Subcategory wrongly on other tickets. The 97% line and the per-pair check are there to stop exactly that.

  | Subcategory | Empty | Under the 97% Subcategory line | Pair kept manual (per-pair check) | Models not sure of the Category |
  |---|---|---|---|---|
  | Fraudeverdenking | 62 | 24 | 28 | 10 |
  | Interne vragen | 92 | 43 (1 of them shown as two choices) | 20 | 29 |
  | DHL | 11 | 6 | 4 | 1 |

- **Surplus against Missende items** already works with two choices. 50 Surplus tickets got two Subcategory options on the card (the 26 Nov check tells two options apart from one), and the agent's value was one of the two on 49.
- **NCO, Rode/gele kaart and Omstickerverzoek** are mostly empty because of the 97% Subcategory line (78 of 98, 26 of 31 and 18 of 21 empty tickets). On those empty tickets the models' best guess is right on 67 of 98, 19 of 31 and 17 of 21. **Informatievoorziening** has 382 empty tickets, with the best guess right on 269. Of those 382, 163 are a pair kept manual, 163 are under the 97% line and 56 are tickets where the models are not sure of the Category.
- **Diverse vragen bol. and URO** look like catch-all or mixed labels. 73.5% (Diverse vragen bol.) and 100% (URO) of their tickets with a Type line carry a Type value that is mostly saved under another Subcategory.

**What we plan to do about it.** The plan is in our weak-spot notes of 23 Nov (outside this repository). In short:

1. Ask CEVA two yes/no questions first, for each weak Subcategory: is it decided by what the warehouse finds, and is it changed after the first email? If yes, no model can pick it from the first email. Then the helper leaves it to the agent, or shows two choices instead of a wrong value, and we tell CEVA that plainly. We also ask what each one means, when to choose it over its neighbour, whether it is a catch-all, and whether a wrong value is worse than an empty one. On 26 Nov these questions still waited for the team's OK.
2. Lowest-risk code steps first, each decided on the validation tickets. The first is to show the models' top two as a suggestion while the field stays empty, so the scores do not change. Later come two choices for Correctie verzoek once CEVA has answered, and a separate Subcategory line under an agreed rule Category.
3. A tool that matches a ticket to CEVA's own explanation of each Subcategory with bge-m3 was built on 23 Nov and tested on made-up data only. It is also outside this repository, and it waits for CEVA's explanations. It may fill a field only if it beats the models' best guess by at least 5 points on validation and its fill line is safe (97% right at the lower end of the 95% interval). We look at the test tickets once per frozen version of the explanations.
4. More validation tickets from CEVA's next export for the pairs kept manual. A better reader for free-text emails without a Type line comes later, and only with CEVA's written AI OK.

Any gain is confirmed on CEVA's next export before it goes to CEVA, the mentor or a slide.

### What this benchmark does not show

- Jul to Sep 2026 is not a sealed test. We improved the methods while looking at those months, so every number has to be confirmed on CEVA's next export.
- It counts right and wrong fields, not the agent's time. CEVA's success measure is the time per ticket (baseline 1,041 s, without waiting), and we have not measured the helper against it yet.
- It only covers export text. The rules and both models learned from the anonymised export, where products and people are tokens. Live TOPdesk emails carry raw product codes and real names, so how the models do on live text is unknown. On CEVA's TOPdesk test environment our read-only tool runs the rules by default. The field models run only with a flag, the data folder, Ollama and CEVA's agreement ([The read-only TOPdesk test](#the-read-only-topdesk-test)).
- We have not scored Dutch and English emails separately yet. That is still open for the BRD (FR4 and FR6).
- The answer key is the value saved at the end. If an agent changes a Subcategory after the warehouse answers, the first email cannot show it, and the helper's proposal counts as wrong. Correctie verzoek may be such a case.
- The averages hide the small Categories. Algemeen and Outbound are never proposed. Macro F1 (62.8) shows this better than right of all.

### How to rerun the field exams

These commands read CEVA's export, so they run on our laptops only, with the data folder from the team OneDrive or Teams. Set `CEVA_DATA_DIR` in every new PowerShell window. All four commands below stop when `CEVA_TEXT_MODE` is set to anything other than `export` (for example `live`).

```powershell
$env:CEVA_DATA_DIR = "<your data folder with 01 Tickets, 02 Request and Action text and 03 Reference>"
uv run ceva-build
uv run ceva-train
uv run python research/compare_rules_vs_words.py --data raw
uv run python research/embed_vs_words.py --data raw --with-our-words --ensemble
```

| Command | What it gives | Time |
|---|---|---|
| `uv run ceva-build` | the simulated TOPdesk and the rules; prints the five fields with the rules alone on 5,189 tickets | 27 s on 8 Nov (the same build before the move to `src/ceva_helper`) |
| `uv run ceva-train` | trains the words and the meaning model (Ollama open with the embedding model) and prints rules alone, B with C and B with the ensemble; `--words-only` needs no Ollama | about 20 minutes the first time for the embeddings (laptop GPU), then about 1 minute (55 s on 8 Nov) |
| [research/compare_rules_vs_words.py](research/compare_rules_vs_words.py) | the 20 Oct exam: rules, words model, A, B and C | not recorded |
| [research/embed_vs_words.py](research/embed_vs_words.py) | the 8 Nov exam with the meaning model and the ensemble (Ollama open) | about 20 minutes the first time, 65 s on 8 Nov from the vector cache |

- Run `ceva-train` again after every `ceva-build`. The helper only refuses a model file trained with another scikit-learn version or another test start, so a model from an older build would still load. `uv run ceva-check-setup` shows whether your set-up matches ours.
- Your numbers should equal the tables above. `ceva-train` printed exactly the exam numbers on 8 Nov, and the same numbers again on 27 Nov in the current package layout.
- `--data clean` reads folder 09 instead of the raw export. On 20 Oct it gave exactly the same result as `--data raw`.
- The exams print percentages and counts only. Both save a counts-only `results_*.json` next to the script, which git ignores. `embed_vs_words.py` also writes one row per test ticket (with Call Numbers) to data folder 10, which stays on the laptop. Never commit or share either one.
- The per-Category and per-Subcategory check cannot be rerun from this repository yet (see above).

See [research/README.md](research/README.md) for the rules of the research folder.

## Benchmark 2: the draft message (local LLM)

This benchmark measures how good the drafted first message to the warehouse colleague is. The draft is still a prototype. No model has passed our bars yet.

The BRD (FR16) asks for a reply template without a model, so a model draft also needs a written scope change. CEVA's written AI OK is not on file yet: the 9 Nov run ran locally on our laptop under our reading of CEVA's answer of 13 Oct, as its results file says.

The helper now uses Ministral 3 14B with draft step version 1 (see below). It replaced Qwen3-4B, which the 9 Nov results were measured with. Its benchmark row (version 1: 57.0% right question, 79.5% safe drafts) is in the table of 26 and 27 Nov; the helper's safety check still refuses every unsafe draft, so a refused draft shows no draft. The agent always reads, edits and sends the message. The code and its counts-only result files are listed in [The code and the result files](#the-code-and-the-result-files), at the end of this section.

### The task

When a ticket needs a warehouse check, the agent writes a first message in English to the warehouse colleague. The helper can draft that message (`src/ceva_helper/draft.py`, behind the "Write the draft" button in the app). [How the draft stays safe](#how-the-draft-stays-safe) lists the steps. What matters for the benchmark:

- The local model writes only the question and the reason, in one or two sentences. Code copies the form lines from the email (location, seller or supplier, product lines) under it.
- Before the model sees the email, every value (codes, counts, dates and so on) is hidden behind a marker like `<<COUNT_A>>`. The markers are put back afterwards, so the model cannot change or invent a number.
- A safety check refuses a draft when the answer is not readable JSON, holds a marker the model made up, holds a digit, or uses one of 14 forbidden words (such as blame, promise, a few Dutch words and "today"). The benchmark also counts a draft as unsafe when it holds a value that is not in the email.
- In the helper a refused draft means no draft, and the agent writes the message as today. The helper never sends anything.

### The test set

Folder 11 of our data folder (made by the LLM notebook from CEVA's export) holds 9,483 tickets that have both a bol form email and the agent's first English message to the colleague, with values hidden behind markers. It is split by time into 6,681 learn tickets and 2,802 test tickets.

Every run uses the same seeded random sample of 200 test tickets (seed 42, not stratified by Subcategory). The answer key is the message the agent really sent.

- Every contestant except the typical message gets the agent's saved Subcategory. So every number is a best case: in live use the helper's own proposal can be empty or wrong.
- Each model also sees up to 3 real agent messages from learn tickets of the same Subcategory as examples. They are the closest ones, and every model gets the same examples for a given email.

### The contestants

| Contestant | What it is |
|---|---|
| Fixed sentence per Subcategory (`rules`, no model) | One fixed polite sentence per Subcategory (the most common kind of ask for it), the email's own Dutch problem text quoted, and the form lines copied by code. Safe by construction. |
| Typical agent message from an older ticket (`typical`, no model) | The most central real agent ask among the latest 150 learn messages of the same request type and site (the request type alone when that group has fewer than 5), with the markers turned into words, plus this email's form lines. It never reads the email's problem. |
| Local models | Qwen3-4B-Instruct-2507 (the helper's model) and other local models, all Q4_K_M files in Ollama, temperature 0, seed 42, the same prompt and examples, a JSON answer of at most 300 tokens, thinking off. |

The typical message is a stand-in taken from older tickets. It is not the agent's own message for this ticket, because that message is the answer key.

### How we score a draft

| Measure | What it counts |
|---|---|
| Safe drafts | Share of the 200 drafts that pass the safety check. |
| Right question | The draft asks for the same kind of thing as the agent. We look for nine keyword families in both asks: still in the warehouse, search, booking, photo, measure, relabel, count, return and information. The agent's first keyword is the label, and the draft is right when that family appears anywhere in its ask. The headline is the share of all 200 tickets. |
| Sounds like an agent | The draft's ask is at least as close in meaning to the agent's ask as two real agent messages about two different tickets of the same kind are to each other (bge-m3 embeddings, cosine, written ask only). |
| Invented values | Drafts with a value that is not in the email. Must be 0. Such a draft counts as unsafe and is replaced by the fixed sentence, so this column is 0 by design. Made-up markers are refused earlier by the safety check (see the refused drafts under the 9 Nov table). |
| Judge | A second local model, llama3.1:8b, scores the draft's ask from 1 to 5 against a written rubric (5 send as is, 4 small edit, 3 big edit, 2 wrong ask, 1 unusable). It sees the masked email and the Subcategory, never the agent's message or the contestant's name. 100 tickets per contestant. |
| Seconds | Time per draft, median and 95th percentile. |

Some things to know before reading the numbers:

- The right question is a keyword check. 41 of the 200 agent messages (20.5%) hold no keyword from the list. Those tickets can never count as right, so no draft can score above 159 of 200, which is 79.5%. We also show the share of the 159 labelled tickets. The fixed sentence and the typical message always contain a listed keyword, so a word the list does not know (like "check the stock") can only hurt a model. Nobody has checked this ruler by hand yet.
- Sounds like an agent has a floor and a ceiling. The floor is the median cosine of 1,000 pairs of unrelated agent asks (0.53). The ceiling, the human line, is the median of 1,000 of 4,624 pairs of two real agent messages for the same request type and site, next to each other in time (0.689). A draft is at human level when its cosine reaches the human line. 30 of the 1,000 unrelated pairs reach it too. The column shows agent-like wording, not that the draft fits this email: the typical message, which never reads the email, reaches the line on 59.0% of the tickets.
- The judge is rough. On 9 Nov it gave the agents' real messages 3.06, lower than every model, because it rewards fluent English and a stated reason. Its scores also move between runs: the fixed sentence got 2.60 on 9 Nov and 2.43 to 2.44 in the runs of 26 and 27 Nov, with the same tickets and the same fixed sentences. We use it only as a rough comparison between models.
- The result files also have "values kept" (the agent's values that are also in the draft). It is 80.6% to 83.9% on every row of 9 Nov, because the same code copies the form lines under every draft, so we leave it out of the tables below.

### System view and model view

The tables in this README use the **system view**: when a model draft fails the safety check, the benchmark counts the fixed sentence in its place, so every row counts the same 200 tickets. The result files also have a **model view** with the model's own safe drafts only.

The helper itself shows no draft after a refusal. Counting only its own safe drafts on 9 Nov, Qwen3-4B asked the right question on 68 of the 200 tickets (34.0%) and sounded like an agent on 99 (49.5%).

### How big a difference counts

With 200 tickets, one share near 50% has a 95% margin of about 6.9 points (about 7.8 on the 159 labelled tickets). That margin is for one share at a time. A gap between two rows on the same tickets needs a paired check on the per-ticket results, which we have not run yet. A 500-ticket run would bring the margin to about 4.4 points.

### The four bars, set on 8 Nov before any real run

A model passes only when it meets all four, measured against the fixed sentence of the same run:

| Bar | Needed |
|---|---|
| 1. Right question, of all 200 tickets | at least 65.0% (the fixed sentence's 55.0% plus 10 points, so 130 of 200) |
| 2. Sounds like an agent | at least 32.5% (the fixed sentence) |
| 3. Invented values | 0 |
| 4. Safe drafts | at least 85% |

### Results of 9 Nov, on our laptop

The first real run, on the 200 test tickets, with Ollama on our laptop (RTX 4070, 8 GB). Best case, system view.

| Contestant | Safe drafts % | Right question % of 200 (tickets) | Right question % of 159 labelled | Sounds like an agent % (tickets) | Invented | Judge 1 to 5 | Seconds median (p95) |
|---|---|---|---|---|---|---|---|
| Fixed sentence per Subcategory (no model) | 100.0 | 55.0 (110) | 69.2 | 32.5 (65) | 0 | 2.60 | 0.0 (0.0) |
| Typical agent message from an older ticket (no model) | 100.0 | 62.0 (124) | 78.0 | 59.0 (118) | 0 | 2.54 | 0.0 (0.04) |
| Qwen3-4B-Instruct-2507, 2.5 GB (the helper's model) | 90.5 | 36.5 (73) | 45.9 | 50.5 (101) | 0 | 3.18 | 1.2 (2.6) |
| Ministral 3 8B Instruct 2512, 6.1 GB | 80.5 | 49.5 (99) | 62.3 | 37.0 (74) | 0 | 3.45 | 2.7 (12.0) |
| Gemma 4 E4B-it, 6.0 GB (rerun, thinking off) | 81.0 | 44.5 (89) | 56.0 | 41.5 (83) | 0 | 3.48 | 1.0 (1.6) |

Source: [results_real_2026-11-09.md](research/benchmark_messages/results_real_2026-11-09.md).

- Qwen3-4B misses bar 1 only. Ministral 3 8B and Gemma 4 E4B miss bars 1 and 4.
- Refused drafts: Qwen 19 (11 forbidden word, 8 made-up marker), Ministral 39 (22 made-up marker, 17 forbidden word), Gemma 38 (21 forbidden word, of which 20 were the Dutch word for stock; 11 made-up marker; 6 cut off).
- Gemma's first run failed: 180 of 200 answers were unreadable. Ollama runs Gemma 4 with thinking on by default, and the thinking alone used the 300-token budget. Since then every model call sends thinking off, and the Gemma row above is the rerun on the same 200 tickets. On 6 tickets Gemma still thought and gave no answer. The first run's file is not in the repository.

### Results of 26 and 27 Nov: bigger models and a safety fix

On 26 and 27 Nov we ran more models on the same 200 tickets and the same exam, on the university remote workspace, not on our laptops. The settings were those of 9 Nov: temperature 0, seed 42, a context of 8,192 tokens, at most 300 answer tokens, thinking off and Q4_K_M files. Two versions of the draft step were tested:

- Version 1 is the helper's draft step as on 9 Nov.
- Version 2 is a safety fix. The prompt names every forbidden word, and a draft that fails the safety check gets one second try. A draft that still fails is replaced by the fixed sentence. The version 2 code is not in the helper and not on GitHub yet; only its results file is.

The fixed sentence and the typical message gave exactly the 9 Nov shares (safe, right question, sounds like an agent) in every run; only their judge scores moved. The version 1 reruns of Qwen3-4B and Ministral 3 8B land within 4 points of their 9 Nov results. So it is the same exam.

| Model | Size installed | Version | Safe % | Right question % | Sounds like an agent % | Invented | Judge | Seconds median (p95), workspace | Bars missed |
|---|---|---|---|---|---|---|---|---|---|
| Ministral 3 3B | about 3.0 GB | 1 | 87.0 | 29.0 | 22.0 | 0 | 3.67 | 3.3 (5.6) | 1, 2 |
| Qwen3-4B (the helper's model) | 2.5 GB | 1 | 89.0 | 39.0 | 46.5 | 0 | 3.31 | 3.0 (5.2) | 1 |
| Qwen3-4B | 2.5 GB | 2 | 97.0 | 38.5 | 47.0 | 0 | 3.15 | 3.0 (6.6) | 1 |
| Ministral 3 8B | 6.1 GB | 1 | 78.5 | 50.5 | 38.5 | 0 | 3.47 | 5.0 (8.7) | 1, 4 |
| Ministral 3 14B | about 9.1 GB | 1 | 79.5 | 57.0 | 45.0 | 0 | 3.45 | 8.6 (15.3) | 1, 4 |
| Ministral 3 14B | about 9.1 GB | 2 | 95.5 | 53.5 | 47.0 | 0 | 3.65 | 7.8 (17.6) | 1 |
| Qwen3-14B | 9.3 GB | 2 | 92.0 | 41.0 | 45.0 | 0 | 3.51 | 8.4 (18.4) | 1 |
| Mistral Small 24B | 15 GB | 2 | 87.5 | 47.0 | 45.5 | 0 | 3.12 | 11.35 (26.4) | 1 |
| Qwen3-32B | 20 GB | 2 | 97.5 | 46.0 | 56.0 | 0 | 3.42 | 17.3 (38.5) | 1 |
| Llama 3.3 70B | 43 GB | 2 | 99.5 | 50.5 | 31.0 | 0 | 3.62 | 34.4 (58.0) | 1, 2 |
| Fixed sentence (no model) | - | - | 100 | 55.0 | 32.5 | 0 | 2.44 | - | reference |
| Typical agent message from an older ticket (no model) | - | - | 100 | 62.0 | 59.0 | 0 | 2.55 | - | reference |

Sources: [model_comparison_2026-11-28.md](research/benchmark_messages/model_comparison_2026-11-28.md) for every model row, and [results_real_2026-11-27-fix.md](research/benchmark_messages/results_real_2026-11-27-fix.md) for the two version 2 rows of Qwen3-4B and the 14B and for the judge of the two reference rows. The comparison page shows the judge of another run of those days (2.43 and 2.54). The version 1 file of 26 Nov and the file of the four biggest models are not in the repository.

The comparison page was written on 28 Nov. Where it differs from this README, this README holds: the 62% row is a typical agent message from an older ticket, not the agents' own text, and the hand check is planned on 40 tickets. Its advice to move to the 14B on CEVA's servers is not a team decision: a new default model needs its own pull request and the team's OK ([decision 0006](docs/decisions/0006-draft-model-setting-and-llm-changes.md)).

How to read it:

- The Ministral sizes include the image part. For the 8B we measured it on our laptop (6.1 GB). For the 3B and the 14B we added the model file and the image file from the model page, so they are estimates. The comparison page lists the Ministral sizes without the image part (about 2, 5 and 8 GB). The sizes of the four biggest models are from ollama.com.
- The workspace seconds only compare models with each other. Qwen3-4B took 3.0 s per draft there, and 1.2 s (9 Nov) and 0.7 s (26 Nov) at the median on our laptop. The 14B does not fit fully on our 8 GB laptop card, so part of it would run on the processor (not measured).
- In the 27 Nov run the judge gave the agents' real messages 3.09 (3.06 on 9 Nov).
- With version 2, Qwen3-4B against the 14B on the right question is 38.5% (95% range 32.0 to 45.4) against 53.5% (46.6 to 60.3). The ranges do not overlap. Part of that gap can come from asking more: a draft counts as right when the agent's kind is among the kinds it asks, and the 14B asks for more than the agent did on 59.7% of its safe drafts, against 45.4% for Qwen3-4B. (Both shares are a bit high, because on the 41 tickets without a keyword every kind in a draft counts as extra.)
- The result files of these runs carry the script's fixed line "run locally and offline on this laptop". The note at the top of each file says where it really ran.

### The kind-first test of 26 Nov

> **Test only, not in the helper. The team has not agreed on it yet and it must be confirmed on 300 new tickets.**

In this test the same Qwen3-4B first picks the kind of question from a short list and then writes the sentence. It gets a hint: the usual kind of question for the email's request type and site (the request type alone, or the Subcategory, when that group has fewer than 5 learn tickets with a known kind). The hint is learned from the learn tickets with the same keyword rules as the score. In the helper the mode is off by default (`first_message(..., kind_mode=False)` in `src/ceva_helper/draft.py`), and no command or page switches it on. The benchmark runs it as the contestant `qwen3-4b-kind`.

We ran it on our laptop on 26 Nov (Ollama 0.40.17, 804 s), on the same 200 tickets. Best case, system view:

| Contestant | Safe % (drafts) | Right question % of 200 (tickets) | Right question % of 159 labelled | Sounds like an agent % (tickets) | Invented | Judge | Seconds median |
|---|---|---|---|---|---|---|---|
| Fixed sentence (no model) | 100.0 (200) | 55.0 (110) | 69.2 | 32.5 (65) | 0 | 2.44 | 0.0 |
| Typical agent message from an older ticket (no model) | 100.0 (200) | 62.0 (124) | 78.0 | 59.0 (118) | 0 | 2.57 | 0.0 |
| Qwen3-4B, normal | 91.0 (182) | 37.0 (74) | 46.5 | 50.5 (101) | 0 | 3.26 | 0.7 |
| Qwen3-4B, kind-first | 93.5 (187) | 63.5 (127) | 79.9 | 45.5 (91) | 0 | 3.07 | 0.8 |

- Kind-first misses bar 1 by 3 tickets (127 against the 130 needed), which is inside the margin. It meets bars 2, 3 and 4.
- It asks the right question on 53 more tickets than normal Qwen (127 against 74). It does not get there by asking more: extra asks went down from 41.2% to 32.1% of the safe drafts. Made-up markers went down from 8 to 3.
- It costs a little elsewhere: 10 fewer tickets at human level (45.5% against 50.5%) and a lower judge score (3.07 against 3.26).

The hint check (`check_kind_hint.py`, counts only, same 200 tickets) shows where the gain comes from:

- Qwen took the hint on 198 of 200 tickets, and on all 159 labelled ones.
- The hint alone is right on 125 of the 159 labelled tickets (78.6%), about the typical message's 78.0%. Qwen's choice is right on the same 125.
- Of the 150 labelled safe drafts, 123 ask the right kind (82.0%) and 27 miss. 22 of those 27 misses are tickets where the agent asked for a booking check or a search (booking 14, search 8). For the same request type and site, agents sometimes ask for the inbound booking and sometimes for a search of the location, and only the email can tell which.

So Qwen copies the hint and writes the sentence, and the hint is the limit. Before we trust the number:

- The list of kinds uses the same words as the keyword ruler, and the hint is learned with that ruler, so part of the gain can come from the ruler.
- The edits were made after seeing the totals of these 200 tickets once, so the result has to hold on 300 new test tickets.

The next idea is a small kind model that reads the email (trained on the learn tickets). It has to beat 78.6% on the same tickets, mainly on booking against search.

The result files of this run are not in the repository, because the team has not agreed on them. [check_kind_hint.py](research/benchmark_messages/check_kind_hint.py) is in the repository.

### What the results mean

- No model passes. Every model and every version misses bar 1, the right question at 65%. Without kind-first the best model is Ministral 3 14B (57.0% with version 1, 53.5% with version 2). The kind-first test reaches 63.5%.
- The two rows without a model are the yardstick. The fixed sentence reaches 55.0%, level with the 14B and above Qwen3-4B. The typical agent message from an older ticket reaches 62.0%, so it would miss bar 1 as well.
- Every model we ran with version 2 is over the safety bar (87.5% or more). With version 1, Ministral 3 8B, Ministral 3 14B and Gemma 4 E4B stay under 85%.
- Models bigger than the 14B are not clearly better. With version 2 the 24B to 70B models reach 46.0% to 50.5% on the right question, 3 to 7.5 points under the 14B's 53.5%, which is within or at the margin, and they are slower. Of the models, Qwen3-32B sounds most like an agent (56.0%), while Llama 3.3 70B (31.0%) and Ministral 3 3B (22.0%) fall under the fixed sentence.
- Our guess, not yet tested, is that the right-question gap is mostly a ruler and prompt problem. The same Qwen3-4B goes from 37.0% to 63.5% with a different prompt and a hint, no draft can score above 79.5% on this ruler, and the typical agent message reaches only 62.0%. The next step is a blind hand check of the keyword ruler on 40 tickets, before we test more or bigger models.

### What it does not show

- How the draft does in live use. Every model got the agent's saved Subcategory, so these are best-case numbers. In the helper the proposal can be empty or wrong.
- Whether the keyword ruler is right. Nobody has checked it by hand yet, and the kind-first list uses the same words.
- How people would rate the drafts. The judge rates the agents' real messages lower than the models, so it only compares models.
- A final verdict. This is one sample of 200 tickets. Our plan takes the verdict from all 2,802 test tickets with the helper's own proposed Subcategory, and gaps between rows still need the paired check.
- Speed at CEVA. The seconds of the 26 and 27 Nov model comparison come from the workspace. The 9 Nov and kind-first seconds come from our laptop. Nothing was timed on a CEVA machine.
- Every kind of invented content. Invented = 0 is partly by design, because an invented value makes a draft unsafe. The check sees numbers, codes, dates and sites, not an invented reason.
- Time saved for the agent. The benchmark does not measure it.

### The code and the result files

`research/` holds the tools we use to measure the helper, this benchmark and the field exams of [Benchmark 1](#benchmark-1-category-subcategory-and-the-other-fields). It imports the helper as `ceva_helper`, but the helper never imports research, so nothing here can break what CEVA gets. Result files hold counts only. Research scripts are not among the 13 commands: start them with `uv run python <path>` from the top folder. [research/README.md](research/README.md) has the commands and the folder rules.

The draft benchmark lives in `research/benchmark_messages/`:

| File | What it does |
|---|---|
| `run_benchmark.py` | Runs the contestants, scores them and writes counts-only results. |
| `contestants.py` | Who writes the message: our fixed sentence per Subcategory, a typical agent message from an older ticket, and the local models (including kind-first). |
| `scores.py` | The scores: safe draft, right question (keyword families), values kept, invented values, how close in meaning to the agent's message (bge-m3), the judge, the privacy scan. |
| `ruler.py` | The frozen scoring rule of 9 Nov, so old numbers stay comparable. |
| `check_kind_hint.py` | A counts-only check of the kind-first run of 26 Nov. |
| `data/` | The made-up set (8 tickets with two human references each) and made-up examples. |
| `results_real_*.json` / `.md`, `results_closure_2026-11-28.*`, `model_comparison_2026-11-28.md` | The counts-only results of the draft runs of 9 and 27 Nov, the first closure code test of 28 Nov (see [Benchmark 3](#benchmark-3-closure-code-a-first-test)), and one page comparing every model we ran on the draft. |

Section 6 of [docs/team/helper_results.md](docs/team/helper_results.md) has a shorter write-up of the 9 Nov run.

### How to rerun the draft benchmark

On the made-up set (8 tickets with two human references each, in `research/benchmark_messages/data/`). It needs Ollama with bge-m3 (for the meaning score, also with `--no-judge`) and Qwen3-4B, and takes about a minute:

```powershell
uv run python research/benchmark_messages/run_benchmark.py --data made_up --contestants rules qwen3-4b --no-judge --results-dir $env:TEMP
uv run pytest research/tests
```

With only 8 tickets the scores only show that the code works. Without `--results-dir`, the run writes `results_made_up_<date>.json` and `.md` next to the script. Git does not ignore them, so delete them and never commit them.

The setup of the 9 Nov run on the real set, for teammates who have folder 11 in their data folder. It writes a new results file with today's date next to the script. Fresh model drafts can differ a little from 9 Nov (normal Qwen3-4B gave 37.0% instead of 36.5% on 26 Nov):

```powershell
$env:CEVA_DATA_DIR = "<your data folder>"
uv run python research/benchmark_messages/run_benchmark.py --data real --limit 200 --contestants rules typical qwen3-4b ministral-3-8b gemma-4-e4b --judge-sample 100
```

`--seed` is 42 by default. The script knows the contestant names `rules`, `typical` (real set only), `qwen3-4b`, `qwen3-4b-kind`, `ministral-3-8b` and `gemma-4-e4b`. Any other model runs under its full Ollama tag as the contestant name. Use `--tag _b` (the tag is added to the file name as is) for a second run on the same day, so an earlier result file is not overwritten.

Rules for a real run:

- First a smoke run on the made-up set.
- The real set needs folder 11 made from CEVA's export, so it runs on our laptops only, through Ollama on 127.0.0.1 ([decision 0006](docs/decisions/0006-draft-model-setting-and-llm-changes.md)).
- Before a new model sees real ticket text, CEVA's written OK for that model must be on file (decision 0006).
- No runs on the university workspace until the team has agreed how we handle the workspace runs of 26 to 28 Nov.
- The per-ticket files (drafts, judge answers, embeddings) go to folder 13 of the data folder and never into Git. A results file next to the script holds counts only. Ticket text never goes into an AI assistant.
- A new default model, a prompt change or switching kind-first on is its own small pull request. It shows the counts on the same 200 test tickets next to the current default, the bars it meets and the team's OK (decision 0006).

## Benchmark 3: closure code, a first test

When an agent closes a ticket, they pick a closure code. On 28 Nov we ran a first test of whether a local model can pick that code from the whole conversation. It is not part of the helper. The counts-only results are [results_closure_2026-11-28.md](research/benchmark_messages/results_closure_2026-11-28.md) and the `.json` next to it. The script of this run is not in the repository, only its results.

### The setup

| What | Value |
|---|---|
| Tickets | 200, a seeded random sample (seed 42) of the 5,094 test tickets created from 1 Jul 2026. The learn tickets are 33,187. |
| Code list | 34 codes, the ones used at least 5 times in the learn tickets. No test ticket in the run has a code outside the list. |
| Models | Ministral 3 14B and Qwen3-4B (both Q4_K_M). Each reads the Subcategory and the whole conversation (for a long one, the first 1,500 and the last 4,500 characters) and gives 3 codes from the list, best first. |
| Baseline (counting, no model) | The 3 codes agents chose most often for the Subcategory in the 6 months before the test period (cell 6 of `research/notebooks/llm_CEVA_all_cells.ipynb`). |
| Where | The university remote workspace, like the 26 and 27 Nov runs. The footer "Run locally, offline" in the file is fixed script text. |

In 4.0% of the conversations the agent's code is written out literally.

The 5,094 matches the test tickets with a closure code in our clean dataset (folder 09), as counted by our LLM notebook. The field exam reads the raw export and has 5,189 test tickets, so the two counts differ. On all 5,094 tickets, the counting test of 12 Oct in that notebook (cell 6b: by request type learned on the last 6 months, with fallbacks for rare types and for emails without a type) had the first code right on 50.3% and the right code among 3 on 74.4%. The baseline of 28 Nov counts by Subcategory on a sample of 200, so it is not the same test.

### The results

| Contestant | First code right % | Right code among the 3 % | No answer | Seconds median (p95), workspace |
|---|---|---|---|---|
| Counting (no model) | 52.5 | 78.0 | 0 | 0.0 (0.0) |
| Ministral 3 14B | 44.0 | 53.5 | 0 | 10.29 (18.81) |
| Qwen3-4B | 38.0 | 55.0 | 0 | 4.17 (7.75) |

The 95% margin on one share near 50% with 200 tickets is about 6.9 points. Counting is ahead of both models on both measures.

First code right for the four most common codes:

| Agent's code (English) | Tickets | Counting % | Ministral 3 14B % | Qwen3-4B % |
|---|---|---|---|---|
| Afmetingen verificatie (dimension check) | 38 | 100.0 | 97.4 | 76.3 |
| Niet gevonden (not found) | 33 | 100.0 | 45.5 | 39.4 |
| Informatie verstrekt (information provided) | 21 | 38.1 | 4.8 | 14.3 |
| Voorraad ligt correct (stock is correct) | 19 | 78.9 | 73.7 | 68.4 |

### What to keep in mind

- None of the three got Alles gevonden (all found, 16 tickets) right first. Counting put Niet gevonden (not found) first on all 16.
- The models beat counting on Geen voorraad (no stock), 66.7% for the 14B and 88.9% for Qwen3-4B against 0.0%, but that is only 9 tickets. Qwen3-4B's most common mix-up goes the other way: it picked Geen voorraad first for 13 tickets whose code was Niet gevonden.
- This is one run on 200 tickets, with two models and one prompt. The per-code shares rest on 5 to 38 tickets each.

## Speed and hardware

We timed the helper on 19 and 20 Nov 2026 with the speed script that is now `ceva-measure-speed`. It ran on made-up emails in the shape of CEVA's export, so no CEVA ticket was read. The field models for this run were trained on 2,000 made-up tickets: the timings are real, the made-up scores mean nothing.

### The test laptop

| Part | What we used |
|---|---|
| Processor | AMD Ryzen 9 8945H (8 cores, 16 logical cores) |
| Memory | 16 GB |
| Graphics card | NVIDIA RTX 4070 Laptop GPU, 8 GB |
| System | Windows 11 |
| Python | 3.12.5, through uv 0.11.17 |
| Ollama | 0.40.16, on 127.0.0.1 only, with `OLLAMA_NO_CLOUD=1` and `OLLAMA_FLASH_ATTENTION=1` |
| Meaning model | bge-m3 |
| Draft model | Qwen3-4B-Instruct-2507, 4-bit file (Q4_K_M) |

### Time per ticket

Medians, with the slowest 5% in brackets. With the graphics card we timed 200 tickets for the fields and 30 drafts. On the processor only (Ollama asked to use no graphics card) we timed 100 tickets and 10 drafts.

| Step | With the graphics card | Processor only |
|---|---|---|
| Fixed rules: clean the email, read the form, five fields, checks | under 0.1 ms | under 0.1 ms |
| Rules plus both field models | 99 ms (123 ms) | 214 ms (235 ms) |
| of which the bge-m3 call to Ollama | 87 ms (114 ms) | 204 ms (223 ms) |
| Draft message: one model call plus the safety check | 371 ms (462 ms) | 8,040 ms (9,379 ms) |
| All steps together | 0.47 s | 8.25 s |
| All steps without the draft | about 0.1 s | about 0.2 s |
| Tickets per hour, one after the other | about 7,600 | about 430 |

All 30 drafts with the graphics card and all 10 on the processor passed the safety check. Like the app, most of these prompts held agent example messages (25 of the 30 and 8 of the 10); a prompt without examples is shorter, so the draft medians are a little optimistic.

### Loading, memory and disk

Loading happens once when a tool starts, and for the two Ollama models again after they have been idle:

- the trained field model file: 9.2 ms;
- the first ticket with the meaning model, including loading bge-m3: 2,423 ms with the graphics card, 1,777 ms without;
- the first draft, including loading the draft model: 5,141 ms with the graphics card, 15,293 ms without.

While it runs, the Python program (rules and both field models) peaked at 170 MB (a shorter run showed 191 MB). Ollama adds 0.7 GB for bge-m3 and 3.3 GB for Qwen3-4B, so everything together takes about 4.2 GB, plus Windows and the browser. With the graphics card the draft model sat fully on the card. On our laptop Ollama keeps one model loaded at a time (`OLLAMA_MAX_LOADED_MODELS=1`), so the 4.2 GB is the total if both models were kept loaded.

Disk, counted on 20 Nov 2026 (the `.venv` size on 26 Nov 2026):

| Part | Size |
|---|---|
| `.venv` right after `uv sync` | 0.49 GB |
| The Ollama program for Windows | 3.4 GB |
| bge-m3 | 1.2 GB |
| Qwen3-4B-Instruct-2507, Q4_K_M | 2.5 GB |
| Total without data | about 7.5 GB (about 7.7 GB with the notebook tools) |

On the real export the trained model file was 14 MB, and the bge-m3 vector cache takes about 4 KB per email. All of that sits in the data folder, never in git.

### One-off jobs, after each new export

| Job | Real export | Made-up data (2,000 tickets, 20 Nov 2026) |
|---|---|---|
| Build the simulated TOPdesk and learn the rules | 27 s for 41,255 tickets (8 Nov 2026) | about 2 s |
| Turn every email into numbers with bge-m3 (first time only, then cached) | about 18 to 20 minutes for 38,377 emails on the graphics card (4 to 8 Nov 2026) | 55 s |
| Train the two field models | 55 s from the vector cache (8 Nov 2026) | 56 s, of which 55 s is the embedding |

### What these timings do not tell

- The made-up emails are shorter than real first emails, so real times will be higher. We have not timed the whole helper on real emails, only the draft: in the benchmark of 9 Nov 2026, on the laptop's graphics card, a draft took 1.2 s at the median (2.6 s for the slowest 5%), with up to 3 example messages (0.7 s in the run of 26 Nov).
- "All steps together" adds two medians, each measured with its model already loaded. On our laptop Ollama keeps one model loaded at a time (`OLLAMA_MAX_LOADED_MODELS=1`), so every switch between bge-m3 and the draft model costs a few seconds. We have not measured the helper with both models kept loaded.
- The product history lookup was not part of these timings.
- Our processor is a fast laptop processor. A standard office laptop will be slower; that is our estimate, not a measurement. An earlier processor-only run on 19 Nov 2026, with other programs open and no example messages in the prompt, gave a 17.6 s median for the draft.
- The helper's compute time is not the agent's time. How much of the 1,041 seconds per ticket the helper saves is not measured yet. The helper also does not start by itself when a ticket arrives in TOPdesk; that would be a later step that we have not built.

To time it yourself (made-up data, Ollama running with both models):

```powershell
uv run ceva-made-up-data
$env:CEVA_DATA_DIR = "$PWD\made_up_data"
uv run ceva-build
uv run ceva-train
uv run ceva-measure-speed --tickets 200 --shape export --with-models --draft 30
uv run ceva-measure-speed --tickets 100 --shape export --with-models --draft 10 --cpu
```

### The draft model next to two bigger models (size only)

Qwen3-4B is the draft model in the helper (the setting `CEVA_DRAFT_MODEL`, decision [0006](docs/decisions/0006-draft-model-setting-and-llm-changes.md)). The table puts it next to two local models of about 14 billion parameters: Qwen3-14B from the same family, and Ministral 3 14B from Mistral AI, which we added because CEVA's D&A team told us it supports Mistral models. All three main files are the same 4-bit type (Q4_K_M). This table compares size and hardware only. It is not a proposal to switch.

| | Qwen3-4B-Instruct-2507 (in the helper) | Qwen3-14B | Ministral 3 14B Instruct 2512 |
|---|---|---|---|
| Made by, licence | Qwen team, Alibaba, Apache 2.0 | Qwen team, Alibaba, Apache 2.0 | Mistral AI, Apache 2.0 |
| Parameters | 4.0 billion | 14.8 billion | 13.9 billion (13.5 billion for text, 0.4 billion for the image part) |
| File on disk (Q4_K_M) | 2.5 GB | 9.0 GB | 8.2 GB, plus 0.9 GB for the image part that the draft does not use |
| Memory while it runs | 3.3 GB (measured) | more than 9 GB (estimate) | more than 9 GB (estimate) |
| Fits on our 8 GB graphics card | yes, fully | no, part of it would run on the processor (estimate) | no, part of it would run on the processor (estimate) |
| Time per draft on our laptop | 371 ms with the graphics card, 8,040 ms without (made-up emails) | not measured | not measured |

The parameters and file sizes of the two 14B models come from the makers' own files on Hugging Face. The model table in [Benchmark 2](#results-of-26-and-27-nov-bigger-models-and-a-safety-fix) uses installed sizes from other sources instead (for example 9.3 GB for Qwen3-14B, from ollama.com), so the two tables differ a little.

Their memory need and the fit on the card are our estimates from the file size. Qwen3-14B first writes out its reasoning unless that is switched off; for drafts we would switch it off.

The only 14B timings we have are from the university workspace, not from a laptop, and they are in the same [Benchmark 2](#results-of-26-and-27-nov-bigger-models-and-a-safety-fix) table. If a 14B model ever replaced Qwen3-4B, we would plan for a graphics card with more than 8 GB, or accept slower drafts on the processor.

## The read-only TOPdesk test

CEVA gave us a TOPdesk test environment with the same set-up as their real one, and an API account. We use it to see what the helper does with tickets as TOPdesk stores them. Two commands do the work:

- `ceva-topdesk-test` reads the test tickets and prints a table per field: proposed, right, wrong, empty;
- `ceva-topdesk-page` shows one ticket at a time on a TOPdesk-style page, with the source of each proposal or the reason a field stayed empty.

Both are in `src/ceva_helper/topdesk/` and `src/ceva_helper/apps/`. To practise without CEVA, `ceva-fake-topdesk` starts a made-up TOPdesk on this laptop. The full steps are in [docs/team/topdesk_test.md](docs/team/topdesk_test.md).

What the test does and does not do:

- It sends read requests (GET) only. All calls go through one function, and there is no code for any other kind of request.
- With `--no-id` it asks for exactly the nine fields we promised CEVA: the ticket number, the short description, the request text, the creation date, and the five saved fields (Category, Subcategory, Call Type, Operator Group, Supplier). It never asks for the caller, and it stops when TOPdesk sends a caller field anyway.
- It runs the rules only. The two field models run only with `--field-models`, which needs the data folder, Ollama and CEVA's OK. The draft stays off.
- With `--text-mode live` it reads text as TOPdesk holds it: products as 13-digit numbers and senders as written names, instead of the tokens of the anonymised export.
- It writes no file and prints counts only. The token is typed into a hidden prompt and never stored.
- No AI assistant and no online AI tool sees the test tickets or their output. Each of us confirmed to CEVA by email that we do not download their data.

To practise on the fake TOPdesk (no login, made-up tickets, in one window: the dry run starts its own fake TOPdesk):

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
uv run ceva-topdesk-test --dry-run --dry-run-shape live --text-mode live --no-id
```

### The result on CEVA's test environment

These are the counts of the read-only run as we prepared them for our meeting with CEVA's data and analytics team on 16 Nov 2026. The run used the rules only.

| Count | Tickets |
|---|---|
| Tickets read | 106 |
| Errors | 0 |
| A Category proposed | 91 |
| A Subcategory proposed | 83 |
| A Call Type proposed | 86 |
| An Operator Group proposed | 80 |
| A Supplier proposed | 79 |

- The saved fields are empty on all 106 test tickets, so we cannot score right or wrong there yet. Asking CEVA to fill them in is on our list of questions.
- Every label our rules can propose exists in CEVA's TOPdesk: 4 of 4 Categories, 9 of 9 Subcategories and 2 of 2 Call Types.
- The test environment has one operator group only, so none of our 6 site queues match there.
- We switched the history check off in this test on purpose, so that no ticket from the export mixes in. To test it, the test environment needs earlier tickets about the same products.
- Writing fields or notes into TOPdesk is not part of this test. It would need a written scope change, because the BRD (FR14) says the helper never writes.

The team review of these tickets, one by one on the page, is described in section 8 of [docs/team/topdesk_test.md](docs/team/topdesk_test.md#8-the-review-task-from-16-nov-2026).

## Evaluation: run history and dashboard

Every real change to the Category and Subcategory helper (new rules, a new model, a new test set) gets one evaluation run. The runs are kept in a history of three CSV files and shown on a Streamlit dashboard, so we can see whether a change made the helper better or worse. The history holds counts and scores only: no ticket text, no Call Number, no product code. Everything sits in `research/evaluation/`, a research tool that is never shipped to CEVA, and [research/evaluation/README.md](research/evaluation/README.md) has the full steps and the columns of each file.

| File | What it does |
|---|---|
| `research/evaluation/run_evaluation.py` | Scores one predictions file (per ticket the saved and the proposed Category and Subcategory) and adds the run to the history. |
| `research/evaluation/eval_dashboard.py` | The dashboard over the history: the trend of F1 and coverage per run, the scores per class, the monitoring signals and the run history. |
| `research/evaluation/live_view.py` | The dashboard's *Live from TOPdesk* source: scores tickets read from the TOPdesk API, in memory. |
| `research/evaluation/make_demo_history.py` | Writes a made-up history to `research/evaluation/demo/`, only to show the layout. |
| `runs.csv`, `class_metrics.csv`, `monitoring.csv` | The real history: one row per run, per run and class, and per monitoring value. Ignored by git like every CSV. |

### What it measures

- **Coverage:** the share of test tickets where the helper filled the field itself. The agent fills in the rest.
- **Micro F1 on the filled tickets** (the headline): how often the filled value is the one the agent saved.
- **Micro F1 on all tickets:** the same, but an empty field counts as a miss. A higher F1 with a lower coverage means the helper leaves more fields empty, not that it got better.
- **Per class:** precision, recall, F1 and support for every Category and Subcategory.

### Add a run and open the dashboard

Make the per-ticket predictions first, for example with `research/embed_vs_words.py` (see [How to rerun the field exams](#how-to-rerun-the-field-exams)). Then score and record them, with the 97% lines that run printed:

```powershell
uv run python research/evaluation/run_evaluation.py --predictions "<data folder>/10 Simulated TOPdesk (Plan B)/per_ticket_embed_bge-m3_c.csv" --method helper_ensemble --model-version "<model build>" --prompt-version "rules <made_on of learned_rules.json>" --test-set-version "export 2026-10-05, test from 2026-07-01" --threshold-category 0.567 --threshold-subcategory 0.628 --notes "what changed since the previous run"
```

The runner refuses a run when a version is empty, the run id already exists, a label is unknown or a column is missing. It never rewrites an old row. Open the dashboard on this laptop only:

```powershell
uv run streamlit run research/evaluation/eval_dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Run the command from the top folder of the repository, not from inside `research/evaluation/`. With no real runs yet, run `uv run python research/evaluation/make_demo_history.py` and pick *Demo (made up)* in the sidebar. A yellow banner marks every demo page.

### Live from TOPdesk (API data only)

The third source in the sidebar reads tickets through the TOPdesk API instead of the recorded runs, and uses no local data at all. The code is in `src/ceva_helper/topdesk/live_scores.py`.

- The tickets come from the API only: GET requests, the nine fields of `--no-id`, never the caller.
- The rules come from the rules file in the package, never from the data folder. The field models, the supplier list, the draft and the product history are off.
- There is no date choice: the page reads every ticket from 1 Jan 2000 up to today, at most 500.
- Nothing is written to disk. Only the saved and proposed Category and Subcategory per ticket and the counts stay in memory, and *Forget login and tickets* drops them. Live results are a snapshot and are not added to the history.

In a plain PowerShell window, start the dashboard as above, open it in a private browser window and pick *Live from TOPdesk*. Fill in the API address (`https://<host>/tas/api`), the login name of the API account and its application token, choose the text mode `live`, and press *Read the tickets*. Tick *Use the made-up fake TOPdesk (rehearsal)* to practise without a login.

On CEVA's test environment the saved Category and Subcategory are empty today, so only coverage shows until they are filled. The TOPdesk page has the same API-only mode: set `$env:CEVA_API_ONLY = "1"` before `uv run ceva-topdesk-page`.

## The data we work with

All data comes from CEVA and stays on our laptops. It never goes into git.

One exception: the draft runs of 26 and 27 Nov and the closure code run of 28 Nov ran on the university remote workspace, not on our laptops (see [Benchmark 2](#results-of-26-and-27-nov-bigger-models-and-a-safety-fix) and [Benchmark 3](#benchmark-3-closure-code-a-first-test)). Decisions [0004](docs/decisions/0004-client-data-rules.md) and [0006](docs/decisions/0006-draft-model-setting-and-llm-changes.md) say the data stays on our laptops and the models run locally only. The team still has to agree how we handle those runs, and until then we run nothing there.

### What CEVA sent us

| Source | What is in it | What we use it for |
|---|---|---|
| The ticket list | One row per ticket, 41,255 tickets, with what the agent saved in TOPdesk: Category, Subcategory, Call Type, Operator Group, supplier number, closure code, dates and status. We have three exports (28 Sep, 2 Oct and 5 Oct 2026); the build reads the one of 5 Oct, which has the site | the answer key of every field score, and the dates for the split |
| The Request and Action text | Per ticket the first email and the whole conversation after it | the text the helper reads |
| Reference files | Supplier numbers, the list of closure codes and, since 16 Nov 2026, CEVA's supplier list with the names TOPdesk uses | supplier names, the data quality check |
| Guidelines | CEVA's two submission guideline PDFs, for LVB and for Own | the 16 templates in `src/ceva_helper/core/registry.yaml` |
| The one-day sample | 110 tickets of 14 Jul 2026 with real product codes, plus the BFC2 re-measuring log and the VW dimension report | our first findings and the data quality check |

CEVA anonymised the text: product codes are stable ITEM tokens, and people are PERSON, OPERATOR and NAME tokens. The export is only partly pseudonymised, so never quote a Call Number, product code, supplier number or seller number outside the team. Category and Subcategory names are fine.

### How the benchmarks use it

- The field exams split the ticket list by date: the helper learns from tickets created from 4 Feb 2025 to 30 Jun 2026 and is tested on the 5,189 tickets created from 1 Jul to 25 Sep 2026 ([How we test](#how-we-test-the-exam)).
- The draft benchmark uses data folder 11: the 9,483 tickets that have both a bol form email and a first English message from the agent to the warehouse colleague, and a sample of 200 of its test tickets ([The test set](#the-test-set)).
- The closure code test uses a sample of 200 of the 5,094 test tickets of its own run ([Benchmark 3](#benchmark-3-closure-code-a-first-test)).

### Where the data lives

The data folder is `data` at the top of the repository (git ignores it) or any folder that `CEVA_DATA_DIR` points at. Its numbered sub-folders 01 to 07 hold CEVA's files as they were sent; 08 to 13 are made by our own scripts. Everything made from ticket text counts as data too: the simulated TOPdesk, the trained model file, the vector cache and the per-ticket files of the benchmarks. The folders are listed one by one in [helper_results.md, section 8](docs/team/helper_results.md#8-the-data).

- Get the data from MoAli through the team OneDrive or Teams only. Never upload it to Colab, ChatGPT or any tool CEVA has not approved, and delete it when the project ends.
- `.gitignore` leaves out the data folder and the file types that hold data or trained models (`*.xlsx`, `*.csv`, `*.parquet`, `*.sqlite`, `*.joblib`, `*.npz`, `*.jsonl` and more).
- `tools/check_client_data.py` stops data files from reaching GitHub (see [The client-data rule](#the-client-data-rule)).
- What we do commit from real runs is counts only, such as `research/benchmark_messages/results_real_2026-11-09.md`.

## What is in each folder

The tree goes two levels deep, three for the helper package. The comment after each line says what is in it.

```text
.                                     the top folder of the repository
|-- README.md                         this page
|-- CONTRIBUTING.md                   how we work: branches, checks, the import rule
|-- pyproject.toml                    the project, its packages and the 13 commands
|-- uv.lock                           the exact package versions we tested
|-- .pre-commit-config.yaml           the checks that run before every commit
|-- .gitignore                        what never goes to GitHub: data, models, made-up data
|-- .gitattributes                    line ends: uv.lock and the rules file keep LF
|-- .python-version                   the Python version uv uses (3.12)
|-- src/ceva_helper/                  the helper, one Python package: the code for CEVA
|   |-- core/                         the engine: pipeline.py, settings.py, registry.yaml
|   |   `-- rules/                    learned_rules.json, so it runs without the data folder
|   |-- lists/                        warehouse list, supplier names, empty suppliers.py
|   |-- fields/                       the two field models (words, meaning), the ensemble
|   |-- topdesk/                      the read-only TOPdesk test (GET only), fake TOPdesk
|   |-- apps/                         the agent card, the TOPdesk-style page, the launcher
|   |-- commands/                     8 of the 13 commands: build, train, monitor, ...
|   `-- draft.py                      the draft message to the colleague (prototype)
|-- tests/                            tests of the helper, made-up data only
|-- notebook/                         Pipeline_walkthrough.ipynb, step by step, no outputs
|-- research/                         our own tools, never shipped to CEVA
|   |-- README.md                     what each research tool is, and the folder rules
|   |-- compare_rules_vs_words.py     the field exam: our rules and the words model
|   |-- embed_vs_words.py             the same exam with the meaning model
|   |-- data_quality.py               the data quality check, counts-only report
|   |-- ceva_glossary.py              Dutch to English list for the labels
|   |-- benchmark_messages/           the draft benchmark, counts-only results
|   |-- evaluation/                   the run history (CSV, ignored by git) and its dashboard
|   |-- learn_pipeline/               practice scripts, one per step, made-up emails
|   |-- notebooks/                    our first data and local model notebooks
|   `-- tests/                        tests of the research code
|-- tools/                            scripts for the repository itself
|   |-- check_client_data.py          stops client data from reaching GitHub
|   `-- tests/                        tests of that check
|-- docs/                             our documents
|   |-- handover/                     for CEVA: how it works, environment, run guide
|   |-- team/                         our notes: results, TOPdesk test, words toolkit
|   |-- decisions/                    our decision records, 0000 to 0006
|   |-- repo-setup/                   the teacher's Golden Path, set-up, testing
|   |-- deliverables/                 what we hand in: proposal, scope, BRD, risks
|   |-- meetings/                     meeting notes, stand-ups and retrospectives
|   `-- presentations/                slides
|-- .github/                          CI workflows, code owners, dependabot, PR template
|-- data/                             ignored by git: CEVA's data, our laptops only
`-- made_up_data/                     ignored by git: made-up data, nothing real
```

| Area | Folders | Who uses it | Goes to CEVA |
|---|---|---|---|
| The helper package | `src/ceva_helper/`, `pyproject.toml`, `uv.lock` | Made for the Account Support agents (through the two pages) and for CEVA's IT (to install it). We build and train it with the commands. | Yes |
| Tests and notebook | `tests/`, `notebook/` | We run the tests before every push and CI runs them on every pull request. The notebook shows the helper step by step to whoever picks up the code. | Yes |
| Research | `research/` | Only our team: the field exams, the draft benchmark, the evaluation dashboard (see [Evaluation](#evaluation-run-history-and-dashboard)), the data quality check, practice scripts and early notebooks. It imports the helper as a package. See [research/README.md](research/README.md). | No |
| Repository tools and docs | `tools/`, `.github/`, `docs/` | Our team and the reviewers: CI, the client-data check, our notes, decisions and deliverables. | Only `docs/handover/` |

- The 13 commands are listed in `pyproject.toml`. Eight have their own file in `commands/`. The other five start from `lists/warehouses.py` (one), `topdesk/` (two) and `apps/launch.py` (two).
- `data/` and `made_up_data/` are ignored by git. `data/` sits on our own laptops only. It holds CEVA's files (`01 Tickets`, `02 Request and Action text`, `03 Reference`) and `10 Simulated TOPdesk (Plan B)`, which `ceva-build` and `ceva-train` fill (the two SQLite files and `field_model.joblib`). It also holds `11 First message to colleague`, the examples the draft reads.
- We made folder 11 from the export with our LLM notebook (see [The test set](#the-test-set)), and `ceva-made-up-data` writes a made-up one. The research code also uses `09 Clean dataset (from 4 Feb 2025)`, `12 Data quality checks` and `13 Message benchmark`. Set `CEVA_DATA_DIR` when the data sits somewhere else.
- `made_up_data/` holds the made-up tickets of `ceva-made-up-data`, and what `ceva-build` and `ceva-train` make from them when `CEVA_DATA_DIR` points there. The walkthrough notebook keeps its own copy in `made_up_data/notebook/`. Nothing in it is real.
- `research/data_quality.py` writes its report to `data_quality/` (ignored by git). Its exception lists can hold Call Numbers, so it writes them to folder 12 of the data folder.
- `src/ceva_helper/lists/suppliers.py` is always the empty file on GitHub. Only `ceva-import-suppliers` fills it, on a laptop, and we never commit a filled one (see [The client-data rule](#the-client-data-rule)).

## The helper package, file by file

Every file imports with the full name, for example `from ceva_helper.core import pipeline`: no relative imports, no `sys.path` lines ([decision 0002](docs/decisions/0002-src-package-layout-and-import-rule.md)). The `__init__.py` files hold a docstring only.

| File | What it does |
|---|---|
| `core/settings.py` | The data folder, the two export files, the test start, the two model names and the Ollama address, set by environment variables (see [Settings](#settings)). `local_ollama_only()` refuses an Ollama that is not on this laptop. `CEVA_TEXT_MODE` is read in `core/pipeline.py`, `CEVA_SUPPLIER_FILE` in `lists/supplier_names.py` and `CEVA_RULES_FILE` by the TOPdesk tools and `ceva-check-setup`. |
| `core/pipeline.py` | The steps for one email (`run()` and the functions in the table above), and the text-mode switch `CEVA_TEXT_MODE`. `require_export_mode()` stops building and training on live text. |
| `core/registry.yaml` | CEVA's template rules as data: the 16 bol templates (9 LVB, 7 Own), the label spellings, the Type aliases, the required fields, the 60-day window, the known mailboxes (empty). |
| `core/rules/learned_rules.json` | The lookup tables learned from the export (Type text to Category and Subcategory, site spelling to Operator Group), so the TOPdesk tools run without the data folder. No ticket text, and no rule with a number of 6 or more digits. Written by `ceva-export-rules`. |
| `draft.py` | The draft of the first message to the warehouse colleague (prototype): `first_message()`, `mask()`, `safety_problems()`, `fill()`, `form_block()`. The kind-first mode is off by default. |
| `fields/words_toolkit.py` | The words model: TF-IDF plus calibrated logistic regression, the 97% line (`pick_threshold()`), and the toolkit's own analysis commands. |
| `fields/ensemble.py` | The meaning model on bge-m3 vectors (`ollama_embed()`), a cache of the vectors per ticket (`VectorCache`), and the ensemble (`predict_ensemble()`). |
| `fields/field_model.py` | The trained bundle (`FieldModel`), saved by `ceva-train`. `apply()` runs both models, `check_each_other()` combines them with the rule. |
| `lists/supplier_names.py` | Finds CEVA's supplier list and maps a supplier number to its TOPdesk name. LVB = number + name, Own = name only. |
| `lists/suppliers.py` | CEVA's supplier list as a Python dictionary. Empty on GitHub, and it must stay empty. |
| `lists/warehouses.py` | CEVA's warehouse table: a Locatie text to the Operator Group (BFC, BFC 2, BFC XL, BFC XL2, BRC, Veerweg, TEST group). Also the `ceva-warehouse` command. |
| `commands/check_setup.py` | `ceva-check-setup`: a short fingerprint of the set-up, so two laptops can be compared. |
| `commands/make_made_up_data.py` | `ceva-made-up-data`: 2,000 made-up tickets in the shape of CEVA's export (seed 42). |
| `commands/build.py` | `ceva-build`: the simulated TOPdesk and the helper store from an export; learns the rules and scores them. |
| `commands/train.py` | `ceva-train`: trains and scores the two field models, picks the 97% lines, saves `field_model.joblib`. |
| `commands/export_rules.py` | `ceva-export-rules`: writes the learned rules to `core/rules/learned_rules.json`. |
| `commands/import_suppliers.py` | `ceva-import-suppliers`: turns CEVA's supplier file into `lists/suppliers.py`. Prints the count only. |
| `commands/measure_speed.py` | `ceva-measure-speed`: times each step on made-up emails and prints the peak memory. |
| `topdesk/readonly_test.py` | `ceva-topdesk-test`: reads tickets from a TOPdesk test environment with GET requests only, runs the helper in memory and prints counts only. It asks for the token without showing it, never reads the caller and writes no data files (and no files at all with `PYTHONDONTWRITEBYTECODE=1`, as the run guide sets). |
| `topdesk/fake_server.py` | `ceva-fake-topdesk`: a made-up TOPdesk on 127.0.0.1, to practise the test and to test it. |
| `topdesk/live_scores.py` | API only: reads tickets from TOPdesk, runs the helper in memory with the rules file and keeps only the saved and proposed labels and the counts. Used by the dashboard's *Live from TOPdesk* view and by the TOPdesk page with `CEVA_API_ONLY=1`. |
| `apps/launch.py` | `ceva-app` and `ceva-topdesk-page`: starts the two Streamlit pages on this laptop only, with no usage statistics. |
| `apps/agent_card.py` | The agent card on the simulated TOPdesk, with four views: TOPdesk view (simulated), Agent card (steps 1 to 7), Results on unseen tickets (API only: tickets read from TOPdesk, no local data), Evaluation history and monitoring (weekly runs, per class scores and monitoring flags of the tickets read through the API; nothing is saved). |
| `apps/topdesk_page.py` | A TOPdesk-style read-only page for the test tickets: per ticket the five proposals and why a field is empty. The draft is behind a switch. |

## Settings

The helper reads its settings from environment variables, never from the code. In PowerShell: `$env:NAME = "value"`, for that window only.

| Setting | Default | What it sets |
|---|---|---|
| `CEVA_DATA_DIR` | `data` in the top folder | The data folder: CEVA's files, or `made_up_data`. |
| `CEVA_TICKETS_FILE` | the ticket export in `01 Tickets` | The ticket export that `ceva-build` reads. |
| `CEVA_TEXT_FILE` | the Request and Action file in `02 Request and Action text` | The email text that `ceva-build` reads. |
| `CEVA_TEST_START` | `2026-07-01` | Tickets from this date are the test tickets; the helper learns only from earlier ones. |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | The local Ollama: 127.0.0.1, localhost or ::1 only. With any other host nothing is sent to Ollama: the commands that need it stop, and the agent card runs without the meaning model and the draft. |
| `CEVA_EMBED_MODEL` | `qwen3-embedding:4b` | The meaning model in Ollama ([decision 0012](docs/decisions/0012-qwen3-embedding-replaces-bge-m3-as-the-meaning-model.md)). `ceva-train` accepts Qwen3-Embedding (`:0.6b`, `:4b`, `:8b`) and `bge-m3`, unless `--words-only`. Not measured yet: after training with it, the file has to be scored. The draft benchmark keeps using bge-m3. |
| `CEVA_DRAFT_MODEL` | `hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M` (with `CEVA_DRAFT_BACKEND=vllm`: `Qwen/Qwen3-8B`) | The draft model ([decision 0006](docs/decisions/0006-draft-model-setting-and-llm-changes.md)): an Ollama tag, or a model id of your vLLM server. |
| `CEVA_DRAFT_BACKEND` | `ollama` | Which local server writes the draft: `ollama` or `vllm` ([decision 0008](docs/decisions/0008-draft-on-a-local-vllm-server.md)). Not benchmarked: the default stays Ollama. |
| `VLLM_URL` | `http://127.0.0.1:8000` | The local vLLM server, used only with `CEVA_DRAFT_BACKEND=vllm`: 127.0.0.1, localhost or ::1 only, like `OLLAMA_URL`, unless `CEVA_VLLM_TRUSTED_HOSTS` names its host. |
| `CEVA_VLLM_SERVERS` | empty | Only with `CEVA_DRAFT_BACKEND=vllm`: one vLLM server per draft button, as `model@address` pairs separated by commas, for example `mistralai/Ministral-3-8B-Instruct-2512@http://ceva-vllm-8b:8000,mistralai/Ministral-3-14B-Instruct-2512@http://ceva-vllm-14b:8000` ([decision 0011](docs/decisions/0011-vllm-as-a-separate-service-on-the-platform.md)). Every address must be this laptop or listed in `CEVA_VLLM_TRUSTED_HOSTS`. Empty: the one server `VLLM_URL`. |
| `CEVA_VLLM_TRUSTED_HOSTS` | empty | Only for the platform (decision 0011): the one plain service name (for example `ceva-vllm`, no dots, no address) that `VLLM_URL` may use besides this laptop. Never applies to `OLLAMA_URL`. |
| `CEVA_DRAFT_TIMEOUT` | `180` | Seconds the draft waits for the model (at most 86400). A CPU server needs more: the first draft also loads the model. |
| `CEVA_HIDE_EANS` | empty | Set to `1` to show every 13-digit number (an EAN) on the agent card as "[13-digit number hidden]", for a screenshot. By default the real numbers are shown, because the agent copies the draft to the warehouse colleague. |
| `CEVA_TEXT_MODE` | `export` | `export` for the anonymised export text, `live` for TOPdesk text. Building and training refuse `live`. The TOPdesk tools ignore it: use `--text-mode` (or the switch on the page). |
| `CEVA_RULES_FILE` | the packaged `learned_rules.json` | Another rules file for the TOPdesk tools. `ceva-topdesk-test` and the TOPdesk page use it only when the data folder holds no `10 Simulated TOPdesk (Plan B)/helper_store.sqlite`; `ceva-fake-topdesk` always takes its labels from it. |
| `CEVA_SUPPLIER_FILE` | not set | A supplier list file (xlsx or csv) instead of `lists/suppliers.py`. |

## The 13 commands

Run each one as `uv run <command>` in the top folder; `--help` shows its options and starts nothing. Each one also runs as `uv run python -m <module>` (the two page commands also take the page name, see [the run guide](docs/handover/3_How_to_run_it_yourself.md#1-the-commands-in-one-table)). [Decision 0003](docs/decisions/0003-the-twelve-commands.md) explains why, and [decision 0007](docs/decisions/0007-a-13th-command-for-monitoring.md) adds the thirteenth.

| Command | File | What it does |
|---|---|---|
| `ceva-check-setup` | `commands/check_setup.py` | Prints a short fingerprint of your set-up (code, commit, `uv.lock`, versions, data folder, rules, Ollama models, the supplier list). Reads only. |
| `ceva-made-up-data` | `commands/make_made_up_data.py` | Writes 2,000 made-up tickets in the shape of CEVA's export. |
| `ceva-build` | `commands/build.py` | Builds the simulated TOPdesk from an export and learns the rules. |
| `ceva-train` | `commands/train.py` | Trains the two field models. With `--words-only` it needs no Ollama. |
| `ceva-app` | `apps/launch.py` > `apps/agent_card.py` | The agent card, on this laptop only. |
| `ceva-topdesk-test` | `topdesk/readonly_test.py` | The read-only TOPdesk test. It prints counts only. Practise first with `--dry-run`. |
| `ceva-fake-topdesk` | `topdesk/fake_server.py` | A made-up TOPdesk on this laptop, to practise the test. |
| `ceva-topdesk-page` | `apps/launch.py` > `apps/topdesk_page.py` | The read-only test as a TOPdesk-style page, one ticket at a time. |
| `ceva-import-suppliers "<file>"` | `commands/import_suppliers.py` | Turns CEVA's supplier list file into `lists/suppliers.py` (never commit it). |
| `ceva-warehouse "<text>"` | `lists/warehouses.py` | Prints the Operator Group the warehouse list gives for a Locatie text. |
| `ceva-export-rules` | `commands/export_rules.py` | Writes the learned rules to `core/rules/learned_rules.json`. Never run it while `CEVA_DATA_DIR` points at made-up data. |
| `ceva-measure-speed` | `commands/measure_speed.py` | Times each step on made-up emails. |
| `ceva-monitor` | `commands/monitor.py` | Weekly monitoring of the ticket stream (volume, Category mix, confidence) against a reference period; writes the dashboard's `monitoring.csv` and flags crossed limits ([4_Monitoring.md](docs/handover/4_Monitoring.md)). |

A safe practice of the TOPdesk test, in one window and without a login, is in [The read-only TOPdesk test](#the-read-only-topdesk-test).

## Tests

```powershell
uv run pytest -q
```

This runs 475 tests: 334 of the helper, 81 of the research code (25 of them for the evaluation) and 60 of the client-data check. All of them use made-up data, and none needs Ollama or the data folder: `tests/conftest.py` removes every `CEVA_*` setting and points Ollama at a closed port, so the tests pass the same on every laptop and on GitHub.

| Test file | Tests | What it checks |
|---|---|---|
| `tests/test_topdesk_readonly.py` | 75 | The read-only TOPdesk test and the fake TOPdesk: cleaning, comparing, paging, privacy, dry runs; nothing is ever written. |
| `tests/test_helper.py` | 72 | Every pipeline step, the rule and model check, the settings. |
| `tests/test_suppliers_dict_and_warehouses.py` | 50 | The supplier dictionary converter, where the supplier list comes from, CEVA's warehouse list. |
| `tests/test_commands.py` | 44 | The 13 commands: listed in `pyproject.toml`, importable, `--help` does no work, the launcher is safe. |
| `tests/test_text_mode.py` | 21 | The export and live text switch: product codes, sender kinds, the build and train guard. |
| `tests/test_made_up_data.py` | 20 | End to end on made-up data: make the data, build, train the words model, run the engine and the app. |
| `tests/test_monitor.py` | 20 | `ceva-monitor`: signals, limits, owners, the history files (never a week twice, no ticket text), the made-up guard, and the command end to end (quiet on a stable replay, exit code 2 on a shift). |
| `tests/test_ensemble.py` | 19 | The meaning model and the ensemble: embedding, vector cache, averaged chances, the fallback. |
| `tests/test_ollama_requests.py` | 13 | What the helper sends to Ollama, and the guards: this laptop only, no proxy. |
| `tests/test_draft_settings.py` | 9 | The draft model setting and the kind-first mode, with Ollama faked. |
| `tests/test_live_scores.py` | 7 | The API-only scoring: rules file only, login clean-up, only labels and counts kept. |
| `tests/test_suppliers_and_rules.py` | 6 | The supplier name lookup, the exported rules file, and a dry run without a data folder. |
| `research/tests/` (3 files) | 56 | The draft benchmark (38), its checks (16) and the live-mode guard of the two exam scripts (2). |
| `research/evaluation/tests/` (2 files) | 25 | The scoring on a hand-computed example and the refusal rules (21), and the live view (4). |
| `tools/tests/test_check_client_data.py` | 60 | The client-data check, on made-up files in temporary git repositories. |

Before you push, run the same checks as CI:

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
uv run python tools/check_client_data.py
```

## Checks on every pull request

A pull request into `dev` needs six checks to pass and one approval from a teammate. A pull request into `main` also needs Merge Source and Docs Build ([decision 0001](docs/decisions/0001-team-workflow-and-branch-rules.md)).

| Check | File | What it checks | Required into `dev` |
|---|---|---|---|
| Branch Name | `.github/workflows/naming-conventions.yml` | The branch is `type/<number>-<words>` (feature, fix, docs, refactor, test, patch, hotfix, chore), with only lower case letters, digits and single hyphens after the number. | yes |
| PR Title | `.github/workflows/naming-conventions.yml` | The title is Conventional Commits: `type(scope): text`. | yes |
| Signed Commits | `.github/workflows/protect-main.yml` | Every commit in the pull request is signed. | yes |
| Lint | `.github/workflows/python-quality.yml` | `ruff check`: style, likely bugs, security, docstrings, no relative imports. | yes |
| Format | `.github/workflows/python-quality.yml` | `ruff format --check`: the code layout. | yes |
| Test | `.github/workflows/python-quality.yml` | First the client-data check, then `pytest`. | yes |
| Merge Source | `.github/workflows/protect-main.yml` | Only `dev` or a `hotfix/` branch may go into `main`. Skipped for pull requests into `dev`. | no (yes into `main`) |
| Docs Build / Docs Publish | `.github/workflows/docs.yml` | pdoc builds the API pages from the docstrings. Publish is switched off and stays off, because the pages would show tables that come from CEVA ([decision 0004](docs/decisions/0004-client-data-rules.md)). | no (Docs Build: yes into `main`) |
| Workflow Audit | `.github/workflows/actions-security.yml` | zizmor checks our workflow files: on a pull request only when a workflow file, `.github/dependabot.yml` or `.pre-commit-config.yaml` changes, and also on every push to `main` or `dev` and once a week. | no |

Skipped is not a failure: the check does not apply to that pull request. Before every commit, `.pre-commit-config.yaml` runs the client-data check, ruff check and format, zizmor and small file checks, and blocks commits straight on `main` or `dev`. `.github/dependabot.yml` opens no version update pull requests for the Python packages until 15 Jan 2027, so we keep the versions we tested; security updates can still come ([decision 0005](docs/decisions/0005-package-version-policy.md)). `.github/CODEOWNERS` makes the three of us the reviewers of every file.

## The client-data rule

CEVA's data never goes into git. So no exports, no ticket text, no drafts, no Call Numbers, case numbers, EANs, seller or supplier numbers or names, and no screenshots of client data.

Two tracked files do come from CEVA: `src/ceva_helper/lists/warehouses.py` (CEVA's warehouse and site names) and `src/ceva_helper/core/rules/learned_rules.json` (labels, site spellings and the zero code learned from the export). They hold no ticket text and no person, seller or supplier, and they may stay only while the repository is private ([decision 0004](docs/decisions/0004-client-data-rules.md)). So the repository stays private, and we never copy it to a public place.

- `src/ceva_helper/lists/suppliers.py` is always empty on GitHub. If you fill it on your laptop with `ceva-import-suppliers`, never stage it. `git restore src/ceva_helper/lists/suppliers.py` puts the empty file back.
- A results file holds counts and percentages only.
- Notebooks are saved without outputs.
- Ticket text never goes into an AI assistant or an online AI tool. The only models that read it are our own local ones: the words model and the models in Ollama on 127.0.0.1 of our own laptops. The workspace runs of 26 to 28 Nov are the one exception (see [The data we work with](#the-data-we-work-with)).

`tools/check_client_data.py` stops a filled supplier list (also under another name), a data file or archive and a notebook with outputs. It runs in CI and as a pre-commit hook. It cannot read the text of a document, so that part stays the reviewer's job.

On a laptop with a filled `suppliers.py` the check fails even when nothing is staged. That is on purpose: never skip it with `--no-verify`. Put the empty file back with `git restore`, and keep CEVA's supplier file in `data\03 Reference` instead, as in [docs/team/topdesk_test.md](docs/team/topdesk_test.md). The rules are in [decision 0004](docs/decisions/0004-client-data-rules.md).

## How we work

Every change starts with an issue, gets its own branch from `dev`, and goes into `dev` through a small pull request that a teammate approves. Every commit is signed. A change to the draft model, its prompt or the kind-first switch is its own small pull request, with the benchmark counts before and after and the team's OK ([decision 0006](docs/decisions/0006-draft-model-setting-and-llm-changes.md)). So is a package version change, with a rerun on the real export ([decision 0005](docs/decisions/0005-package-version-policy.md)). The full rules are in [CONTRIBUTING.md](CONTRIBUTING.md).

## Known limits and next steps

### Limits

- The field numbers come from a development test. We improved the methods while looking at Jul to Sep 2026, so every number has to hold on CEVA's next export. Dutch and English emails are not scored apart yet, and we have not measured how much of the agent's 1,041 seconds per ticket the helper saves ([What this benchmark does not show](#what-this-benchmark-does-not-show)).
- Some labels stay with the agent. Algemeen and Outbound are never proposed. Correctie verzoek is never right, and Fraudeverdenking, Interne vragen, URO and DHL are never right and almost always empty ([Per Category and per Subcategory](#per-category-and-per-subcategory)). The Operator Group score is from before CEVA's warehouse list was added.
- The draft is a prototype. No model reaches the 65% bar on the right question yet ([What the results mean](#what-the-results-mean)). The safety fix of 27 Nov (version 2) was tested in the benchmark but is not in the helper and not on GitHub. The kind-first mode is in `draft.py`, but it is off by default and no command or page switches it on. Its test of 26 Nov reached 63.5%, 3 tickets under the bar; the team has not agreed on it, and it must hold on 300 new tickets first ([The kind-first test of 26 Nov](#the-kind-first-test-of-26-nov)).
- The draft scores are a best case on one ruler. Every contestant got the agent's saved Subcategory, and the right question is a keyword check that nobody has checked by hand yet ([What it does not show](#what-it-does-not-show)).
- Real names are not masked in the draft step, so the draft stays off on live data unless someone switches it on.
- The closure code is not in the helper. In the first test, counting beat both models ([Benchmark 3](#benchmark-3-closure-code-a-first-test)).
- Live TOPdesk text needs `--text-mode live` (the default is `export`; the shape check advises which fits), but the models were trained on the anonymised export text. The read-only TOPdesk test uses the rules only, unless `--field-models` is given (only with CEVA's agreement), and in live mode it marks the model counts as untested.
- Some code has no direct unit test: the functions inside the two Streamlit pages (each page is opened once by Streamlit's test tool), `commands/measure_speed.py` beyond `--help`, and the toolkit's own analysis commands in `fields/words_toolkit.py`.
- Nothing is written into TOPdesk. We have not built anything that writes into TOPdesk. That would first need CEVA's written OK and a check by CEVA's D&A team.

### Next steps

From our roadmap of 19 Nov 2026, the open Musts before the feature freeze on Fri 11 Dec 2026:

- Closure code (need 7, FR7): a model on the whole conversation that beats counting, shown as a top 3 on the card at closing and never pre-selected. The BRD target is 70% agreement.
- Origin of the discrepancy (FR8): ask CEVA again for its list of reasons. Without it, the BRD fallback is the result without the origin.
- Product history (FR10, FR11): the 90-day view, EAN and supplier across sites, and a report of how often a product comes back within 90 days, by site, stream, category and supplier.
- Tableau (FR12): a data source and two views, as a workbook in the CEVA environment that CEVA's analyst can update alone.
- Field scores per language (FR6, FR4), with F1 and a confusion matrix per field, and an agreement with CEVA on which number the 85 to 90% target means.
- The card (FR13): copy the fields in one go, the closure code top 3, and a design review with agents.
- At the freeze: rerun the final numbers, freeze the code and open a pull request from `dev` to `main` with a tag. In the week after, agent sessions on the history check and the card, if CEVA agrees.

From the benchmarks:

- Confirm every field number on CEVA's next export.
- Ask CEVA the two yes/no questions for each weak Subcategory, then take the lowest-risk step first: show the models' top two as a suggestion while the field stays empty ([Per Category and per Subcategory](#per-category-and-per-subcategory)).
- A blind hand check of the keyword ruler on 40 tickets, before we test more or bigger draft models.
- Kind-first: confirm it on 300 new test tickets. A small kind model that reads the email then has to beat the hint's 78.6%, mainly on booking against search.
- A paired check on the per-ticket results for every gap between two draft rows.

## Where the long documents are

| Document | What it is |
|---|---|
| [docs/handover/](docs/handover/README.md) | The documents for CEVA: how the helper works, the environment, the run guide and the page about the code. |
| [docs/team/helper_results.md](docs/team/helper_results.md) | How the helper decides, and its numbers of 8 and 9 Nov 2026 with the commands to recompute them. |
| [docs/team/topdesk_test.md](docs/team/topdesk_test.md) | How we run the read-only test on CEVA's TOPdesk test environment. |
| [docs/team/words_toolkit.md](docs/team/words_toolkit.md) | The words toolkit behind the words model. |
| [docs/decisions/](docs/decisions/README.md) | Our decision records. |
| [research/README.md](research/README.md) | Our research tools and their rules. |
| [docs/repo-setup/](docs/repo-setup/Golden-Path.md) | The teacher's Golden Path, with its set-up and testing guides. |
| `docs/deliverables/`, `docs/meetings/`, `docs/presentations/` | What we hand in, meeting notes and slides. The project scope is `docs/deliverables/CEVA_SSA_Project_Scope_2026-09-21.pdf`. |
