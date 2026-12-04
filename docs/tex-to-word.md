# LaTeX 转 Word 工具与流程

本工具把已有 LaTeX 文稿转换为 `.docx`，不执行翻译、润色或内容改写。
目标是尽可能保留章节、公式、图片、表格、引用和交叉引用。

## 文件位置

- 通用 CLI：`tools/tex_to_word.py`
- Codex/ARIS Skill：`skills/tex-to-word/SKILL.md`
- QA 清单：`skills/tex-to-word/references/qa-checklist.md`

## 依赖

必需：

- Python 3.10+
- Pandoc 3.x

可选：

- Poppler `pdftoppm`：文稿包含 PDF 图片时必需
- `python-docx`：应用基础 Word 页面与字体样式
- Tectonic、XeLaTeX 或 latexmk：预先生成准确的 `.aux`
- LibreOffice：将 DOCX 渲染为 PDF/PNG，执行视觉检查

macOS 示例：

```bash
brew install pandoc poppler tectonic
python3 -m pip install python-docx
```

## 标准流程

### 1. 先编译 LaTeX

转换器从 `.aux` 读取图、表、公式和章节编号。建议先正常编译论文：

```bash
cd path/to/paper
tectonic main.tex --keep-intermediates
```

也可使用 `latexmk`：

```bash
latexmk -xelatex -interaction=nonstopmode main.tex
```

### 2. 转换

英文文稿：

```bash
python tools/tex_to_word.py path/to/main.tex \
  --output path/to/main.docx \
  --language en \
  --strict \
  --report path/to/main-docx-report.json
```

已经是中文的文稿：

```bash
python tools/tex_to_word.py path/to/main.tex \
  --output path/to/main.docx \
  --language zh \
  --strict
```

该参数只影响交叉引用前缀和字体，不会翻译正文。

### 3. 检查审计报告

工具会输出 JSON：

```json
{
  "embedded_media": 25,
  "expected_media": 25,
  "omml_math_nodes": 407,
  "unresolved_commands": {},
  "missing_labels": [],
  "warnings": []
}
```

`--strict` 下，图片、标签或命令残留会令程序以状态码 `2` 退出。

### 4. 渲染检查

使用 Documents skill 的 `render_docx.py` 将 DOCX 渲染为逐页 PNG，然后检查：

- 公式是否完整且可编辑；
- 图片是否清晰、未裁切；
- 表格是否越界；
- 标题、摘要、附录和参考文献是否齐全；
- 中文字体是否乱码。

系统没有 LibreOffice 时，至少执行 ZIP、XML、媒体数和 OMML 结构检查，并在交付时说明未完成视觉 QA。

## 常用参数

| 参数 | 说明 |
|---|---|
| `--output` | 必填，输出 DOCX |
| `--language en/zh` | 交叉引用语言与基础字体 |
| `--aux FILE` | 指定用于解析编号的 `.aux` |
| `--work-dir DIR` | 指定中间文件目录 |
| `--reference-doc FILE` | 使用 Word 模板的样式 |
| `--csl FILE` | 指定 Pandoc 引用样式 |
| `--dpi N` | PDF 图片栅格化分辨率，默认 300 |
| `--toc` | 生成目录；默认不额外添加 |
| `--number-sections` | 由 Pandoc 编号章节；默认不额外编号 |
| `--no-style` | 不执行 python-docx 基础样式处理 |
| `--strict` | 发现结构问题时返回非零状态 |
| `--report FILE` | 保存 JSON 审计报告 |
| `--keep-work` | 保留展开后的 TeX 和转换图片 |

## 工具行为

1. 移除 LaTeX 注释，再递归展开存在的 `\input` 和 `\include`。
2. 从 `.aux` 实体化 `\ref`、`\eqref`、`\cref` 和 `\Cref`。
3. 查找 `\graphicspath` 和相对图片路径。
4. 将 PDF 图片转换为 300 dpi PNG；复制 PNG/JPEG/WebP。
5. 识别多个 `\bibliography` 文件及 biblatex `\addbibresource`。
6. 调用 Pandoc，令支持的数学公式转换为 Word OMML。
7. 检测嵌入媒体、OMML 数量、缺失标签和残留 LaTeX 命令。

## 已知局限

- TikZ、PGFPlots 和 PSTricks 应先在 LaTeX 中导出为 PDF/PNG。
- 复杂自定义宏可能需要在转换前展开或替换。
- `multirow`、跨页复杂表格和出版商专用表格通常需要 Word 中人工复核。
- `multirow` 会被降级为普通单元格并产生警告；严格模式会失败。
- BibTeX `.bst` 与 CSL 并非一一对应；投稿格式要求严格时应通过
  `--csl` 提供期刊样式，并核对全部引用。
- Pandoc 不等同于 TeX 排版引擎，分页和浮动体位置不会与 PDF 完全一致。
- PDF 图片会被栅格化；如需矢量图，可在后处理阶段替换为 Word 支持的 SVG/EMF。
- 没有最新 `.aux` 时，交叉引用可能保留标签名，严格模式会报错。

## 故障排查

### 找不到图片

确认图片路径相对根 `main.tex` 可解析，或在 LaTeX 中设置 `\graphicspath`。
使用 `--keep-work` 查看展开后的 `expanded_for_word.tex`。

### 公式数量为零

先确认源文件使用 Pandoc 支持的标准数学环境。复杂宏应改写为标准 LaTeX 数学语法，或为 Pandoc 提供兼容定义。

### 引用未解析

确保 `.bib` 文件存在，`\bibliography{...}` 路径正确，并由 Pandoc `--citeproc` 处理。对于仅有 `.bbl`、没有 `.bib` 的工程，需要先恢复 BibTeX 数据或单独预处理参考文献。

### Word 打开后版式变化

使用 `--reference-doc template.docx` 固定 Word 样式，并通过 LibreOffice/Word 渲染后逐页检查。
