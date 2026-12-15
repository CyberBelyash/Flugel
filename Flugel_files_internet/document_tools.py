"""Markdown-backed document tools shared by both model providers."""
from __future__ import annotations

import ast
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Literal

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
MAX_TEXT = 500_000
MAX_FILE = 32 * 1024 * 1024


class DocumentRequest(BaseModel):
    operation: Literal["create", "read", "update", "delete", "confirm"]
    path: str = Field(description="Путь к .pdf или .docx внутри workspace")
    markdown: str | None = Field(default=None, max_length=MAX_TEXT, description="Полный Markdown с формулами $...$ и таблицами")
    find: str | None = Field(default=None, description="Точный фрагмент исходного Markdown для замены")
    replace: str | None = Field(default=None, description="Новый Markdown вместо find")
    replace_all: bool = False
    overwrite: bool = Field(default=False, description="Разрешить перезапись при create")
    confirmation_token: str | None = None


class FormulaRequest(BaseModel):
    latex: str = Field(min_length=1, max_length=4000, description="LaTeX формула без символов $")
    display: bool = False


class TableRequest(BaseModel):
    headers: list[str] = Field(min_length=1, max_length=30)
    rows: list[list[str]] = Field(max_length=1000)
    alignment: list[Literal["left", "center", "right"]] | None = None


class ScheduleRequest(BaseModel):
    path: str = Field(description="Новый .pdf или .docx в workspace")
    tasks: list[int] = Field(min_length=1, max_length=50)
    processors: int = Field(ge=1, le=16)
    iterations: int = Field(default=100, ge=1, le=500)
    generations: int = Field(default=30, ge=1, le=200)
    seed: int = 42
    overwrite: bool = False


DOCUMENT_TOOL_SPECS = {
    "document_crud": (DocumentRequest, "Создаёт, читает, обновляет и удаляет PDF/DOCX через Markdown. Для update передай полный markdown или точные find и replace. Удаление требует confirm с токеном."),
    "document_formula": (FormulaRequest, "Создаёт Markdown-фрагмент математической формулы LaTeX для вставки в документ."),
    "document_table": (TableRequest, "Создаёт Markdown-таблицу из заголовков и строк для вставки в документ."),
    "schedule_report": (ScheduleRequest, "Создаёт отчёт PDF/DOCX о балансировке задач алгоритмами CPM, GA и surrogate из lab1_app5."),
}

# Restrict math commands to mathematical notation.
MATH_COMMANDS = set("""
frac dfrac tfrac sqrt sum prod int iint oint lim min max arg log ln exp sin cos
tan cot sec csc arcsin arccos arctan alpha beta gamma delta epsilon varepsilon
zeta eta theta vartheta iota kappa lambda mu nu xi pi varpi rho sigma tau
upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon
Phi Psi Omega mathrm mathbf mathit mathbb mathcal operatorname text left right
big Big bigg Bigg cdot times div pm mp le leq ge geq ne neq approx sim equiv
in notin subset subseteq superset superseteq cup cap emptyset infty partial
nabla forall exists to rightarrow leftarrow implies iff ldots cdots dots
vdots ddots overline underline hat widehat bar vec dot ddot cases matrix
pmatrix bmatrix vmatrix begin end quad qquad space limits underbrace overbrace
mid sup boxed tag langle rangle bigl bigr Bigl Bigr longrightarrow mapsto tilde
""".split())


def validate_math(latex: str) -> str:
    if not latex.strip() or any(c in latex for c in ("$", "#", "%", "\x00")) or "^^" in latex:
        raise ValueError("Недопустимый синтаксис формулы")
    for command in re.findall(r"\\([A-Za-z]+)", latex):
        if command not in MATH_COMMANDS:
            raise ValueError(f"Команда LaTeX не поддерживается: \\{command}")
    for environment in re.findall(r"\\(?:begin|end)\s*\{([^}]+)\}", latex):
        if environment not in {"matrix", "pmatrix", "bmatrix", "vmatrix", "cases", "aligned"}:
            raise ValueError(f"Окружение LaTeX не поддерживается: {environment}")
    return latex


