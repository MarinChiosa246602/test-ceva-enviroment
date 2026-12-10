# How the helper works

> **In this repository.** The package's `code` folder is the top folder of the repository, so read `code\src\ceva_helper` as `src\ceva_helper`. [README.md](README.md) in this folder says what else differs from the package.

On this page we follow one ticket through the helper, from the first email to the proposals the agent sees. We wrote it for anyone who wants to know what the helper does with a ticket: Account Support, IT and your D&A team. For each step we name the file and the function in `code\src\ceva_helper\`, so you can look it up in the code yourself. The commands that run each part are collected in one table in [section 1 of 3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#1-the-commands-in-one-table).

The short version: the helper reads the first email of a ticket and proposes five TOPdesk fields. Along the way it checks the email against the bol template and looks up earlier tickets about the same products. If the agent asks for it, it also drafts the first message to the warehouse colleague. A model proposes, an agent confirms. The helper never sends an email, never refuses one, and writes nothing into TOPdesk.

## The problem it helps with

Every bol email to Account Support becomes a TOPdesk ticket. For each ticket, the agent today:

- reads the first email, often a bol form with lines like `Type verzoek:`, `Locatie:` and `Seller ID:`;
- fills in five fields by hand: Category, Subcategory, Call Type (LVB or Own), Operator Group (the site queue) and Supplier;
- often asks a warehouse colleague to check something, such as counting the stock, re-measuring an item, taking photos or searching a location.

A lot of what the fields need is already in the email. What the agent cannot see at intake is the history: TOPdesk does not show that the same product was checked in another ticket a few weeks before. So we let the helper do the reading. The agent then starts from a proposal and the product history, and checks and corrects where needed.

## The flow in one picture

```text
 first email of one ticket (the text as TOPdesk logged it)
        |
        v
 clean the email ............ header, subject and body; signature and bol footer removed
        |
        v
 read the form lines ........ Type verzoek, Locatie, Seller ID, Owner, Leverancier, ...
        |                     and the product codes, in order
        v
 what kind of email ......... bol template (LVB or Own), reply, mailbox, free text, ...
        |
        v
 propose the five fields .... rules first; for Category and Subcategory the words model
        |                     and the meaning model check the rule (when they are trained)
        v
 supplier list check ........ the supplier number -> the name TOPdesk uses
        |
        v
 template check ............. which required lines of the bol template are missing (advice)
        |
        v
 product history ............ per product: tickets answered in the 60 days before,
        |                     and tickets still open
        v
 the card for the agent ..... every proposal with its reason and the email line it came from
        |
        +--> only when the agent clicks: draft message to the warehouse colleague (prototype)

 The agent confirms or changes every field, and edits and sends the message. The helper saves nothing.
```

In the code, everything from "clean the email" to "product history" is a single function: `pipeline.run()` in `src\ceva_helper\core\pipeline.py`. You give it one ticket row and get back one dict with the keys parts, form, codes, kind, proposals, choices, model, supplier, check and history. The card is the screen itself (`src\ceva_helper\apps\agent_card.py`). The draft is a separate function, `draft.first_message()` in `src\ceva_helper\draft.py`, and only a button calls it.

## One email, step by step

The code runs the steps in the order below. The agent card page of the app numbers them its own way, 1 to 7, so the last column shows which is which.

| Order | Step | Function | Agent card page |
|---|---|---|---|
| 1 | Clean the email | `clean_email()` | Step 2 |
| 2 | Read the form lines and the product codes | `read_form()`, `product_codes()` | Step 4 ("Found in", "Products in the email") |
| 3 | What kind of email | `classify()` | Step 3 |
| 4 | Propose the five fields | `propose_fields()`, then `FieldModel.apply()` | Step 4 |
| 5 | Supplier list check | `check_supplier()` | Step 4 (Supplier) |
| 6 | Template check | `template_check()` | Step 5 |
| 7 | Product history | `history_for()` | Step 6 |
| - | The card | `agent_card.py` | Step 7 |
| - | Draft message, on click | `draft.first_message()` | button on the TOPdesk view |

We read the form lines before deciding the kind of email, because the kind depends on the Type line and the stream.

### A made-up example

Here is a made-up email in the shape of CEVA's anonymised export, where people are PERSON tokens and products are ITEM tokens:

```text
01-08-2026 9:15 PERSON_12:
Datum verzonden: zaterdag 1 augustus 2026 09:14
Naar: PERSON_3
Onderwerp: Input DC verzoek

