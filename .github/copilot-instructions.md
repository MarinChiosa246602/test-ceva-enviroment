# Copilot Code Review Instructions

## Project Context

This is the Support Stream Analytics (SSA) project for CEVA Logistics, the fulfilment
partner for bol. The system processes ~25,000 contested-order support tickets a year
(disputed size, colour, missing/damaged items), most of which arrive as Dutch-language
free text plus structured fields (category, subcategory, warehouse, closure code,
supplier, SKU). Some requests arrive as Excel files instead of the standard template.

The project has five work packages:
- **WP1** — data pipeline: ingesting and parsing ticket data (including the Excel path) into clean structured fields keyed by item ID, seller, and warehouse.
- **WP2** — information extraction: NLP/LLM extraction of unstructured detail (stock-check findings, wrong colour vs. wrong item, resolution) from Dutch ticket text.
- **WP3** — similar-case and root-cause detection: entity matching on item ID/seller to surface similar historical cases and where volume concentrates.
- **WP4** — workload analytics feeding into the team's existing Tableau environment.
- **WP5** — a human-reviewed AI ticket assistant: pre-fills facts, surfaces similar resolved cases, and drafts a response grounded in those cases for an agent to edit before sending.

Ticket text may contain personal and commercial data; the pseudonymization approach for
this data is still being finalized with the client, so treat any code path touching raw
ticket text as sensitive until that's resolved.

---

## General Rules

- All functions and classes must have docstrings — no exceptions
- No hardcoded values: warehouse codes, closure-code mappings, model/provider names,
  Tableau workbook/datasource identifiers, and file paths must come from config or
  environment variables, not inline
- No raw ticket data, email text, Excel exports, or extracted PII committed to the repo
- Flag any function exceeding 50 lines — it probably needs splitting
- Use Python logging, not print statements
- All new functionality must have at least one unit test
- Code that handles Dutch-language text should not assume English tokenization,
  stopword lists, or date/number formats — flag any locale assumption left hardcoded

---

## WP1: Data Pipeline

- Ingestion code for the standard ticket template and the Excel path must be clearly
  separated, each independently testable
- Flag any parsing logic that silently drops or defaults a missing field rather than
  logging/flagging it — given ~25,000 tickets/year, silent data loss compounds fast
- Keying logic (item ID, seller, warehouse) must be centralized, not re-implemented
  per module — flag duplicated key-construction logic
- Pipeline steps should be idempotent and safely re-runnable on the same batch of tickets

---

## WP2: Information Extraction (NLP / LLM)

- Extraction functions must validate input (non-empty text, expected encoding) before
  processing, and handle malformed or empty ticket bodies without raising unhandled exceptions
- Any call to an external LLM provider must go through a single wrapper/service module —
  flag direct provider SDK calls scattered across the codebase
- Prompt templates should live in versioned files/config, not inline strings buried in
  business logic — flag hardcoded prompts as a "no hardcoded values" violation
- Extraction output going to the Measurement Trust team must match the agreed schema —
  flag any ad hoc field added without updating that shared schema/contract
- Confidence or extraction-quality signals should be attached to extracted fields where
  the extraction method supports it, so downstream WP3/WP5 steps can filter on them

---

## WP3: Similar-Case & Root-Cause Detection

- Entity-matching logic (fuzzy/exact matching on item ID, seller) should be in
  separate, testable functions from the aggregation/reporting logic that consumes it
- Flag any code that treats "same SKU checked again" as an automatic duplicate/repeat —
  the brief is explicit that repeat checks can have different outcomes as stock changes;
  matching logic should surface similarity, not silently collapse cases
- Root-cause aggregations (by warehouse, category, size group, seller) should be
  parameterized, not hardcoded to specific warehouse or seller values

---

## WP4: Tableau Integration

- No Tableau credentials, personal access tokens, or workbook URLs hardcoded — use
  environment variables or a config file
- Data written out for Tableau consumption should go through a defined export/interface
  module, not ad hoc CSV/DB writes scattered through the analytics code — flag direct
  writes that bypass it
- Flag any change to exported field names/types without a note on whether the existing
  Tableau workbook needs updating (ownership of the Tableau layer between bol and CEVA
  is still an open item — don't assume which side updates the workbook)

---

## WP5: AI-Assisted Ticket Handling

- Draft-response generation must always be grounded in retrieved similar/resolved
  tickets — flag any code path that can produce a draft without a grounding step,
  even for testing/demo purposes
- Every generated draft must carry the source ticket(s) it was grounded on, so a
  reviewing agent can trace where the draft came from
- No code path may auto-send a response without human review — flag any endpoint,
  script, or scheduled job that skips the review step, even behind a feature flag
- LLM provider selection is still pending client approval — keep the provider
  swappable behind the WP2 wrapper module rather than assuming a specific vendor

---

## Data, Privacy, and PII

- Any code reading raw ticket email bodies must clearly separate "raw" from
  "pseudonymized" data structures — flag code that mixes the two or that could leak
  raw text into logs, error messages, or Tableau exports
- Flag any logging statement that could print ticket text, customer names, or
  addresses at any log level
- Database/storage queries on ticket data must use parameterised inputs — flag any
  string-formatted queries
- Flag any direct database access outside a dedicated data access layer

---

## Code Quality

- No unused imports
- No commented-out code blocks left in PRs
- Environment-specific config (dev/staging/prod, and per work-package model or
  provider config) should be separated, not branched on with if/else in business logic
- Flag any bare `except:` clauses — always catch specific exceptions
- Avoid mutable default arguments in function signatures
- Flag any function mixing more than one work package's concerns (e.g. extraction
  logic embedded inside a Tableau export function) — keep WP boundaries in the code
  matching the WP boundaries in the project
