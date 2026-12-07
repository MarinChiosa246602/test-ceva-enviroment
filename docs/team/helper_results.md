# The CEVA SSA helper: how it works and how to run it

Status on 8 Nov 2026. The helper is a prototype that runs on a simulated TOPdesk. Category and Subcategory
come from three sources that check each other: our rule, the words model and the meaning model (section 4).
Every number in this file was recomputed on 8 Nov 2026 unless its line says otherwise, and every table says
how to recompute it.

Read sections 1 to 6 to understand the helper, sections 7 to 10 to install and run it.

> This page was the README of the helper folder on `dev` until we moved the helper to `src/ceva_helper`
> (decision 0002). In that move we updated the paths, the commands, the test count and the lines about the
> supplier list. The results and the status are still those of 8 and 9 Nov 2026, so section 11 is older than the
> TOPdesk test (see [topdesk_test.md](topdesk_test.md)). The current run guide is
> [3_How_to_run_it_yourself.md](../handover/3_How_to_run_it_yourself.md).

## 1. What the helper does

When a bol email arrives at CEVA Account Support, the helper reads that first email and prepares the ticket:

- it proposes the TOPdesk fields: Category, Subcategory, Call Type (LVB or Own), site queue (Operator Group), Supplier;
- it checks the bol template: are all required fields in the email?
- it shows the product history: was the same product handled in the last 60 days, or is it in an open ticket?
- it can draft the first message to the warehouse colleague (a prototype, section 6).

A model proposes, an agent confirms. The helper never sends anything, never refuses an email and never writes
into TOPdesk. Every proposal shows its value, its reason and the line of the email it came from, and the agent
can change it.

We have no access to CEVA's TOPdesk, so the helper runs on a simulated TOPdesk ("Plan B"): CEVA's ticket export
is loaded into a local database and the emails are replayed in time order, as if they arrive now. History only
uses tickets from before the moment an email arrives.

## 2. How it works, step by step

```mermaid
flowchart TD
    A[First email of the ticket] --> B[Step 2: clean the email]
    B --> C[Step 4a: read the form lines and product codes]
    C --> D[Step 3: kind of email, LVB or Own, template]
    D --> E[Step 4b: propose the TOPdesk fields with rules]
    E --> F[Category and Subcategory: the words model and the meaning model vote, the rule checks them]
    F --> G[Step 4c: supplier list check]
    G --> H[Step 5: template check]
    H --> I[Step 6: product history, 60 days]
    I --> J[Agent card / TOPdesk view: the agent checks and decides]
    J --> K[Step 7b: draft message to the warehouse colleague, PROTOTYPE]
```

| Step | What happens | File and function (in `src/ceva_helper/`) |
|---|---|---|
| 2 | Cut off the TOPdesk header line, read the subject, stop at the signature, drop logos and footers | `core/pipeline.py` `clean_email()` |
| 4a | Find every `Label: value` line and map it to a field with the spellings in `core/registry.yaml`; collect the product codes | `core/pipeline.py` `read_form()`, `product_codes()` |
| 3 | Decide the kind of email (bol form, reply, mailbox, carrier, free text), the stream (Seller ID = LVB; Owner BOL or Leverancier = Own) and the template | `core/pipeline.py` `classify()` |
| 4b | Propose Call Type, site and Supplier with rules; Category and Subcategory with rules and the two models (section 4) | `core/pipeline.py` `propose_fields()`, `fields/field_model.py`, `fields/ensemble.py` |
| 4c | Look the supplier number up in the supplier list | `core/pipeline.py` `check_supplier()` |
| 5 | Check the required fields of the template; advice only | `core/pipeline.py` `template_check()` |
| 6 | For each product: earlier tickets in the 60 days before this email, and tickets still open | `core/pipeline.py` `history_for()` |
| all | Run steps 2 to 6 for one email and return one package | `core/pipeline.py` `run()` |
| 7b | Draft the first message to the warehouse colleague with a local model (prototype) | `draft.py` `first_message()` |

`core/registry.yaml` holds the rules from CEVA's two guideline PDFs (LVB and OWN): 16 templates (9 LVB, 7 OWN),
which label spellings mean which field, which request type spellings mean which template, the required fields
per template, and the 60-day history window. When a template changes, edit this file, not the code.

## 3. How the numbers in this file are measured

Every score in this file is measured the same way. Read this once.

**The answer key** is the value the agent saved in TOPdesk, as found in CEVA's export. A proposal is right when
it equals that value, wrong when it differs, empty when the helper proposed nothing.

**The split is by time, never at random.** The helper imitates real use: learn from the past, fill in the future.

