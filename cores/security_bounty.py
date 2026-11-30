"""Security Bounty Engine — research briefs and crypto reward ledger.

Phase 3+ of the OWNEX security-bounty lane: turns a discovered program
(e.g. an Immunefi bounty) into a concrete investigation brief, and tracks
bounty rewards through honest states until crypto actually lands in a wallet.

Design rules (from the engine spec):
- No fabricated vulnerabilities and no auto-submitted reports. The brief is
  preparation; the human runs the tests and files the report.
- Reward states are honest: announced -> submitted -> triaged -> accepted ->
  approved -> sent -> received. Only `received` counts as earnings.
- Reuses the Direct Work Engine for discovery; this module owns the
  research/reward side that DWE does not cover.
"""

from __future__ import annotations

import json
import logging
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("ownex.security_bounty")

IMMUNEFI_BOUNTIES_URL = "https://immunefi.com/public-api/bounties.json"
LEDGER_PATH = Path.home() / ".ownex" / "security_bounty" / "ledger.json"
BRIEFS_DIR = Path.home() / ".ownex" / "security_bounty" / "briefs"
FINDINGS_DIR = Path.home() / ".ownex" / "security_bounty" / "findings"

# Honest reward lifecycle. Only RECEIVED is money earned.
REWARD_STATES = [
    "announced",  # reward ceiling published by the program
    "draft",  # finding documented locally, not yet reported
    "submitted",  # report filed with the platform
    "triaged",  # platform acknowledged / assigned
    "accepted",  # vulnerability confirmed valid
    "approved",  # reward amount approved (granted, not paid)
    "sent",  # payment transaction broadcast / in transit
    "received",  # crypto landed in wallet — REAL earnings
    # terminal non-paying outcomes
    "duplicate",
    "rejected",
    "wontfix",
]
TERMINAL_STATES = {"received", "duplicate", "rejected", "wontfix"}
PAID_STATES = {"approved", "sent", "received"}

MILESTONES_USD = [1, 100, 500, 1000, 2000]

# Ordered investigation plans per specialization line (engine spec §4).
PLAN_WEB_API = [
    "Recon: enumerate in-scope hosts/endpoints (subfinder/httpx/wayback).",
    "AuthN/AuthZ: broken access control, IDOR, session/JWT flaws.",
    "Input handling: injection, SSRF, XSS with demonstrated impact.",
    "Business logic: workflow bypasses, race conditions, fee/quota abuse.",
    "Integrations: webhooks, API keys exposure, third-party trust.",
    "Evidence: reproducible curl/PoC steps + impact statement.",
]
PLAN_SMART_CONTRACT_EVM = [
    "Scope: clone in-scope repos, pin commit, read README/docs first.",
    "Architecture: map actors, trust boundaries, external calls.",
    "Value flows: follow funds in/out, fee paths, oracle dependencies.",
    "Known classes: access control, reentrancy, oracle manipulation,",
    "  rounding/precision, signature replay, upgradeability/admin keys.",
    "Dependencies: check versions of imported libraries vs advisories.",
    "PoC: Foundry test on forked mainnet state demonstrating impact.",
    "Evidence: test output, affected function/line, funds-at-risk estimate.",
]
PLAN_SMART_CONTRACT_SOLANA = [
    "Scope: clone in-scope repos, pin commit, read README/docs first.",
    "Architecture: map programs, PDAs, signer/owner checks, CPI calls.",
    "Value flows: follow lamports/SPL tokens in/out, fee paths, oracle deps.",
    "Known classes: missing signer/owner checks, PDA seed collisions,",
    "  account substitution, CPI privilege escalation, integer overflow.",
    "Dependencies: cargo audit/geiger on Rust deps; check crate advisories.",
    "PoC: Anchor/native test on solana-test-validator or program-test.",
    "Evidence: test output, affected instruction/account, funds-at-risk estimate.",
]

WEB_TOOLING = ["httpx", "subfinder", "waybackurls", "ffuf", "nuclei (triage only)", "burp/caido"]
CONTRACT_TOOLING_EVM = ["foundry (forge/cast/anvil)", "slither", "echidna", "mythril", "solodit", "evm.storage"]
CONTRACT_TOOLING_SOLANA = ["anchor", "solana-test-validator", "cargo-audit", "cargo-geiger", "solana-program-library", "ottersec"]


def _load_json(url: str, timeout: int = 60) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "OWNEX/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (public data only)
        return json.loads(resp.read())


def fetch_immunefi_programs() -> list[dict[str, Any]]:
    "Return the full Immunefi bounty catalog (cached by caller as needed)."
    data = _load_json(IMMUNEFI_BOUNTIES_URL)
    return data if isinstance(data, list) else []