def formula_fragment(request: FormulaRequest) -> dict:
    latex = validate_math(request.latex.strip())
    inline = "$" + latex + "$"
    return {"success": True, "operation": "formula",
            "data": {"markdown": "$$\n" + latex + "\n$$" if request.display else inline}}


def table_fragment(request: TableRequest) -> dict:
    n = len(request.headers)
    if any(len(row) != n for row in request.rows):
        raise ValueError("Число ячеек каждой строки должно совпадать с числом заголовков")
    alignment = request.alignment or ["left"] * n
    if len(alignment) != n:
        raise ValueError("Число выравниваний должно совпадать с числом столбцов")

    def cell(value: str) -> str:
        return value.replace("|", r"\|").replace("\r", " ").replace("\n", " ")

    def line(values) -> str:
        return "| " + " | ".join(values) + " |"

    separators = {"left": ":---", "center": ":---:", "right": "---:"}
    lines = [line(map(cell, request.headers)), line(separators[a] for a in alignment)]
    lines.extend(line(map(cell, row)) for row in request.rows)
    return {"success": True, "operation": "table", "data": {"markdown": "\n".join(lines)}}


def pandoc_path() -> str:
    if configured := os.getenv("FLUGEL_PANDOC"):
        return configured
    try:
        import pypandoc
        return pypandoc.get_pandoc_path()
    except (ImportError, OSError):
        if found := shutil.which("pandoc"):
            return found
        raise RuntimeError("Установите pypandoc_binary в окружение flugel") from None


def run_pandoc(args: list[str], data: bytes = b"", cwd: Path | None = None) -> bytes:
    result = subprocess.run([pandoc_path(), *args], input=data, capture_output=True,
                            cwd=cwd, timeout=90, check=False)
    if result.returncode:
        raise RuntimeError("Pandoc: " + result.stderr.decode("utf-8", "replace")[-1500:])
    return result.stdout


def _validate_ast(node) -> None:
    if isinstance(node, dict):
        kind = node.get("t")
        if kind in {"RawInline", "RawBlock", "Image"}:
            raise ValueError("Встроенный HTML, raw LaTeX и изображения не поддерживаются")
        if kind == "Math":
            validate_math(node["c"][1])
        for value in node.values():
            _validate_ast(value)
    elif isinstance(node, list):
        for value in node:
            _validate_ast(value)


def markdown_ast(markdown: str) -> bytes:
    if not markdown.strip() or len(markdown) > MAX_TEXT:
        raise ValueError("Markdown пуст или превышает допустимый размер")
    raw = run_pandoc(["-f", "markdown-raw_tex-yaml_metadata_block", "-t", "json"],
                     markdown.encode("utf-8"))
    ast_data = json.loads(raw)
    ast_data["meta"] = {}
    _validate_ast(ast_data)
    return json.dumps(ast_data, ensure_ascii=False).encode("utf-8")


def page_margins() -> dict[str, float]:
    # Read only literal constants, without executing the laboratory script.
    tree = ast.parse((ROOT / "lab1_app5.py").read_text(encoding="utf-8"))
    values = {}
    for item in tree.body:
        if isinstance(item, ast.Assign) and isinstance(item.value, ast.Constant):
            for target in item.targets:
                if isinstance(target, ast.Name) and target.id.startswith("PAGE_") and target.id.endswith("_MARGIN_MM"):
                    values[target.id] = float(item.value.value)
    return {side: values.get(f"PAGE_{side.upper()}_MARGIN_MM", default)
            for side, default in (("left", 30), ("right", 15), ("top", 16), ("bottom", 16))}