| Tickets | Created | Used for |
|---|---|---|
| 2,878 | before 4 Feb 2025 | dropped: CEVA switched to the current Category and closure code lists on 4 Feb 2025 |
| 33,188 | 4 Feb 2025 to 30 Jun 2026 | learning the rules and the models; the newest 5,857 of them set the models' 97% lines |
| 5,189 | 1 Jul to 25 Sep 2026 | the test: never seen while learning |

The test set is 5,189 tickets in the build (every ticket from 1 Jul) and 5,174 in the exams, which keep only
tickets where the agent filled in both Category and Subcategory.

**The three numbers of a field.** "Proposed for" = on how many of the test tickets the helper filled the field.
"Right when proposed" = of those, how many matched the agent's value. "Right of all" = right tickets counted
over all test tickets = proposed for x right when proposed. "Wrong of all" = filled but different from the
agent's value, counted over all test tickets. Per 100 test tickets, "93 right, 3 wrong" means 93 tickets already
correct when the agent opens them, 3 the agent must notice and fix, and 4 left empty for the agent to type.
The wrong ones are the cost; the empty ones cost nothing extra.

**"96% sure" on the agent card** is the models' confidence for that one email, a display, not a score.

## 4. Category and Subcategory: three sources that check each other

**Source 1, our rule.** From the learning tickets we learn, for each text after "Type verzoek:" in the email,
the Category and the Subcategory the agents chose most often. A rule is kept only when at least 60% of those
tickets agree and there are at least 5 of them (`learn()` in `src/ceva_helper/commands/build.py`). No Type line, or a
type without a kept rule: no proposal. The rule reads nothing else in the email. It is precise (97.8% right when
it proposes) and blind on emails without a Type line (it proposes on 77.7% of tickets).

**Source 2, the words model: TF-IDF + calibrated logistic regression** (`src/ceva_helper/fields/words_toolkit.py`, see [words_toolkit.md](words_toolkit.md)).
It counts the words:
1. it cleans the text (no greeting, no sign-off, no numbers) and adds three helper words from its own pattern
   reader (request type, location, template shape);
2. TF-IDF turns words and word pairs into a row of numbers, one column per word (common words weigh little,
   rare words more);
3. a balanced logistic regression learns one weight per word per Category from the learning tickets: a word that
   appeared mostly with one Category gets points for it, a word spread over all Categories gets about zero.
   For a new email the points of its words are added up per Category, the biggest total wins, and the gap to
   the others becomes a percentage;
4. calibration makes that percentage honest: the learning tickets are split in 3 parts, each part is predicted
   by a model that did not learn from it, and a correction curve is fitted so that "80%" is right about 80 times
   in 100. The 97% line below only works on honest percentages;
5. one model picks the Category, then a model for that Category picks the Subcategory; the Subcategory chance is
   multiplied by the Category chance, because the Subcategory can only be right if the Category under it is.

**Source 3, the meaning model: bge-m3 embeddings + calibrated logistic regression** (`src/ceva_helper/fields/ensemble.py`).
The email is turned into 1,024 numbers (an embedding) by bge-m3, a multilingual sentence model running locally
in Ollama. Two emails that mean the same get close numbers, even in two languages or with different words,
because the model reads every word next to its neighbours. The same logistic regression, calibration and lines
as in source 2 are learned on those numbers instead of on the words. Nothing leaves the laptop. bge-m3 never saw
CEVA's tickets: it only gives the position of a text, the logistic regression learned on our tickets says which
Category lives at that position.

**Our engine's five words (C).** Both models also read five extra words that our engine (the reader of source 1)
made from the email, appended to the text. For a made-up email they look like this:

```
our_type_retour  our_tpl_retouren  our_stream_lvb  our_kind_bol_template_lvb  our_loc_bfc2
```

In words: the text after "Type verzoek:", the template our registry recognised, LVB or Own, the kind of email
(bol form, free text, reply, ...), and the site from the "Locatie" line. A missing value becomes `none`. Every
one of them is read from the email itself, never from the answer, so nothing can cheat. They help because senders
write the same thing in many ways; the five words are always spelled the same (`our_words()` in `fields/field_model.py`).

**The ensemble.** For every email the words model and the meaning model each give a chance per Category. The
chances are averaged class by class (`predict_ensemble()`), and the Subcategory the same way under the chosen
Category. The averaged chance gets its own 97% line, picked on the 5,857 validation tickets (`thresholds()`):
the lowest confidence where at least 97% of the filled values above it were right, with at least 50 tickets.
Pairs (Category, Subcategory) with fewer than 20 validation fills or under 95% right stay manual. Why two models
together beat each one: they make different mistakes, so where they agree the averaged chance is more
trustworthy and more tickets pass the line, and where they disagree the average drops and the field stays empty,
which is the safe outcome. On 8 Nov 2026 the ensemble's Category line was 0.567 against 0.587 for the words
model alone: where two readers agree, a lower confidence is already trustworthy.

