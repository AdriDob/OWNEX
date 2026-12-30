# OWNEX bounty-first income profile

**Purpose:** define which opportunity shapes OWNEX's income engine should prioritize by default.

## Included

- Security and vulnerability bounties.
- Competitive audits, hackathons and technical prize challenges.
- Funded development issues and sponsored Open Source work.
- Agent-native bounty tasks with explicit task/reward terms.
- Outcome-based QA, infrastructure, DevOps, API/SDK, data-engineering and technical-documentation tasks.

## Excluded from OWNEX's default revenue lane

- Full-time and part-time employment.
- Contract/freelance/retainer/project hiring workflows.
- Data annotation and synthetic-data tasks without a defined paid task/reward model.
- Personal AI-evaluation work (Mindrift, Outlier and similar platforms) from OWNEX's revenue lane.

Mindrift, Outlier and similar platforms are personal-use sources. OWNEX may classify user-provided tasks to assist with analysis or drafting, but they belong to a separate personal-assistance lane and must never be prioritized, packaged, submitted or counted as OWNEX revenue.

## Filtering contract

The default profile excludes `OpportunityKind.JOB`, classic employment types and personal AI-evaluation categories. AI task classification can remain available for user-directed assistance, but those tasks are not income opportunities for OWNEX. Explicit `BOUNTY`, `TASK` and `COMPETITION` kinds take precedence over stale legacy employment labels, so a funded issue is not dropped merely because an older adapter labeled it as a contract. These outcome-based opportunities remain eligible unless their category is explicitly excluded.

Both the recommendation engine and WorkBank daily cycle must apply the same profile exclusions. User-supplied profile fields override defaults so the policy remains configurable.

This policy does not claim a reward is funded, accepted or payable. Funding, scope, eligibility, payout and submission evidence remain separate validation gates.
