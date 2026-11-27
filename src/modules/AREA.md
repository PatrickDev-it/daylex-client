# Reusable modules

Each folder owns an independently installable package with its own manifest, README and tests (rfc/061). A module
knows nothing of the products that install it: their policy, credentials, identity, language and UI stay in the
consumer's adapter. The server consumes the public API of each.
`agent_providers` sends one prompt to any model provider (Anthropic, OpenAI, Gemini, DeepSeek, any Chat Completions
server) with the caller's credential, or to Claude through the signed-in Claude Code login.
`bounded_planner` turns closed goal codes into a validated schedule and a checked report; the model is the caller's.
`page_ocr` reads one page image into plain text with MiniCPM-OCR 1.0 and PP-DocLayoutV3; its tests need neither.

```check
python -m unittest discover -s agent_providers/tests -t agent_providers
python -m unittest discover -s bounded_planner/tests -t bounded_planner
python -m unittest discover -s page_ocr/tests -t page_ocr
python -m ruff check agent_providers bounded_planner
```
