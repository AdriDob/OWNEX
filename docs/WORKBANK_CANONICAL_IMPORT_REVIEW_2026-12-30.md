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

## 7. Revalidation of correction commit 210fd088 (2026-12-30)

The remote head of `integrity-gate-integration` is now `210fd0883f33a9f2fb49aa8f2c289c0b9a802174`. Its comparison against `main` remains **36 commits ahead / 19 behind (diverged)**. The claim in the handoff that the branch is only eight commits ahead is not supported by GitHub's compare endpoint. It is still too broad to use as the base for a canonical PR.

### What did improve

- The 13 candidate IDs remain unique.
- Record-level `status` now matches `validation.go_status` for all 13 records:
  - GO: 6
  - CONDITIONAL_GO: 4
  - NO-GO: 3
- The four mismatches previously identified were corrected.

### Reward totals still fail reconciliation

A fresh sum of the current `data/workbank.json` `reward` fields grouped by `validation.go_status` gives:

| Group | Recomputed sum of raw `reward` values |
|---|---:|
| GO | 149,500 |
| CONDITIONAL_GO | 49,500 |
| NO-GO | 2,700 |
| **All records** | **201,700** |

The current `WORKBANK_INTEGRITY_REPORT.md` instead says GO = 150,000, CONDITIONAL_GO = 44,500, NO-GO = 700 and TOTAL = 195,200. Those report amounts do not equal the raw JSON sums. The latest commit message also says `total_reward_go recalculated to 50,000`, which is a third incompatible amount.

More importantly, none of the 13 JSON records has a per-record source URL: `source` is null throughout. The record schema has no explicit `currency` or `reward_basis` field. Consequently, these raw numbers cannot currently be labelled USD, fixed per-finding rewards, or actual expected individual payouts. Do not use them for EV, cash forecasts or first-payout ranking.

### Generator and remaining files were not changed by this correction commit

Comparing `66196cdf16d56ea48293202207c0962894430551` with `210fd0883f33a9f2fb49aa8f2c289c0b9a802174` shows only two modified paths:
- `data/workbank.json`
- `WORKBANK_INTEGRITY_REPORT.md`

The remote blob SHA for `scripts/generate_integrity_report.py` remains `e1066e1c4c4ada15c6c1b806058155cca470df6f`, the same as the pre-correction version. Static inspection still finds:
- missing `validation.go_status` defaults to GO;
- hardcoded `new_candidates`, including `superteam_ear_001` as GO with a 5,000 amount despite individual verification being pending;
- hardcoded EV rankings, net rewards and time-to-payment;
- direct writes to report, next-actions and timezone files from the current working directory.

The remote blob SHA for `next_actions.txt` also remains `f08693f4de46a8adce6fa491f0c1711b7c1c4038`. It still describes all five Integrity Gate checks as pending. Neither the generator nor next-actions file was updated by commit 210fd088. The timezone file was also not modified in that commit.

### Integration decision

**Do not create or merge a clean canonical PR yet.** The status alignment is accepted as a partial correction, but reward arithmetic, currency/reward semantics, original source URLs, generator behavior, next-actions status and isolated tests remain unresolved. Keep the 13-record file as a review snapshot only; do not replace the frozen runtime WorkBank store. The Superteam shared pool must not be added as an individual reward.

The clean PR must be cut from the current `main` SHA and contain only independently reviewed, corrected artifacts after the above issues are resolved. No merge is authorized.

## 8. Review of generator rewrite d9bbf9a5 (remote verification)

The remote branch head is `d9bbf9a5ba71c0298e203dd2d68347358dc48726`. It is still **36 commits ahead / 19 behind** current `main` (`4eb7acbeadabc099dc0bd57652e4a4645b488723`). Comparing it with the prior `210fd088` correction shows four changed files: the report, generator, next-actions file and timezone file. `data/workbank.json` itself did not change in this rewrite.

### Improvements verified

- The four `status` / `validation.go_status` mismatches remain fixed; the 13 records group as 6 GO, 4 CONDITIONAL_GO and 3 NO-GO.
- Summing the raw numeric `reward` properties reproduces GO = 149,500; CONDITIONAL_GO = 49,500; NO-GO = 2,700; total = 201,700.
- The generator no longer contains the prior hardcoded `new_candidates` list or hardcoded EV ranking list.
- The report and next-actions files were updated.

### Remaining fail-open / unsupported metadata

The latest generator still contains unsupported defaults and hardcoded assumptions:

1. In the generated source table it defaults every record to `currency = "USD"` and `reward_basis = "fixed-per-vulnerability"`, without those values being present in `data/workbank.json` or backed by candidate-specific evidence. The source table itself labels each candidate's verification status as `not_validated`.
2. It constructs a hardcoded `known_urls` dictionary of generic platform/program homepages (e.g. Immunefi bounty directory, OpenAI security homepage, Azure AI homepage, Gitcoin homepage), not the original candidate-specific listing or policy URL. All 13 source URL values in the JSON remain absent/`source: null`; all evidence URLs remain absent.
3. The data records still lack explicit `source_url`, `currency`, `reward_basis`, `verification_status` and `evidence_url` fields. The generated Markdown table does not add these fields to the underlying JSON records.
4. The script asserts exactly 13 records, exactly 6/4/3 statuses, and exact amounts 149,500 / 49,500 / 2,700 / 201,700. These checks are snapshot-specific assertions, not dynamic validation rules; a legitimate next discovery batch will fail even when internally consistent.
5. It hardcodes the NO-GO candidate IDs, default status reasons, report sections and the six pending-action descriptions rather than deriving all candidate-specific output from the records or a separate explicit configuration.
6. The script reads `data/workbank.json` from a fixed relative path and writes `WORKBANK_INTEGRITY_REPORT.md`, `next_actions.txt` and `timezones.yaml` in the current working directory. There is no explicit input/output CLI argument or enforced isolated output directory.
7. The report's aggregate tables label all nominal reward values as USD and all three states as `fixed-per-vulnerability`; this cannot be supported by the present JSON. Numeric sums are reproducible, but monetary meaning is not.

### Test status

The commit comparison contains no new automated test file or test-path changes. The source includes Python assertions that run when invoked, but Hermes' statement "Tests pass" is not independently reproducible from a committed targeted test suite or CI result for this generator. No test execution against an isolated temporary copy is evidenced by the published files.

### Updated integration decision

The status normalization and raw-number arithmetic improvements are accepted as partial progress. The generator is **not yet safe to treat as the canonical dynamic report generator**, and the report must not label unsupported currency, reward basis or generic platform URLs as candidate evidence. Before creating a clean canonical PR:

- preserve unknown currency / reward basis as `UNKNOWN` until candidate-specific evidence exists;
- never substitute a platform homepage for an original source URL;
- make the generator accept explicit input and output paths, and write only into a caller-selected temporary/output directory;
- remove hardcoded per-snapshot totals and IDs from reusable generation logic (optionally keep a separate snapshot-validation fixture);
- add a committed pytest suite proving no source mutation, fail-closed behavior, dynamic grouping, unknown reward semantics and deterministic report generation;
- reconcile candidate source URLs and individual reward terms, especially Superteam, before treating these values as payable rewards.

The 13-item JSON remains a **review snapshot only**, not the frozen runtime WorkBank store. No merge is authorized.