**B: the rule and the models check each other** (`check_each_other()` in `fields/field_model.py`):

| Situation | What the agent sees |
|---|---|
| Our rule and the models' best guess agree | The value: "rule ...; model agrees (96% sure)" |
| Our rule and the models disagree on the Category | Nothing filled; both pairs offered: "our rule: A / a; the model: B / b" |
| Agree on the Category, differ on the Subcategory | Category filled; two Subcategory choices |
| No rule, the models are above their line | The models' value: "model (98% sure)" |
| No rule, the models are below their line | Empty; the agent types it |

A Subcategory is never shown next to a Category it does not belong to. Without Ollama the words model works
alone with its own line and the agent card says so; without any trained model the helper uses the rules only.

**A, B and C, the letters.** In the comparison of 20 Oct 2026 we named the ways to combine our rule with a model.
A: the rule first, the model only where the rule is empty (dropped: 6.1% of pairs wrong). B: the rule and the
model check each other, as in the table above. C: the model also reads our engine's five words. "B with C" is
the helper before November: the rule and the words model (with our words) checking each other. "B with ensemble"
is the helper now: the rule and the two models' average checking each other.

**The exam.** Same learning tickets, same 5,174 test tickets, for every row; both models read our five words.
Percent of all 5,174 tickets. Run on 8 Nov 2026.

| Method | Category right of all % | Category wrong of all % | Pair right of all % | Pair wrong of all % | Two choices (right answer among them) |
|---|---|---|---|---|---|
| Our rules alone | 76.0 | 1.7 | 68.0 | 5.9 | |
| Words model alone | 91.4 | 2.9 | 52.6 | 0.5 | |
| Meaning model alone | 91.0 | 2.7 | 54.0 | 0.6 | |
| Ensemble words + meaning | 92.6 | 2.7 | 57.2 | 0.5 | |
| Rules + words model (B with C, the helper until Nov) | 92.3 | 3.2 | 70.2 | 4.3 | 39 (39) |
| Rules + meaning model | 92.2 | 2.9 | 70.3 | 4.8 | 51 (50) |
| **Rules + ensemble (the helper now)** | **93.1** | **2.9** | **72.4** | **4.6** | **32 (32)** |

**How to read the table.** Every percent is of the 5,174 test tickets (created 1 Jul to 25 Sep 2026, never seen
while learning). For each ticket a method either fills the field or leaves it empty. A filled value is right when
it equals the value the agent saved in TOPdesk and wrong when it differs. So every row splits the 5,174 tickets in
three parts: right of all, wrong of all, and the rest, left empty for the agent to type.

- First row, our rules alone, Category: 76.0% right of all = about 3,932 tickets filled with the agent's value;
  1.7% wrong of all = about 88 tickets filled with another value; the other 22.3% = about 1,154 tickets left empty
  (no Type line, or a type without a kept rule).
- Last row, the helper now, Category: about 4,817 right, 150 wrong, 207 empty.
- "Pair" is Category and Subcategory together: the fully pre-filled ticket. Pair right of all = both fields filled
  and both equal to the agent's values. Pair wrong of all = both filled and at least one differs. A ticket with
  only the Category filled counts as empty for the pair, not as wrong. Last row: 72.4% = about 3,746 tickets fully
  pre-filled and right, 4.6% = about 238 with a wrong field, 23.0% = about 1,190 where the agent types at least the
  Subcategory. The pair is lower than the Category because the Subcategory confidence is the Category chance times
  the Subcategory chance, so it passes its line less often.
- The models alone fill few pairs (52.6% to 57.2%); the rows with our rule fill many more (70.2% to 72.4%) because
  the rule fills Subcategories the models leave empty.
- "Two choices" exists only for the rows with our rule. It counts the tickets where the rule and the models
  disagreed on the Category, so the agent saw both pairs instead of a filled value; these tickets count as empty
  in the other columns. The number in brackets says on how many of them the agent's value was one of the two.
  32 (32): on all 32 tickets the right answer was on the card.
- Counts are rounded from the percentages (percent x 5,174).

Recompute: `uv run python research/embed_vs_words.py --data raw --with-our-words --ensemble` (20 minutes the
first time for the embeddings, then 1 to 2 minutes from the cache); the rows for the rules and for B with C are
also in `uv run python research/compare_rules_vs_words.py --data raw` (20 Oct 2026, same numbers).
`uv run ceva-train` prints the same B rows from inside the helper (checked 8 Nov 2026: identical, including the
two-choice counts and the 97% lines; checked again on 27 Nov 2026 in the package layout: the same numbers).

