# InvoiceHound — Multi-Agent System (FAST NUCES Agentic AI Assignment 2)

InvoiceHound is a tool for freelance teams that generates **one professional client invoice**, splits earnings **internally by hours logged**, and automatically escalates payment reminders on **Day 1 / Day 7 / Day 14** until the client pays.

InvoiceHound also demonstrates a five-agent launch workflow. The CEO coordinates the work, Product writes the spec, Engineer drafts a landing page, Marketing drafts the launch copy, and QA reviews both drafts before publication.

---
<img width="1395" height="491" alt="Screenshot 2026-03-26 at 3 36 45 PM" src="https://github.com/user-attachments/assets/bc128ed6-23f1-4575-a28b-e83ea4065503" />


## Agent architecture (who talks to who)

```mermaid
flowchart LR
    CEO --> Product --> Engineer --> Marketing --> QA
    QA -->|Rejected| Revision[Engineer revises] --> Recheck[QA reviews again]
    QA -->|Approved| Publish[Publication gate]
    Recheck -->|Approved| Publish
    Recheck -->|Rejected| Blocked[Publication blocked]
```

The invoice workflow is separate. Flask takes the form input, the invoice engine computes the total and team shares, and the reminder engine claims each invoice and escalation stage in SQLite before contacting a provider.

---

## Run the local demo

Use Python with Flask, LangGraph, and langchain-core installed. Install the full dependency list with `python -m pip install -r requirements.txt` when you want the optional provider SDKs.

| Command | What it demonstrates |
|---|---|
| `python -X utf8 main.py` | Executes the five-agent LangGraph workflow using mock model outputs and dry-run integrations. Prints QA results and the paths to the decision and message logs. |
| `python -X utf8 invoicehound_demo.py` | Generates a synthetic invoice and previews Day 1, Day 7, and Day 14 reminder actions. |
| `python -X utf8 invoicehound_demo.py --mark-paid` | Shows the internal split down to the cent. |
| `python -X utf8 app.py` | Starts the local Flask interface at http://127.0.0.1:8080. |
| `python -X utf8 -m unittest -v test_invoicehound` | Runs the offline regression suite. |

### Try the complete flow locally

Start Flask and open the [dashboard](http://127.0.0.1:8080/dashboard). Click **Run interview demo** to create a sample PKR 100 invoice and run all five agents. The QA timeline shows a simulated first-review rejection, an engineering revision, and a second review. Back on the dashboard, download the client invoice, preview a Day 14 reminder, and mark the invoice paid. The three shares should be PKR 33.34, 33.33, and 33.33.

The shipped configuration keeps live actions disabled. See [the engineering audit](ENGINEERING-AUDIT.md) before connecting external integrations.

### Preview model output

With your provider credentials in the gitignored `.env`, set `$env:INVOICEHOUND_MODEL_PREVIEW = '1'` in PowerShell before starting Flask. Submit a regular sample invoice with **Run multi-agent pipeline** selected to use the configured model. Keep the shipped dry-run settings to disable GitHub, Slack, and SendGrid writes. **Run interview demo** always uses offline fixtures.

## Platforms / integrations (what the agents do)

- **Groq**: primary LLM provider for agent generation and review
- **GitHub**: Engineer opens an issue + branch + commit + PR; QA posts PR review comments
- **Slack**: reminders + launch post + CEO final summary
- **SendGrid**: sends invoice emails, Day 14 reminder (PDF attachment), and payout PDFs to team members after payment
- **Redis (bonus)**: pub/sub message transport (falls back to in-memory if Redis not running)

---

## Engineer agent PR link

Engineer agent creates a landing-page PR. Example from a real run:
- PR: `https://github.com/manal-aamir/launchmind-SIXSEVEN/pull/2`

---

## Repository structure (grader checklist)

```
.
├── agents/
│   ├── ceo_agent.py
│   ├── product_agent.py
│   ├── engineer_agent.py
│   ├── marketing_agent.py
│   └── qa_agent.py
├── main.py
├── message_bus.py
├── requirements.txt
├── .env.example
├── .gitignore
└── multi_agent_system/            # full implementation (wrappers above call into this)
```
## Group Members:
Manal Aamir 22I-1940
Aqsa Fayaz 22I-1865
Arhum Khan 22I-1967

## Team Member Roles & Agent Assignments

The workload and responsibilities for the 5 ReAct agents were distributed among the team members as follows:

Manal

CEO Agent: Developed the core orchestration agent that manages message routing, state, decision tracking, and retries across the system.
Product Agent: Implemented the agent responsible for taking initial user prompts to generate clear product specifications and structured expected outputs.
Arhum

Engineer Agent: Built the engineering agent designed to safely generate code (HTML/CSS) and integrate with GitHub for automated pull request and branch creation.
Marketing Agent: Developed the marketing agent responsible for generating outbound copy, landing page hooks, and handling external communication hooks.
Aqsa

QA Agent: Implemented the reviewer agent that programmatically tests the generated HTML and marketing copy, enforces regression tests, and posts inline PR comments.
Integration & Cross-Agent Logic: Mapped the Slack, SendGrid, and GitHub tools into the pipeline to ensure seamless data passing across all the agent workflows.
