## What this changes

<!-- One or two sentences. -->

## Checklist

- [ ] `.venv/bin/pytest` passes.
- [ ] Nothing connects to the internet during processing (the only exception is the one-time
      model download by rembg).
- [ ] No real photos added to the repository (synthetic images only).
- [ ] New user-facing messages go through `Texte(...)`, with French and English in `textes.py`.
- [ ] A change users will notice has a line in `CHANGELOG.md`.

## Sensitive files

Changes to these files are reviewed line by line, whoever proposes them. Tick the ones this pull
request touches and say why:

- [ ] `AGENTS.md` or `CLAUDE.md`: instructions read by AI coding assistants working on the project
- [ ] `installer.command` or `src/resell_studio/interface/application.py`: code run on the
      user's Mac at install or launch
- [ ] `pyproject.toml` dependencies: code downloaded from the internet at install
- [ ] `.github/`: automation that runs on GitHub
