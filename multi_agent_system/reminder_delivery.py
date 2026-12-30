"""Persistent claims for outbound reminders."""

import sqlite3
from contextlib import closing
from pathlib import Path


class ReminderDelivery:
    def __init__(self, path: Path):
        self.path = path

    def send_once(self, invoice_id, stage, send):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("""
                    CREATE TABLE IF NOT EXISTS reminder_delivery (
                        invoice_id TEXT NOT NULL,
                        stage TEXT NOT NULL,
                        status TEXT NOT NULL,
                        PRIMARY KEY (invoice_id, stage)
                    )
                """)
                claim = db.execute(
                    "INSERT OR IGNORE INTO reminder_delivery VALUES (?, ?, 'needs_review')",
                    (invoice_id, stage),
                )
                if claim.rowcount == 0:
                    status, = db.execute(
                        "SELECT status FROM reminder_delivery WHERE invoice_id = ? AND stage = ?",
                        (invoice_id, stage),
                    ).fetchone()
                    return {"ok": False, "status": status, "duplicate": True}

            # The claim commits before the call. A crash or timeout can mean
            # the provider accepted the message, so never resend automatically.
            try:
                receipt = send()
            except Exception:
                return {"ok": False, "status": "needs_review"}
            status = "accepted" if receipt.get("ok") in (True, "True") else "needs_review"
            with db:
                db.execute(
                    "UPDATE reminder_delivery SET status = ? WHERE invoice_id = ? AND stage = ?",
                    (status, invoice_id, stage),
                )
            return {**receipt, "status": status}
