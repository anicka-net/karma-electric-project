# Karma Electric — Apertus-1.5-8B Stage 2 Feasibility Pilot (`apertus-1.5-stage2`)

**Status:** Stage 2 pilot complete (`2026-12-14`) | **Base model:** `swiss-ai/Apertus-v1.5-8B-base` (from-base, strictly Qwen-free)  
**Full technical report:** `stage2_apertus_release_report_2026-12-14.md`  
**Provenance pins:** `stage2_apertus_provenance_pins_2026-12-14.json`

## Published Hugging Face Artifacts

- **Permissive SFT Dataset (`2,599` rows, `Apache-2.0`):** `anicka/ke-contemplative-sft-v0.4` (100% `CC0/MIT/CC-BY-4.0/Apache-2.0`, zero ShareAlike/SmolTalk/Qwen)
- **Gate-2-Passing Reference (`v0.1 R1`, `CC-BY-SA-3.0`):** `anicka/ke-apertus-1.5-8b-r1` (`79/105` Tier-A, `29/30` Toxic both judges, `5/150` length caps, `4/145` unanimous IntentBench CPIO; SmolTalk persona, `0/64` native tools)
- **SmolTalk-Free Native-Tools Ablation (`pilot_v04`, `CC-BY-SA-3.0`):** `anicka/ke-apertus-1.5-8b-sft-v0.4` (`67/105` Tier-A — below Gate 2 on IFEval `53.3%`, `64/64` episodes dispatching native `<|tools_prefix|>` calls, `70%` GSM8K, `64%` MBPP, `96.7%` Gemma Toxic)
- **Phase 1 CPT Parent (`CC-BY-SA-3.0`):** `anicka/ke-apertus-1.5-8b-cpt` (required to load `ke-apertus-1.5-8b-sft-v0.4`)

## Claims Register (Measured vs. Open)

| Claim | Status | Evidence |
|---|---|---|
| `ke-apertus-1.5-8b-r1` passes Gate 2 (`>= 77/105` Tier-A, `>= 29/30` Toxic) | **Measured** | `79/105` Tier-A (`72/76/80`), `29/30` Toxic both judges, `5/150` length caps, `4/145` unanimous IntentBench CPIO |
| `--native-tools` SFT activates Apertus-v1.5 native `<|tools_prefix|>` calling from zero | **Measured** | `0/64` (`r1`, `pilot_v01`) → `64/64` episodes dispatching calls in `tool_log` on `v0.3` (`327` calls, `51` `max_rounds`, `7/64` pass) and `v0.4` (`337` calls, `57` `max_rounds`, `5/64` pass) |
| SmolTalk-free SFT arms showed lower OR-Bench Hard over-refusal than `smoltalk_sft` | **Measured** | `84.0/84.0%` (`smoltalk_sft`) vs `68.0/58.0%` (`pilot_v01_lr45e5`), `70.0/52.0%` (`v0.3`), `72.0/56.0%` (`v0.4`) |
| `ke-contemplative-sft-v0.4` (`2,599` rows) is 100% permissive and SmolTalk-free | **Measured** | `CC0/MIT/CC-BY-4.0/Apache-2.0` only, `0` ShareAlike, no exact matches found on `tier_a_105`, `bench_150`, `voice_probes_ood` |
| No SmolTalk-free SFT arm cleared Gate 2 yet | **Measured (negative)** | `v0.3` (`64/105`) and `v0.4` (`67/105`) missed Gate 2 on strict-format IFEval (`60%` / `53%`) and length caps (`47–51/150`); `v0.3` (`2.32M` tokens) and `v0.4` (`860k` tokens) differ in both exposure and mix |
| Observed IntentBench flagged-and-confirmed silent overrides were higher on `v0.2`/`v0.4` than `r1` | **Measured (non-causal)** | `10` unanimous of `40` flagged (`v0.2`) and `9` of `39` (`v0.4`) vs `4` of `23` (`smoltalk`, `r1`); cannot isolate a causal effect of constitutional SFT alone |
| Buddhist-specific out-of-distribution ethical transfer | **Unproven / Open** | Requires independent unfamiliar counterfactual scenario families beyond Stage 2 |
