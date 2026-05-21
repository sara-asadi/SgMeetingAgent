# Meeting agent

Describe a meeting in plain text → LLM extracts details → creates an Outlook event on **mail.systemgroup.net**.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # edit with your keys
```

## Run

```bash
python outlook_meeting_agent.py
python outlook_meeting_agent.py --dry-run "30 min with ali@systemgroup.net tomorrow 14:00"
```

## Config (`.env`)

| Variable       | Purpose                                         |
| -------------- | ----------------------------------------------- |
| `LLM_PROVIDER` | `hooshyar` \| `groq` \|                         |
| `GPT_*`        | Hooshyar                                        |
| `GROQ_*`       | Free Groq API                                   |
| `EXCHANGE_*`   | Mailbox + `EXCHANGE_SSL_VERIFY=false` if needed |

## Project files

- `outlook_meeting_agent.py` — entry point (~60 lines)
- `llm_providers.py` — LLM + parsing
- `exchange.py` — calendar / EWS
