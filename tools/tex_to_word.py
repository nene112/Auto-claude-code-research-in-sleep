#!/usr/bin/env python3
"""Convert a LaTeX paper to DOCX without translating or rewriting its text."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path


IMAGE_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".webp")
LEFTOVER_COMMANDS = (
    "includegraphics",
    "\\ref",
    "\\eqref",
    "\\cref",
    "\\Cref",
    "\\cite",
    "\\input",
    "\\include",
    "\\multirow",
)


@dataclass
class AuditReport:
    output: str
    embedded_media: int
    expected_media: int
    omml_math_nodes: int
    unresolved_commands: dict[str, int]
    missing_labels: list[str]
    warnings: list[str]


def run(command: list[str], cwd: Path | None = None) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def require_program(name_or_path: str) -> str:
    path = shutil.which(name_or_path) if "/" not in name_or_path else name_or_path
    if not path or not Path(path).exists():
        raise RuntimeError(f"Required program not found: {name_or_path}")
    return path


def strip_tex_comments(text: str) -> str:
    cleaned: list[str] = []
    for line in text.splitlines():
        cut = len(line)
        for index, char in enumerate(line):
            if char != "%":
                continue
            slashes = 0
            cursor = index - 1
            while cursor >= 0 and line[cursor] == "\\":
                slashes += 1
                cursor -= 1
            if slashes % 2 == 0:
                cut = index
                break
        cleaned.append(line[:cut])
    return "\n".join(cleaned)


def expand_inputs(path: Path, seen: set[Path] | None = None) -> str:
    seen = seen or set()
    path = path.resolve()
    if path in seen:
        raise RuntimeError(f"Recursive LaTeX input detected: {path}")
    seen.add(path)
    text = strip_tex_comments(path.read_text(encoding="utf-8"))

    pattern = re.compile(r"\\(?:input|include)\{([^}]+)\}")

    def replace(match: re.Match[str]) -> str:
        child = path.parent / match.group(1)
        if child.suffix != ".tex":
            child = child.with_suffix(".tex")
        if not child.exists():
            return match.group(0)
        return "\n" + expand_inputs(child, seen.copy()) + "\n"

    return pattern.sub(replace, text)


def parse_labels(aux_path: Path | None) -> dict[str, str]:
    if not aux_path or not aux_path.exists():
        return {}
    labels: dict[str, str] = {}
    pattern = re.compile(r"\\newlabel\{([^}@]+)\}\{\{([^{}]+)\}")
    for line in aux_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        match = pattern.search(line)
        if match:
            labels[match.group(1)] = match.group(2)
    return labels


def join_values(values: list[str], language: str) -> str:
    if language == "zh":
        return "、".join(values)
    if len(values) == 1:
        return values[0]
    if len(values) == 2:
        return f"{values[0]} and {values[1]}"
    return ", ".join(values[:-1]) + f", and {values[-1]}"


def reference_name(label: str, command: str, language: str) -> tuple[str, str]:
    prefix = label.split(":", 1)[0]
    if language == "zh":
        names = {
            "fig": ("图", ""),
            "tab": ("表", ""),
            "eq": ("式", ""),
            "sec": ("第", "节"),
            "app": ("附录", ""),
        }
        return names.get(prefix, ("", ""))
    names = {
        "fig": "Figure",
        "tab": "Table",
        "eq": "Equation",
        "sec": "Section",
        "app": "Appendix",
    }
    name = names.get(prefix, "")
    if command == "cref":
        name = name.lower()
    return name, ""


def materialize_references(
    text: str, labels: dict[str, str], language: str
) -> tuple[str, list[str]]:
    missing: set[str] = set()

    def value(key: str) -> str:
        if key not in labels:
            missing.add(key)
        return labels.get(key, key)

    def replace_cref(match: re.Match[str]) -> str:
        command, raw = match.group(1), match.group(2)
        keys = [item.strip() for item in raw.split(",")]
        prefixes = [key.split(":", 1)[0] for key in keys]
        if len(set(prefixes)) > 1:
            rendered = []
            for key in keys:
                prefix, suffix = reference_name(key, command, language)
                separator = " " if language == "en" and prefix else ""
                rendered.append(f"{prefix}{separator}{value(key)}{suffix}")
            return join_values(rendered, language)
        prefix, suffix = reference_name(keys[0], command, language)
        separator = " " if language == "en" and prefix else ""
        return (
            f"{prefix}{separator}"
            f"{join_values([value(key) for key in keys], language)}{suffix}"
        )

    text = re.sub(r"\\(Cref|cref)\{([^}]+)\}", replace_cref, text)
    text = re.sub(
        r"\\eqref\{([^}]+)\}",
        lambda match: f"({value(match.group(1))})",
        text,
    )
    text = re.sub(
        r"\\ref\{([^}]+)\}",
        lambda match: value(match.group(1)),
        text,
    )
    return text, sorted(missing)


def parse_graphic_paths(text: str, source_dir: Path) -> list[Path]:
    paths = [source_dir]
    for raw in re.findall(r"\\graphicspath\{((?:\{[^}]+\})+)\}", text):
        for item in re.findall(r"\{([^}]+)\}", raw):
            paths.append((source_dir / item).resolve())
    return paths


def resolve_image(raw: str, search_paths: list[Path]) -> Path | None:
    candidate = Path(raw)
    names = [candidate] if candidate.suffix else [
        candidate.with_suffix(ext) for ext in IMAGE_EXTENSIONS
    ]
    for base in search_paths:
        for name in names:
            path = name if name.is_absolute() else base / name
            if path.exists():
                return path.resolve()
    return None


def convert_images(
    text: str,
    source_dir: Path,
    work_dir: Path,
    pdftoppm: str,
    dpi: int,
) -> tuple[str, int, list[str]]:
    output_dir = work_dir / "media"
    output_dir.mkdir(parents=True, exist_ok=True)
    search_paths = parse_graphic_paths(text, source_dir)
    missing: list[str] = []
    converted: dict[Path, Path] = {}

    pattern = re.compile(r"(\\includegraphics(?:\[[^\]]*\])?)\{([^}]+)\}")

    def replace(match: re.Match[str]) -> str:
        command, raw = match.group(1), match.group(2)
        source = resolve_image(raw, search_paths)
        if not source:
            missing.append(raw)
            return match.group(0)
        if source not in converted:
            stem = f"{len(converted) + 1:03d}_{source.stem}"
            if source.suffix.lower() == ".pdf":
                if not pdftoppm:
                    raise RuntimeError(
                        "pdftoppm is required because the paper contains PDF figures"
                    )
                target = output_dir / f"{stem}.png"
                run(
                    [
                        pdftoppm,
                        "-png",
                        "-r",
                        str(dpi),
                        "-singlefile",
                        str(source),
                        str(target.with_suffix("")),
                    ]
                )
            else:
                target = output_dir / f"{stem}{source.suffix.lower()}"
                shutil.copy2(source, target)
            converted[source] = target
        relative = converted[source].relative_to(work_dir).as_posix()
        return f"{command}{{{relative}}}"

    return pattern.sub(replace, text), len(converted), missing


def find_bibliographies(text: str, source_dir: Path) -> list[Path]:
    names: list[str] = []
    for raw in re.findall(r"\\bibliography\{([^}]+)\}", text):
        names.extend(item.strip() for item in raw.split(","))
    names.extend(re.findall(r"\\addbibresource(?:\[[^\]]*\])?\{([^}]+)\}", text))
    paths: list[Path] = []
    for name in names:
        path = source_dir / name
        if path.suffix != ".bib":
            path = path.with_suffix(".bib")
        if path.exists() and path.resolve() not in paths:
            paths.append(path.resolve())
    return paths


def prepare_latex(
    main_tex: Path,
    work_dir: Path,
    language: str,
    aux_path: Path | None,
    pdftoppm: str,
    dpi: int,
) -> tuple[Path, int, list[str], list[Path], list[str], list[str]]:
    text = expand_inputs(main_tex)
    warnings: list[str] = []
    text, missing_labels = materialize_references(
        text, parse_labels(aux_path), language
    )
    text, image_count, missing_images = convert_images(
        text, main_tex.parent, work_dir, pdftoppm, dpi
    )
    bibliographies = find_bibliographies(text, main_tex.parent)
    text = re.sub(r"\\bibliographystyle\{[^}]+\}", "", text)
    if bibliographies:
        text = re.sub(r"\\bibliography\{[^}]+\}", "", text)
        text = re.sub(
            r"\\addbibresource(?:\[[^\]]*\])?\{[^}]+\}", "", text
        )
        text = text.replace("\\printbibliography", "")
    if "\\multirow" in text:
        warnings.append(
            "multirow cells were flattened; verify row-span meaning manually"
        )
    text = re.sub(
        r"\\multirow\{[^}]+\}\{[^}]+\}\{([^{}]*)\}",
        r"\1",
        text,
    )
    for command in ("\\listoffigures", "\\listoftables"):
        if command in text:
            warnings.append(
                f"{command} is not reliably preserved by Pandoc"
            )
    text = text.replace("\\linenumbers", "")
    prepared = work_dir / "expanded_for_word.tex"
    prepared.write_text(text, encoding="utf-8")
    return (
        prepared,
        image_count,
        missing_labels,
        bibliographies,
        missing_images,
        warnings,
    )


def style_docx(path: Path, language: str) -> None:
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt
    except ImportError:
        return

    document = Document(path)
    for section in document.sections:
        section.top_margin = Cm(2.54)
        section.bottom_margin = Cm(2.54)
        section.left_margin = Cm(2.54)
        section.right_margin = Cm(2.54)

    east_asia = "宋体" if language == "zh" else "Times New Roman"
    for name in ("Normal", "Body Text", "First Paragraph"):
        if name not in document.styles:
            continue
        style = document.styles[name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(10.5)
        style._element.get_or_add_rPr().get_or_add_rFonts().set(
            qn("w:eastAsia"), east_asia
        )
    for table in document.tables:
        table.autofit = True
    document.save(path)


def audit_docx(
    output: Path,
    expected_media: int,
    missing_labels: list[str],
    warnings: list[str],
) -> AuditReport:
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        document = archive.read("word/document.xml").decode("utf-8")
    media = [name for name in names if name.startswith("word/media/")]
    leftovers = {
        command: document.count(command)
        for command in LEFTOVER_COMMANDS
        if document.count(command)
    }
    return AuditReport(
        output=str(output),
        embedded_media=len(media),
        expected_media=expected_media,
        omml_math_nodes=document.count("<m:oMath"),
        unresolved_commands=leftovers,
        missing_labels=missing_labels,
        warnings=warnings,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert LaTeX to DOCX without translating the source text."
    )
    parser.add_argument("main_tex", type=Path, help="Root LaTeX file")
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--aux", type=Path, help="Compiled .aux for references")
    parser.add_argument("--language", choices=("en", "zh"), default="en")
    parser.add_argument("--pandoc", default="pandoc")
    parser.add_argument("--pdftoppm", default="pdftoppm")
    parser.add_argument("--reference-doc", type=Path)
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--toc", action="store_true")
    parser.add_argument("--number-sections", action="store_true")
    parser.add_argument("--csl", type=Path, help="Pandoc CSL citation style")
    parser.add_argument("--no-style", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--report", type=Path, help="Write JSON audit report")
    parser.add_argument("--keep-work", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    main_tex = args.main_tex.resolve()
    output = args.output.resolve()
    if not main_tex.exists():
        raise FileNotFoundError(main_tex)
    pandoc = require_program(args.pandoc)
    pdftoppm = (
        shutil.which(args.pdftoppm)
        if "/" not in args.pdftoppm
        else args.pdftoppm
        if Path(args.pdftoppm).exists()
        else ""
    )
    aux = args.aux.resolve() if args.aux else main_tex.with_suffix(".aux")

    temporary = None
    if args.work_dir:
        work_dir = args.work_dir.resolve()
        work_dir.mkdir(parents=True, exist_ok=True)
    else:
        temporary = tempfile.TemporaryDirectory(prefix="tex-to-word-")
        work_dir = Path(temporary.name)

    (
        prepared,
        expected_media,
        missing_labels,
        bibliographies,
        missing_images,
        preparation_warnings,
    ) = prepare_latex(
        main_tex, work_dir, args.language, aux, pdftoppm, args.dpi
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        pandoc,
        str(prepared),
        "--from=latex",
        "--to=docx",
        "--standalone",
        f"--resource-path={work_dir}:{main_tex.parent}",
        f"--output={output}",
    ]
    if args.toc:
        command.append("--toc")
    if args.number_sections:
        command.append("--number-sections")
    if bibliographies:
        command.append("--citeproc")
        for bibliography in bibliographies:
            command.append(f"--bibliography={bibliography}")
    if args.csl:
        command.append(f"--csl={args.csl.resolve()}")
    if args.reference_doc:
        command.append(f"--reference-doc={args.reference_doc.resolve()}")
    run(command, cwd=work_dir)
    if not args.no_style and not args.reference_doc:
        style_docx(output, args.language)

    warnings = preparation_warnings + [
        f"Missing image: {item}" for item in missing_images
    ]
    report = audit_docx(output, expected_media, missing_labels, warnings)
    report_text = json.dumps(asdict(report), ensure_ascii=False, indent=2)
    print(report_text)
    if args.report:
        report_path = args.report.resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report_text + "\n", encoding="utf-8")

    failed = (
        report.embedded_media != report.expected_media
        or bool(report.unresolved_commands)
        or bool(report.missing_labels)
        or bool(report.warnings)
    )
    if args.keep_work and temporary:
        saved = output.parent / f"{output.stem}_work"
        if saved.exists():
            shutil.rmtree(saved)
        shutil.copytree(work_dir, saved)
    if temporary:
        temporary.cleanup()
    return 2 if args.strict and failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"tex-to-word: {error}", file=sys.stderr)
        sys.exit(1)