def render_document(markdown: str, output: Path, work: Path) -> None:
    ast_data = markdown_ast(markdown)
    if output.suffix.lower() == ".docx":
        run_pandoc(["-f", "json", "-t", "docx", "-o", str(output)], ast_data, work)
        return
    margins = page_margins()
    engine = os.getenv("FLUGEL_TEX_ENGINE")
    if engine:
        # Opt-in LaTeX path uses the supplied geometry.sty in the working directory.
        shutil.copyfile(ROOT / "geometry.sty", work / "geometry.sty")
        geometry = ",".join(f"{key}={value:g}mm" for key, value in margins.items())
        run_pandoc(["-f", "json", "-o", str(output), f"--pdf-engine={engine}",
                    "-V", f"geometry:{geometry}", "-V", "mainfont=DejaVu Sans"], ast_data, work)
        return
    try:
        import typst
    except ImportError:
        raise RuntimeError("Установите typst или настройте FLUGEL_TEX_ENGINE") from None
    body = run_pandoc(["-f", "json", "-t", "typst"], ast_data, work).decode("utf-8")
    margin = ", ".join(f"{key}: {value:g}mm" for key, value in margins.items())
    source = (f'#set page(paper: "a4", margin: ({margin}), numbering: "1")\n'
              '#set text(font: "Times New Roman", size: 12pt)\n'
              '#let horizontalrule = line(start: (25%, 0%), end: (75%, 0%))\n' + body)
    typst_file = work / "document.typ"
    typst_file.write_text(source, encoding="utf-8")
    typst.compile(str(typst_file), output=str(output), root=str(work))


