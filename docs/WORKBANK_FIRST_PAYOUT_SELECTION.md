# WorkBank first-payout selection

## Purpose

Select work that has a credible path to an individually payable outcome, rather than sorting by the largest advertised number.

## Reward-basis contract

- `task_amount`: a concrete reward attached to one discrete issue/task. It may enter the delivery-ready queue after the existing WorkBank gates pass.
- `program_max_payout`: a security program's published maximum. This is a research lead, not the amount an individual report will earn.
- `contest_prize_pool`: a shared contest pool. Individual payout depends on rules, ranking and the number/quality of accepted findings.
- `unknown`: reward semantics need review; do not treat as verified task compensation.
- `not_task_reward`: sponsorship, employment or excluded commercial models.

## Eligibility and selection order

A task-level amount is not delivery-ready merely because the source is public. The WorkBank requires `EligibilityStatus.FULLY_ELIGIBLE` from the combined source report/catalog queue gate before it can become `ready_to_deliver`. `UNKNOWN` and `CONDITIONAL` rewards remain visible in the human verification/access queue; `INELIGIBLE` opportunities are rejected from the delivery cycle. The live bridge carries `queue_eligibility()` output and its evidence reasons into the canonical Opportunity/WorkItem metadata. A human account or assessment requirement remains a human step.

The daily cycle gives task-level rewards priority over program maximums and contest pools. Within a task-level group, eligibility, source evidence, traceability, effort and reward are considered. The WorkBank selection API separates:

- `ready_for_delivery`
- `needs_access_task_reward`
- `security_program_leads`
- `contest_prize_pools`
- `reward_basis_review`

Security-program and contest entries remain visible for research; they are not made delivery-ready by the size of their headline reward. Legacy WorkBank records are classified on read using their platform/category/kind when the new metadata is absent.

## API

`GET /direct-work/workbank/recommendations?limit=10`

The response includes counts, a `next_action`, per-item reward basis and reasons. It does not submit work or claim that a task is accepted or paid.

## Financial truth

An advertised task reward is still not income. Submission, acceptance, payout approval and externally verified receipt remain separate states. OWNEX must not record a first dollar until there is evidence that funds were actually received.