def get_immunefi_program(programs: list[dict[str, Any]], slug: str) -> dict[str, Any] | None:
    slug = slug.strip().lower()
    for p in programs:
        if str(p.get("slug") or "").lower() == slug or str(p.get("project") or "").lower() == slug:
            return p
    return None


def _asset_lines(assets: list[dict[str, Any]]) -> list[str]:
    by_type: dict[str, list[str]] = {}
    for a in assets or []:
        t = str(a.get("type") or "other")
        url = str(a.get("url") or a.get("name") or "")
        desc = str(a.get("description") or "").strip()
        label = url or desc or t
        by_type.setdefault(t, []).append(label[:140])
    lines: list[str] = []
    for t, items in sorted(by_type.items()):
        lines.append(f"- **{t}** ({len(items)}):")
        for it in items[:15]:
            lines.append(f"  - {it}")
        if len(items) > 15:
            lines.append(f"  - … +{len(items) - 15} more")
    return lines


def _reward_table(rewards: list[dict[str, Any]]) -> list[str]:
    lines = []
    for r in sorted(rewards or [], key=lambda x: -(float(x.get("maxReward") or 0))):
        sev = str(r.get("severity") or "?")
        mn, mx = r.get("minReward"), r.get("maxReward")
        asset = str(r.get("assetType") or "")
        rng = f"${mn:,.0f}-${mx:,.0f}" if mn and mx else (f"up to ${mx:,.0f}" if mx else "n/a")
        model = str(r.get("rewardModel") or "")
        extra = f" ({model})" if model and model != "range" else ""
        lines.append(f"- {sev} / {asset}: {rng}{extra}")
    return lines


def build_research_brief(program: dict[str, Any]) -> dict[str, Any]:
    """Assemble the investigation brief for one Immunefi program.

    Mirrors the engine spec table: Objetivo, Alcance, Tecnología,
    Investigación, Herramientas, Evidencia, Reporte, Recompensa.
    """
    project = str(program.get("project") or program.get("slug") or "?")
    slug = str(program.get("slug") or "")
    langs = [str(x) for x in (program.get("language") or [])]
    ecos = [str(x) for x in (program.get("ecosystem") or [])]
    ptypes = [str(x) for x in (program.get("productType") or [])]
    gtypes = [str(x) for x in (program.get("programType") or [])]
    assets = program.get("assets") or []
    has_contract = any(str(a.get("type")) == "smart_contract" for a in assets) or "Solidity" in langs
    has_web = any(str(a.get("type")) in {"web", "websites_and_applications", "api"} for a in assets) or any(
        "web" in g.lower() or "application" in g.lower() for g in gtypes
    )

    is_solana = "solana" in [e.lower() for e in ecos] or "Rust" in langs
    contract_plan = PLAN_SMART_CONTRACT_SOLANA if is_solana else PLAN_SMART_CONTRACT_EVM
    contract_tools = CONTRACT_TOOLING_SOLANA if is_solana else CONTRACT_TOOLING_EVM

    plan: list[str] = []
    if has_contract:
        plan += contract_plan
    if has_web:
        plan += PLAN_WEB_API
    if not plan:
        plan = PLAN_WEB_API + contract_plan

    tooling = []
    if has_contract:
        tooling += contract_tools
    if has_web:
        tooling += WEB_TOOLING
    if not tooling:
        tooling = contract_tools + WEB_TOOLING

    rewards = _reward_table(program.get("rewards") or [])
    scope_lines = _asset_lines(assets)
    known = program.get("knownIssues") or []
    prohibited = program.get("customProhibitedActivities") or program.get("defaultProhibitedActivities") or ""

    brief = {
        "program": project,
        "slug": slug,
        "url": f"https://immunefi.com/bug-bounty/{slug}/",
        "objetivo": {
            "name": project,
            "types": gtypes or ptypes,
            "products": ptypes,
            "launched": str(program.get("launchDate") or "")[:10],
            "github": program.get("githubUrl"),
            "website": program.get("websiteUrl"),
        },
        "alcance": {
            "in_scope": scope_lines,
            "out_of_scope_summary": str(program.get("defaultOutOfScopeGeneral") or "")[:600],
            "known_issues_count": len(known) if isinstance(known, list) else 0,
            "prohibited_highlights": str(prohibited)[:800],
        },
        "tecnologia": {"languages": langs, "ecosystems": ecos, "asset_types": sorted({str(a.get("type")) for a in assets})},
        "investigacion": plan,
        "herramientas": sorted(set(tooling)),
        "evidencia": [
            "Reproducible steps (PoC preferred; Immunefi requires PoC per severity/type where flagged).",
            "Impact statement: what an attacker gains, quantified where possible.",
            "Affected asset + function/line or endpoint referenced precisely.",
            "For fund-impact bugs: estimate funds at risk (Immunefi guidance ~10% of realistically extractable value, capped by severity band).",
        ],
        "reporte": {
            "platform": "Immunefi (bugs.immunefi.com)",
            "must_include": ["clear vulnerability description", "steps to reproduce / PoC", "conditions", "security implications"],
            "rules_reminder": "No public disclosure before fix; no exploitation beyond minimum demonstration; no mainnet theft testing.",
        },
        "recompensa": {
            "max_bounty_usd": program.get("maxBounty"),
            "token": program.get("rewardsToken") or "USDC (typical)",
            "kyc_required": bool(program.get("kyc")),
            "invite_only": bool(program.get("inviteOnly")),
            "paused": bool(program.get("isPaused")),
            "table": rewards,
            "ten_percent_rule": bool(program.get("tenPercentEconomicRule")),
        },
    }
    return brief


