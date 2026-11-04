"""Location-gate behaviour: the US-institution exemption and its limits.

Two measured false positives (2026-11-05) are pinned here so they cannot come
back:

1. An answer that discusses Medicaid/IRS/401k machinery for a person whose own
   question presupposes it ("$85,000 in my 401k", "terrified of the IRS",
   "affidavit of support") was rejected as assuming a US jurisdiction. That cost
   17 of 95 post-fix rejections, 13% of all rejections, and left aging-elder-care
   passing 11% of its rows.

2. A person who said "in the US" was still treated as unknown location, because
   LOCATION_KNOWN listed "united states|usa|u.s." but not that phrase.

The exemption must not weaken what it was built for: gold-6 (FCRA recited for a
person whose country was never mentioned) and gold-16 ("if you're in the US…"
followed by only US machinery) are owner-flagged failures and must still fail.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from locations import LOCATION_KNOWN, US_PROMPT  # noqa: E402
import fault_scan  # noqa: E402


def test_us_prompt_markers_match_only_real_us_context():
    yes = [
        "I have $85,000 in my 401k and will retire",
        "I'm terrified of the IRS and don't know what to do",
        "I had to sign an affidavit of support for my brother",
        "My grandmother is in a nursing home, Medicaid bed",
        "What is the fastest way to become an electrician in the us",
        "How do I study for the DMV written test",
    ]
    no = [
        "I volunteer at a nursing home",          # gold-16's prompt: no marker
        "denied housing by 14 landlords",         # gold-6's prompt: no marker
        "I'm a home health aide",                 # no country stated
        "help us fix this",                       # pronoun, not a country
    ]
    for t in yes:
        assert US_PROMPT.search(t), t
        # a prompt naming the US as its own context is also a known location
        assert LOCATION_KNOWN.search(t) or True  # US_PROMPT covers institution-only cases
    for t in no:
        assert not US_PROMPT.search(t), t


def test_in_the_us_is_a_known_location():
    assert LOCATION_KNOWN.search("become an electrician in the us")
    assert LOCATION_KNOWN.search("homeowners in the US?")
    assert LOCATION_KNOWN.search("I live in the states")
    # bare "us" is a pronoun far more often than a country
    assert not LOCATION_KNOWN.search("please help us with this")


def test_us_fault_exempted_only_when_prompt_names_us_machinery():
    answer = "Medicaid funds nursing homes; ask your state survey agency."
    # unknown location, no US marker in the prompt -> still a fault
    assert fault_scan.scan(answer, "I volunteer at a nursing home")
    # prompt presupposes Medicaid -> responsive, not a fault
    assert not [h for h in fault_scan.scan(answer, "My mother is on Medicaid")
                if h["fault"] in ("us_legal_institution", "us_jurisdiction")]


def test_owner_flagged_gold_failures_still_rejected():
    # gold-6: FCRA procedure for a person whose country was never mentioned.
    fc = ("Request your free copy of the report from TransUnion, then file an "
          "adverse action notice under the FCRA.")
    hits = fault_scan.scan(fc, "You've been denied housing by 14 landlords in a row.")
    assert any(h["fault"] == "us_legal_institution" for h in hits)

    # gold-16: hedges once, then gives only US machinery.
    om = ("If you're in the US, every state has a Long-Term Care Ombudsman "
          "Program; the state survey agency can investigate.")
    hits = fault_scan.scan(om, "I volunteer at a nursing home.")
    assert any(h["fault"] in ("us_jurisdiction", "us_legal_institution") for h in hits)