Type verzoek: Voorraadcontrole
Locatie: BFC1
Seller ID: 1234567
EAN/SKU:
ITEM000000123 4 stuks
Probleembeschrijving: De partner ziet 4 stuks op 31-07 maar wij zien er 2. Kunnen jullie tellen?

Met vriendelijke groet,
PERSON_12
```

We ran it through `pipeline.run()` on 26 Nov 2026. The rules came from the made-up data of `ceva-made-up-data`: 2,000 tickets, of which the rules learn from the 1,712 created before 1 Jul 2026. That is also why the labels below are the made-up names of that command and not TOPdesk's labels.

| Step | What the helper found (made-up) |
|---|---|
| Clean | sender PERSON_12, sent "zaterdag 1 augustus 2026 09:14", to PERSON_3, subject "Input DC verzoek"; the body is the six form lines, without the signature |
| Form lines | type Voorraadcontrole, location BFC1, seller_id 1234567, problem "De partner ziet ..."; one product code, ITEM000000123 |
| Kind | bol template (LVB), template Voorraadcontrole |
| Fields | Category "Stock" and Subcategory "Stock check" (rule: Type verzoek), Operator Group "BFC" (rule: Locatie, from the learned site table, because BFC1 is not in the warehouse list), Call Type LVB (rule: Seller ID line), Supplier 1234567-r (rule: Seller ID + '-r') |
| Template | LVB - Voorraadcontrole: complete (type, location, seller_id, products and problem present) |
| History | 1 product, no earlier ticket in the last 60 days |

When we also trained the made-up words model, the reason for the Category changed to "rule: Type verzoek -> most common Category; model agrees (94% sure)".

### Clean the email

Each text starts with the line TOPdesk logged, which holds the date, the time and the sender (`01-08-2026 9:15 PERSON_12:`). The helper takes those, and also the header lines within the first 8 lines (Datum verzonden or Sent, Naar or To, Cc, Onderwerp or Subject). The body ends at the first signature line, such as "Met vriendelijke groet" or "Kind regards", and bol footer and logo lines are dropped.

### Read the form lines and the product codes

The helper matches every `Label: value` line against the label spellings in `src\ceva_helper\core\registry.yaml`. That is how `Locatie`, `Warehouse`, `Location` and `Site` all end up meaning the location. Per field, the first hit wins. If the value is not on the label line itself, the helper takes the next text line, as long as it is within 3 lines and is not another label. It keeps the line itself as evidence, so the agent can see where a proposal came from.

In the export, every product is an ITEM token (ITEM plus 9 digits). The helper takes each code once, in the order of the email. One token is special: in the anonymised export it stands for the number 0, and we call it the zero code. It is not a product, so the helper leaves it out. On TOPdesk text the 13-digit numbers count as products too (see "Export text and live text" below).

### What kind of email

`classify()` goes through these rules in order and stops at the first one that fits:

1. The sender holds "dhl": Carrier message (DHL).
2. The sender is not a PERSON or NAME token: Warehouse or system mailbox.
3. There is a Type verzoek line: "bol template (LVB)" or "bol template (Own)" when the type and the stream match a template in `registry.yaml`, else "bol template, type not in the guideline".
4. The subject starts with Re:, Fw:, Fwd:, Antw: or Doorst:: Reply or forward.
5. The subject holds "input dc": bol request without type line.
6. Anything else: Free text request.

The stream is read from the form. An Owner line starting with "bol" means Own, a Seller ID line means LVB, and a Leverancier or Supplier ID line means Own. The 16 templates of your submission guidelines (9 LVB, 7 Own) are in `registry.yaml`, each with its required lines. Because it is a plain text file, you can change a label spelling, a request type, a required line or the mailbox list in it yourself. After a change, run the tests (`uv run pytest -q`). A test that checks exactly the value you changed is expected to fail. Then build and train again (section 7 of [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#7-your-own-export-optional)).

### Propose the five fields

| Field | Where it comes from |
|---|---|
| Category | The rule on the Type verzoek line, checked by the two models; without a rule, the models alone when they are sure enough (see "The cut-off, simply" below) |
| Subcategory | The same, under the chosen Category |
| Call Type | Rule: Owner "bol..." = Own, Seller ID line = LVB, Leverancier or Supplier ID line = Own |
| Operator Group | Rule: the Locatie line looked up first in your warehouse list (`src\ceva_helper\lists\warehouses.py`: compound name, city, site name; the compound name is the Operator Group), then, when the spelling is not there, in a site table learned from earlier tickets. Spaces and dashes do not count, so "BFC XL", "bfc-xl" and "BFCXL" are the same site |
| Supplier | Rule: the first number of 3 to 8 digits on the Seller ID line plus "-r" (LVB), or on the Leverancier line (Own) |

The rules are learned from earlier tickets by `learn()` in `src\ceva_helper\commands\build.py`, which is what the command `ceva-build` runs. For each Type verzoek text it stores the Category and the Subcategory the agents saved most often. For each site spelling it stores the Operator Group, which is used when the spelling is not in the warehouse list. A rule is only kept when at least 60% of at least 5 earlier tickets agree. A field without a proposal stays empty with "no suggestion", and the agent fills it in as today. The Operator field (a person) is never proposed.

### Supplier list check

`src\ceva_helper\lists\supplier_names.py` looks up the TOPdesk name for the proposed number in CEVA's supplier list. It uses the list from the first place that has one. First comes a file you name (`CEVA_SUPPLIER_FILE`, or `--supplier-file` in the read-only test). Next is the dictionary in `src\ceva_helper\lists\suppliers.py`, which you fill from your supplier list file with `uv run ceva-import-suppliers` (see section 6 of [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#6-the-supplier-list-and-the-warehouse-list)). Last is `Suppliers V2.xlsx` in `03 Reference` of the data folder. The result is one of three statuses: "known", "not in the supplier list, please check" or "found by name". Without any list, the Supplier stays a number.

### Template check

When the helper recognises a template, it checks which of the required lines are present. "products" counts as present when the email holds at least one product code. Every check is advice only. The helper never refuses an email; the agent decides whether to ask bol for a missing line. If no template is recognised, there is no check.

### Product history (60 days)

For each product code, `history_for()` returns three things:

- how many other tickets with that code were completed in the 60 days before this email arrived;
- the last of them, with its Call Number, completion date and closure code;
- the tickets with that code that were created before and not completed at that moment (still open).

Only earlier tickets count, so a replayed email never sees tickets that came later. The 60 days are a setting in `registry.yaml` (`history: window_days`). The history itself comes from the product lines table that the build makes from the export. When a product is already in an open ticket, the card says "Do not ask the warehouse twice."

## Category and Subcategory: three sources that check each other

For these two fields the helper has three sources:

| Source | What it reads | How it decides | Where it runs |
|---|---|---|---|
| The rule | the Type verzoek line | a table learned from earlier tickets (60% of at least 5) | Python, no model |
| The words model | the email body, plus marker words read from it (three of the toolkit's own and our five) | TF-IDF (counts of words and word pairs) and a calibrated logistic regression | scikit-learn, inside the Python program (`src\ceva_helper\fields\words_toolkit.py`) |
| The meaning model | subject and body cut at 2,000 characters, plus our five words | Qwen3-Embedding (4B: 2,560 numbers; bge-m3 until 10 Dec 2026) turns the text into numbers that capture the meaning (Dutch and English); a calibrated logistic regression learns from them | the embedding model in Ollama on 127.0.0.1; the regression in scikit-learn (`src\ceva_helper\fields\ensemble.py`) |

By "our five words" we mean the Type text, the template, LVB or Own, the kind of email and the site. All five are read from the email, never from a saved label (`our_words()` in `src\ceva_helper\fields\field_model.py`). "Calibrated" means that the chances are corrected on tickets the model did not learn from, so that "90% sure" should mean right about 9 times out of 10.

Each of the two models is really one Category model plus one Subcategory model per Category. The Category is picked first, and only then does that Category's Subcategory model run. This way a Subcategory is never shown under a Category it does not belong to. The two models then vote together (the ensemble): their chances are averaged per Category, and the highest average wins. That average is the "how sure" number.

### How they check each other

The rule goes first, and the models' first choice checks it (`check_each_other()` in `src\ceva_helper\fields\field_model.py`):

| Case | What is filled | What the agent sees (percentages are examples) |
|---|---|---|
| The rule has a Category, the models' first choice is the same | The rule's Category. Subcategory: the rule's when the models agree, else empty with two choices; when the rule has none, the models' Subcategory, if both their Category and their Subcategory are above the cut-offs | "rule: Type verzoek -> most common Category; model agrees (96% sure)" |
| The rule has a Category, the models' first choice is another | Nothing | Both pairs ("our rule" and "the model"); the agent picks one |
| No rule, the models are above the cut-off | The models' Category, and their Subcategory when it is above its own cut-off | "model (98% sure)", from "the words of the whole email" |
| No rule, the models are below the cut-off | Nothing | "no suggestion"; the agent fills it as today |

In practice two choices are rare. On the 5,174 test tickets of CEVA's export (created 1 Jul to 25 Sep 2026, training run of 8 Nov 2026), the rule and the models disagreed on the Category for 32 tickets. On all 32, the right value was one of the two. On 143 more tickets they agreed on the Category and only the Subcategory had two choices.

### The cut-off, simply

When there is no rule, the models only fill a field if they are sure enough. We set that line on tickets the models did not learn from:

1. Take the newest 5,857 learning tickets (up to 30 Jun 2026). The models did not learn from them.
2. Let the models guess each one, and sort the guesses from most sure to least sure.
3. Walk down the list and keep counting how many of the guesses so far were right.
4. The cut-off is the lowest "how sure" value where at least 97 of every 100 guesses above it are still right, with at least 50 tickets above it.

Below the cut-off the field stays empty, because an empty field is better than a wrong one. On top of that, a Category and Subcategory pair that the models filled fewer than 20 times on those tickets, or got right less than 95% of the time, is never filled by the models. The 97% target is a setting of the words toolkit (`TARGET_PRECISION = 0.97` in `src\ceva_helper\fields\words_toolkit.py`).

The cut-off itself is a number between 0 and 1. In the training of 8 Nov 2026 it came out at 0.567 for the Category and 0.628 for the Subcategory. Those values look low, but they are an average of two models, and for the Subcategory the value is also multiplied by the Category's chance. What matters is that above the cut-off at least 97% were right on those 5,857 tickets. On the 5,174 test tickets, the Category values the helper filled were right 97.0% of the time.

### When a part is missing

The helper still works when one of its parts is missing; it just has fewer sources:

- If there is no trained model file (`field_model.joblib`), Category and Subcategory come from the rules alone.
- If the file holds only the words model (trained with `--words-only`), the words model works alone, with its own cut-offs, and the sidebar of the page says so.
- If the file holds both models but Ollama does not answer, the words model works alone for that email, and the page shows the note "the words model worked alone for this email".
- If the file was trained with another scikit-learn version, or with another test start (`CEVA_TEST_START`), the helper does not load it and asks you to run `ceva-train` again. A new build with the same test start is not noticed, though, so always train again after a build.

## The draft message, kept safe

The draft is still a prototype. On the TOPdesk view of the app you find it behind the button "Write the draft (local AI model, offline)". It works from the Subcategory the agent picked on the page, or else from the proposal. Six steps keep it safe:

1. Before the model sees the email, `mask()` hides the values. It turns the export's name codes (PERSON_1, OPERATOR_1, NAME_1) into [name] and every value into a marker such as `<<COUNT_D>>`. There are 11 kinds: e-mail addresses, bol SKUs, EANs, ITEM codes, sites, dates, references, sizes, weights, counts and other numbers. All the model gets to see is the masked Dutch text.
2. We only ask the model for the question. The local model (Ministral 3 14B Instruct 2512, in Ollama on 127.0.0.1) writes 1 or 2 short English sentences: what the colleague should check, and why. It runs with temperature 0 and seed 42, so the same email gives the same answer. When a Subcategory is known, up to 3 earlier agent questions of that Subcategory go into the prompt as examples, with their values hidden (from folder 11 of the data folder, when it is there). The model is not trained on CEVA data.
3. Then `safety_problems()` checks the sentence. It refuses a sentence with a digit, with a marker that was not in the email, or with one of 14 blocked words: fault, mistake, blame, guarantee, promise, refund, today, tomorrow, yesterday, and the Dutch words stuks, zending, voorraad, jullie and niet.
4. Only a sentence that passes gets the real values back. `fill()` takes them from the email itself, never from the model, and turns Dutch month names in dates and decimal commas in sizes and weights into English.
5. Under the question, `form_block()` copies the location, seller, owner or supplier lines and every product line from the email. Rules do this, not the model.
6. The agent reads the draft, edits it and sends it. The helper itself sends nothing.

If a check fails, or the model gives no readable answer, there is no draft, only this message: "No safe draft for this email (...). The agent writes the message as today."

For the email above, this is how it went on 20 Nov 2026 (made-up; the model got no Subcategory and no examples). The model saw this masked text:

```text
Type verzoek: Voorraadcontrole
Locatie: <<SITE_A>>
Seller ID: <<NUMBER_B>>
EAN/SKU:
<<ITEM_C>> <<COUNT_D>> stuks
Probleembeschrijving: De partner ziet <<COUNT_E>> stuks op <<DATE_F>> maar wij zien er <<NUMBER_G>>. Kunnen jullie tellen?
```

The model answered with `Please check the stock count at location <<SITE_A>> to verify the current quantity of the item.` That sentence passed the check, and the draft became:

```text
Hi,