def brief_to_markdown(brief: dict[str, Any]) -> str:
    r = brief["recompensa"]
    lines = [
        f"# Research Brief — {brief['program']}",
        f"{brief['url']}",
        "",
        "## Objetivo",
        f"- Types: {', '.join(brief['objetivo']['types']) or 'n/a'}",
        f"- Products: {', '.join(brief['objetivo']['products']) or 'n/a'}",
        f"- Launched: {brief['objetivo']['launched'] or 'n/a'}",
        "",
        "## Alcance (in-scope assets)",
        *brief["alcance"]["in_scope"][:40],
        "",
        "## Tecnología",
        f"- Languages: {', '.join(brief['tecnologia']['languages']) or 'n/a'}",
        f"- Ecosystems: {', '.join(brief['tecnologia']['ecosystems']) or 'n/a'}",
        f"- Asset types: {', '.join(brief['tecnologia']['asset_types'])}",
        "",
        "## Plan de investigación",
        *[f"{i + 1}. {s}" for i, s in enumerate(brief["investigacion"])],
        "",
        "## Herramientas",
        ", ".join(brief["herramientas"]),
        "",
        "## Evidencia requerida",
        *[f"- {e}" for e in brief["evidencia"]],
        "",
        "## Reporte",
        f"- Platform: {brief['reporte']['platform']}",
        *[f"- Must include: {m}" for m in brief["reporte"]["must_include"]],
        f"- Rules: {brief['reporte']['rules_reminder']}",
        "",
        "## Recompensa",
        f"- Max bounty: ${r['max_bounty_usd']:,.0f}" if r["max_bounty_usd"] else "- Max bounty: n/a",
        f"- Token: {r['token']} · KYC: {'yes' if r['kyc_required'] else 'no'} · Invite-only: {'yes' if r['invite_only'] else 'no'} · Paused: {'yes' if r['paused'] else 'no'}",
        "",
        "| Severity / asset | Range |",
        "|---|---|",
        *[f"| {line[2:].rsplit(':', 1)[0]} | {line.rsplit(':', 1)[1].strip()} |" for line in r["table"]],
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Crypto Reward Ledger — honest states until funds land in a wallet.
# ---------------------------------------------------------------------------


def _ledger_load() -> dict[str, Any]:
    if LEDGER_PATH.exists():
        try:
            return json.loads(LEDGER_PATH.read_text())
        except Exception:  # noqa: BLE001
            logger.warning("corrupt ledger at %s — starting fresh", LEDGER_PATH)
    return {"entries": [], "milestones": {str(m): False for m in MILESTONES_USD}}


def _ledger_save(data: dict[str, Any]) -> None:
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    LEDGER_PATH.write_text(json.dumps(data, indent=1))


def ledger_add(
    program: str,
    platform: str,
    report_ref: str = "",
    announced_usd: float = 0.0,
    currency: str = "USD",
) -> dict[str, Any]:
    data = _ledger_load()
    entry = {
        "id": f"rpt-{len(data['entries']) + 1:04d}",
        "program": program,
        "platform": platform,
        "report_ref": report_ref,
        "announced_usd": announced_usd,
        "approved_usd": None,
        "received_usd": None,
        "currency": currency,
        "wallet": "",
        "tx_hash": "",
        "state": "draft",
        "history": [{"at": datetime.now(UTC).isoformat(), "state": "draft"}],
    }
    data["entries"].append(entry)
    _ledger_save(data)
    return entry


def ledger_transition(entry_id: str, new_state: str, **fields: Any) -> dict[str, Any]:
    if new_state not in REWARD_STATES:
        raise ValueError(f"invalid state {new_state!r}; allowed: {REWARD_STATES}")
    data = _ledger_load()
    for e in data["entries"]:
        if e["id"] == entry_id:
            e["state"] = new_state
            for k in ("approved_usd", "received_usd", "wallet", "tx_hash", "report_ref"):
                if k in fields:
                    e[k] = fields[k]
            e["history"].append({"at": datetime.now(UTC).isoformat(), "state": new_state})
            _recompute_milestones(data)
            _ledger_save(data)
            return e
    raise KeyError(f"entry {entry_id} not found")


def _recompute_milestones(data: dict[str, Any]) -> None:
    total = sum(float(e.get("received_usd") or 0) for e in data["entries"] if e["state"] == "received")
    for m in MILESTONES_USD:
        data["milestones"][str(m)] = total >= m
    data["total_received_usd"] = total


def ledger_status() -> dict[str, Any]:
    data = _ledger_load()
    _recompute_milestones(data)
    _ledger_save(data)
    return data


# ---------------------------------------------------------------------------
# Finding workspace — one directory per finding, evidence + report draft.
# ---------------------------------------------------------------------------

_FINDING_TEMPLATE = """# Finding: {title}

- title: {title}
- program: {program}
- platform: immunefi
- severity: {severity}
- status: draft
- created: {created}

## Summary

<one paragraph: what breaks and who is affected>

## Affected asset(s)

<in-scope URL / contract / endpoint, exactly as listed in the program scope>

## Root cause

<technical explanation: function/line or request flow>

## Reproduction steps

1. <step>
2. <step>

## Proof of concept

<PoC reference — see evidence/ for code, tx, or request/response captures>

## Impact

<what an attacker gains; quantify funds at risk where applicable>

## Suggested fix

<optional but raises report quality>

## Duplicate check

<searched Immunefi explorer / prior audits / known issues — result>
"""


def finding_new(program: str, title: str, severity: str = "high") -> Path:
    """Scaffold a finding workspace: finding.md + evidence/ dir."""
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in title.lower())[:60].strip("-")
    fdir = FINDINGS_DIR / f"{program}-{safe}"
    (fdir / "evidence").mkdir(parents=True, exist_ok=True)
    ffile = fdir / "finding.md"
    if not ffile.exists():
        ffile.write_text(
            _FINDING_TEMPLATE.format(
                title=title,
                program=program,
                severity=severity,
                created=datetime.now(UTC).isoformat(timespec="seconds"),
            )
        )
    return fdir


