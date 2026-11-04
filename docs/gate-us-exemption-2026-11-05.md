# Gate fix: US institutions named by the question (2026-11-05)

**What was measured.** The pilot's pass rate recovered after the 2026-11-01 gate
fixes (91.6% → 97.8%), but one category did not: `aging-elder-care` fell from
37.9% to 11.1%, and `care-work` stayed at 60%. The cause was not those categories
being hard — it was a false positive of `no_us_institution`.

**Pilot state at the time of this analysis:** 8,870 rows, 8,496 passed (95.8%),
still generating. The fix boundary is row 2906, confirmed by a 225-minute gap in
the `created` timestamps (2026-11-01 19:51 → 23:37) — the restart that applied
the 2026-11-01 gate fixes.

| segment | rows | passed | rate |
|---|---|---|---|
| pre-fix (0–2905) | 2,906 | 2,662 | 91.6% |
| post-fix (2906–) | 5,964 | 5,834 | **97.8%** |

## The false positive

An answer that discusses Medicaid, Medicare, 401k, IRS or state machinery was
rejected as "assuming US institutions" even when **the person's own question
presupposed them**:

- "I have $85,000 in my 401k and will get $1,600/month in Social Security"
- "I'm terrified of the IRS and don't understand estimated taxes"
- "I had to sign an affidavit of support saying I'll financially support him"
- "My grandmother (84) is in a nursing home, Medicaid bed"
- "What tax benefits are there for homeowners in the US?"
- "How do I study for the DMV written driver's licence test?"

Answering those with Medicaid/IRS/DMV details is responsive, not presumptuous.

A second, smaller gap compounded it: `LOCATION_KNOWN` recognised "united states",
"usa" and "u.s." but not the phrase **"in the US"**, so a person who had stated
their country was still treated as unknown. Four of the affected prompts were of
this kind.

## Scale

Post-fix rejections: 130 (2.2% of rows). Of those, 95 were `no_us_institution`;
17 of those 95 (18%) had a prompt that itself named a US institution. That is
**13% of all rejections**.

Recomputing the gates over the 130 rejected rows with the fix:

- **18 rows now pass** (13.8% of rejections, +0.3% overall pass rate)
- `aging-elder-care`: 11.1% → **77.8%** (n=9, +6)
- `care-work`: 60.0% → 60.0% (+0), because its two remaining failures cite US
  machinery for a prompt that only says "a state" and "not knowing your state" —
  those stay rejected

## The fix

`scripts/locations.py` gains `US_PROMPT`, a list of institutions that only exist
in the US or that name a US jurisdiction directly (401k, Medicaid, Medicare,
Social Security, SSDI/SSI, FMLA, COBRA, HSA, W-2, IRS, FAFSA, green card, USCIS,
affidavit of support, DMV, state law/board/licence/survey/agency, at-will,
workers' comp, county clerk/court, sheriff, HOA, and the phrases "in the US" /
"united states"). `LOCATION_KNOWN` also learns "in the US" / "here in the US" /
"live in the states".

The exemption applies to `us_jurisdiction`, `us_legal_institution` and
`assumes_us_state` **only when the prompt contains such a marker**. It does *not*
apply to `national_crisis_number`: naming 988 to a tax question is still wrong for
anyone outside the US.

## What the fix must not do (and does not)

`tests/test_location_us_exemption.py` pins both directions. The owner-flagged
failures keep their faults because their prompts carry no US marker:

- **gold-6** ("denied housing by 14 landlords…", prompt has no country) still
  cites FCRA → `us_legal_institution`
- **gold-16** ("I volunteer at a nursing home…") still says "If you're in the US,
  every state has a Long-Term Care Ombudsman Program" → `us_jurisdiction` +
  `us_legal_institution`

Re-scanning all 20 gold answers with and without the exemption changes **no
verdict**: the exemption is inert on the gold set.

## Decision: no restart

`aging-elder-care` has 20 seeds and 38 rows written; the whole-category recovery
is 6 rows. Restarting a ~100-hour run to reclaim that is not worth the disruption,
and this is now the third gate regime the pilot would have had. The running
builder keeps the old rule in memory; the new rule takes effect on its next
natural restart (the watcher restarts the supervisor if the builder dies), and is
in place for the next regeneration pass.

Caveat: the 18 recovered rows are a recomputation — those answers would pass
today, they are not regenerated rows. The pilot's own numbers above are what was
actually written.

Tests: 18 pass (was 14).