In short: the old helper got 92 of 100 Categories right with 3 wrong; the new one 93 right with 3 wrong
(about 41 more right and 16 fewer wrong out of 5,174). On the pair 72 right against 70, with 0.3 points more
wrong (about 114 more tickets with both fields right, about 16 more with a wrong field). On the 977 test emails
without a Type line, where the rule proposes nothing, the words model gets 73.4% of the Categories right of all
and the ensemble 77.0%, with fewer wrong (6.9% against 8.4%). When the rule and the models disagree on the
Category, the right answer was one of the two choices on all 32 tickets.

The decision rule we use: a method replaces another only when right of all goes up and wrong of all does not go
up, confirmed on a later export. The ensemble meets it for the Category. For the pair it trades more coverage
for a little more risk; that trade is a team and CEVA decision, and the words-only helper stays one setting away
(`uv run ceva-train --words-only`).

## 5. The other fields: rules only

Call Type, site and Supplier come from the template lines only, written from CEVA's guidelines, nothing learned:
Owner starts with BOL gives Own; a Seller ID line gives LVB; a Leverancier or Supplier ID line gives Own.
Supplier is the first 3 to 8 digits of the Seller ID plus "-r" (LVB) or the digits of the Leverancier line (Own).
The site comes from the Locatie line, looked up in a learned table like the Category rule.

Rules alone on the 5,189 test tickets:

| TOPdesk field | Proposed for (% of 5,189 tickets) | Right when proposed (% of the filled ones) | Right of all (% of 5,189 tickets) |
|---|---|---|---|
| Category | 77.6 | 97.6 | 75.8 |
| Subcategory | 73.8 | 92.0 | 67.9 |
| Call Type | 85.9 | 96.1 | 82.6 |
| Operator Group (site) | 81.7 | 95.1 | 77.7 |
| Supplier | 79.3 | 93.1 | 73.9 |

**How to read the table.** The build's test set is every ticket created from 1 Jul 2026: 5,189 tickets (section 3).
"Proposed for" = on what share of them the rule filled the field. "Right when proposed" = of the filled ones, what
share equalled the agent's value. "Right of all" = the right ones over all 5,189 = proposed for x right when
proposed.

- First row, Category: filled on 77.6% = about 4,027 tickets. Of those, 97.6% = about 3,930 equal the agent's
  value, which is 75.8% of all 5,189. The other 2.4% of the filled ones = about 97 tickets (1.9% of all) got another
  value. The remaining 22.4% = about 1,162 tickets were left empty (no Type line, or a type without a kept rule).
- Subcategory: filled about as often (73.8%) but right less often (92.0%), because the same Type text goes with
  more than one Subcategory more often than with more than one Category.
- Call Type is filled most often (85.9%): it needs only one of the Owner, Seller ID or Leverancier lines.
  Supplier is filled least often (79.3%): it needs a Seller ID or Leverancier line with digits.
- The Category row differs a little from section 4 (75.8 against 76.0) because the two test sets differ by 15
  tickets (section 3).

Recompute: `uv run ceva-build` (27 s; run on 8 Nov 2026, equal to
the 11 Oct and 2 Nov runs). It also prints the lines below.

Kinds of email in the test set: bol template LVB 2,858, bol template Own 1,017, free text 424, a type not in the
guideline 332, no Type line 316, reply or forward 186, mailbox 41, carrier 15.

Template check: recognised in 3,875 emails (the two bol template kinds), complete in 3,363. Product history:
4,525 test emails carry a product code; for 1,242 of them a product was answered in the 60 days before; for 248
a product sits in a ticket still open.

## 6. The draft message to the warehouse colleague (PROTOTYPE)

The BRD says no model for drafts, so this stays a prototype until CEVA's written OK (D1) is filed. The helper's
draft model is Qwen3-4B-Instruct-2507 (the default of the setting `CEVA_DRAFT_MODEL` in
`src/ceva_helper/core/settings.py`, decision 0006). On 9 Nov 2026 it was compared with two other
local models and with two drafts that use no model (the table below shows the three models; the two no-model
drafts are the comparison lines quoted under it); the team has not changed the model.

How it works: it runs offline in Ollama on this laptop; every value in the email (codes, numbers, dates, names)
is hidden behind a marker like `<<COUNT_A>>` before the model sees the text and put back afterwards; the model
writes only 1 or 2 sentences, using 3 real agent examples of the same Subcategory; rules copy the form lines
under it; a safety check rejects drafts with made-up markers, digits, blame or promise words, or Dutch words;
nothing is sent, the agent reads, edits and sends. Since 9 Nov 2026 every model call sends thinking off (Gemma 4
thinks by default in Ollama and spent the whole token budget on it) and, when an answer cannot be read, the stop
reason and the token counts are stored with the draft.