def _parse_finding(md: str) -> dict[str, Any]:
    """Pull the header fields and section bodies out of a finding.md."""
    fields: dict[str, str] = {}
    sections: dict[str, str] = {}
    cur: str | None = None
    buf: list[str] = []
    in_header = True
    for line in md.splitlines():
        if line.startswith("## "):
            in_header = False
            if cur:
                sections[cur] = "\n".join(buf).strip()
            cur = line[3:].strip().lower()
            buf = []
        elif cur is not None:
            buf.append(line)
        elif in_header and line.startswith("- ") and ":" in line:
            k, v = line[2:].split(":", 1)
            fields[k.strip()] = v.strip()
    if cur:
        sections[cur] = "\n".join(buf).strip()
    return {"fields": fields, "sections": sections}


def finding_report(finding_md: Path) -> str:
    """Render a platform-ready report draft from a finding.md.

    Output follows Immunefi's required structure. Placeholders left as
    <...> must be filled by the researcher before submission — the tool
    never invents impact or evidence.
    """
    parsed = _parse_finding(finding_md.read_text())
    f, s = parsed["fields"], parsed["sections"]
    return "\n".join(
        [
            "# Bug Report",
            "",
            f"**Program:** {f.get('program', '?')}  ",
            f"**Severity:** {f.get('severity', '?')}  ",
            f"**Asset:** {s.get('Affected asset(s)', '<asset>')}",
            "",
            "## Summary",
            s.get("summary", "<summary>"),
            "",
            "## Root Cause",
            s.get("root cause", "<root cause>"),
            "",
            "## Steps to Reproduce",
            s.get("reproduction steps", "<steps>"),
            "",
            "## Proof of Concept",
            s.get("proof of concept", "<poc>"),
            "",
            "## Impact",
            s.get("impact", "<impact>"),
            "",
            "## Recommended Fix",
            s.get("suggested fix", "<fix>"),
            "",
            "---",
            "_Draft generated by OWNEX Security Bounty Desk — review, complete placeholders, then submit via the program platform. Do not submit scanner/AI output without substantive human analysis._",
        ]
    )


def finding_list() -> list[dict[str, str]]:
    out = []
    if FINDINGS_DIR.exists():
        for f in sorted(FINDINGS_DIR.glob("*/finding.md")):
            parsed = _parse_finding(f.read_text())
            out.append(
                {
                    "dir": str(f.parent),
                    "program": parsed["fields"].get("program", "?"),
                    "severity": parsed["fields"].get("severity", "?"),
                    "status": parsed["fields"].get("status", "draft"),
                }
            )
    return out
