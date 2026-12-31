"""AI Bounty Engine — orchestrates the full auto-hunting pipeline."""

from __future__ import annotations

import logging
from typing import Any

from core.ai_bounty.monitor import AIBountyChallenge, AIBountyMonitor
from core.ai_bounty.publisher import AIBountyEventPublisher

_AI_SCAN_TARGETS: dict[str, list[str]] = {
    "imbue": [
        "https://imbue.com",
        "https://api.imbue.com",
    ],
    "anthropic": [
        "https://anthropic.com",
        "https://api.anthropic.com",
    ],
    "openai": [
        "https://openai.com",
        "https://api.openai.com",
        "https://chatgpt.com",
    ],
    "google_ai": [
        "https://ai.google",
        "https://makersuite.google.com",
        "https://generativelanguage.googleapis.com",
    ],
}

logger = logging.getLogger("orion.ai_bounty.engine")

SCORE_WEIGHTS = {
    "expected_payout": 0.3,
    "confidence": 0.25,
    "effort_hours": -0.2,
    "tool_coverage": 0.15,
    "freshness": 0.1,
}


class AIBountyEngine:
    """Orchestrates the AI bounty auto-hunting pipeline.

    Flow:
    1. Discover new challenges (from monitor or manual input)
    2. Scan targets using existing tools
    3. Compile findings into structured reports
    4. Track submission state
    """

    def __init__(self, monitor: AIBountyMonitor | None = None) -> None:
        self._monitor = monitor or AIBountyMonitor()
        self._publisher = AIBountyEventPublisher()
        self._scan_history: dict[str, dict[str, Any]] = {}
        self._report_queue: list[dict[str, Any]] = []

    @property
    def monitor(self) -> AIBountyMonitor:
        return self._monitor

    def discover_all(self) -> list[AIBountyChallenge]:
        """Discover all known AI bounty programs and register base challenges with default targets."""
        challenges: list[AIBountyChallenge] = []
        for program in AIBountyMonitor().get_programs():
            pid = program["platform_id"]
            targets = _AI_SCAN_TARGETS.get(pid, [])
            challenge = self._monitor.register_challenge(
                platform=pid,
                challenge_id=f"{pid}_program",
                title=program["name"],
                url=program["url"],
                targets=targets,
                description=program.get("description", ""),
                severity="medium",
            )
            challenges.append(challenge)
        return challenges

    def scan_challenge(
        self,
        platform: str,
        challenge_id: str,
        targets: list[str] | None = None,
    ) -> dict[str, Any]:
        """Fail closed with a useful reason, even on partially initialized instances."""
        monitor = getattr(self, "_monitor", None)
        challenge = monitor.get_challenge(platform, challenge_id) if monitor is not None else None

        if targets == [] or (challenge is not None and not challenge.targets):
            error = "No targets to scan; verified program scope and authorization are required before scanning."
        elif monitor is not None and challenge is None:
            error = f"Challenge {platform}/{challenge_id} not found; scanning is disabled."
        else:
            error = (
                f"Scanning {platform}/{challenge_id} is disabled until verified program scope "
                "and per-request authorization are supplied."
            )

        logger.warning(
            "[AI_BOUNTY] Scan blocked for %s/%s: %s",
            platform,
            challenge_id,
            error,
        )
        return {
            "platform": platform,
            "challenge_id": challenge_id,
            "targets": [],
            "findings": [],
            "total_findings": 0,
            "scan_duration_ms": 0.0,
            "error": error,
            "errors": [error],
            "scan_blocked": True,
        }

    def _run_scan_on_target(
        self,
        target: str,
        focus_areas: list[str],
    ) -> dict[str, Any]:
        """Fail closed: this private scanner has no scope authorization input."""
        logger.warning("[AI_BOUNTY] Direct target scan blocked: missing verified program scope")
        return {
            "findings": [],
            "error": "verified program scope and authorization are required before scanning",
            "scan_blocked": True,
        }

    def _auto_queue_reports(
        self,
        platform: str,
        challenge_id: str,
        findings: list[dict[str, Any]],
    ) -> None:
        """Generate structured report drafts from findings."""
        if not findings:
            return

        report_entry = {
            "platform": platform,
            "challenge_id": challenge_id,
            "program": AIBountyMonitor().get_programs(),
            "total_findings": len(findings),
            "high_severity": sum(1 for f in findings if f.get("severity") in ("high", "critical")),
            "medium_severity": sum(1 for f in findings if f.get("severity") == "medium"),
            "low_severity": sum(1 for f in findings if f.get("severity") == "low"),
            "findings": findings,
            "generated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        }
        self._report_queue.append(report_entry)

        self._publisher.report_ready(
            platform=platform,
            challenge_id=challenge_id,
            report_id=len(self._report_queue),
            findings_count=len(findings),
            estimated_payout=self._estimate_payout(findings),
        )
        logger.info(
            "Report queued for %s/%s: %d high, %d medium findings",
            platform,
            challenge_id,
            report_entry["high_severity"],
            report_entry["medium_severity"],
        )

    def _estimate_payout(self, findings: list[dict[str, Any]]) -> float:
        """Rough payout estimate based on findings severity."""
        total = 0.0
        for f in findings:
            sev = f.get("severity", "medium")
            if sev == "critical":
                total += 5000
            elif sev == "high":
                total += 1500
            elif sev == "medium":
                total += 500
            else:
                total += 100
        return total

    def assess_opportunity(self, platform: str, challenge_id: str) -> dict[str, Any]:
        """Assess the expected value of pursuing a challenge."""
        challenge = self._monitor.get_challenge(platform, challenge_id)
        if challenge is None:
            return {"error": f"Challenge {platform}/{challenge_id} not found"}

        payout_estimate = 1500.0
        effort_hours = 4.0
        confidence = 0.4

        if challenge.payout_range:
            try:
                parts = challenge.payout_range.replace("$", "").split(" - ")
                if len(parts) == 2:
                    payout_estimate = (float(parts[0]) + float(parts[1])) / 2
            except (ValueError, IndexError):
                pass

        ev = payout_estimate / effort_hours * confidence

        if ev > 100:
            action = "high_priority"
        elif ev > 30:
            action = "worth_pursuing"
        elif ev > 10:
            action = "low_priority"
        else:
            action = "skip"

        result = {
            "platform": platform,
            "challenge_id": challenge_id,
            "title": challenge.title,
            "estimated_payout": payout_estimate,
            "effort_hours": effort_hours,
            "confidence": confidence,
            "expected_value_per_hour": round(ev, 2),
            "recommended_action": action,
        }

        self._publisher.opportunity_assessed(
            platform=platform,
            challenge_id=challenge_id,
            ev=ev,
            effort_hours=effort_hours,
            action=action,
        )
        return result

    def get_pending_reports(self) -> list[dict[str, Any]]:
        return list(self._report_queue)

    def get_scan_history(self, platform: str | None = None) -> list[dict[str, Any]]:
        results = list(self._scan_history.values())
        if platform:
            results = [r for r in results if r.get("platform") == platform]
        return results

    def get_stats(self) -> dict[str, Any]:
        total_findings = sum(r.get("total_findings", 0) for r in self._scan_history.values())
        total_scans = len(self._scan_history)
        total_reports = len(self._report_queue)
        return {
            "total_scans": total_scans,
            "total_findings": total_findings,
            "total_reports_queued": total_reports,
            "avg_findings_per_scan": round(total_findings / total_scans, 1) if total_scans else 0,
        }
