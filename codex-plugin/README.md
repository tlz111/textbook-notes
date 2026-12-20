# 教材精讲 / Textbook notes

Codex plugin for turning a textbook section into a reviewed Word study guide. It reads the PDF section, supplements the omitted derivation steps, adds targeted worked examples at difficult points, creates labeled explanatory figures, and builds a `.docx` with native Word equations.

## Use

Use the `textbook-notes` skill (`$textbook-notes`) in Codex. The skill is in `skills/textbook-notes/SKILL.md`; its Python scripts are in `skills/textbook-notes/scripts/`.

## Requirements

- Python packages: `python-docx`, `pypdf`, `Pillow` (see `requirements.txt`).
- A Python runtime with those packages. Prefer the Codex runtime and follow the built-in `documents` skill or `load_workspace_dependencies`.
- Recommended: the built-in `pdf` and `documents` skills, for rendering scanned pages and for rendering/checking the final DOCX.

## Install

From the parent repository:

```bash
codex plugin marketplace add tlz111/textbook-notes
codex plugin add textbook-notes@textbook-notes
```

From a local checkout, replace the first argument with the repository path.

## License

MIT
