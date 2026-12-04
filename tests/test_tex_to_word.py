from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/tex_to_word.py"
SPEC = importlib.util.spec_from_file_location("tex_to_word", TOOL)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class TexToWordTests(unittest.TestCase):
    def test_expand_inputs_and_references(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "section.tex").write_text(
                r"See \cref{fig:test} and Eq. \eqref{eq:test}.",
                encoding="utf-8",
            )
            (root / "main.tex").write_text(
                r"\input{section}", encoding="utf-8"
            )
            expanded = MODULE.expand_inputs(root / "main.tex")
            converted, missing = MODULE.materialize_references(
                expanded,
                {"fig:test": "2", "eq:test": "4"},
                "en",
            )
            self.assertIn("figure 2", converted)
            self.assertIn("(4)", converted)
            self.assertEqual(missing, [])

    def test_commented_input_is_not_expanded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "draft.tex").write_text("SECRET", encoding="utf-8")
            (root / "main.tex").write_text(
                "% \\\\input{draft}\nVisible", encoding="utf-8"
            )
            self.assertEqual(MODULE.expand_inputs(root / "main.tex"), "\nVisible")

    @unittest.skipUnless(
        shutil.which("pandoc"), "Pandoc is required for integration test"
    )
    def test_minimal_docx_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            main = root / "main.tex"
            output = root / "out.docx"
            report = root / "report.json"
            main.write_text(
                r"""
\documentclass{article}
\begin{document}
\section{Test}
Inline math $x^2+y^2=z^2$.
\begin{equation}
E=mc^2
\end{equation}
\end{document}
""".strip(),
                encoding="utf-8",
            )
            command = [
                str(TOOL),
                str(main),
                "--output",
                str(output),
                "--report",
                str(report),
                "--no-style",
            ]
            completed = subprocess.run(
                command, check=False, capture_output=True, text=True
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue(output.exists())
            with zipfile.ZipFile(output) as archive:
                document = archive.read("word/document.xml")
            self.assertIn(b"<m:oMath", document)
            self.assertTrue(report.exists())


if __name__ == "__main__":
    unittest.main()
