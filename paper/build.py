"""Build the manuscript, then compile and verify a clean copy of its arXiv source ZIP."""

import argparse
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
GENERATORS = (("analysis", "results"), ("release", "release"), ("experiments", "experiments"),
              ("semantic", "semantic"))
RESULTS = tuple(output + ".tex" for _, output in GENERATORS)
SOURCE_FILES = ("main.tex", *RESULTS, "miami-wikipedia-table.jpg")
SUPPLEMENT = ("README.txt", "analysis.py", "check_tasks.py", "cta.tsv", "cpa.tsv",
              "report.json", "siblings.json", "sensitivity.json", "audit.json",
              "release.py", "release.json", "review.tsv", "experiments.py",
              "pages.py", "pages.json", "transfers.py", "transfers.json",
              "proposals.py", "proposals.json", "veto.tsv", "order.py", "order.tsv", "fresh.tsv",
              "residual.py", "residual.json", "residual.tsv", "sample.py", "sample.json",
              "context.py", "context.tsv", "context_changes.tsv", "baseline.py", "refinements.tsv",
              "semantic.py", "semantic.json", "semantic_sample.tsv", "semantic_roles.tsv",
              "semantic_cells.tsv", "semantic_checks.tsv")


def run(directory, *args):
    job = subprocess.run(args, cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if job.returncode:
        raise RuntimeError(job.stdout[-2000:].decode(errors="replace"))


def compile_tex(directory, *, bibtex=False, sources_only=False):
    flags = ("-draftmode",) if sources_only else ()
    args = ("pdflatex", *flags, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "main.tex")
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
    aux = (directory / "main.aux").read_text()
    return int(re.search(r"\\@abspage@last\{(\d+)\}", aux)[1])


def metadata(directory, pages):
    source = (directory / "main.tex").read_text()
    macros = "\n".join((directory / f).read_text() for f in RESULTS)
    pairs = re.findall(r"mt@(\w+)\\endcsname\{(.*)\}", macros)
    results = dict(pairs)
    if len(results) != len(pairs):
        raise ValueError("Duplicate manuscript macro")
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


def build(*, sources_only=False):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for name in (*SOURCE_FILES, "references.bib"):
            shutil.copyfile(PAPER / name, root / name)
        pages = compile_tex(root, bibtex=True, sources_only=sources_only)
        archive = root / f"{STEM}-arxiv-source.zip"
        clean = root / "clean"
        with ZipFile(archive, "x") as bundle:
            for name in (*SOURCE_FILES, "main.bbl", *("anc/" + n for n in SUPPLEMENT)):
                path = (PAPER if name.startswith("anc/") else root) / name
                bundle.writestr(ZipInfo(name), path.read_bytes(), compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as bundle:
            bundle.extractall(clean)
        for script, output in GENERATORS:
            run(clean, sys.executable, "-I", f"anc/{script}.py", "--output", "check.tex")
            if (clean / "check.tex").read_bytes() != (clean / f"{output}.tex").read_bytes():
                raise ValueError(f"Rebuild {output}.tex from the supplement")
            (clean / "check.tex").unlink()
        if compile_tex(clean, sources_only=sources_only) != pages:
            raise ValueError("Page count changed in the standalone package")
        fields = metadata(clean, pages)
        (PAPER / "arxiv-metadata.txt").write_text(fields, encoding="ascii")
        if not sources_only:
            shutil.copyfile(clean / "main.pdf", PAPER / "main.pdf")
            shutil.copyfile(clean / "main.pdf", PAPER / f"{STEM}.pdf")
        shutil.copyfile(root / "main.bbl", PAPER / "main.bbl")
        shutil.copyfile(archive, PAPER / archive.name)
        print(f"{pages} pages, SHA-256 {sha256(archive.read_bytes()).hexdigest()}  {archive.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources-only", action="store_true", help="Check and package sources without producing PDF files")
    build(sources_only=parser.parse_args().sources_only)
