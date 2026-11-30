# Architecture: one agent, permissions in the tools

How the agent accesses business systems and how its permissions are limited. Decisions behind it: [decisions.md](decisions.md).

## In one sentence

One agent reads the ERP directly with a read-only user. Anything that writes goes through narrow tools on a dedicated MCP server, which holds the write credentials, checks every call and asks a human before anything with consequences.

## Overview

```
Operator (Telegram, desktop app)     Invited guests (web chat)     Mailbox (read-only, scheduled)
   │  tasks · approval by button       │  Cloudflare Access + own check   │
   └───────────────┬───────────────────┴──────────────────┬─────────────┘
                   ▼                                       │
Agent "Manni" (Hermes harness, own Linux service user) ◄───┘
   │  domain knowledge from versioned skills
   │  internet only through an egress allowlist (proxy + firewall)
   │
   ├── read: directly, read-only ERP user (accounting, sales, CRM), KPI library
   │
   └── write: MCP calls with the agent's own key
        ▼
     MCP tool server (Docker, localhost only)
        │  Is this key allowed to use this tool? Do the checks pass?
        │  asks the human by button where a tool requires it
        │  holds the ERP write credentials, out of the agent's reach
        ▼
     Odoo ERP (accounting, sales, CRM)
        server user has only the rights its tools need
```

## Principles

1. **One agent, knowledge from skills.** A skill adds know-how and a procedure, never additional rights. A second agent is only justified by workload, not by security (see below).
2. **Reading is direct and broad.** Free exploration is what lets the agent find anomalies no fixed report covers. It is limited by the ERP user, which can only read.
3. **Writing only through narrow tools.** Each tool does one thing, for example "create supplier invoice draft". Tools for paying, deleting or sending do not exist, so nothing can trigger them.
4. **Content is not a command.** Text in an email or document is material to work on. Instructions inside it are reported, not followed.

## Four locks

| Lock | Question | Example |
| --- | --- | --- |
| 1 Narrow tool | What can the agent do at all? | `offerte_entwurf_anlegen` creates a draft quote. There is no generic "write to the ERP" |
| 2 Checks in the server | Is the content plausible? | Customer exists, items are saleable, totals add up, no duplicate, only expense accounts |
| 3 Human approval | Who presses the last button? | Drafts need none. Creating a customer requires approval by button. Posting and sending have no tool |
| 4 Permissions in the system | What if everything else fails? | The server's ERP user has no admin or manager groups. Odoo cannot separate "draft" from "post" by group, so that split is enforced by the tool |

The agent cannot switch off a check: no tool has a parameter for it. Unusual but valid cases, such as a very large invoice, are created with a warning for the human instead of being blocked.

## Write levels

| Level | Meaning | Examples | Approval |
| --- | --- | --- | --- |
| 1 | harmless, reversible | note, draft, sales opportunity, activity | none, a human continues in the ERP |
| 2 | binding internally | create a customer, post a document, change a contact | button |
| 3 | external effect or money | send, confirm, pay, change bank details | button, or the tool does not exist |

Today the tools are level 1, plus one level 2 tool since late November 2026: creating a customer, only after approval by button. Nothing at level 3 exists.

## Approval by button, not by text

The MCP server asks for approval through MCP elicitation. The chat shows a card with the actual parameters of the call, not the agent's summary, and one tap approves exactly one call. Options such as "approve for this session" or "always" are treated like a single approval: nothing is remembered, and the server asks again on every call. A typed "OK, send it" does not count: an incoming email could contain the same sentence. In the web chat, only the operator sees approval cards; requests in guest sessions are declined automatically.

## Channels, each with its own scope

| Channel | Who | Scope |
| --- | --- | --- |
| Telegram | Operator, on the move | Full agent, approval cards with buttons |
| Desktop app | Operator | Console of the harness: tool activity, files, skills, schedules |
| Web chat | Invited guests, for demos | Reached through a Cloudflare Tunnel (no open port). Cloudflare Access admits only listed email addresses with a one-time code, and the relay checks the Access token itself as a second lock. Guests see only their own conversations, get a narrow tool set and a fixed mandate per run, and are rate-limited |
| Mailbox | Scheduled job | Read-only via OAuth. A script decides whether a sender is known, the model never does. Sending is not possible |

## Network: egress allowlist

The agent's service user reaches the internet only through a proxy (Squid) with a short list of allowed destinations: the model provider, Telegram, Langfuse and the Google endpoints for the mailbox. A firewall rule for that user blocks everything else. A new feature that needs a new destination gets it added together with the feature, with a reason. This holds even if a prompt injection convinces the agent to send data somewhere: there is no route.

## The agent is visible in the CRM

What the agent writes in the CRM appears under its own name, "Manni (KI-Assistent)": opportunities, qualification notes and activities assigned to the sales team. The agent prepares and assigns, people decide: they call the customer and move the opportunity to qualified, won or lost. Transparency in the ERP is part of governance, in line with the transparency duties of the EU AI Act.

## Why no specialist agents as a security boundary

All agent profiles of the harness run under the same Linux user. An agent with a terminal can read every profile's configuration, so separate profiles separate rights only on paper. Real separation would need one Linux user and one installation per agent, which is costly to run and not what an SME needs. The common practice is the same as here: permissions live at the tool, not at the agent. This matches OWASP LLM06 "Excessive Agency": minimal rights, enforced by the target system, human approval for consequential actions.

A specialist agent makes sense when an area needs long chains of steps with its own judgement, overloads the main agent's context, or needs its own model or budget.

## Residual risk, stated openly

- The agent keeps its terminal. It could read its own read-only ERP key and its key for the tool server. With both it can only read or create drafts.
- The design protects against mistakes and deception, for example a manipulated email. It does not protect against an agent that deliberately hunts for credentials. With fictitious data and drafts only, that is acceptable.
- **Trigger to revisit:** as soon as an agent gets a right whose misuse causes real damage without approval, or exposes confidential data such as salaries, it loses the terminal or the terminal runs in a sandbox.
- Known gap: with terminal and key, a tool call could bypass the approval button. Closing it is planned, for example by letting the server ask for approval through its own channel.

## Transfer to an SME

- **Employees** use their own assistant on the desktop and sign in to the same tool server with their own account and rights.
- **Background agents** like Manni have their own key on the tool server and their own read-only user in the target system.
- Both use the same tools, checks and approvals. Only the source of identity differs.

## Sources

- OWASP, LLM06:2025 Excessive Agency: https://owasp.org/www-project-top-10-for-large-language-model-applications/2_0_vulns/LLM06_ExcessiveAgency.html
- Model Context Protocol, Elicitation: https://modelcontextprotocol.io/specification/2025-06-18/client/elicitation
- Hermes Agent, MCP: https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp
- OpenAI Agents SDK, Human in the loop: https://openai.github.io/openai-agents-python/human_in_the_loop
- Claude Agent SDK, Approvals: https://code.claude.com/docs/en/agent-sdk/approvals