First test, 200 test tickets, 16 Oct 2026, Qwen only: a safe draft for 87.5%; 88.7% of the agent's product codes,
IDs and site present in the draft; the same action as the agent in 69% of the 45 tickets where both actions
could be recognised (the LLM notebook `research/notebooks/llm_CEVA_all_cells.ipynb`, cells 8 to 13).

**The message benchmark, 9 Nov 2026.** 200 real test tickets, a seeded random sample of the 2,802 test tickets
of folder 11. The answer key is the agent's real first message. Five contestants wrote from the same masked
email: a fixed sentence per Subcategory ("rules", the helper's fallback), the most typical real agent ask for
the same request type and site ("typical", learn tickets only), and three local models at temperature 0 with
the same 3 examples. Every contestant got the agent's saved Subcategory, so every number is an upper bound.
System view: when a model draft fails the safety check the agent gets the rules draft instead, so every row
counts the same 200 tickets.

| Local model | Safe drafts % | Same kind of ask as the agent % (of 159 labelled) | At the human line % | Judge 1 to 5 |
|---|---|---|---|---|
| Qwen3-4B-Instruct-2507 | 90.5 | 45.9 | 50.5 | 3.18 |
| Ministral 3 8B Instruct 2512 | 80.5 | 62.3 | 37.0 | 3.45 |
| Gemma 4 E4B-it (rerun, thinking off) | 81.0 | 56.0 | 41.5 | 3.48 |

How to read it. "Safe drafts" = passed the safety check (readable JSON, no made-up marker, no digit, none of 14
forbidden words, no value that is not in the email); no draft on any row held an invented value. "Same kind of
ask" = the draft asks for the same kind of thing as the agent (nine keyword families, for example count, search,
photo, measure); 159 of the 200 agent messages have a recognised kind. "At the human line" = the draft's ask is
at least as close in meaning (bge-m3 embeddings, cosine) to the agent's ask as two real agent messages about two
different tickets of the same kind are to each other (unrelated pairs 0.53, human pairs 0.689, medians of 1,000
pairs each). "Judge" = a second local model (llama3.1:8b), blind to the agent's message and to the contestant,
on 100 tickets per row; it rates the agents' own messages 3.06, so the column is indicative only.

What it means. The two comparison lines without a model: the rules draft (always safe) has the same kind of ask
as the agent on 69.2% of the labelled tickets (55.0% of all 200) and sits at the human line on 32.5%; the typical
agent ask on 78.0% and 59.0%. Under the team's decision rule of 8 Nov 2026 (same kind of ask at least 10 points
above the rules draft over all 200, human line not below the rules draft, invented values 0, safe at or above
85%) no model passes: Qwen fails the keyword gate only (36.5% against 55.0% of all 200), Ministral and Gemma fail
the keyword gate and the safety gate. The keyword check is not validated by hand yet: the fixed sentence and the typical ask always
contain a listed keyword, so a word the list does not know ("check the stock") can only hurt the model rows.
Next: a blind hand check of 40 tickets, a 500-ticket run, and CEVA's written OK. Gemma's first run failed on
180 of 200 tickets because of the thinking default; the row above is the rerun with thinking off on the same
tickets, and 6 answers still ran out of tokens while thinking.

Recompute: `uv run python research/benchmark_messages/run_benchmark.py --data real --limit 200 --contestants
rules typical qwen3-4b ministral-3-8b gemma-4-e4b --judge-sample 100` (Ollama open with the three models and
llama3.1:8b; 2,642 s on 9 Nov on a laptop GPU with Gemma still thinking, about 6 minutes from the cache). The
counts-only results are `research/benchmark_messages/results_real_2026-11-09.json` and `.md`; the per-ticket
files stay in folder 13, local only. The full report with the measurement checks is the project file
`CEVA_SSA_Message_Benchmark_Real_Result_2026-11-09.md`.

## 7. Requirements: what to install

