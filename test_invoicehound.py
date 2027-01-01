import contextlib
from concurrent.futures import ThreadPoolExecutor
import io
import sys
import tempfile
import time
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

import main
from agents.ceo_agent import CEOAgent
from agents.qa_agent import QAAgent
from multi_agent_system.groq_client import GroqClient
from multi_agent_system.reminder_delivery import ReminderDelivery
from multi_agent_system.invoice_engine import InvoiceEngine, LineItem, TeamMember
from multi_agent_system.reminder_engine import ReminderEngine


def sample_invoice(hours=(1, 1, 1)):
    return InvoiceEngine().create_invoice(
        "Demo", "Test client", "client@example.test",
        [TeamMember(str(i), f"member{i}@example.test", h) for i, h in enumerate(hours)],
        [LineItem("Work", 1, 100)],
    )


class InvoiceRegressionTests(unittest.TestCase):
    def test_invalid_qa_response_cannot_approve_a_launch(self):
        provider = Mock(model="test")
        provider.review_copy.return_value = {"verdict": "pass", "issues": []}
        qa = QAAgent(provider, Mock())
        for response in (
            None,
            {"verdict": "pass"},
            {"verdict": "pass", "issues": None},
            {"verdict": "pass", "issues": ""},
            {"verdict": "fail", "issues": []},
        ):
            with self.subTest(response=response):
                provider.review_html.return_value = response
                passed, _, issues, _ = qa.run({"engineer": {"html": "<h1>Demo</h1>"}})
                self.assertFalse(passed)
                self.assertTrue(issues)

    def test_split_preserves_every_cent(self):
        splits = sample_invoice().payment_splits
        amounts = [Decimal(str(item["amount"])) for item in splits.values()]
        self.assertEqual(amounts, [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")])
        self.assertEqual(sum(amounts), Decimal("100.00"))

    def test_non_finite_hours_rejected(self):
        with self.assertRaisesRegex(ValueError, "finite"):
            sample_invoice((1, float("nan")))

    def test_day_14_uses_invoice_recipient_and_skips_paid_invoice(self):
        email = Mock()
        email.send_email.return_value = {"ok": "True"}
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        ledger = ReminderDelivery(Path(directory.name) / "reminders.sqlite3")
        engine = ReminderEngine(Mock(), email, "", dry_run=False, delivery=ledger)
        invoice = sample_invoice()
        with patch("multi_agent_system.reminder_engine._WEASYPRINT_OK", False):
            engine.check_and_send(invoice, 14)
            self.assertEqual(email.send_email.call_args.kwargs["to_email"], invoice.client_email)
            retry = ReminderEngine(Mock(), email, "", dry_run=False, delivery=ledger)
            self.assertTrue(retry.check_and_send(invoice, 15)["receipts"]["email"]["duplicate"])
            invoice.paid = True
            self.assertEqual(engine.check_and_send(invoice, 14)["action_taken"], "none_paid")
            email.send_email.assert_called_once()

    def test_offline_graph_runs_engineer_revision_and_second_qa(self):
        qa_steps = [
            (False, "Broken first draft", ["Missing requirement"], {}),
            (True, "Approved after revision", [], {}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = io.StringIO()
            with (
                patch.object(sys, "argv", ["main.py"]),
                patch.object(main, "__file__", str(Path(directory) / "main.py")),
                patch.object(QAAgent, "run", side_effect=qa_steps) as review,
                contextlib.redirect_stdout(output),
            ):
                main.main()
            self.assertEqual(review.call_count, 2)
            self.assertIn("QA passed   : True", output.getvalue())

    def test_delivery_claim_survives_concurrent_attempts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reminders.sqlite3"
            send = Mock(return_value={"ok": True})
            with ThreadPoolExecutor(max_workers=8) as pool:
                receipts = list(pool.map(
                    lambda _: ReminderDelivery(path).send_once("INV-1", "day_7", send), range(8)
                ))
            self.assertEqual(sum(not r.get("duplicate") for r in receipts), 1)
            send.assert_called_once()

    def test_ambiguous_timeout_is_not_resent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reminders.sqlite3"
            send = Mock(side_effect=TimeoutError)
            self.assertEqual(ReminderDelivery(path).send_once("INV-1", "day_7", send)["status"], "needs_review")
            self.assertTrue(ReminderDelivery(path).send_once("INV-1", "day_7", send)["duplicate"])
            send.assert_called_once()

    def test_rendered_amounts_match_the_invoice_and_payout(self):
        invoice = sample_invoice()
        engine = InvoiceEngine()
        self.assertIn("PKR 100.00", engine.generate_html(invoice))
        self.assertNotIn("110.00", engine.generate_html(invoice))
        self.assertIn("PKR 33.34", engine.generate_member_invoice_html(invoice, "0"))
        engine.approve_delivery(invoice)
        invoice.payment_splits["0"]["amount"] = 500
        with self.assertRaisesRegex(ValueError, "reconcile"):
            engine.approve_delivery(invoice)

    def test_live_adapters_wait_for_real_approval(self):
        for outcome in ("failed", "mock", "approved"):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as directory:
                groq = GroqClient("")
                verdict = {"verdict": "fail" if outcome == "failed" else "pass", "issues": []}
                if outcome == "mock":
                    verdict["_mock_review"] = True
                github, slack, email = Mock(), Mock(), Mock()
                github.repo = "demo/portfolio"
                github.create_pr.return_value = {"number": 1, "html_url": "https://example.test/pr/1"}
                github.create_issue.return_value = {"html_url": "https://example.test/issue/1"}
                github.get_pr.return_value = {"head": {"sha": "fixture"}}
                email.send_email.return_value = {"ok": "True"}
                slack.post_block_message.return_value = {"ok": True}
                slack.post_message.return_value = {"ok": True}
                review_started = Mock()

                def review(*args):
                    self.assertFalse(github.mock_calls or email.mock_calls or slack.mock_calls)
                    review_started()
                    return verdict

                ceo = CEOAgent(groq, slack, github, email, "summary", "launches",
                               Path(directory), dry_run_actions=False)
                # A provider configured with controlled outputs; no network.
                with (patch.object(groq, "enabled", True),
                      patch.object(groq, "review_html", side_effect=review),
                      patch.object(groq, "review_copy", side_effect=review),
                      contextlib.redirect_stdout(io.StringIO())):
                    result = ceo.run("Synthetic InvoiceHound demo", dry_run=False)
                self.assertGreaterEqual(review_started.call_count, 2)
                if outcome == "approved":
                    self.assertEqual(result["publication"]["status"], "submitted")
                    github.create_pr.assert_called_once()
                    email.send_email.assert_called_once()
                    slack.post_block_message.assert_called_once()
                else:
                    self.assertEqual(result["publication"]["status"], "blocked")
                    self.assertFalse(github.mock_calls or email.mock_calls or slack.mock_calls)

    def test_web_flow_create_preview_remind_and_mark_paid(self):
        import app as web

        with tempfile.TemporaryDirectory() as directory:
            store = Path(directory)
            with patch.object(web, "STORE_DIR", store):
                client = web.app.test_client()
                created = client.post("/submit", data={
                    "project_name": "Portfolio demo", "client_name": "Example Client",
                    "client_email": "client@example.test", "item_desc[]": "Design",
                    "item_qty[]": "2", "item_price[]": "50", "member_name[]": "Demo Member",
                    "member_role[]": "Designer", "member_email[]": "member@example.test",
                    "member_hours[]": "2",
                })
                self.assertEqual(created.status_code, 302)
                invoice_id, = [path.stem for path in store.glob("INV-*.json")]
                invoice = client.get(f"/download/{invoice_id}/full")
                self.assertIn(b"PKR 100.00", invoice.data)
                self.assertNotIn(b"Demo Member", invoice.data)
                self.assertEqual(client.post(f"/remind/{invoice_id}/14").status_code, 302)
                self.assertEqual(client.post(f"/paid/{invoice_id}").status_code, 302)
                self.assertTrue(web._load(invoice_id)["paid"])
                self.assertEqual(web._load(invoice_id)["payment_splits"]["Demo Member"]["amount"], 100)
                self.assertEqual(client.post(f"/remind/{invoice_id}/14").status_code, 302)
                self.assertIn("none_paid", web._load(invoice_id)["reminder_receipts"])

    def test_dashboard_demo_shows_qa_recovery_and_survives_restart(self):
        import app as web

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                patch.object(web, "STORE_DIR", root),
                patch.object(web, "PROJECT_ROOT", root),
                patch.object(web, "_pipeline_states", {}),
                patch.object(web, "execute_actions", False),
            ):
                client = web.app.test_client()
                self.assertIn(b"Run interview demo", client.get("/dashboard").data)
                created = client.post("/demo")
                self.assertEqual(created.status_code, 302)
                invoice_id = created.location.rsplit("/", 1)[-1]
                deadline = time.monotonic() + 10
                while not web._pipeline_states[invoice_id].get("done") and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(web._pipeline_states[invoice_id].get("done"))
                web._pipeline_states.clear()
                result = client.get(created.location)
                self.assertEqual(result.status_code, 200)
                self.assertIn(b"rejected the first draft", result.data)
                self.assertIn(b"Publication simulated (dry run)", result.data)
                self.assertIn(b"View agent run", client.get("/dashboard").data)

    def test_payout_notification_is_deduplicated_across_engine_restarts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "deliveries.sqlite3"
            slack = Mock()
            slack.post_block_message.return_value = {"ok": True}
            invoice = sample_invoice()
            first = ReminderEngine(slack, Mock(), "team", dry_run=False, delivery=ReminderDelivery(path))
            second = ReminderEngine(slack, Mock(), "team", dry_run=False, delivery=ReminderDelivery(path))
            self.assertEqual(first.distribute_payment(invoice)["slack_receipt"]["status"], "accepted")
            self.assertTrue(second.distribute_payment(invoice)["slack_receipt"]["duplicate"])
            slack.post_block_message.assert_called_once()

    def test_invoice_labels_render_as_literal_text(self):
        invoice = sample_invoice()
        invoice.client_name = "A & B <Studio>"
        invoice.line_items[0].description = "Design <Draft>"
        html = InvoiceEngine().generate_html(invoice)
        self.assertIn("A &amp; B &lt;Studio&gt;", html)
        self.assertIn("Design &lt;Draft&gt;", html)
        self.assertNotIn("<Studio>", html)

    def test_failed_save_preserves_previous_invoice(self):
        import app as web

        with tempfile.TemporaryDirectory() as directory:
            store = Path(directory)
            with patch.object(web, "STORE_DIR", store):
                web._save({"invoice_id": "INV-1", "paid": False})
                with self.assertRaises(TypeError):
                    web._save({"invoice_id": "INV-1", "paid": object()})
                self.assertFalse(web._load("INV-1")["paid"])
                self.assertEqual(list(store.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
