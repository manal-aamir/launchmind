# InvoiceHound engineering audit

## Verified

- LangGraph runs CEO → Product → Engineer → Marketing → QA. A failed review sends the draft back to Engineer for revision and then through a second QA review. Draft generation and review make no GitHub, Slack, or SendGrid writes.
- Live launch publishing requires a passing review from a configured model. Rejected and mock approvals never call publishing adapters. The older AutoGen demo runs with publication disabled.
- Invoice delivery runs a separate financial QA check on the recipient, total, and payment allocation. The invoice HTML, reminders, and payout statements use line-item totals and reconciled shares. The demo has no automatic tax. Client invoice downloads omit the internal team split.
- The reminder ledger claims each invoice and escalation stage in SQLite before attempting delivery. Retries and concurrent requests share that claim. An uncertain result stays flagged for provider reconciliation, so a timeout never triggers an automatic resend.
- Fourteen tests cover the Flask invoice lifecycle, the one-click demo after restart, QA approval and rejection, malformed review responses, the revision edge, deadline escalation, duplicate and uncertain delivery, and correct totals.

## Live operation

The default commands in the README are safe offline demos. Live publishing was tested with mock adapters. Shared deployment and real billing require sandbox verification, authentication, deployment configuration, and a defined tax policy. Launch publication spans multiple providers. If a step stops after an earlier provider accepts a write, reconcile the external state before rerunning the launch. Keep the reminder SQLite file alongside the invoice data across app restarts.

## Interview walkthrough

Show the offline demo, then explain how LangGraph separates artifact generation, QA, and publishing. Describe the retry trade-off: claiming the action first prevents duplicate messages when a provider accepts a request and the connection times out, but a genuinely unsent message may need manual recovery. Use the rendered total and payout test to show how a financial invariant catches defects a plausible-looking invoice can hide.