| What | Version | Why |
|---|---|---|
| Windows 10 or 11, PowerShell | | the commands below are written for it; Linux and macOS work with the same `uv` commands |
| Python | 3.12 | `pyproject.toml` requires 3.12 |
| uv | current | installs the exact package versions from `uv.lock` |
| Python packages | pinned in `pyproject.toml`, exact in `uv.lock` (decision 0005) | streamlit 1.65.0, pandas 2.3.3, numpy 2.2.6, pyarrow 25.0.1, PyYAML 6.0.3, openpyxl 3.1.5, scikit-learn 1.7.2, joblib 1.6.0, matplotlib 3.10.9 |
| Ollama | current (tested with 0.40) | runs the local models on 127.0.0.1 |
| bge-m3 in Ollama | 1.2 GB | the meaning model (required for the three-source helper) |
| Qwen3-4B-Instruct-2507 Q4_K_M in Ollama | 2.5 GB | the draft prototype (optional) |
| Disk, memory | about 6 GB free, 16 GB RAM | models, data, caches |
| Graphics card | optional | embedding all emails once took 18 minutes on a laptop GPU; CPU time not measured yet |
| The data | at least folders 01, 02 and 03 (section 8) | CEVA's ticket list, the email texts and the supplier numbers; the build makes folder 10 from them. Folder 11 only for the draft prototype; 05 and 09 only for the quality check and the exams. From the team OneDrive or Teams only, never from git |

Install, once, in PowerShell:

```powershell
winget install --id=astral-sh.uv -e
uv sync --locked
winget install --id=Ollama.Ollama -e
ollama pull bge-m3
ollama pull hf.co/unsloth/Qwen3-4B-Instruct-2507-GGUF:Q4_K_M
```

