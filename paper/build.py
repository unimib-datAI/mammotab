"""Build the manuscript, then compile and verify a clean copy of its arXiv source ZIP."""

from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


PAPER = Path(__file__).resolve().parent
STEM = "mammotab-2026-v3.0-alpha"
SOURCE_FILES = ("main.tex", "results.tex", "miami-wikipedia-table.jpg")
SUPPLEMENT = ("README.txt", "analysis.py", "check_tasks.py", "cta.tsv", "cpa.tsv",
              "report.json", "siblings.json", "sensitivity.json", "audit.json")


def run(directory, *args):
    job = subprocess.run(args, cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if job.returncode:
        raise RuntimeError(job.stdout[-2000:].decode(errors="replace"))


def compile_tex(directory, *, bibtex=False):
    args = ("pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "main.tex")
    if bibtex:
        run(directory, *args)
        run(directory, "bibtex", "main")
    for _ in range(3):
        run(directory, *args)
    log = (directory / "main.log").read_text(errors="replace")
    warnings = re.findall(r"^.*(?:Warning:|Overfull|Underfull|Missing character:).*$", log, re.M)
    # No EPS input is used. Keep shell escape disabled for both builds.
    warnings = [w for w in warnings if w != "Package epstopdf Warning: Shell escape feature is not enabled."]
    if warnings:
        raise ValueError("\n".join(warnings))
    return int(re.search(r"Output written on main.pdf \((\d+) pages?", log)[1])


def metadata(directory, pages):
    source = (directory / "main.tex").read_text()
    results = dict(re.findall(r"mt@(\w+)\\endcsname\{(.*)\}", (directory / "results.tex").read_text()))
    title = re.search(r"\\newcommand\{\\papertitle\}\{(.*)\}", source)[1]
    author = re.search(r"\\author\{([^\\]+)", source)[1]
    abstract = source.split(r"\begin{abstract}")[1].split(r"\end{abstract}")[0]
    abstract = re.sub(r"\\res\{(\w+)\}", lambda m: results[m[1]], abstract)
    abstract = " ".join(abstract.replace(r"\unknown{}", "UNKNOWN").replace(r"\%", "%").split())
    if not abstract.isascii() or len(abstract) > 1920 or "\\" in abstract:
        raise ValueError("Check abstract formatting for arXiv")
    figures = source.count(r"\begin{figure}") + source.count(r"\captionof{figure}")
    tables = source.count(r"\begin{table}") + source.count(r"\captionof{table}")
    return (f"Title\n{title}\n\nAuthors\n{author}\n\nAbstract\n{abstract}\n\n"
            f"Comments\n{pages} pages, {figures} figures, {tables} tables. "
            "Includes aggregate counts and Python verification scripts.\n")


def build():
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for name in (*SOURCE_FILES, "references.bib"):
            shutil.copyfile(PAPER / name, root / name)
        pages = compile_tex(root, bibtex=True)
        archive = root / f"{STEM}-arxiv-source.zip"
        clean = root / "clean"
        supplement = SUPPLEMENT
        if (PAPER / "anc" / "timing.json").is_file():
            supplement = (*supplement, "timing.json")
        with ZipFile(archive, "x") as bundle:
            for name in (*SOURCE_FILES, "main.bbl", *("anc/" + n for n in supplement)):
                path = (PAPER if name.startswith("anc/") else root) / name
                bundle.writestr(ZipInfo(name), path.read_bytes(), compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as bundle:
            bundle.extractall(clean)
        run(clean, sys.executable, "-I", "anc/analysis.py", "--output", "check.tex")
        if (clean / "check.tex").read_bytes() != (clean / "results.tex").read_bytes():
            raise ValueError("Rebuild results.tex from the supplement")
        (clean / "check.tex").unlink()
        if compile_tex(clean) != pages:
            raise ValueError("Page count changed in the standalone package")
        fields = metadata(clean, pages)
        (PAPER / "arxiv-metadata.txt").write_text(fields, encoding="ascii")
        shutil.copyfile(clean / "main.pdf", PAPER / f"{STEM}.pdf")
        shutil.copyfile(root / "main.bbl", PAPER / "main.bbl")
        shutil.copyfile(archive, PAPER / archive.name)
        print(f"{pages} pages, SHA-256 {sha256(archive.read_bytes()).hexdigest()}  {archive.name}")


if __name__ == "__main__":
    build()
