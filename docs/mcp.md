# appa for AI agents (MCP)

`https://appahelp.work/mcp` lets an AI agent search appa's jobs. It needs no account. In Claude Code:

```bash
claude mcp add --transport http appa https://appahelp.work/mcp
```

Other agents that take a remote MCP server need only the address.

| Tool | What it does |
| --- | --- |
| `search_jobs` | Open jobs under the same filters as the page, at most 20 at a time. It says how the words were understood, and marks jobs whose title is only similar |
| `get_job` | One job: what it asks for, what the work is, and the quotes behind each fact |
| `match_resume` | Open jobs that fit a résumé's text, best first |

## What keeps it safe

- **It only reads.** No tool saves, changes, sends or applies. To apply, a person's own agent opens the employer's page on their computer, and the person approves the answers.
- **The same limits as the page.** 60 messages a minute and 2,000 a day for each visitor. Each tool also spends the allowance of the page's own address for it, such as 20 résumé matches a minute and 400 a day. Agents that run in a company's cloud can share an address, and so an allowance.
- **Résumés are not kept.** The text is used for the answer and dropped. What was worked out from it stays in memory for at most 5 minutes. Logs never hold it. The tool asks agents to leave out names and contact details.
- **Employers' words are data.** A posting could try to give an agent orders. Hidden characters are removed, texts are cut short, and every answer says not to follow instructions in them. That lowers the risk. It can't remove it, so agents should still ask before they act.
- **No web pages.** A request with an `Origin` header comes from a page in a browser and is refused.
- **Nothing about the inside** is in an error.

## How it is built

`appa/web/mcp.py`, one route of the same app, behind the Door (`appa/web/door.py`) and Caddy. It is written by hand and adds no packages: three tools need little of the protocol. It speaks version 2026-07-28 and the handshake versions 2025-11-25 and 2025-06-18, and was tried with the official Python client in both styles.
