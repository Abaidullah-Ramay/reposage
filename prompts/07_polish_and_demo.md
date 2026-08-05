# Phase 7 — Polish & demo

Read `CLAUDE.md` if you haven't already this session. This is the last
phase — everything works by now, this phase makes it read like a
finished portfolio piece rather than a pile of working code.

## Goal

A complete `README.md` (architecture diagram, setup, testing, demo
walkthrough), a CI workflow, and an MIT license.

## Deliverables

### `.github/workflows/tests.yml`

```yaml
name: Tests

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install dependencies
        run: pip install -r requirements-dev.txt
      - name: Run unit tests
        run: pytest tests/ -v
```

### `LICENSE`

Standard MIT license text, with the copyright line as:

```
Copyright (c) 2026 <ask the user for their name here — do not guess it>
```

### `README.md`

Rewrite the README (created as a stub in Phase 1) to include, in this
order:

1. **Title + one-line CI badge**:
   ```
   [![Tests](https://github.com/<github-username>/reposage/actions/workflows/tests.yml/badge.svg)](https://github.com/<github-username>/reposage/actions/workflows/tests.yml)
   ```
   Ask the user for their GitHub username to fill in `<github-username>`
   — don't guess it.

2. **Description** — agentic RAG assistant that ingests a GitHub repo,
   answers questions, generates onboarding docs, flags tech debt, and
   acts on what it finds via GitHub/Notion MCP. Mention both interfaces:
   CLI (`main.py`) and browser chat UI (`ui/app.py`).

3. **Architecture diagram** (Mermaid — renders natively on GitHub):
   ```mermaid
   flowchart TD
       A[GitHub repo URL] --> B[Clone + chunk<br/>split by function/class]
       B --> C[Embed + index<br/>one Qdrant collection per repo]
       C --> D[RepoSage agent<br/>search, tech debt, docs]
       D --> E[MCP actions<br/>GitHub issues, Notion docs]
       D --> F[CLI chat]
       D --> G[Streamlit chat UI]
   ```

4. **Tech stack table** — same as the one in `CLAUDE.md`'s "Tech stack"
   section.

5. **Setup** (uv-based, macOS):
   ```bash
   git clone https://github.com/<github-username>/reposage.git
   cd reposage
   uv venv reposage --python 3.12
   source reposage/bin/activate
   uv pip install -r requirements.txt
   cp .env.example .env   # then fill in your API keys and tokens
   docker run -p 6333:6333 qdrant/qdrant   # in a separate terminal
   ```

6. **Usage** — both interfaces:
   ```bash
   # CLI
   python main.py --repo https://github.com/<owner>/<repo>

   # Browser UI
   streamlit run ui/app.py
   ```

7. **Testing & evaluation** section:
   ```bash
   uv pip install -r requirements-dev.txt
   pytest tests/ -v                 # deterministic tools, no API keys needed
   python -m eval.run_ragas_eval    # RAG quality, real API calls, has a cost
   ```
   Include the note about the `ragas==0.2.15` / `langchain-community<0.4`
   version pin and why it's there.

8. **Demo** — a short transcript (CLI or UI, whichever the user prefers)
   they can use as a script for a recording:
   ```
   > What does the add_one function do, and where is it defined?
   It's defined in src/sample/simple.py — it takes a number and returns
   that number plus one.

   > Any tech debt I should know about?
   Found 6 items: 3 undocumented functions in noxfile.py, an undocumented
   TestSimple class and test_add_one method, and an undocumented
   add_one function. Want me to file GitHub issues for these?

   > yes, go ahead
   Filed 6 issues in <owner>/<repo>, one per finding.
   ```

9. **License** section linking to `LICENSE`.

Point out to the user: for the best demo, don't just run this against
`pypa/sampleproject` again — that repo is clean, so `find_tech_debt` and
the onboarding doc generator won't have much to show off. Suggest running
it against one of their own smaller, slightly messier repos before
recording anything.

## Validation gate

1. Full clean-room check:
   ```bash
   pytest tests/ -v
   ```
   All tests green.
2. `streamlit run ui/app.py` still works end to end.
3. Read through the rendered `README.md` in VS Code's markdown preview —
   confirm the Mermaid diagram actually renders (VS Code needs a Mermaid
   preview extension, or just trust that GitHub renders it natively) and
   there are no leftover `<placeholder>` values you forgot to ask the
   user about.

## Commit

```bash
git add .
git commit -m "Phase 7: README, architecture diagram, CI, license, demo script"
```

## Project complete

All 7 phases are done. Remaining steps are the user's to do, not yours:
push to GitHub, verify the CI badge goes green on the first push, and
record the demo.
