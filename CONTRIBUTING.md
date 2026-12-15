# Contributing to RA6M5 AI Server

Thank you for helping improve `ra6m5-ai-server`!

## Development Setup

```bash
python -m venv .venv
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## Pull Request Guidelines

1. Keep functions focused and add unit tests under `tests/` for any new parsing rule, endpoint, or bridge behavior.
2. Never commit real device UIDs, broker passwords, or `.env` files.
3. Ensure `python -m unittest discover -s tests -v` passes before opening a PR.