There is no `requirements.txt` any more: `uv.lock` holds the exact versions, and a machine without uv gets uv
first (section 2 of [3_How_to_run_it_yourself.md](../handover/3_How_to_run_it_yourself.md#2-what-you-need)).

Settings are environment variables, never edits in the code (`src/ceva_helper/core/settings.py`):

| Variable | Default | Meaning |
|---|---|---|
| `CEVA_DATA_DIR` | `<repository>/data` | the data folder (section 8) |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | the local Ollama server |
| `CEVA_EMBED_MODEL` | `bge-m3` | the embedding model of the meaning model |
| `CEVA_DRAFT_MODEL` | the Qwen3-4B-Instruct-2507 tag above | the draft model (decision 0006) |

The other settings (the export files, the test start, the text mode, the supplier file) are in "Our settings" of
[2_Environment_and_requirements.md](../handover/2_Environment_and_requirements.md#our-settings).

Check `$env:CEVA_DATA_DIR` before every run: if it is set, every script reads and writes there.

## 8. The data

The data never goes into git. It comes from CEVA and stays on our laptops. Get it from MoAli through the team
OneDrive or Teams only. Never upload it to Colab, ChatGPT or any tool CEVA has not approved. Delete it when the
project ends.

**How the folders are organised.** One data folder with numbered sub-folders. Folders 01 to 07 hold the files
exactly as CEVA sent them, nothing edited; folders 08 to 13 are made by our own scripts and notebooks from those
files. Every script reads the folders by these fixed names, so the names must stay exactly as below. The data
folder itself is `data` at the top of this repository (git ignores it) or any folder you choose, pointed at by
`CEVA_DATA_DIR` (section 7). Check `$env:CEVA_DATA_DIR` before every run: if it is set, every script reads and
writes there.

**The minimum to run the helper:** folders 01, 02 and 03. The build turns them into folder 10, and the app runs on
folder 10 only. Folder 11 is needed only for the draft prototype (the "Write the draft" button) and the message
benchmark; 05 and 09 only for the data quality check and for the exams with `--data clean`.

| Folder | Who made it | What is in it | Needed by |
|---|---|---|---|
| `01 Tickets` | CEVA | The ticket list: one row per ticket (41,255) with everything the agent saved in TOPdesk: Call Number, creation and completion dates, Category, Subcategory, Call Type, Operator Group (site), supplier number, Closure Code, status. Three exports: 28 Sep 2026 (csv), 2 Oct 2026 (xlsx) and 5 Oct 2026 `Logged tickets 2025-2026 (with Site).xlsx`, the one the build reads; the older two stay for the quality check | the build (answer key and dates), the quality check, the exams |
| `02 Request and Action text` | CEVA | `2026-10-03 Requests-actions 2025-2026 (anonymized, UTF-8).csv`: per ticket the first email (`verzoek`) and the whole conversation after it (`actie`). Anonymised by CEVA: product codes replaced by stable ITEM tokens, people by PERSON, OPERATOR and NAME tokens | the build (the emails the helper reads), the quality check, the exams |
| `03 Reference` | CEVA | `2026-10-02 Suppliers.xlsx` (supplier numbers only, no names), `2026-09-28 Closure codes - TOPdesk.xlsx` (the list of closure codes) and, since 16 Nov 2026, `Suppliers V2.xlsx` (supplier numbers with their TOPdesk names; client data, never in git) | the supplier names (`src/ceva_helper/lists/supplier_names.py` reads `Suppliers V2.xlsx`), the quality check |
| `05 Sample (one day)` | CEVA | `sample ceva data.xlsx`: one day, 14 Jul 2026, 110 tickets with real EANs, plus the BFC2 re-measuring log and the VW dimension report | the quality check only |
| `09 Clean dataset (from 4 Feb 2025)` | us, the EDA notebook | Our cleaned tables from 4 Feb 2025, when CEVA switched to the current lists: `tickets_clean.parquet` (the ticket list), `data+mail.parquet` (one row per ticket with the first email joined to the ticket fields; the words model toolkit reads it), `messages.parquet` (every message of every conversation, one row per message), `closure_code_numbers.csv` | the notebooks, the exams with `--data clean` |
| `10 Simulated TOPdesk (Plan B)` | us, the scripts of section 9 | `simulated_topdesk.sqlite` (the tickets with their emails, like TOPdesk), `helper_store.sqlite` (the learned rules, the product lines for the history check, the test results), `field_model.joblib` (the trained words and meaning models), the vector cache `embeddings_<model>_c.npz` (one embedding per email, so the exams rerun in minutes), the per-ticket exam files `per_ticket_embed_*.csv` | the app, the training script, the exams |
| `11 First message to colleague` | us, the LLM notebook | `first_message_to_colleague.parquet`: the 9,483 tickets that have both a bol form email and a first English message from the agent to the warehouse colleague, values hidden behind markers, split learn 6,681 / test 2,802; plus two small samples of model drafts from October | the draft prototype (its examples) and the message benchmark |
| `12 Data quality checks` | us, `research/data_quality.py` | the full lists of tickets that fail a rule | review only |
| `13 Message benchmark` | us, the message benchmark | one folder per run (`real_<date>`): the drafts of every contestant, the judge answers, the embeddings and one row per ticket. The counts-only results go next to the script | review only |

The full team folder also holds `04 Guidelines` (CEVA's LVB and OWN submission guideline PDFs, the source of
`registry.yaml`), `06 Visit documents`, `07 Project briefs` and `08 New closure codes` (our subset of tickets from
4 Feb 2025 for the closure code work). No script in this folder reads them.

The export is only partly pseudonymised. Never quote real Call Numbers, EANs or supplier numbers outside the team.
Everything in folders 10 to 13 is made from ticket text: local only, never in git (`.gitignore` blocks the file
types).

## 9. Run it

From the top folder of the repository, in this order:

```powershell
uv run ceva-build    # 1. simulated TOPdesk + rules + their scores (27 s)
uv run ceva-train    # 2. words + meaning model, prints the three methods (20 min once, then 1 min)
```

Steps 1 and 2 run once, and again after every new CEVA export. Step 2 refuses an older build. Add `--words-only`
to step 2 for the helper without the meaning model (no Ollama needed).

The supplier names come from CEVA's `Suppliers V2.xlsx` in data folder `03 Reference`. You can also fill
`src/ceva_helper/lists/suppliers.py` on your laptop with `uv run ceva-import-suppliers "<file>"`, but never stage
that file (decision 0004).

Start the app. The command starts Streamlit on 127.0.0.1 with usage statistics off; open the address it prints
after `URL:`:

```powershell
uv run ceva-app
```

Sidebar: which emails to replay (one day, many EAN codes, products checked before, one Call Number, or paste your
own made-up email), and which sources decide Category and Subcategory. TOPdesk view: the ticket with the proposals
and their reasons, the notes, earlier tickets, the draft button. Agent card: the same email step by step. Results:
the scores on the unseen tickets for the three methods.

The exams and the other tools:

```powershell
uv run python research/compare_rules_vs_words.py --data raw                        # rules, words model, B with C
uv run python research/embed_vs_words.py --data raw --with-our-words --ensemble     # + meaning model and ensemble (Ollama open)
uv run python research/data_quality.py                                             # 41 rules, prints counts only
uv run python research/learn_pipeline/step2_clean_email.py                         # practice, made-up emails, no data needed
uv run pytest                                                                      # 427 tests (28 Nov 2026)
```

The exams print percentages and counts only and save a `results_*.json` next to the script (counts only) and a
per-ticket file in data folder 10 (local only).

## 10. The files

The helper's files are in `src/ceva_helper/`; every file and command is listed in
[code_README.md](../handover/code_README.md). The ones this page talks about:

| File | What it does | When it runs |
|---|---|---|
| `src/ceva_helper/core/settings.py` | Where the data and Ollama are (`CEVA_DATA_DIR`, `OLLAMA_URL`, `CEVA_EMBED_MODEL`, `CEVA_DRAFT_MODEL` and more) | read by the other files |
| `src/ceva_helper/core/registry.yaml` | The rules from CEVA's guidelines | read by `core/pipeline.py` |
| `src/ceva_helper/core/pipeline.py` | The engine: steps 2 to 6 for one email | called by the app and the scripts |
| `src/ceva_helper/fields/field_model.py` | Category and Subcategory: the models' guess and the B check against our rule; our five words | called by `pipeline.run()` when a model is trained |
| `src/ceva_helper/fields/ensemble.py` | The meaning model: the embedded text, the Ollama call, the vector cache, fit and predict on vectors, the averaging, the 97% line | used by `field_model.py`, the training and the exam |
| `src/ceva_helper/fields/words_toolkit.py` | The words model toolkit (TF-IDF + calibrated logistic regression, thresholds, label audit) | used by `field_model.py` |
| `src/ceva_helper/draft.py` | Step 7b: the draft message (prototype): mask, model call with thinking off, check, unmask | "Write the draft" button, the benchmark |
| `src/ceva_helper/commands/build.py` (`ceva-build`) | Builds the simulated TOPdesk, learns the rules, scores them | once, and after every new export |
| `src/ceva_helper/commands/train.py` (`ceva-train`) | Trains the words model and the meaning model, prints the three methods on the replay tickets, saves `field_model.joblib` | once, after the build (Ollama open) |
| `src/ceva_helper/apps/agent_card.py` (`ceva-app`) | The app: TOPdesk view, agent card, results | while the demo runs |
| `src/ceva_helper/lists/` | The supplier names (`supplier_names.py`), the supplier list (`suppliers.py`, empty on GitHub) and the warehouse list (`warehouses.py`) | read by the engine and the TOPdesk tools |
| `research/compare_rules_vs_words.py` | The exam of section 4, rows for the rules and B with C | when you want to re-check |
| `research/embed_vs_words.py` | The exam of section 4 with the meaning model and the ensemble | when you want to re-check |
| `research/benchmark_messages/run_benchmark.py`, `scores.py`, `contestants.py` | The message benchmark of section 6: the five contestants, the scores (safety, kind of ask, values, meaning, judge), the two views, counts-only results | when you want to re-check (Ollama open) |
| `research/learn_pipeline/step*.py` | Practice scripts, one per engine step, made-up emails only | to learn the code |
| `research/data_quality.py` | The data quality check: 41 rules over 9 dimensions (15 Oct 2026: total score 97.8, 36 pass, 2 warn, 3 fail) | after every new export |
| `tests/`, `research/tests/`, `tools/tests/` | 427 tests on made-up data (28 Nov 2026): 327 of the helper, 40 of the research code, 60 of the client-data check | `uv run pytest` |

## 11. Limits

- Jul to Sep 2026 is not a sealed test: the methods were improved while looking at these months. Confirm every
  number on the next CEVA export.
- The meaning model is a pretrained encoder that reads ticket text locally. Check that CEVA's AI approval covers
  it, and measure the time per email on a CPU-only laptop, before a pilot.
- Need 7, the result and reason of a check (closure code and origin of the discrepancy), is not in the helper.
  A first closure code test in the LLM notebook (12 Oct 2026): the agent's code among 3 suggestions in 74.4% of
  5,094 tickets.
- The draft message is a prototype. On the 9 Nov 2026 benchmark no local model passed the team's decision rule
  (section 6); the helper keeps Qwen3-4B until the hand check of the keyword ruler and a 500-ticket run.
- No connection to the real TOPdesk: a test environment and a read-only API account were asked from CEVA.
- The demo reads anonymised product codes (ITEM...); on CEVA's real emails we add the 13-digit EAN pattern.
- Supplier names come from CEVA's supplier list on our laptops; on GitHub the list is always empty.
- No Docker image yet.

## 12. Rules for the team

- Data stays on our laptops: never commit or upload anything from the data folder.
- Never commit trained models, caches or local databases (`*.joblib`, `*.npz`, `*.sqlite`, `*.csv`; `.gitignore` blocks them).
- Never stage a filled `src/ceva_helper/lists/suppliers.py`; `tools/check_client_data.py` stops it (decision 0004).
- Never quote real Call Numbers, EANs, supplier or seller IDs outside the team.
- Clear notebook outputs before you push a notebook.
- Do not paste ticket text into AI tools. Code and counts are fine.
- The helper only proposes; an agent always checks and decides.

## 13. Credits

- Marin Chiosa: the words model toolkit, now `src/ceva_helper/fields/words_toolkit.py` (TF-IDF + calibrated logistic regression, thresholds, label audit).
- Mohammadali Jaberi (MoAli): the rules engine, the template registry, the simulated TOPdesk and app, the meaning
  model and the ensemble, the draft prototype, the exams and the data quality check.
- Patrick Bom: the BRD, the ethical plan and the reviews.
- The whole team: the scope, the research and the client meetings.
