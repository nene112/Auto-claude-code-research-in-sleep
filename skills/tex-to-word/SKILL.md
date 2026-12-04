---
name: tex-to-word
description: Convert an existing LaTeX paper or report to Microsoft Word DOCX without translating, paraphrasing, or changing its technical content. Use when the user asks for tex-to-word, LaTeX-to-DOCX, TeX 转 Word, formula-preserving Word conversion, or conversion that must retain figures, tables, citations, and cross-references.
---

# LaTeX To Word

Convert the source with the repository tool:

```bash
python tools/tex_to_word.py path/to/main.tex \
  --output path/to/paper.docx \
  --language en \
  --strict \
  --report path/to/conversion-report.json
```

Use `--language zh` only to format reference prefixes and East Asian fonts for
an already-Chinese source. Never translate or rewrite text.

## Workflow

1. Locate the root `.tex`, figures, bibliography, and compiled `.aux`.
2. Compile LaTeX first when `.aux` is absent or stale. Use the `paper-compile`
   skill when compilation requires diagnosis.
3. Run `tools/tex_to_word.py`. Prefer a writable output and work directory.
4. Read the JSON audit. Require:
   - embedded media equals expected media;
   - no unresolved LaTeX commands;
   - no missing labels or images;
   - a plausible nonzero OMML count when the source contains mathematics.
5. Render the DOCX and inspect every page using the Documents skill. If
   LibreOffice is unavailable, perform structural QA and disclose that visual
   render QA was not completed.
6. Deliver only the final DOCX unless the user requests the report or
   intermediates.

## Conversion Rules

- Preserve wording, section order, equations, numerical values, captions, and
  citation meaning.
- Convert PDF figures to 300 dpi PNG because Word does not reliably embed PDF.
- Use Pandoc's native DOCX writer so supported equations become editable OMML.
- Resolve `\ref`, `\eqref`, `\cref`, and `\Cref` from the compiled `.aux`.
- Use `--reference-doc` when the user provides a Word template.
- Add `--toc` or `--number-sections` only when the source or user requests them.
- Supply `--csl` when citation style must match a journal and citeproc is used.
- Treat custom environments, TikZ/PGFPlots, complex `multirow` tables, and
  publisher-specific macros as manual-review items.

Read [references/qa-checklist.md](references/qa-checklist.md) before final
delivery. For installation, command options, limitations, and troubleshooting,
read the repository guide at `docs/tex-to-word.md`.
