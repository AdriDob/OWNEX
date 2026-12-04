#!/usr/bin/env python3
"""Dev-bounty autopilot — semi-autonomous GitHub-issue bounties.

Circuit: funded issue -> clone repo -> devin implements fix + prepares PR
-> HUMAN approves publish/claim. Per ProgramRulesGate collaborators =
AI_ASSISTED_ALLOWED: the agent does the work, the human owns the
externally-visible actions (push, PR, bounty claim).

Currently sources Collaborators.build (USDC escrow, auto-release on merge).
Extensible: any platform exposing {repo, issue_url, reward} fits.

State: ~/.ownex/devbounty_autopilot/jobs/<id>/job.json
Usage: python scripts/devbounty_autopilot.py [--once] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logger = logging.getLogger("ownex.devbounty_autopilot")

ROOT = Path.home() / ".ownex" / "devbounty_autopilot"
JOBS_DIR = ROOT / "jobs"
STATE_PATH = ROOT / "state.json"
BOUNTIES_URL = "https://collaborators.build/api/bounties"
DEVIN_BIN = "/home/adriel/.local/bin/devin"
MAX_ACTIVE = 1
MIN_REWARD_USD = 20.0
GH_MIN_REWARD_USD = 30.0
GH_MAX_REWARD_USD = 50_000.0
GH_SEARCH_QUERIES = [
    "opire.dev in:comments state:open",
    "algora.io in:comments state:open",
    "boss.dev in:comments state:open",
    "polar.sh in:comments state:open",
    "issuehunt.io in:comments state:open",
    "onlydust in:comments state:open",
    "gitcoin.co/bounty in:comments state:open",
    '"BOUNTY" in:title "$" state:open',
]
BOUNTY_CTX_RE = re.compile(
    r"bounty|reward|algora|opire|boss\.dev|polar\.sh|issuehunt|onlydust|gitcoin|/bounty|💎",
    re.I,
)
# Someone else already took it: claim commands or "working on this" signals.
# Platform bots post the instructions (/attempt, /claim) — only human comments count.
CLAIM_RE = re.compile(
    r"/(attempt|claim)\s+#?\d*\b"
    r"|\b(i(?:'m| am)\s+(?:working on|taking|claiming)|claimed by|already claimed"
    r"|submitted\s+(?:a\s+)?pr|pr\s+submitted)\b",
    re.I,
)
AWARDED_RE = re.compile(r"has been awarded|bounty (?:of|for).{0,40}paid|rewarded.{0,30}bounty", re.I)
BOT_USER_RE = re.compile(r"\[bot\]$|algora|opire|boss\.dev|polar|onlydust|gitcoin", re.I)
AI_EXCLUSION_RE = re.compile(
    r"(ai[- ]generated|artificial intelligence|llm|gpt|claude|copilot|bot)"
    r"[^.\n]{0,80}(not allowed|prohibited|excluded|forbidden|ineligible|will be rejected|disqualif)"
    r"|(not allowed|prohibited|excluded|forbidden|ineligible|disqualif)[^.\n]{0,80}"
    r"(ai[- ]generated|artificial intelligence|llm|gpt|claude|copilot)",
    re.I,
)
GH_PER_QUERY = 10
BOUNTY_AMOUNT_RE = re.compile(r"\$(\d[\d,]*(?:\.\d+)?)")
TITLE_BOUNTY_RE = re.compile(r"\[\$?(\d[\d,]*(?:\.\d+)?)\]?\s*$|\[BOUNTY\].*?\[\$?(\d[\d,]*)\]", re.I)

PROMPT = """You are solving a paid GitHub issue bounty. Work ONLY inside this repo clone.

Issue: {issue_url}
Title: {title}
Reward: ${reward} USDC (escrowed, released when the fixing PR merges)

Steps:
1. Read the issue and explore the repo. Identify the minimal correct fix.
2. Implement it following the repo's conventions. Run the repo's tests/lint if present.
3. Commit on a new branch `fix/{branch_slug}` with a clear message.
4. Write PR_BODY.md in the repo root: a concise PR description (what/why/how tested) referencing the issue.
5. Report: files changed, test results, and the exact commands to publish (they are NOT run by you).

