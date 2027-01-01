"""
QA / Reviewer Agent — Agent 5.

Powered by Groq (llama-3.3-70b-versatile) independently of the other agents.
Reviews the Engineer's HTML and Marketing copy, posts inline PR comments,
and returns a structured pass/fail report to the CEO.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from multi_agent_system.groq_client import GroqClient
from multi_agent_system.integrations.github_client import GitHubClient


class QAAgent:
    agent_name = "qa"

    def __init__(
        self,
        groq_client: GroqClient,
        github_client: GitHubClient,
        dry_run: bool = True,
    ) -> None:
        self.groq = groq_client
        self.github_client = github_client
        self.dry_run = dry_run

    _BASELINE_COMMENTS = [
        "The features section should explicitly mention the Day 1 / Day 7 / Day 14 "
        "reminder escalation schedule — this is InvoiceHound's core differentiator.",
        "Recommend updating CTA to 'Start Chasing Invoices Free' to match brand voice "
        "and reinforce the no-awkward-follow-up positioning.",
    ]

    @staticmethod
    def _extract_added_lines_from_patch(patch: str) -> List[int]:
        added: List[int] = []
        current_new_line = 0

        for raw in patch.splitlines():
            if raw.startswith("@@"):
                match = re.search(r"\+(\d+)(?:,\d+)?", raw)
                if match:
                    current_new_line = int(match.group(1))
                continue

            if raw.startswith("+") and not raw.startswith("+++"):
                if current_new_line > 0:
                    added.append(current_new_line)
                current_new_line += 1
            elif raw.startswith("-") and not raw.startswith("---"):
                continue
            else:
                if current_new_line > 0:
                    current_new_line += 1

        return added

    def _post_two_review_comments(
        self,
        pr_number: int,
        head_sha: str,
        comments: List[str],
    ) -> Dict[str, Any]:
        pr_files = self.github_client.list_pr_files(pr_number)
        index_file = next((f for f in pr_files if f.get("filename") == "index.html"), None)
        patch = str((index_file or {}).get("patch", ""))
        added_lines = self._extract_added_lines_from_patch(patch)

        line1: Optional[int] = added_lines[0] if len(added_lines) >= 1 else None
        line2: Optional[int] = added_lines[1] if len(added_lines) >= 2 else line1

        if not line1 or not line2:
            raise ValueError("No suitable added lines found for inline comments")

        posted: List[Dict[str, Any]] = []
        posted.append(
            self.github_client.create_review_comment_inline(
                pr_number=pr_number,
                commit_id=head_sha,
                path="index.html",
                body=comments[0],
                line=line1,
                side="RIGHT",
            )
        )
        posted.append(
            self.github_client.create_review_comment_inline(
                pr_number=pr_number,
                commit_id=head_sha,
                path="index.html",
                body=comments[1],
                line=line2,
                side="RIGHT",
            )
        )
        return {"ok": True, "mode": "inline", "comments": posted}

    def run(self, outputs: Dict[str, Dict]) -> Tuple[bool, str, List[str], Dict]:
        product = outputs.get("product", {})
        engineer = outputs.get("engineer", {})
        marketing = outputs.get("marketing", {})
        html = str(engineer.get("html", ""))

        html_review = self.groq.review_html(product, html)
        copy_review = self.groq.review_copy(marketing)

        issues: List[str] = []
        if not html.strip():
            issues.append("The landing page is missing.")
        for label, review in (("HTML", html_review), ("Copy", copy_review)):
            verdict = review.get("verdict") if isinstance(review, dict) else None
            findings = review.get("issues") if isinstance(review, dict) else None
            if (
                verdict not in ("pass", "fail")
                or not isinstance(findings, list)
                or any(not isinstance(issue, str) or not issue.strip() for issue in findings)
            ):
                issues.append(f"{label} review returned an invalid response.")
                continue
            issues.extend(findings)
            if verdict == "fail" and not findings:
                issues.append(f"{label} review failed without a specific finding.")
        passed = not issues

        notes = "QA passed — HTML and copy approved." if passed else "QA failed — issues found."
        report = {
            "llm": f"groq/{self.groq.model}",
            "html_review": html_review,
            "copy_review": copy_review,
            "review_receipt": {"ok": False, "reason": "draft"},
            "mock_review": any(
                isinstance(review, dict) and review.get("_mock_review") is True
                for review in (html_review, copy_review)
            ),
        }
        return passed, notes, issues, report

    def publish_review(self, pr_number: int, *, approved: bool) -> dict:
        if self.dry_run or approved is not True:
            raise ValueError("Approved QA is required to publish review comments.")
        pr = self.github_client.get_pr(int(pr_number))
        head_sha = str(pr.get("head", {}).get("sha", ""))

        raw_comments = list(self._BASELINE_COMMENTS)

        try:
            review_receipt = self._post_two_review_comments(
                pr_number=int(pr_number),
                head_sha=head_sha,
                comments=raw_comments[:2],
            )
        except Exception:
            c1 = self.github_client.create_review_comment(
                pr_number=int(pr_number),
                commit_id=head_sha,
                path="index.html",
                body=raw_comments[0],
            )
            c2 = self.github_client.create_review_comment(
                pr_number=int(pr_number),
                commit_id=head_sha,
                path="index.html",
                body=raw_comments[1],
            )
            review_receipt = {"ok": True, "mode": "file", "comments": [c1, c2]}
        return review_receipt


__all__ = ["QAAgent"]

