# WorkBank canonical import review — 2026-12-30

**Review target:** `integrity-gate-integration`  
**Remote branch head:** `c669c3e6d9e9f414401300ea342765faffc3624a`  
**Current `main`:** `4eb7acbeadabc099dc0bd57652e4a4645b488723`  
**Comparison:** 34 commits ahead / 19 commits behind (`diverged`)  
**Decision:** **DO NOT MERGE OR OPEN A PR FROM THIS BRANCH AS-IS.** The five WorkBank artifacts are present, but the branch is not a narrow data-only change and the candidate data/report/generator are internally inconsistent.

## 1. Branch integration boundary

The remote branch exists and contains the five named files:
- `data/workbank.json`
- `WORKBANK_INTEGRITY_REPORT.md`
- `next_actions.txt`
- `scripts/generate_integrity_report.py`
- `timezones.yaml`

However, comparing the branch to the current `main` reports **34 ahead / 19 behind**, not the seven-ahead/zero-behind summary supplied by Hermes. The full comparison includes numerous unrelated code, test, UI, workspace and historical backup changes, not just the five listed files. Therefore the branch must not be used as the base of a canonical WorkBank PR. A later cleanup must start from the current `main` and move only reviewed, corrected artifacts.

This does not change or merge `main`.

## 2. Candidate snapshot: count matches, field semantics do not

The JSON contains 13 unique IDs and the nested `validation.go_status` groups as:
- `GO`: 6
- `CONDITIONAL_GO`: 4
- `NO-GO`: 3

But the separate top-level `status` field reports 10 `GO` and 3 `NO-GO`. Four records are contradictory:

| Candidate | `status` | `validation.go_status` |
|---|---|---|
| `microsoft_ai_0` | GO | CONDITIONAL_GO |
| `openai_0` | GO | CONDITIONAL_GO |
| `microsoft_ai_1` | GO | CONDITIONAL_GO |
| `openai_1` | GO | CONDITIONAL_GO |

The top-level `validation_summary` says 6/4/3, but the record-level `status` fields do not. Downstream consumers that read `status` instead of `validation.go_status` can wrongly promote four conditional candidates.

All 13 records have `source: null`; no original per-record URL is present. The records do not provide a verifiable source crosswalk, reward basis, currency or evidence URL. The platform/payment text alone is not account-level proof of payout readiness from Argentina.

## 3. Reward arithmetic is not reproducible

The JSON's top-level summary says:
- `total_reward_go = 1190`
- `avg_reward_go = 198.3`

But summing the per-item `reward` fields by nested `validation.go_status` yields:
- GO: **149,500**
- CONDITIONAL_GO: **49,500**
- NO-GO: **2,700**

The report also says `USD 199,000` and the top-level `status` classification places all ten GO/conditional records together. No per-item `reward_go_actual`, `reward_basis` or `currency` field is available to reproduce the USD 1,190 figure or establish which `reward` values are per-finding awards versus program maxima or shared pools. Do not use these amounts in EV, first-payout ranking or income forecasts until each row has source-backed reward semantics.

## 4. Superteam crosswalk is missing

`superteam_ear_001` is **not one of the 13 items** in `data/workbank.json`.

The generator contains a separate hardcoded `new_candidates` list that includes `superteam_ear_001` with `status: GO` and `reward: 5000`, while its reason itself says individual bounty verification is pending. It is therefore not a canonical candidate record and not evidence of an individual USD 5,000 reward. The external audit in PR #111 records the MultiHopper lead as a shared prize pool with conditional volume/sponsor requirements, and explicitly says the original ID-to-URL match is unverified. Preserve that distinction; do not import the pool as a task amount.

## 5. Generator and next-actions file are not safe as a canonical generator

Static review of `scripts/generate_integrity_report.py` found:
- Missing `validation.go_status` defaults to `GO`, which is fail-open; an incomplete candidate can be promoted by omission.
- The six `new_candidates` and five EV ranking entries are hardcoded rather than loaded from the discovery/source records; `superteam_ear_001` is hardcoded as GO.
- EV values, net rewards, time-to-payment and candidate ranking are hardcoded, not derived from evidence-backed item-level fields.
- The script writes `WORKBANK_INTEGRITY_REPORT.md`, `next_actions.txt` and `timezones.yaml` in the current working directory. Do not run it against the repo/runtime store until it is corrected and exercised only in an isolated temporary copy.
- Some report labels and counts are hardcoded (including the NO-GO header), so the script is not a fully dynamic, fail-closed integrity report.

`next_actions.txt` still lists all five audit tasks as pending, including OpenAI, Copilot, Argentina payment documentation, Azure and Superteam. This conflicts with the claim that the Integrity Gate audit is 5/5 complete. It should distinguish externally documented checks from unresolved candidate/account/source reconciliation.

The timezone file declares UTC and Buenos Aires, but the generated report and record timestamps are naive strings without an explicit UTC offset; the stated `%z` format is not consistently enforced. Normalize timestamps with timezone-aware values before using them as evidence.

## 6. Required remediation before canonical PR

1. Keep this branch unmerged. Do not rebase it onto `main` as a shortcut; it contains a broad, unrelated diff.
2. Create a new branch from the **current** `main` only after the candidate snapshot is corrected and reviewed.
3. For every candidate, require a stable ID, original HTTPS source URL, original title, source-verification timestamp, country/payout evidence, explicit currency, and reward basis (`task_amount`, `fixed_reward_schedule`, `program_max_payout`, `shared_prize_pool`, or `unknown`).
4. Make `status` a single derived canonical field, or remove it and expose only one validated enum. Missing/unknown evidence must fail closed; never default to GO.
5. Recompute summary counts and amounts from canonical records. Exclude program maxima and shared pools from individual reward sums.
6. Reconcile `superteam_ear_001` against its original discovery JSON and exact listing URL; do not infer the match from the amount 5,000.
7. Rewrite the report generator as a read-only input / explicit output tool with deterministic tests. It must not overwrite source data, and it must not invent candidate rows or EV rankings.
8. Update `next_actions.txt` so completed documentation tasks are separated from the remaining candidate/account-level gates.
9. Obtain a separate, owner-authorized, read-only export before any interaction with the frozen runtime WorkBank. Do not start the backend/scheduler, alter `OWNEX_DATA_DIR` after singleton initialization, or copy this snapshot over the operational store.

**Financial truth:** this branch does not establish any bounty acceptance, payout approval or received funds. Verified external income remains **USD 0**.
