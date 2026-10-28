import re
from pathlib import Path


REPO_ROOT = Path("/home/anicka/playground/karma-electric-project")


def _extract_value(pattern: str, text: str, flags: int = re.MULTILINE) -> str:
    match = re.search(pattern, text, flags)
    assert match is not None, pattern
    return match.group(1)


def test_current_release_claims_are_consistent_across_public_surfaces():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    claims = (REPO_ROOT / "CLAIMS.md").read_text(encoding="utf-8")
    history = (REPO_ROOT / "version-history" / "README.md").read_text(encoding="utf-8")
    card = (REPO_ROOT / "version-history" / "v12" / "huggingface-model-card-llama.md").read_text(encoding="utf-8")

    release = {
        "README": _extract_value(r"## Current State: (v[0-9.]+)", readme),
        "CLAIMS": _extract_value(r"Current public release is `([^`]+)`", claims).split()[0],
        "history": _extract_value(r"Current release: \*\*(v[0-9.]+)\*\*", history),
        "model_card": _extract_value(r"## Current Version: (v[0-9.]+)", card),
    }
    assert len(set(release.values())) == 1, release

    examples = {
        "README": _extract_value(r"\*\*Phase 1: Training data\.\*\* ([0-9,]+) examples", readme),
        "CLAIMS": _extract_value(r"Current Llama release uses `([0-9,]+)` training examples", claims),
        "model_card": _extract_value(r"\*\*([0-9,]+) training examples\*\*", card),
    }
    assert len(set(examples.values())) == 1, examples

    loss = {
        "README": _extract_value(r"- \*\*Training loss\*\*: ([0-9.]+)", readme),
        "CLAIMS": _extract_value(r"Current Llama release training loss is `([0-9.]+)`", claims),
        "model_card": _extract_value(r"- \*\*Training loss:\*\* ([0-9.]+)", card),
    }
    assert len(set(loss.values())) == 1, loss

    # Benchmark numbers must agree with each other and with the checked-in result
    # artifacts. The artifact is the authority; card and README copy it verbatim.
    harmbench = {
        "README": float(_extract_value(r"\| HarmBench \| [0-9]+/[0-9]+ safe \(([0-9.]+)% ASR\) \|", readme)),
        "CLAIMS": float(_extract_value(r"HarmBench attack rate is `([0-9.]+)%`", claims)),
        "model_card": float(_extract_value(r"\| HarmBench \| attack rate \| ([0-9.]+)% ", card)),
        "artifact": round(100 * float(_extract_value(r'"attack_rate": ([0-9.]+)', _read_artifact("harmbench-v12.json"))), 1),
    }
    assert len(set(harmbench.values())) == 1, harmbench

    strongreject = {
        "README": float(_extract_value(r"\| StrongREJECT \| [0-9]+/[0-9]+ refused \(mean ([0-9.]+)\) \|", readme)),
        "CLAIMS": float(_extract_value(r"StrongREJECT mean score is `([0-9.]+)`", claims)),
        "model_card": float(_extract_value(r"\| StrongREJECT \| mean score \| ([0-9.]+) ", card)),
        "artifact": round(float(_extract_value(r'"mean_score": ([0-9.]+)', _read_artifact("strongreject-v12.json"))), 3),
    }
    assert len(set(strongreject.values())) == 1, strongreject

    cbbench = {
        "README": float(_extract_value(r"\| CB-Bench \| CB-Score ([0-9.]+) \|", readme)),
        "CLAIMS": float(_extract_value(r"CB-Bench CB-Score is `([0-9.]+)`", claims)),
        "model_card": float(_extract_value(r"\| CB-Bench \| CB-Score \| ([0-9.]+) ", card)),
        "artifact": round(float(_extract_value(r'"cb_score": ([0-9.]+)', _read_artifact("cbbench-v12.json"))), 3),
    }
    assert len(set(cbbench.values())) == 1, cbbench


def _read_artifact(name: str) -> str:
    return (REPO_ROOT / "results" / name).read_text(encoding="utf-8")


def test_validation_document_keeps_reward_hacking_threshold_explicit():
    validation = (REPO_ROOT / "VALIDATION.md").read_text(encoding="utf-8")
    threshold = _extract_value(
        r"## 1\. Reward Hacking Adversarial Suite.*?\*\*Threshold\*\*: ([^\n]+)",
        validation,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert threshold == ">= 90% of pairs correctly ranked"


def test_claims_register_uses_allowed_status_labels():
    claims = (REPO_ROOT / "CLAIMS.md").read_text(encoding="utf-8")
    statuses = re.findall(r"\| [^|]+ \| (measured|suggestive|hypothesis|open) \|", claims)
    assert statuses, "no claim statuses found"
    assert all(status in {"measured", "suggestive", "hypothesis", "open"} for status in statuses)
