# DOCX QA Checklist

## Structural

- Open the DOCX as a ZIP and confirm `word/document.xml` is readable.
- Confirm embedded media count matches the unique referenced figures.
- Confirm mathematical papers contain OMML nodes (`<m:oMath`).
- Search for unresolved `\input`, `\includegraphics`, `\ref`, `\eqref`,
  `\cref`, `\Cref`, `\cite`, and `\multirow`.
- Confirm the title, abstract, headings, tables, appendices, and references are
  present and ordered correctly.
- Confirm citations are rendered and the bibliography is not duplicated.

## Visual

- Render all pages with the Documents skill.
- Inspect formulas for missing delimiters, subscripts, accents, and matrices.
- Inspect figures for clipping, low resolution, wrong aspect ratio, and caption
  separation.
- Inspect wide tables for overflow and lost merged-cell meaning.
- Check page breaks around headings, figures, tables, and appendices.
- Verify CJK glyphs and Latin mathematical symbols use available fonts.

## Content Preservation

- Do not translate, summarize, paraphrase, or "improve" prose.
- Do not change numbers, units, equation notation, method names, or references.
- Record unsupported constructs instead of silently deleting them.
