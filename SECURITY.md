# Security Policy

## Supported Versions

Only the latest release on the `main` branch receives security updates.

| Branch / Version | Supported |
|-----------------|-----------|
| `main` (latest) | Yes |
| Older commits | No |

## Reporting a Vulnerability

**Contact:** rponnt4dev@gmail.com

Please include:
- A clear description of the vulnerability
- Steps to reproduce
- Potential impact assessment

**Response timeline:** We aim to acknowledge reports within 48 hours and provide a fix or
workaround within 90 days of validation.

**Disclosure:** We follow responsible disclosure. Please do not publicly disclose until a fix
is available, or 90 days have passed since the initial report, whichever comes first.

## Sensitive Files

The following files contain credentials and must never be committed to the repository:

- `.env` — all secrets (DB, Redis, Telegram, Anthropic API key)
- `~/.openclaw/openclaw.json` — generated at deploy-time with Telegram token injected
- `~/.openclaw/cache/*.parquet` — OHLCV data cache (not sensitive, but large — in .gitignore)

The repository contains `.env.example` with placeholder values only. Never fill in real
credentials to `.env.example`.

## Pre-commit Hooks

This project uses [pre-commit](https://pre-commit.com/) with:
- `ruff` — Python linting and formatting
- `detect-secrets` — prevents accidental secret commits

To install: `pip install pre-commit && pre-commit install`