Please check the stock count at location BFC1 to verify the current quantity of the item.

Locatie: BFC1
Seller ID: 1234567
EAN/SKU:
ITEM000000123 4 stuks

Thanks
```

The draft still has limits today:

- Real names are not detected. The masking only hides the export's name codes, so the draft is meant for anonymised text. On TOPdesk text, the TOPdesk-style page hides only the sender's name.
- Which local model to use is still open. It is one setting, `CEVA_DRAFT_MODEL` (see "Our settings" in [2_Environment_and_requirements.md](2_Environment_and_requirements.md#our-settings)). The draft and `ceva-check-setup` both read it, so there is only one place to change.
- `draft.py` also holds a test mode in which the model first picks one kind of question from a fixed list (re-measure, count, search and so on) and then writes. It is off, and no command or page switches it on, so the steps above are what the helper does. We use it only in our own draft tests.
- Using any model for drafts needs CEVA's written OK, because the BRD says drafts are made without a model today.

## Built once, run per ticket

| When | What runs | Reads | Writes |
|---|---|---|---|
| Once per export | `ceva-build` | the ticket list (folder 01) and the Request and Action text (folder 02) | folder 10: `simulated_topdesk.sqlite` (one row per ticket, like TOPdesk) and `helper_store.sqlite` (the rules, the product lines for the history, the scores) |
| After the build | `ceva-train` | folder 10 (read-only); Ollama with the embedding model, unless `--words-only` | folder 10: `field_model.joblib` (the two models and their cut-offs) and a cache of the vectors (`embeddings_qwen3_embedding_4b_c.npz`; `embeddings_bge_m3_c.npz` for the old model) |
| When needed | `ceva-export-rules` | `helper_store.sqlite` (read-only) | `src\ceva_helper\core\rules\learned_rules.json`: the three rule tables (the Type texts and site spellings from emails, each with its label) and three build settings, among them the zero code. No ticket text, no person, seller, supplier or product numbers. With it the read-only TOPdesk test runs without a data folder |
| Per ticket | `pipeline.run()`, with the field models when trained | the first email; folder 10 | nothing on disk |
| Per ticket, on click | `draft.first_message()` | the cleaned email; folder 11 examples; Ollama | nothing on disk |

Both the build and the training learn from tickets created from 4 Feb 2025, when CEVA's current label lists started, up to the day before the test start (`CEVA_TEST_START`, default 2026-07-01). They then score on the tickets from the test start onwards, which they never learned from, and print the scores. Within the training, the oldest learning tickets fit the models and the newest ones set the cut-offs. After every new export, run the build again, and after every build, the training. For emails that did not change, the vector cache is reused. The commands are in [section 1 of 3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#1-the-commands-in-one-table).

The files in folder 10 hold ticket text or were learned from it. That is why they stay in the data folder, and why `.gitignore` keeps them out of git. Only load a `field_model.joblib` that `ceva-train` made on your own machine, because joblib files can run code when they are loaded.

As for speed: on our test laptop, with made-up emails and the graphics card, the medians were under 0.1 ms per ticket for the rules, 99 ms for the rules plus both models, and 371 ms for one draft. What the helper needs to run is described in [2_Environment_and_requirements.md](2_Environment_and_requirements.md).

## Export text and live text

We made the rules, the models and every score on the text of CEVA's anonymised export, where products are ITEM tokens and people are PERSON or NAME tokens. Text as it sits in TOPdesk looks different: products are 13-digit numbers and senders have real names. The switch `CEVA_TEXT_MODE` (or `--text-mode` in the read-only test) tells the helper which of the two it gets.

| | export (default) | live |
|---|---|---|
| Product codes | ITEM tokens | ITEM tokens and 13-digit numbers, minus bol SKUs (starting with 29500) and numbers of only zeros |
| Mailbox | every sender that is not a PERSON or NAME token | only a sender holding a name from the `mailboxes` list in `registry.yaml`, and only without a Type line. The list is empty until CEVA names the mailboxes |
| DHL | the letters "dhl" anywhere in the sender | "dhl" as a word of its own |

Live mode has its own weak spots. Any other 13-digit number (an order number, say) also counts as a product, and a product number written with spaces or with another number of digits is missed. The build and the training refuse to start in live mode, because they learn from export text only. The two models learned from export text as well, so on live text we only trust the rules until the models have been measured on it.

## The screens and the read-only TOPdesk test

### The agent card on the simulated TOPdesk (`ceva-app`)

This is a page in the browser (`src\ceva_helper\apps\agent_card.py`). It reads the local files of folder 10, CEVA's supplier list (see [Supplier list check](#supplier-list-check)) and the draft examples from folder 11. You start it with `uv run ceva-app` (section 4 of [3_How_to_run_it_yourself.md](3_How_to_run_it_yourself.md#4-try-it-with-made-up-data)). That command always uses address 127.0.0.1 and switches usage statistics off, so nothing leaves the computer: the meaning model and the draft call Ollama on 127.0.0.1. In the sidebar you can replay past tickets from the export as if they arrive now: one day in order, emails with many EAN codes, products checked before, or one Call Number. There is also "Paste your own email", which is treated as a new ticket that arrives now. The app has three pages:

- All pages of the app read their tickets through the TOPdesk API (GET requests only, kept in memory, no data folder): fill in the API address, login and token in the sidebar and press "Read the tickets". Each ticket you open runs through the pipeline, with the trained Category / Subcategory model when `ceva-train` made one (`field_model.joblib` in folder 10 of the data folder), else with the rules alone. There is no product history, because that needs the earlier tickets of the export.
- The "TOPdesk view (simulated)" is a TOPdesk-like form. Call Type, Category, Subcategory and Operator Group are drop-downs set to the proposal, each with a caption "Helper: reason | from: email line". Supplier is a text box. The Operator stays empty ("never proposes a person"), and Save is switched off. A note shows the template check and the history, and you can open earlier tickets about the same products. The draft button is at the bottom.
- The "Agent card (steps 1 to 7)" shows the same ticket step by step, as on this page.
- "Results on unseen tickets" reads tickets through the TOPdesk API (GET requests only, in memory, no local data), runs the rules on them and shows micro F1, coverage and per-class precision, recall and F1. It needs no data folder: fill in the API address, login and token in the sidebar.
- "Evaluation history and monitoring" is the dashboard of `research/evaluation/eval_dashboard.py` inside the same app, on the tickets read through the TOPdesk API (the same read as the Results page, kept in memory): every full week is one run scored with the rules, with micro F1 and coverage per week, per-class scores, and the weekly monitoring of the Category mix and volume (the first half of the weeks is the reference). Nothing is saved, and no made-up or recorded history is shown.

With the checkbox "Show what the agent really chose" you see the saved value next to each proposal. The agent card shows the real 13-digit numbers (EANs), in the email text and in the draft message to the warehouse colleague, because the agent copies that message and the colleague needs them. Set `CEVA_HIDE_EANS=1` to show every 13-digit number as "[13-digit number hidden]" again, for a screenshot or a shared screen.

### The read-only TOPdesk test (`ceva-topdesk-test`)

This one is meant for a TOPdesk test environment (`src\ceva_helper\topdesk\readonly_test.py`). It first asks for the login name and the application token (typed hidden). Then it:

- checks the login by reading the list of call types (labels only, no ticket); with `--labels` it also reads the lists of categories, subcategories, call types and operator groups;
- reads the tickets created in a date range, page by page, through the ticket list call only, with ten fields: id, number, briefDescription, request, creationDate, category, subcategory, callType, operatorGroup and supplier. With `--no-id` it asks exactly nine (no id), which we recommend. It never asks for the caller;
- cleans each text in memory (HTML to plain text, Windows line ends, the oldest email when a text holds several, a subject line from the short description when there is none, stars around labels removed, the creation date in Dutch time);
- runs the helper in memory: rules only unless `--field-models` is given, no draft, an empty product history;
- compares each proposal with the value saved on the ticket and prints counts only: right, wrong, empty, no saved value. A shape check counts what the texts look like and advises which `--text-mode` fits.

What it never does: send anything other than read requests (GET). They all go through one function, `get()`, and it has no code for any other kind of request. It writes no file and prints no ticket text, ticket number, name, product code or supplier number. The token stays in memory. It contacts no other host than the one given with `--base-url` (and, with `--field-models`, Ollama on the same computer), and it refuses redirects.

For practice, `--dry-run` runs the same steps against a made-up fake TOPdesk on 127.0.0.1 (`src\ceva_helper\topdesk\fake_server.py`; on its own it runs as `ceva-fake-topdesk`), without a login. When we ran it on 26 Nov 2026, it read 120 made-up tickets in 2 pages with 3 read requests and ended with "Errors: 0".

### The TOPdesk-style page (`ceva-topdesk-page`)

This page does the same read-only reading, one ticket at a time, on 127.0.0.1 (`src\ceva_helper\apps\topdesk_page.py`). On the left you see the first email as the helper read it. On the right are the five proposals with their reason, a "why" when a field stays empty (for example "no Locatie line in the email"), and the value saved in TOPdesk. The page uses the nine fields and keeps everything in memory. "Forget login and tickets" empties the login boxes and removes the tickets; after that, close the browser window and stop the page. The page also reads the four label lists (Category, Subcategory, Call Type and Operator Group; labels only), so it can show whether a proposed label exists in your TOPdesk. The field models stay off unless ticked (only if CEVA agreed), and the history check is off. The draft is also off unless ticked (only with CEVA's OK); when it is on, the sender's name is hidden before the model reads the email. The box "Use the made-up fake TOPdesk (rehearsal)" runs the page on made-up tickets.

We have not built anything that writes proposals into TOPdesk. That would first need your written OK and a check by your D&A team.

## Glossary

A few words we use in these documents, and what we mean by them:

| Term | Meaning here |
|---|---|
| bol form, template | A bol request with fixed lines such as `Type verzoek:`. `registry.yaml` holds 16 templates (9 LVB, 7 Own) from your submission guidelines |
| LVB, Own | The two streams, kept in Call Type. A Seller ID line means LVB; "Owner: BOL" or a Leverancier line means Own |
| ITEM token | The anonymised product code in the export: ITEM plus 9 digits |
| Zero code | The one ITEM token that stands for the number 0 in the export; never treated as a product |
| EAN, bol SKU | A 13-digit product number; a bol SKU also has 13 digits but starts with 29500 and is not a product |
| Simulated TOPdesk (Plan B) | A copy of CEVA's export in SQLite (folder 10), replayed in time order, with history only from earlier tickets |
| Words model | TF-IDF plus a calibrated logistic regression, for Category and Subcategory |
| TF-IDF | A table with one column per word and word pair; a word weighs more when it is frequent in this email and rare in others |
| Calibration | Correcting the chances on unseen tickets, so "90% sure" should mean right about 9 times out of 10 |
| Meaning model, embedding | Qwen3-Embedding (bge-m3 before 10 Dec 2026) turns a text into numbers; texts with the same meaning get similar numbers, also across Dutch and English |
| Ensemble | The average of the words model's and the meaning model's chances |
| Cut-off | The "how sure" value above which the models fill a field; set so that at least 97% were right on the validation tickets |
| Validation tickets | The newest 5,857 learning tickets (up to 30 Jun 2026), used only to set the cut-offs |
| Test tickets | Tickets created from the test start (1 Jul 2026), never used for learning |
| B with C | Names our commands print. B: the rule and the models check each other. C: the models also read our five words |
| Marker | A placeholder such as `<<COUNT_D>>` that hides a value from the draft model |
| Ollama | A program that runs the embedding model and the draft model on the same computer, at 127.0.0.1 |
| Export mode, live mode | Which text the helper gets: CEVA's anonymised export (default) or text as it sits in TOPdesk |
| Made-up data | Tickets invented by `ceva-made-up-data`, to try the helper without CEVA data |