class DocumentService:
    def __init__(self, workspace: Path):
        self.root = workspace.resolve()
        self._lock = threading.RLock()
        self._pending: dict[str, tuple[Path, tuple, float]] = {}

    def path(self, raw: str) -> Path:
        if not raw or ".." in Path(raw).parts:
            raise ValueError("Некорректный путь")
        path = (self.root / raw).resolve()
        if not path.is_relative_to(self.root) or path.suffix.lower() not in {".pdf", ".docx"}:
            raise ValueError("Нужен путь .pdf или .docx внутри workspace")
        return path

    def source_path(self, path: Path) -> Path:
        source = path.with_name(path.name + ".md").resolve()
        if not source.is_relative_to(self.root):
            raise ValueError("Исходный Markdown находится вне workspace")
        return source

    @staticmethod
    def fingerprint(path: Path, source: Path) -> tuple:
        return tuple((p.stat().st_size, p.stat().st_mtime_ns) if p.is_file() else None
                     for p in (path, source))

    def read(self, path: Path, source: Path) -> tuple[str, str]:
        if not path.is_file():
            raise ValueError("Документ не найден")
        if path.stat().st_size > MAX_FILE:
            raise ValueError("Документ превышает 32 МБ")
        if source.is_file() and source.stat().st_mtime_ns >= path.stat().st_mtime_ns:
            if source.stat().st_size > MAX_TEXT * 4:
                raise ValueError("Исходный Markdown слишком большой")
            return source.read_text(encoding="utf-8"), "markdown_source"
        if path.suffix.lower() == ".docx":
            text = run_pandoc(["-f", "docx", "-t", "markdown", str(path)]).decode("utf-8")
            return text[:MAX_TEXT], "docx_conversion"
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            raise ValueError("Зашифрованный PDF не поддерживается")
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        return text[:MAX_TEXT], "pdf_text"

    def execute(self, name: str, params: dict) -> dict:
        try:
            if name not in DOCUMENT_TOOL_SPECS:
                raise ValueError("Неизвестный инструмент документов")
            request = DOCUMENT_TOOL_SPECS[name][0].model_validate(params)
            if name == "document_formula":
                return formula_fragment(request)
            if name == "document_table":
                return table_fragment(request)
            if name == "schedule_report":
                return self.schedule(request)
            with self._lock:
                return self.crud(request)
        except Exception as exc:
            return {"success": False, "operation": params.get("operation", name), "error": str(exc)}

    def crud(self, request: DocumentRequest) -> dict:
        path = self.path(request.path)
        source = self.source_path(path)
        op = request.operation
        data = {"path": str(path), "source_path": str(source)}
        if op == "read":
            markdown, origin = self.read(path, source)
            return {"success": True, "operation": op, "data": {**data, "markdown": markdown, "origin": origin}}
        if op == "delete":
            if not path.is_file():
                raise ValueError("Документ не найден")
            now = time.monotonic()
            self._pending = {k: v for k, v in self._pending.items() if v[2] > now}
            token = secrets.token_hex(16)
            self._pending[token] = (path, self.fingerprint(path, source), now + 300)
            return {"success": False, "operation": op, "requires_confirmation": True,
                    "confirmation_token": token, "data": data}
        if op == "confirm":
            pending = self._pending.pop(request.confirmation_token or "", None)
            if not pending or pending[0] != path or pending[2] <= time.monotonic():
                raise ValueError("Неверный или истёкший токен подтверждения")
            if pending[1] != self.fingerprint(path, source):
                raise ValueError("Документ изменился после запроса удаления")
            path.unlink()
            if source.is_file():
                source.unlink()
            return {"success": True, "operation": op, "data": data}
        if op == "create":
            if (path.exists() or source.exists()) and not request.overwrite:
                raise ValueError("Документ или исходный Markdown уже существует")
            if request.markdown is None:
                raise ValueError("Для create нужен markdown")
            markdown = request.markdown
        else:
            if not path.is_file():
                raise ValueError("Документ не найден")
            if request.markdown is not None:
                if request.find is not None or request.replace is not None:
                    raise ValueError("Передайте markdown или find и replace")
                markdown = request.markdown
            else:
                markdown, origin = self.read(path, source)
                if origin != "markdown_source" and path.suffix.lower() == ".pdf":
                    raise ValueError("У PDF нет исходного Markdown. Передайте полный markdown для обновления")
                if not request.find or request.replace is None:
                    raise ValueError("Для update нужны markdown или find и replace")
                count = markdown.count(request.find)
                if not count or (count != 1 and not request.replace_all):
                    raise ValueError(f"Найдено совпадений: {count}. Уточните find или включите replace_all")
                markdown = markdown.replace(request.find, request.replace)
        self.save(path, source, markdown)
        return {"success": True, "operation": op, "data": data}

    def save(self, path: Path, source: Path, markdown: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".flugel-doc-", dir=path.parent) as directory:
            work = Path(directory)
            output = work / ("output" + path.suffix.lower())
            render_document(markdown, output, work)
            if not output.is_file() or output.stat().st_size == 0:
                raise RuntimeError("Конвертер не создал документ")
            md = work / "source.md"
            md.write_text(markdown, encoding="utf-8")
            os.replace(output, path)
            os.replace(md, source)

    def schedule(self, request: ScheduleRequest) -> dict:
        self.path(request.path)
        if any(task <= 0 for task in request.tasks):
            raise ValueError("Веса задач должны быть положительными")
        spec = importlib.util.spec_from_file_location("flugel_lab_report", ROOT / "lab1_app5.py")
        if spec is None or spec.loader is None:
            raise RuntimeError("Не удалось загрузить lab1_app5.py")
        lab = importlib.util.module_from_spec(spec)
        # dataclasses resolves the module through sys.modules.
        import sys
        sys.modules[spec.name] = lab
        spec.loader.exec_module(lab)
        markdown, _ = lab.report_markdown(
            request.tasks, request.processors, iterations=request.iterations,
            ga_generations=request.generations, ga_population=20, seed=request.seed, author=None)
        with self._lock:
            return self.crud(DocumentRequest(operation="create", path=request.path,
                                             markdown=markdown, overwrite=request.overwrite))