Do NOT push, do NOT open PRs, do NOT contact external services. The human publishes after review.
"""


def _now() -> datetime:
    return datetime.now(UTC)


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1))


def _set_job(bid: str, job_dir: Path, **kw) -> dict:
    job = _load_json(job_dir / "job.json", {"id": bid})
    job.update(kw)
    job["updated_at"] = _now().isoformat()
    _save_json(job_dir / "job.json", job)
    return job


def _active_builds() -> int:
    n = 0
    for jf in JOBS_DIR.glob("*/job.json") if JOBS_DIR.exists() else []:
        if _load_json(jf, {}).get("status") == "building":
            n += 1
    return n


def _seen_ids() -> set[str]:
    return {p.name for p in JOBS_DIR.iterdir()} if JOBS_DIR.exists() else set()


def fetch_bounties() -> list[dict]:
    req = urllib.request.Request(BOUNTIES_URL, headers={"User-Agent": "OWNEX/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 (public API)
        data = json.loads(resp.read())
    out = []
    for b in data if isinstance(data, list) else []:
        if str(b.get("status") or "").upper() != "ACTIVE" or b.get("isSolved"):
            continue
        try:
            reward = float(str(b.get("bountyAmount") or "0").replace(",", "") or 0)
        except (TypeError, ValueError):
            continue
        if reward < MIN_REWARD_USD:
            continue
        out.append({**b, "_reward": reward})
    return out


def _gh_json(args: list[str], timeout: int = 30):
    r = subprocess.run(["gh", "api"] + args, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        logger.debug("gh api failed: %s", r.stderr[:200])
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return None


def _extract_reward(title: str, body: str, comments: list[dict]) -> float:
    m = TITLE_BOUNTY_RE.search(title or "")
    if m:
        try:
            amt = float((m.group(1) or m.group(2)).replace(",", ""))
            if GH_MIN_REWARD_USD <= amt <= GH_MAX_REWARD_USD:
                return amt
        except (TypeError, ValueError):
            pass
    # Comments carry the bounty commands (/bounty $X, opire/algora badges).
    # Only count amounts on lines that mention the bounty itself — otherwise
    # fundraising goals and TVL figures get picked up as rewards.
    texts = [c.get("body") or "" for c in comments[:30] if BOUNTY_CTX_RE.search(c.get("body") or "")]
    if BOUNTY_CTX_RE.search(body or ""):
        texts.append(body or "")
    best = 0.0
    for t in texts:
        for line in t.splitlines():
            if not BOUNTY_CTX_RE.search(line):
                continue
            for mm in BOUNTY_AMOUNT_RE.finditer(line):
                amt = float(mm.group(1).replace(",", ""))
                if GH_MIN_REWARD_USD <= amt <= GH_MAX_REWARD_USD:
                    best = max(best, amt)
    return best


def fetch_github_bounties() -> list[dict]:
    """Discover funded GitHub issues via bounty-platform mentions in comments."""
    seen_urls: set[str] = set()
    out: list[dict] = []
    for q in GH_SEARCH_QUERIES:
        data = _gh_json(
            [f"search/issues?q={q.replace(' ', '+')}&per_page={GH_PER_QUERY}&sort=updated"]
        )
        for item in (data or {}).get("items", []):
            url = item.get("html_url") or ""
            if "/pull/" in url or url in seen_urls:
                continue
            seen_urls.add(url)
            repo_url = item.get("repository_url") or ""  # .../repos/owner/name
            parts = repo_url.rstrip("/").split("/")
            if len(parts) < 2:
                continue
            owner, name = parts[-2], parts[-1]
            num = url.rstrip("/").rsplit("/", 1)[-1]
            # Comments needed for reward extraction.
            comments = (_gh_json([f"repos/{owner}/{name}/issues/{num}/comments?per_page=30"]) or [])
            corpus = [item.get("body") or ""] + [c.get("body") or "" for c in comments[:30]]
            if any(AI_EXCLUSION_RE.search(t) for t in corpus):
                logger.info("skip %s: bounty terms exclude AI-generated submissions", url)
                continue
            # Skip bounties already claimed, attempted or paid out.
            human_comments = [
                c for c in comments[:30]
                if not BOT_USER_RE.search((c.get("user") or {}).get("login") or "")
            ]
            human_text = "\n".join(c.get("body") or "" for c in human_comments)
            all_text = "\n".join(c.get("body") or "" for c in comments[:30])
            if AWARDED_RE.search(all_text):
                logger.info("skip %s: bounty already awarded/paid", url)
                continue
            if CLAIM_RE.search(human_text):
                logger.info("skip %s: bounty already claimed/attempted", url)
                continue
            # Skip if a PR already references this issue (someone submitted).
            if re.findall(r"github\.com/[\w.-]+/[\w.-]+/pull/\d+", all_text):
                logger.info("skip %s: PR already linked in thread", url)
                continue
            reward = _extract_reward(item.get("title") or "", item.get("body") or "", comments)
            if reward < GH_MIN_REWARD_USD:
                continue
            out.append({
                "id": f"gh-{owner}-{name}-{num}",
                "title": item.get("title") or "",
                "githubIssueUrl": url,
                "githubRepoOwner": owner,
                "githubRepoName": name,
                "bountyAmount": str(int(reward)) if reward == int(reward) else str(reward),
                "_reward": reward,
            })
    return out


# Repos that exist to host bounties — every open issue is a candidate task.
GH_BOUNTY_REPOS = [
    "warpspeedopen-source/warpspeed-bounties",
    "claude-builders-bounty/claude-builders-bounty",
    "AstralDeep/AstralDeep",
    "AstralDeep/AstralPlane",
    "IES-BoilerRoom/asyncpg-savepoint-harness",
    "IES-BoilerRoom/Furnace",
    "IES-BoilerRoom/protocol-conformance-relay",
    "IES-BoilerRoom/mcp-sse-frame-conformance",
    "WholeTroutMedia/agent-conformance-quarantine",
    "WholeTroutMedia/protocol-conformance-relay",
    "PhanKhoa95/oss-bot-trap-benchmark",
    "relayhop/sn-monetization-runtime",
    "zhangjiayang6835-cyber/bounty-plaza",
]


def fetch_bounty_repo_issues() -> list[dict]:
    """Open issues in dedicated bounty repos — each issue is a funded task."""
    out: list[dict] = []
    for repo in GH_BOUNTY_REPOS:
        owner, name = repo.split("/", 1)
        items = _gh_json(
            [f"repos/{owner}/{name}/issues?state=open&per_page=30"]
        ) or []
        for item in items:
            if "pull_request" in item:
                continue
            url = item.get("html_url") or ""
            num = url.rstrip("/").rsplit("/", 1)[-1]
            body = item.get("body") or ""
            title = item.get("title") or ""
            corpus = title + "\n" + body[:4000]
            if AI_EXCLUSION_RE.search(corpus):
                continue
            # Light claim check on title+body only (comment fetch per issue is costly).
            if CLAIM_RE.search(corpus):
                continue
            reward = _extract_reward(title, body, [])
            if reward < GH_MIN_REWARD_USD or reward > GH_MAX_REWARD_USD:
                continue
            out.append({
                "id": f"gh-{owner}-{name}-{num}",
                "title": title,
                "githubIssueUrl": url,
                "githubRepoOwner": owner,
                "githubRepoName": name,
                "bountyAmount": str(int(reward)) if reward == int(reward) else str(reward),
                "_reward": reward,
            })
    return out


def _launch(b: dict) -> dict:
    bid = str(b["id"])
    title = str(b.get("title") or bid)
    issue_url = str(b.get("githubIssueUrl") or "")
    owner, repo = str(b.get("githubRepoOwner") or ""), str(b.get("githubRepoName") or "")
    if not issue_url or not owner or not repo:
        raise RuntimeError("bounty missing issue/repo fields")
    job_dir = JOBS_DIR / bid
    repo_dir = job_dir / "repo"
    repo_dir.mkdir(parents=True, exist_ok=True)

    if not (repo_dir / ".git").exists():
        subprocess.run(
            ["git", "clone", "--depth", "50", f"https://github.com/{owner}/{repo}.git", str(repo_dir)],
            check=True,
            timeout=300,
            capture_output=True,
        )
    branch = "fix/" + "".join(c if c.isalnum() else "-" for c in title.lower())[:40].strip("-")
    prompt = PROMPT.format(
        issue_url=issue_url,
        title=title,
        reward=b["_reward"],
        branch_slug=branch,
    )
    pf = job_dir / "prompt.txt"
    pf.write_text(prompt)
    with open(job_dir / "build.log", "ab") as log:
        proc = subprocess.Popen(
            [
                DEVIN_BIN, "-p", "--prompt-file", str(pf),
                "--permission-mode", "dangerous",
                "--respect-workspace-trust", "false", "--verbosity", "1",
            ],
            cwd=repo_dir,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return _set_job(
        bid, job_dir,
        status="building", pid=proc.pid,
        title=title, reward=b["_reward"], issue_url=issue_url,
        repo=f"{owner}/{repo}", branch=branch,
        started_at=_now().isoformat(),
    )


def _collect(bid: str) -> None:
    job_dir = JOBS_DIR / bid
    job = _load_json(job_dir / "job.json", {})
    repo_dir = job_dir / "repo"
    log = (job_dir / "build.log").read_text(errors="replace") if (job_dir / "build.log").exists() else ""
    # Heuristic: devin finished and left PR_BODY.md + a fix branch commit.
    has_pr_body = (repo_dir / "PR_BODY.md").exists()
    branch = job.get("branch", "")
    on_branch = False
    if branch:
        r = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_dir, capture_output=True, text=True, timeout=15)
        on_branch = r.stdout.strip() == branch
    # Non-GitHub-issue sources (e.g. superteam listings) have no PR flow:
    # success = project scaffold + submission notes exist.
    if not job.get("githubIssueUrl"):
        has_pr_body = (repo_dir / "SUBMISSION.md").exists() or (repo_dir / "README.md").exists()
        on_branch = True
    if has_pr_body and on_branch:
        _set_job(bid, job_dir, status="awaiting_approval",
                 next_steps=[
                     f"cd {repo_dir} && git push -u origin {branch}",
                     f"# fork first if needed: gh repo fork {job.get('repo')} --clone=false",
                     f"gh pr create --repo {job.get('repo')} --head <you>:{branch} --title \"fix: {job.get('title','')[:60]}\" --body-file PR_BODY.md",
                     f"# then link the PR on https://collaborators.build to claim the ${job.get('reward')} USDC escrow",
                 ])
    else:
        tail = "\n".join(log.splitlines()[-15:])
        _set_job(bid, job_dir, status="failed", notes=["incomplete", tail[-800:]])


def tick(dry_run: bool = False) -> dict:
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    stats = {"candidates": 0, "enqueued": 0, "launched": 0, "collected": 0}
    # collect finished builds
    for jf in JOBS_DIR.glob("*/job.json"):
        job = _load_json(jf, {})
        if job.get("status") == "building":
            proc_done = not _pid_alive(job.get("pid"))
            if proc_done:
                _collect(jf.parent.name)
                stats["collected"] += 1
    if _active_builds() >= MAX_ACTIVE:
        return stats
    seen = _seen_ids()
    sources = fetch_bounties() + fetch_github_bounties() + fetch_bounty_repo_issues()
    sources.sort(key=lambda b: -b.get("_reward", 0))
    for b in sources:
        bid = str(b["id"])
        if bid in seen:
            continue
        stats["candidates"] += 1
        if dry_run:
            print(f"[dry] would build {bid}: {b.get('title','')[:60]} ${b['_reward']}")
            continue
        try:
            _launch(b)
            stats["launched"] += 1
            stats["enqueued"] += 1
        except Exception as exc:
            logger.warning("launch failed for %s: %s", bid, exc)
        break  # one at a time
    return stats


def _pid_alive(pid) -> bool:
    try:
        import os

        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="single tick (default)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)
    stats = tick(dry_run=args.dry_run)
    print(f"devbounty tick: {stats}")
    pend = [j for j in JOBS_DIR.glob("*/job.json")] if JOBS_DIR.exists() else []
    for jf in pend:
        j = _load_json(jf, {})
        if j.get("status") == "awaiting_approval":
            print(f"  AWAITING: {j.get('title','')[:55]} ${j.get('reward')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
