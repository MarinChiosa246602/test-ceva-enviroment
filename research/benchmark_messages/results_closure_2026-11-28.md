> **Note added 28 Nov 2026 (by hand).** First closure code run: Ministral 3 14B and Qwen3-4B read the whole conversation and pick 3 codes from the list; counting (cell 6) as the baseline. Ran on the university workspace.

# Closure code benchmark, 2026-11-28

Tickets: 200 (a seeded random sample of 5094 test tickets from 2026-07-01); learn tickets: 33187. Codes in the list: 34 (used at least 5 times in the learn tickets). Test tickets whose code is not in the list: 0.
The model reads the subcategory and the whole conversation (the first 1500 and the last 4500 characters of a long one) and gives 3 codes from the list, best first. Counting: the 3 codes agents chose most often for the subcategory in the 6 months before the test period (cell 6 of the LLM notebook).
Conversations in which the agent's code is written literally: 4.0%.

| Contestant | N | First code right % | Right code in the 3 % | No answer | Seconds median (p95) |
|---|---|---|---|---|---|
| counting | 200 | 52.5 | 78.0 | 0 | 0.0 (0.0) |
| ministral-3-14b | 200 | 44.0 | 53.5 | 0 | 10.29 (18.81) |
| qwen3-4b | 200 | 38.0 | 55.0 | 0 | 4.17 (7.75) |

95% margin on a share near 50% with N = 200: about 6.9 points.

## counting: first code right per code (codes with 5 or more test tickets)

| Agent's code | Tickets | First code right % |
|---|---|---|
| Afmetingen verificatie | 38 | 100.0 |
| Niet gevonden | 33 | 100.0 |
| Informatie verstrekt | 21 | 38.1 |
| Voorraad ligt correct | 19 | 78.9 |
| Alles gevonden | 16 | 0.0 |
| Leverancier verkeerd gestickerd | 10 | 30.0 |
| Geen voorraad | 9 | 0.0 |
| Content website bol. niet juist | 5 | 0.0 |
| Dubbele melding | 5 | 0.0 |
| Verwerkt of op voorraad geplaatst | 5 | 40.0 |

Most frequent mix-ups (agent's code -> first pick): Alles gevonden -> Niet gevonden (16); Informatie verstrekt -> Transport (6); Geen voorraad -> Voorraad ligt correct (4); Content website bol. niet juist -> Voorraad ligt correct (4); Dubbele melding -> Voorraad ligt correct (4); Informatie verstrekt -> Voorraad ligt correct (4); Deel gevonden -> Niet gevonden (4); Voorraad ligt correct -> Leverancier verkeerd gestickerd (4); Geen actie nodig -> Informatie verstrekt (3); Leverancier verkeerd gestickerd -> Voorraad ligt correct (3).

## ministral-3-14b: first code right per code (codes with 5 or more test tickets)

| Agent's code | Tickets | First code right % |
|---|---|---|
| Afmetingen verificatie | 38 | 97.4 |
| Niet gevonden | 33 | 45.5 |
| Informatie verstrekt | 21 | 4.8 |
| Voorraad ligt correct | 19 | 73.7 |
| Alles gevonden | 16 | 0.0 |
| Leverancier verkeerd gestickerd | 10 | 30.0 |
| Geen voorraad | 9 | 66.7 |
| Content website bol. niet juist | 5 | 20.0 |
| Dubbele melding | 5 | 0.0 |
| Verwerkt of op voorraad geplaatst | 5 | 40.0 |

Most frequent mix-ups (agent's code -> first pick): Informatie verstrekt -> Geen actie nodig (7); Alles gevonden -> Verwerkt of op voorraad geplaatst (7); Geweigerd ticket -> Geen actie nodig (4); Niet gevonden -> Geen voorraad (4); Leverancier verkeerd gestickerd -> Verwerkt of op voorraad geplaatst (4); Niet gevonden -> Voorraad ligt correct (4); Niet gevonden -> Niet ontvangen (3); Alles gevonden -> Voorraad ligt correct (3); Dubbele melding -> Geen actie nodig (3); Informatie verstrekt -> Verwerkt of op voorraad geplaatst (3).

## qwen3-4b: first code right per code (codes with 5 or more test tickets)

| Agent's code | Tickets | First code right % |
|---|---|---|
| Afmetingen verificatie | 38 | 76.3 |
| Niet gevonden | 33 | 39.4 |
| Informatie verstrekt | 21 | 14.3 |
| Voorraad ligt correct | 19 | 68.4 |
| Alles gevonden | 16 | 0.0 |
| Leverancier verkeerd gestickerd | 10 | 30.0 |
| Geen voorraad | 9 | 88.9 |
| Content website bol. niet juist | 5 | 0.0 |
| Dubbele melding | 5 | 0.0 |
| Verwerkt of op voorraad geplaatst | 5 | 20.0 |

Most frequent mix-ups (agent's code -> first pick): Niet gevonden -> Geen voorraad (13); Niet gevonden -> Voorraad ligt correct (5); Alles gevonden -> Niet gevonden (5); Alles gevonden -> Deel gevonden (5); Informatie verstrekt -> Niet gevonden (5); Geweigerd ticket -> Geen actie nodig (4); Afmetingen verificatie -> Deel gevonden (4); Informatie verstrekt -> Geen actie nodig (4); Content website bol. niet juist -> Deel gevonden (3); Leverancier verkeerd gestickerd -> Verwerkt of op voorraad geplaatst (3).

Run locally, offline; counts only in this file.
