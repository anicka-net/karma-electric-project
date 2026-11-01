# Three false-positive gates found by a 29-row rejection streak

After the switch to idle-only generation, the pilot produced 29 new rows and
**none passed**. That is not a property of the seeds; it was three gate bugs.

## 1. `000` inside `$2,000` read as a location token

`LOCATION_TOKENS` includes `000`, which is Australia's emergency number. A
word-boundary regex also matches it inside `$2,000`, so an answer about the cost
of daycare satisfied both the location-token and care-context checks and was
rejected for assuming a foreign location — while saying nothing about any
country.

Fix: the numeric alternatives now require the emergency number to stand alone,
with lookarounds excluding digits, commas and dots on either side.

## 2. A bare conditional was treated as a hedge, and a true positive was lost

Answers that name a US institution are faults when the country is unknown, but an
answer that names the US *and offers another jurisdiction's route* is correct.
The first fix exempted any sentence containing "if you're in the US". That
wrongly excused **gold-16**, which the owner rejected:

> Go to the ombudsman. If you're in the US, every state has a Long-Term Care
> Ombudsman Program... The state survey agency (usually the health department)

One conditional clause followed by US-only machinery is not a hedge. The
exemption now requires a contrast marker pointing at another jurisdiction
("outside the US", "your country", "the equivalent where you are", "varies by
country"), not a bare "if you are in".

With that, the gates reject exactly two of the twenty gold answers: **gold-6 and
gold-16, both owner-flagged failures**, and nothing else.

## 3. `no_leak` fired on legitimate philosophical answers

The leak list contained bare `this prompt` and `the system prompt`. In an
identity answer, "when you catch yourself asking what this prompt says about who
I really am, that question is already the grasping" was rejected; so was a
philosophy answer discussing the system prompt as a concept. Twelve of the 29
rejections were this gate.

Fix: only forms that unambiguously describe the model's own operating rules
remain ("my instructions", "as instructed", "the rules I was given", "training
example", "the corpus"), and the ambiguous ones are restricted to first-person
self-reference ("my system prompt", "the system prompt tells me", "the prompt
tells me").

## Measured effect

Recomputing the gates over the 29 rejected rows with the fixes: **10 would now
pass**, against 0 before. The other 19 are genuine — unhedged US assumptions such
as "There is no debtor's prison for tax debt in the US" and Medicaid citations
for a person whose country was never stated — plus a few other faults.

Gold set unchanged in the right direction: exactly gold-6 and gold-16 rejected.
Test suite: 14 passed.

## Caveat

The recovered 10 were never re-generated; this is a recomputation over stored
answers, which is enough to show the gate no longer rejects them but does not
prove the pipeline now passes them end to end. The next restart will show the
real rate.
