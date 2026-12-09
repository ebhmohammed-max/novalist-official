#!/usr/bin/env python3
"""kindle-studio — build a judgeable Kindle book project from the files in it.

Commands, run from the repo root:

    python tools/kindle_studio/cli.py doctor
        What this machine can and cannot do for a KDP project.

    python tools/kindle_studio/cli.py init --code KAS-001 --title "..." --author "..."
        Scaffold a project under book/ with every file the pipeline reads.

    python tools/kindle_studio/cli.py figures
        Render figures/specs.json to figures/*.png and a contact sheet.

    python tools/kindle_studio/cli.py cover
        Render cover/concepts.json to cover/*.png at KDP's exact ratio.

    python tools/kindle_studio/cli.py build
        Assemble the EPUB and validate it.

    python tools/kindle_studio/cli.py check
        Validate the manuscript, figures and cover without writing an EPUB.

    python tools/kindle_studio/cli.py demo --project /tmp/demo
        Copy the worked example there and try the whole pipeline in a minute.

    python tools/kindle_studio/cli.py score
        Score the book and print the publish gate.

    python tools/kindle_studio/cli.py prose
        Measure reading grade, sentence length and stock phrasing. Advisory
        only: it tells the author where to look, it never rewrites a line.

    python tools/kindle_studio/cli.py report
        One HTML readout of everything: build/report.html

    python tools/kindle_studio/cli.py niche
        Score a niche dossier against the evidence you collected, refusing a
        claim labelled VERIFIED that has no source and date.

    python tools/kindle_studio/cli.py preflight
        Run every gate in order against a dated KDP policy snapshot and print
        one verdict. A stale snapshot fails: confidence is not evidence.

    python tools/kindle_studio/cli.py handoff
        Assemble the twelve numbered deliverables into handoff/, saying plainly
        which are finished, which are drafts and which do not exist yet.

    python tools/kindle_studio/cli.py listing --template
        Start the KDP metadata; then run without --template to check it and
        write build/listing.md, the sheet you paste into KDP.

    python tools/kindle_studio/cli.py import --file draft.docx
        Convert a Word document into manuscript.md, carrying headings, lists,
        tables and images across, and reporting everything it could not carry.

    python tools/kindle_studio/cli.py facts --template
        Extract every checkable claim (numbers, money, dates, measures) into
        facts.csv. A claim with no basis recorded blocks the build.

    python tools/kindle_studio/cli.py blueprint --interview --harvest
        Check the chapter plan against its word budget, count the concrete
        detail in the draft, and write the questions only the author can answer.

    python tools/kindle_studio/cli.py provenance --template
        Start the authorship log; then rerun without --template to get the
        disclosure answer sheet.

Exit codes: 0 clean, 1 findings that block publishing, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.kindle_studio import (  # noqa: E402
    blueprint as blueprint_mod,
    cover as cover_mod,
    docsource,
    epub,
    facts,
    figures as figures_mod,
    handoff as handoff_mod,
    listing,
    matter,
    manuscript,
    niche,
    policy,
    prose,
    provenance,
    report as report_mod,
    scorecards,
    validate,
)
from tools.kindle_studio.raster import png_size  # noqa: E402


def _project(path_arg: str | None) -> Path:
    project = Path(path_arg).resolve() if path_arg else Path.cwd() / "book"
    if not project.exists():
        raise SystemExit(
            f"no project at {project}; run 'cli.py init' first or pass --project"
        )
    return project


def _load_json(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(f"missing {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit(f"{path} is not valid JSON: {error}") from error


def _meta(book: dict) -> matter.BookMeta:
    data = book.get("book") or {}
    return matter.BookMeta(
        title=str(data.get("title", "")),
        subtitle=str(data.get("subtitle", "")),
        author=str(data.get("author", "")),
        language=str(data.get("language", "en")),
        book_code=str(data.get("book_code", "")),
        edition=str(data.get("edition", "First edition")),
        year=int(data.get("year", 0) or 0),
        copyright_holder=str(data.get("copyright_holder", "")),
        website=str(data.get("website", "")),
        isbn=str(data.get("isbn", "")),
        series_name=str(data.get("series_name", "")),
        series_number=str(data.get("series_number", "")),
        disclaimer=str(data.get("disclaimer", "")),
        ai_text_disclosure=str(data.get("ai_text_disclosure", "")),
        ai_image_disclosure=str(data.get("ai_image_disclosure", "")),
        overrides=book.get("overrides") or {},
    )


def _document(project: Path):
    manuscript_path = project / "manuscript.md"
    if not manuscript_path.exists():
        raise SystemExit(f"missing {manuscript_path}")
    try:
        return manuscript.parse(manuscript_path.read_text(encoding="utf-8"))
    except manuscript.ManuscriptError as error:
        raise SystemExit(f"manuscript problem: {error}") from error


def _figure_assets(project: Path):
    specs = _load_json(project / "figures" / "specs.json") if (project / "figures" / "specs.json").exists() else {"figures": []}
    raw = specs.get("figures", specs if isinstance(specs, list) else [])
    return raw


def _render_figures(project: Path, write: bool) -> list:
    specs = _figure_assets(project)
    out_dir = project / "figures"
    assets = []
    for spec in specs:
        try:
            rendered = figures_mod.render(spec)
        except figures_mod.FigureError as error:
            raise SystemExit(f"figure problem: {error}") from error
        slug = rendered.id.replace(".", "-")
        if write:
            (out_dir / f"{slug}.png").write_bytes(rendered.png)
        caption = str(spec.get("caption", "")).strip()
        assets.append(
            epub.FigureAsset(
                id=rendered.id,
                filename=f"{slug}.png",
                alt=rendered.alt,
                caption=caption,
                width=rendered.width,
                height=rendered.height,
                png=rendered.png,
                kind=rendered.kind,
                min_contrast=rendered.min_contrast,
            )
        )
    return assets


def _render_cover(project: Path, write: bool):
    path = project / "cover" / "concepts.json"
    if not path.exists():
        return [], None
    data = _load_json(path)
    specs = data.get("concepts") if isinstance(data, dict) else data
    try:
        covers = cover_mod.prepare(specs)
    except cover_mod.CoverError as error:
        raise SystemExit(f"cover problem: {error}") from error
    chosen = data.get("chosen") if isinstance(data, dict) else None
    primary = covers[0].png if covers else None
    if chosen:
        for concept in covers:
            if concept.concept == chosen:
                primary = concept.png
    if write:
        out = project / "cover"
        for concept in covers:
            (out / f"{concept.concept}.png").write_bytes(concept.png)
            (out / f"{concept.concept}-thumbnail.png").write_bytes(concept.thumbnail)
            (out / f"{concept.concept}-grayscale.png").write_bytes(cover_mod.grayscale(concept.png))
        if primary:
            (out / "cover.png").write_bytes(primary)
    return covers, primary


def _image_names(project: Path) -> set[str]:
    return set(_images(project))



def _images(project: Path) -> dict[str, bytes]:
    folder = project / "images"
    if not folder.exists():
        return {}
    result = {}
    for item in sorted(folder.iterdir()):
        if item.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
            result[item.name] = item.read_bytes()
    return result


def cmd_doctor(_args) -> int:
    import shutil

    print("Kindle Author Studio capability check\n")
    rows = [
        ("Python", sys.version.split()[0], "required by every command"),
        ("EPUB builder", "built in", "writes EPUB 3 with NCX, nav and alt text"),
        ("Figure engine", "built in", "deterministic PNG diagrams, no AI imagery"),
        ("Cover forge", "built in", "1600x2560 typographic covers plus grayscale"),
        ("Package validator", "built in", "zip structure, manifest, links, alt text"),
        ("Image library", "not needed" if not _has_module("PIL") else "Pillow present", "JPEG is not produced here; PNG only"),
        ("epubcheck (Java)", shutil.which("java") or "absent", "built-in validator substitutes, with narrower scope"),
        ("Kindle Previewer", shutil.which("kindlepreviewer") or "absent", "device QA is manual; see docs"),
        ("pandoc", shutil.which("pandoc") or "absent", "not required"),
        ("Amazon/KDP network", _reach("https://kdp.amazon.com"), "policy text must be pasted in by hand"),
    ]
    width = max(len(row[0]) for row in rows)
    for name, status, note in rows:
        print(f"  {name.ljust(width)}  {status:<14}  {note}")
    print(
        "\nNothing here claims a capability it does not have. The two gaps that matter "
        "for a launch are epubcheck and Kindle Previewer; both are manual steps in "
        "docs/kindle-studio.md, and the built-in validator covers the structural rules "
        "that a bad EPUB fails on."
    )
    return 0


def _has_module(name: str) -> bool:
    try:
        __import__(name)
    except ImportError:
        return False
    return True


def _reach(url: str) -> str:
    """Actually fetch the URL. A TCP connect is not proof that a host answers."""
    import urllib.error
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": "kindle-studio doctor"})
    try:
        with urllib.request.urlopen(request, timeout=6) as response:
            return f"reachable ({response.status})"
    except urllib.error.HTTPError as error:
        return f"reachable ({error.code})"
    except Exception as error:  # noqa: BLE001 - report the class, not a traceback
        return f"blocked ({type(error).__name__})"


def cmd_init(args) -> int:
    project = Path(args.project).resolve() if args.project else Path.cwd() / "book"
    if project.exists() and any(project.iterdir()) and not args.force:
        raise SystemExit(f"{project} already has files; pass --force to scaffold anyway")
    (project / "figures").mkdir(parents=True, exist_ok=True)
    (project / "cover").mkdir(parents=True, exist_ok=True)
    (project / "images").mkdir(parents=True, exist_ok=True)
    (project / "drafts").mkdir(parents=True, exist_ok=True)

    book = {
        "book": {
            "title": args.title or "Working Title",
            "subtitle": "",
            "author": args.author or "Pen Name",
            "language": "en",
            "book_code": args.code or "KAS-000",
            "edition": "First edition",
            "year": 0,
            "copyright_holder": "",
            "website": "",
            "isbn": "",
            "series_name": "",
            "series_number": "",
            "disclaimer": "",
            "ai_text_disclosure": "",
            "ai_image_disclosure": "",
        },
        "disclosure": {"ai_text": "", "ai_images": "", "ai_translation": ""},
        "overrides": {},
    }
    (project / "book.json").write_text(json.dumps(book, indent=2) + "\n", encoding="utf-8")

    book_rel = project.relative_to(ROOT) if ROOT in project.parents or project == ROOT else project
    (project / "manuscript.md").write_text(
        "# Start Here\n\n"
        "This page is yours. Write it in your own words or delete it and write nothing\n"
        "until you have something to say. The toolkit supplies structure, not prose.\n\n"
        f"[[note: Replace this scaffold. The manuscript is the one file only you can fill.]]\n",
        encoding="utf-8",
    )
    figure_spec = {
        "figures": [
            {
                "id": "fig-01-method",
                "kind": "steps",
                "title": "The method at a glance",
                "subtitle": "Rename the stages to match yours; delete this figure if you have none.",
                "palette": "slate",
                "width": 1200,
                "alt": "A four-stage numbered sequence showing the book's method from first step to result.",
                "caption": "Figure 1. The method, stage by stage.",
                "items": [
                    {"title": "Stage one", "body": "What the reader does first, in one sentence."},
                    {"title": "Stage two", "body": "The step most people skip, and what it costs them."},
                    {"title": "Stage three", "body": "Where the work starts to compound."},
                    {"title": "Stage four", "body": "The finished state and how to hold it."},
                ],
            }
        ]
    }
    (project / "figures" / "specs.json").write_text(
        json.dumps(figure_spec, indent=2) + "\n", encoding="utf-8"
    )
    cover_spec = {
        "concepts": [
            {
                "concept": "concept-a",
                "layout": "bar",
                "palette": "midnight",
                "title_lines": ["Working", "Title"],
                "subtitle": "What the book gives the reader, in one line",
                "author": args.author or "Pen Name",
                "kicker": "A practical guide",
                "tagline": "",
                "badge": "",
            },
            {
                "concept": "concept-b",
                "layout": "band",
                "palette": "paper",
                "title_lines": ["Working Title"],
                "subtitle": "What the book gives the reader, in one line",
                "author": args.author or "Pen Name",
                "kicker": "A practical guide",
            },
            {
                "concept": "concept-c",
                "layout": "frame",
                "palette": "jade",
                "title_lines": ["Working", "Title"],
                "subtitle": "What the book gives the reader, in one line",
                "author": args.author or "Pen Name",
                "kicker": "",
            },
        ],
        "chosen": "",
    }
    (project / "cover" / "concepts.json").write_text(
        json.dumps(cover_spec, indent=2) + "\n", encoding="utf-8"
    )
    scorecard = {
        "readability_pass": False,
        "fact_ledger_clean": False,
        "look_inside_pass": False,
        "packaging_pass": False,
        "promise_pass": False,
        "original_assets": 0,
        "voice_profile_pass": False,
        "concrete_detail_pass": False,
        "original_framework": False,
        "filler_check_pass": False,
    }
    (project / "scorecard.json").write_text(
        json.dumps(scorecard, indent=2) + "\n", encoding="utf-8"
    )
    listing_spec = {
        "keywords": [""] * 7,
        "description": {
            "hook": "",
            "promise": "",
            "inside": [],
            "for_who": "",
            "not_for": "",
            "credibility": "",
            "action": "",
        },
    }
    (project / "listing.json").write_text(
        json.dumps(listing_spec, indent=2) + "\n", encoding="utf-8"
    )
    provenance.write_template(
        project / "provenance.csv", chapters=1, figures=["fig-01-method"]
    )
    # The plan and the tracker are the author's own files. Scaffolding them empty
    # is honest: the toolkit will not write a launch plan on the author's behalf.
    (project / "launch.md").write_text(
        "# Launch plan\n\nWrite this yourself. `cli.py handoff` lists the checks that\n"
        "are mechanical; the rest is a judgement about your readers.\n",
        encoding="utf-8",
    )
    (project / "tracker.md").write_text(
        "# Book tracker\n\n| Book | Stage | Gate | What failed | What to change |\n"
        "| --- | --- | --- | --- | --- |\n| | | | | |\n",
        encoding="utf-8",
    )
    print(f"Scaffolded {book_rel}")
    print(
        "Next: put your manuscript in place. If you wrote it in Word or Google Docs,"
        "\n      export it as .docx and run:"
        f"\n        python3 tools/kindle_studio/cli.py import --file DRAFT.docx"
        f" --project {book_rel}"
        "\n      Otherwise edit manuscript.md yourself."
        "\n      Then run 'cli.py figures', 'cli.py cover' and 'cli.py build'."
    )
    return 0


def _load_ledger(project: Path, document=None):
    """Parse facts.csv if it exists; return None when the ledger is absent."""
    path = project / "facts.csv"
    if not path.exists():
        return None
    try:
        rows = facts.parse(path.read_text(encoding="utf-8"))
    except facts.FactError as error:
        raise SystemExit(f"fact ledger problem: {error}") from error
    return facts.audit(document, rows)


def cmd_handoff(args) -> int:
    """Assemble the numbered deliverable set into handoff/."""
    project = _project(args.project)
    result = handoff_mod.build(project)
    written = handoff_mod.write(result)
    print(handoff_mod.readme(result).rstrip("\n"))
    print()
    print(f"Wrote {len(written)} file(s) to {project / 'handoff'}")
    return 0 if not result.missing else 1


def cmd_facts(args) -> int:
    """Audit every checkable claim, or write a template with the claims filled in."""
    project = _project(args.project)
    path = project / "facts.csv"
    document = _document(project)

    if args.template:
        if path.exists() and not args.force:
            raise SystemExit(f"{path} exists; pass --force to overwrite it")
        path.write_text(facts.template(document), encoding="utf-8")
        count = len(facts.claims_in(document))
        print(f"Wrote {path} with {count} claim(s) found in the manuscript.")
        print("Fill 'basis', 'reference' and 'checked'; a blank basis blocks the build.")
        return 0

    ledger = _load_ledger(project, document)
    if ledger is None:
        raise SystemExit(f"missing {path}; run 'cli.py facts --template' to start one")

    print(facts.render(ledger).rstrip("\n"))
    return 0 if ledger.clean else 1


def cmd_blueprint(args) -> int:
    """Write, check and interview against a chapter-by-chapter blueprint."""
    project = _project(args.project)
    path = Path(args.file).resolve() if args.file else project / "blueprint.json"

    if args.template:
        if path.exists() and not args.force:
            raise SystemExit(f"{path} exists; pass --force to overwrite it")
        path.write_text(
            json.dumps(blueprint_mod.template(args.book or ""), indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote {path}")
        print(
            "A chapter needs a promise and at least one section; a section needs a "
            f"title and a budget of {blueprint_mod.MIN_WORDS}-{blueprint_mod.MAX_WORDS} words."
        )
        return 0

    if not path.exists():
        raise SystemExit(f"missing {path}; run 'cli.py blueprint --template' to start one")
    try:
        plan = blueprint_mod.load(path)
    except blueprint_mod.BlueprintError as error:
        raise SystemExit(f"blueprint problem: {error}") from error

    if not plan.chapters:
        raise SystemExit(f"{path} has no chapters yet; fill in the template first")

    print(f"Blueprint — {plan.book}")
    print(f"{len(plan.chapters)} chapters, {plan.budget:,} words budgeted")
    if plan.premise:
        print(f"  premise: {plan.premise}")
    print()

    document = None
    if (project / "manuscript.md").exists():
        try:
            document = manuscript.parse((project / "manuscript.md").read_text(encoding="utf-8"))
        except manuscript.ManuscriptError as error:
            raise SystemExit(f"manuscript problem: {error}") from error

    if args.interview:
        sheet = blueprint_mod.interview(plan, document)
        out = project / "drafts" / "interview-sheet.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(sheet, encoding="utf-8")
        print(sheet.rstrip("\n"))
        print(f"\nWrote {out}")

    if args.harvest:
        if document is None:
            raise SystemExit("no manuscript.md yet; nothing to harvest")
        results = blueprint_mod.harvest(document)
        print("Concrete material per chapter")
        print("-" * 29)
        for result in results:
            print(f"  {result.chapter[:34]:<34} {result.summary()}")
        empty = [r for r in results if r.concrete_total == 0]
        if empty:
            print()
            print(f"{len(empty)} chapter(s) contain no concrete detail at all:")
            for result in empty:
                print(f"  - {result.chapter}")
            print("These are the chapters that read as advice. Interview yourself on them.")

    present, gaps = blueprint_mod.coverage(plan, document) if document else (0, [])
    if document is None:
        print(f"\nCoverage: 0 of {len(plan.chapters)} chapters written")
        for chapter in plan.chapters:
            print(f"  - chapter {chapter.number} {chapter.title!r} not started")
    else:
        print(
            f"\nCoverage: {present} of {len(plan.chapters)} chapters at 60% of budget or more"
        )
        for gap in gaps:
            print(f"  - {gap}")

    out = project / "blueprint-report.md"
    out.write_text(blueprint_mod.markdown(plan, document), encoding="utf-8")
    print(f"\nWrote {out}")
    return 0 if document is not None and not gaps else (0 if document is None and present == 0 else 1)


def cmd_niche(args) -> int:
    """Score a niche dossier and print the gate plus the concept card."""
    path = Path(args.niche_file).resolve() if args.niche_file else _project(args.project) / "niche.json"
    if args.template:
        if path.exists() and not args.force:
            raise SystemExit(f"{path} exists; pass --force to overwrite it")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(niche.template(args.name or path.parent.name), indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {path}")
        print("Each criterion needs at least one claim with an evidence label and a source.")
        return 0
    if not path.exists():
        raise SystemExit(f"missing {path}; run 'cli.py niche --template' to start one")
    try:
        dossier = niche.load(path)
    except niche.NicheError as error:
        raise SystemExit(f"niche problem: {error}") from error

    print(niche.render(dossier).rstrip("\n"))
    card = niche.score(dossier)
    verdict, blockers = niche.gate(card, dossier)
    out = path.parent / "niche-report.md"
    out.write_text(niche.markdown(dossier, card, verdict, blockers), encoding="utf-8")
    print(f"\nWrote {out}")
    return 0 if verdict == "PROCEED" else 1


def cmd_figures(args) -> int:
    project = _project(args.project)
    assets = _render_figures(project, write=True)
    for asset in assets:
        width, height = png_size(asset.png)
        print(f"  {asset.filename:<28} {width}x{height}  {len(asset.png) // 1024} KB")
    print(f"\n{len(assets)} figure(s) written to {project / 'figures'}")
    return 0


def cmd_cover(args) -> int:
    project = _project(args.project)
    covers, chosen = _render_cover(project, write=True)
    if not covers:
        print("no cover/concepts.json; nothing rendered")
        return 0
    for concept in covers:
        width, height = png_size(concept.png)
        print(
            f"  {concept.concept:<12} {concept.layout:<7} {concept.palette:<9} "
            f"{width}x{height} ratio {height / width:.3f} contrast {concept.min_contrast:.1f}:1"
        )
    print(f"\nWrote {len(covers)} concept(s) plus grayscale copies; cover.png is the chosen one.")
    return 0


def cmd_build(args) -> int:
    project = _project(args.project)
    book = _load_json(project / "book.json")
    document = _document(project)
    # Refuse before writing anything: a corrupt photo copied into the archive
    # produces a book that validates cleanly and shows the reader a broken box.
    damaged = validate.check_images(project)
    if damaged.errors:
        print(validate.format_report(damaged, "Image files"))
        print(
            "FAIL: the book was not built. Replace or re-export the files above, "
            "then build again."
        )
        return 1
    figure_assets = _render_figures(project, write=True)
    covers, cover_png = _render_cover(project, write=True)
    assets = _images(project)

    out = project / "build" / "book.epub"
    # Nested navigation is the default: a reader with a two-level contents list
    # can jump to a section, and a book without sections is unaffected.
    depth = int(book.get("navigation", {}).get("depth", 2) or 2)
    result = epub.build(
        document, _meta(book), cover_png, figure_assets, assets, out, nav_depth=depth
    )
    report = validate.check_package(out)
    print(validate.format_report(report, f"Package validation: {out.name}"))
    for warning in result.warnings:
        print(f"  [build] {warning}")
    for note in result.document_notes:
        print(f"  [build] {note}")
    (project / "build" / "validation.txt").write_text(
        validate.format_report(report, "Package validation"), encoding="utf-8"
    )
    print(f"{result.chapters} chapters, {result.words:,} words, {result.images} images")
    # A referenced image that resolves to nothing is dropped from the book. The
    # package can still be structurally perfect, so this has to be checked here.
    dropped = [w for w in result.warnings if "was not found in images/" in w]
    if dropped:
        print(
            f"\nFAIL: {len(dropped)} image reference(s) point at no file. The book was "
            "built without them. Fix the path, or add the file to images/ and build again."
        )
        return 1
    return 0 if report.ok else 1


def _load_provenance(project: Path):
    return provenance.load(project / "provenance.csv")


def cmd_check(args) -> int:
    project = _project(args.project)
    book = _load_json(project / "book.json")
    document = _document(project)
    figure_specs = _figure_assets(project)
    _covers, cover_png = _render_cover(project, write=False)
    report = validate.check_source(
        book, document, figure_specs, cover_png, _image_names(project)
    )
    # The image bytes themselves. Structure can be perfect around a file that
    # no e-reader can draw.
    damaged = validate.check_images(project)
    report.findings.extend(damaged.findings)
    print(validate.format_report(report, "Manuscript checks"))
    return 0 if report.ok else 1


def cmd_score(args) -> int:
    project = _project(args.project)
    book = _load_json(project / "book.json")
    document = _document(project)
    scores = _load_json(project / "scorecard.json") if (project / "scorecard.json").exists() else {}
    figure_assets = _render_figures(project, write=False)
    _covers, cover_png = _render_cover(project, write=False)

    package_report = validate.Report()
    built = project / "build" / "book.epub"
    if built.exists():
        package_report = validate.check_package(built)
        stale_sources = validate.staleness(project, built)
        if stale_sources:
            package_report.error(
                "package.stale",
                f"{', '.join(stale_sources)} changed after the EPUB was built; the "
                "package does not contain the current text",
            )
    else:
        package_report.error("package.absent", "no built EPUB; run 'cli.py build' first")

    log = _load_provenance(project)
    prose_report = prose.analyse(document, language=_meta(book).language)
    fact_ledger = _load_ledger(project, document)
    bqi = scorecards.book_quality(
        document,
        package_report,
        figure_assets,
        cover_png,
        scores,
        prose_report,
        fact_ledger,
        log.rows,
        project,
    )
    hai = scorecards.human_authenticity(log.rows, scores, project)
    licence_ok = bool((project / "LICENCES.md").exists())
    # Only the honesty blockers block publication here. An empty keyword slot or
    # a missing description slot is unfinished work, which preflight reports;
    # a description claiming the book is clinically proven is a false statement.
    listing_blockers: list[str] = []
    listing_path = project / "listing.json"
    if listing_path.exists():
        meta_title = str(book.get("book", {}).get("title", ""))
        meta_subtitle = str(book.get("book", {}).get("subtitle", ""))
        listing_blockers = [
            item
            for item in listing.ListingReport(
                _load_json(listing_path), meta_title, meta_subtitle
            ).blockers()
            if item.startswith(("description:", "keyword:"))
        ]
    verdict, blockers = scorecards.gate(
        bqi,
        hai,
        package_report,
        licence_ok,
        scorecards.unevidenced(project, scores),
        listing_blockers,
    )

    print(scorecards.render(bqi))
    print(scorecards.render(hai))
    print(f"Publish gate: {verdict}")
    for blocker in blockers:
        print(f"  - {blocker}")
    if not blockers:
        print("  Every hard gate passed. The final submit in KDP is still yours to click.")
    if not licence_ok:
        print("  Note: add LICENCES.md listing every image, font and quote you did not make yourself.")
    for error in log.errors:
        print(f"  provenance: {error}")
    return 0 if verdict == "PUBLISH READY" else 1


def cmd_preflight(args) -> int:
    """Run every gate in order and print one verdict, against a dated rulebook."""
    project = _project(args.project)
    book = _load_json(project / "book.json")
    title = _meta(book).title or "untitled"
    document = _document(project)
    scores = _load_json(project / "scorecard.json") if (project / "scorecard.json").exists() else {}

    snapshot = policy.bundled()
    if args.snapshot:
        try:
            snapshot = policy.load(args.snapshot)
        except (policy.SnapshotError, OSError, ValueError) as error:
            raise SystemExit(f"policy snapshot problem: {error}") from error

    result = policy.Preflight(book=title, snapshot=snapshot, rules=list(snapshot.rules))

    # 1. The rulebook itself. A compliance check against stale rules is worse
    # than none, so this blocks rather than warns.
    age = snapshot.age_days()
    result.add(
        "Policy snapshot",
        not snapshot.stale(),
        f"taken {snapshot.date}, {age} day(s) old"
        + ("" if not snapshot.stale() else f"; stale beyond {policy.STALE_AFTER_DAYS} days")
        + "; check each rule against its reference",
    )

    # 2. Manuscript and package.
    source_report = validate.check_source(
        book,
        document,
        _figure_assets(project),
        _render_cover(project, write=False)[1],
        _image_names(project),
    )
    result.add(
        "Manuscript structure",
        source_report.ok,
        "manuscript, figures and cover validate" if source_report.ok else _first(source_report),
    )

    # 2b. The picture files themselves. A corrupt photo leaves every structural
    # check green and lands in the book as a broken box.
    damaged = validate.check_images(project)
    result.add(
        "Image files",
        damaged.ok,
        f"{len(_image_names(project))} picture file(s) are readable"
        if damaged.ok
        else _first(damaged),
    )

    built = project / "build" / "book.epub"
    if built.exists():
        package_report = validate.check_package(built)
    else:
        package_report = validate.Report()
        package_report.error("package.absent", "no built EPUB; run 'cli.py build' first")
    stale_sources = validate.staleness(project, built)
    result.add(
        "Built EPUB",
        package_report.ok and not stale_sources,
        (
            f"package {package_report.verdict()}"
            if not package_report.ok
            else f"package {package_report.verdict()}, but {', '.join(stale_sources)} "
            f"changed after it was built; run 'cli.py build' again"
        ),
    )

    # 3. Facts.
    ledger = _load_ledger(project, document)
    if ledger is None:
        result.add("Fact ledger", False, "no facts.csv; nothing backs your numbers")
    else:
        blocking = ledger.blocking()
        result.add(
            "Fact ledger",
            ledger.clean,
            ledger.summary() if ledger.clean else blocking[0],
        )

    # 4. Scorecard and gate.
    log = _load_provenance(project)
    bqi = scorecards.book_quality(
        document,
        package_report,
        _render_figures(project, write=False),
        _render_cover(project, write=False)[1],
        scores,
        prose.analyse(document, language=_meta(book).language),
        ledger,
        log.rows,
        project,
    )
    hai = scorecards.human_authenticity(log.rows, scores, project)
    licence_ok = bool((project / "LICENCES.md").exists())
    verdict, blockers = scorecards.gate(
        bqi, hai, package_report, licence_ok, scorecards.unevidenced(project, scores)
    )
    weak = [c for c in bqi.criteria if c.share < 0.7]
    result.add(
        "Book Quality Index",
        bqi.total >= 90 and not weak,
        f"{bqi.total}/{bqi.maximum}"
        + (
            ""
            if bqi.total >= 90 and not weak
            else "; lowest: " + ", ".join(f"{c.name} {c.points}/{c.maximum}" for c in weak[:2])
        ),
    )
    weak_hai = [c for c in hai.criteria if c.share < 0.7]
    result.add(
        "Human Authenticity Index",
        hai.total >= 90 and not weak_hai,
        f"{hai.total}/{hai.maximum}"
        + (
            ""
            if hai.total >= 90 and not weak_hai
            else "; lowest: " + ", ".join(f"{c.name} {c.points}/{c.maximum}" for c in weak_hai[:2])
        ),
    )
    result.add("Licence log", licence_ok, "LICENCES.md present" if licence_ok else "no LICENCES.md")
    result.add(
        "Publish gate",
        verdict == "PUBLISH READY",
        verdict if verdict == "PUBLISH READY" else f"{verdict}: {blockers[0]}",
    )

    # 5. Metadata. One evaluator, so the pre-flight and `listing` cannot
    # disagree about the same file.
    listing_path = project / "listing.json"
    if listing_path.exists():
        meta = _meta(book)
        report = listing.ListingReport(_load_json(listing_path), meta.title, meta.subtitle)
        blockers = report.blockers()
        result.add(
            "Listing metadata",
            not blockers,
            report.summary() if not blockers else f"{report.summary()}; {blockers[0]}",
        )
        # The description can be incomplete without being dishonest. Only a
        # claim that breaks a rule blocks; an empty slot is advisory, because an
        # author may legitimately publish with fewer than seven keywords.
        claim_blockers = [b for b in blockers if b.startswith("description:")]
        result.add(
            "Description claims",
            not claim_blockers,
            "no banned claims in the description"
            if not claim_blockers
            else claim_blockers[0],
        )
    else:
        result.add("Listing metadata", False, "no listing.json; run 'cli.py listing --template'")
        result.add("Description claims", False, "no description to audit", blocking=False)

    # 6. Disclosure, from the log rather than from memory.
    answers = provenance.answer_sheet(log)
    undisclosed = [q for q, (answer, _why) in answers.items() if answer not in {"No", "Yes"}]
    result.add(
        "Disclosure answers",
        not undisclosed and not log.errors,
        "derived from provenance.csv"
        if not undisclosed and not log.errors
        else (log.errors[0] if log.errors else f"{undisclosed[0]} unanswered"),
    )

    # 7. Handoff completeness: the set exists or it does not.
    handoff_dir = project / "handoff"
    result.add(
        "Deliverable set",
        (handoff_dir / "README.md").exists(),
        "handoff/README.md present" if (handoff_dir / "README.md").exists() else "run 'cli.py handoff'",
        blocking=False,
    )

    print(policy.render(result).rstrip("\n"))
    out = policy.write(result, project)
    print(f"\nWrote {out}")
    return 0 if result.ok else 1


def _first(report) -> str:
    """The first real problem in a validate.Report, for a one-line pre-flight row.

    This read `report.items` with an `item.ok` flag, which a Report has never
    had, so every failing step in pre-flight said "unknown problem" instead of
    naming the file or the chapter the author has to fix.
    """
    errors = getattr(report, "errors", [])
    if errors:
        return f"{errors[0].code}: {errors[0].message}"
    warnings = getattr(report, "warnings", [])
    if warnings:
        return f"{warnings[0].code}: {warnings[0].message}"
    return "no problem found"


def cmd_prose(args) -> int:
    project = _project(args.project)
    book = _load_json(project / "book.json")
    document = _document(project)
    report = prose.analyse(document, language=_meta(book).language)
    print(prose.render(report))
    return 0


def cmd_provenance(args) -> int:
    project = _project(args.project)
    path = project / "provenance.csv"
    if args.template:
        document = _document(project)
        figures = [str(spec.get("id")) for spec in _figure_assets(project)]
        provenance.write_template(path, len(document.chapters), figures)
        print(f"Wrote {path} with a row per chapter and figure. Fill in how each was made.")
        return 0
    log = _load_provenance(project)
    for error in log.errors:
        print(f"  [provenance] {error}")
    answers = provenance.answer_sheet(log)
    print(provenance.render_answers(answers))
    (project / "build").mkdir(exist_ok=True)
    (project / "build" / "disclosure-answers.txt").write_text(
        provenance.render_answers(answers), encoding="utf-8"
    )
    return 0 if not log.errors else 1


def cmd_report(args) -> int:
    project = _project(args.project)
    book = _load_json(project / "book.json")
    document = _document(project)
    figure_assets = _render_figures(project, write=False)
    covers, cover_png = _render_cover(project, write=False)
    scores = _load_json(project / "scorecard.json") if (project / "scorecard.json").exists() else {}

    built = project / "build" / "book.epub"
    package_report = (
        validate.check_package(built)
        if built.exists()
        else _absent_package_report()
    )
    source_report = validate.check_source(
        book, document, _figure_assets(project), cover_png, _image_names(project)
    )
    log = _load_provenance(project)
    prose_report = prose.analyse(document, language=_meta(book).language)
    fact_ledger = _load_ledger(project, document)
    bqi = scorecards.book_quality(
        document,
        package_report,
        figure_assets,
        cover_png,
        scores,
        prose_report,
        fact_ledger,
        log.rows,
        project,
    )
    hai = scorecards.human_authenticity(log.rows, scores, project)
    licence_ok = bool((project / "LICENCES.md").exists())
    verdict, blockers = scorecards.gate(
        bqi, hai, package_report, licence_ok, scorecards.unevidenced(project, scores)
    )
    answers = provenance.answer_sheet(log)

    listing_html = ""
    listing_path = project / "listing.json"
    if listing_path.exists():
        spec = _load_json(listing_path)
        chunks = ["<h3>Royalty scenarios</h3>"]
        price = float(spec.get("price", 4.99) or 4.99)
        size = built.stat().st_size / 1048576 if built.exists() else 1.0
        chunks.append(f"<pre>{listing.price_scenarios(price, max(size, 0.1))}</pre>")
        keywords = [str(k) for k in spec.get("keywords", [])]
        errors, advice = listing.keyword_report(
            str(book.get("book", {}).get("title", "")),
            str(book.get("book", {}).get("subtitle", "")),
            keywords,
        )
        chunks.append("<h3>Keyword audit</h3><ul>")
        chunks.extend(f"<li>{item}</li>" for item in errors or ["No errors in the seven slots."])
        chunks.extend(f"<li>{item}</li>" for item in advice)
        chunks.append("</ul>")
        description = spec.get("description") or {}
        if all(str(description.get(key, "")).strip() for key in ("hook", "promise")):
            try:
                variants = listing.build_descriptions(description)
            except listing.ListingError as error:
                chunks.append(f"<p>{error}</p>")
            else:
                chunks.append("<h3>Description variants</h3>")
                for variant in variants:
                    chunks.append(
                        f"<p><b>{variant.label}</b> · {variant.words} words · "
                        f"{len(variant.html)} characters</p>"
                    )
                    if variant.problems:
                        chunks.append("<ul>")
                        chunks.extend(f"<li>{item}</li>" for item in variant.problems)
                        chunks.append("</ul>")
                    chunks.append(f"<pre>{variant.plain}</pre>")
        else:
            chunks.append(
                "<p>Fill the description slots in listing.json to generate the three "
                "description variants here.</p>"
            )
        listing_html = "".join(chunks)

    page = report_mod.build(
        meta=book.get("book", {}),
        document=document,
        figures=figure_assets,
        cover_concepts=covers,
        package_report=package_report,
        source_report=source_report,
        bqi=bqi,
        hai=hai,
        gate_verdict=verdict,
        gate_blockers=blockers,
        answers=answers,
        listing_html=listing_html,
        provenance_rows=len(log.rows),
        prose_report=prose_report,
    )
    out = project / "build" / "report.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"Wrote {out}")
    print(
        f"Book Quality Index {bqi.total}/{bqi.maximum} · "
        f"Human Authenticity Index {hai.total}/{hai.maximum} · {verdict}"
    )
    return 0 if verdict == "PUBLISH READY" else 1


def _absent_package_report() -> validate.Report:
    report = validate.Report()
    report.error("package.absent", "no built EPUB yet; run 'cli.py build'")
    return report


def _demo_blueprint() -> dict:
    """A plan the demo manuscript already contradicts, which is the point.

    Its budget is deliberately larger than the sample text, so `blueprint
    --harvest` shows a real diagnosis rather than a clean bill of health.
    """
    def chapter(title, promise, *sections):
        return {"title": title, "promise": promise, "sections": list(sections)}

    def section(title, words, purpose, question, fact=""):
        return {
            "title": title,
            "words": words,
            "purpose": purpose,
            "questions": [question],
            "facts": [fact] if fact else [],
        }

    return {
        "book": "Quiet Kitchen",
        "premise": "Most weeknight cooking fails from too many decisions, not too little time.",
        "reader": "Cooks because they must, four nights a week.",
        "transformation": "Gets one good dinner made without decision fatigue.",
        "chapters": [
            chapter(
                "How to use this book",
                "Sets the four-decision frame in under a page.",
                section("The four decisions", 300, "Name the frame.", "Which decision was hardest to accept?", "The four decisions in order"),
            ),
            chapter(
                "Why the kitchen gets loud",
                "Shows that a busy kitchen is a decision problem.",
                section("The open fridge", 450, "Make the reader recognise their own evening.", "What does your 6:40pm look like?", "The most common failure moment"),
            ),
            chapter(
                "The one-pan rule",
                "Gives a rule the reader can apply tonight.",
                section("Choosing the pan", 500, "One decision replaces five.", "What did you get wrong first?", "Pan size by number of eaters"),
                section("When one pan is wrong", 300, "Keep the rule honest.", "When does the rule fail?"),
            ),
            chapter(
                "Timing beats tasting",
                "Replaces taste with a timer and a reason to trust it.",
                section("The first timer", 400, "Show the change.", "What did timing fix?", "Timings for three proteins"),
            ),
            chapter(
                "Notes are the whole method",
                "Shows the habit that makes the second attempt easier.",
                section("One line per meal", 350, "Make the note small enough to survive.", "What do you actually write down?", "A real note from the log"),
            ),
        ],
    }


def _demo_photo() -> bytes:
    """A plain, clearly synthetic image so `demo` exercises the images folder.

    It is not art and it is not a photograph: a solid card with a drawn border,
    made by the same canvas the figures use. Its only job is to be a real file
    that a real `![alt](images/...)` reference resolves to, so the one part of
    the pipeline a demo used to skip is now covered.
    """
    from tools.kindle_studio.raster import Canvas

    canvas = Canvas(900, 600, background=(246, 241, 232))
    for inset in (60, 68):
        canvas.rect(inset, inset, 780 - 2 * (inset - 60), 480 - 2 * (inset - 60), (52, 74, 60))
    canvas.rect(76, 76, 748, 448, (246, 241, 232))
    canvas.rect(110, 300, 680, 4, (52, 74, 60))
    return canvas.to_png()


def _demo_niche() -> dict:
    """A small, honest dossier: claims, labels, sources, and a concept card."""
    def claim(text: str, label: str, source: str = "", date: str = "") -> dict:
        return {"claim": text, "evidence": label, "source": source, "date": date}

    return {
        "niche": "weeknight cooking for people who dislike cooking",
        "category": "Cookbooks, Food & Wine > Quick & Easy",
        "concept": {
            "title_shape": "Quiet Kitchen",
            "promise": "Four decisions that make weeknight cooking calmer, not faster.",
            "reader": "Cooks because they must, four nights a week, with no interest in becoming a cook.",
            "moment": "6:40pm, tired, fridge open, deciding nothing.",
            "transformation": "Gets one good dinner made without decision fatigue or a sink of pans.",
            "angle": "Every quick cookbook sells speed. This one sells fewer decisions.",
            "not_this": "Not a meal-prep planner, not a 15-minute recipe collection.",
            "proof": "Cooking logs and repeated meals, not invented menus.",
        },
        "borrowed_concept": {"source_title": "", "differs_by": ""},
        "evidence": {
            "demand": [
                claim("Quick & Easy is a stable category with a permanent audience", "ESTIMATED", "publisher category lists", "2026-12-07"),
                claim("Interest is seasonal but persistent", "INFERRED"),
            ],
            "competition": [
                claim("The Kindle Quick & Easy top sellers are celebrity-led cookbooks", "VERIFIED", "https://us.amazon.com/Best-Sellers-Kindle-Store-Quick-Easy-Cooking/zgbs/digital-text/156202011", "2026-12-07"),
                claim("Self-published entrants in the same category sit far down the sales rank, 590K-738K", "VERIFIED", "https://us.amazon.com/Budget-Friendly-Weeknight-Dinners-Delicious-Affordable-ebook/dp/B0HDCBJPKQ", "2026-12-07"),
            ],
            "buyer": [
                claim("Buyer is time-poor rather than enthusiast", "ESTIMATED", "review language", "2026-12-07"),
            ],
            "advantage": [
                claim("Author has cooking logs to draw on", "ESTIMATED", "own material", "2026-12-07"),
            ],
            "difference": [
                claim("Top titles sell recipes; few sell decision reduction", "ESTIMATED", "category browsing", "2026-12-07"),
            ],
            "series": [claim("Opens to equipment, timing and batch volumes", "INFERRED")],
            "visual": [claim("Timelines and pan diagrams suit the material", "INFERRED")],
            "durability": [claim("Home cooking is durable", "ESTIMATED", "long category history", "2026-12-07")],
            "reach": [claim("Readers gather in home-cooking newsletters", "INFERRED")],
            "compliance": [
                claim("No medical or financial claims; recipes are the author's own", "INFERRED"),
            ],
        },
        "sources": [
            {"url": "https://us.amazon.com/Best-Sellers-Kindle-Store-Quick-Easy-Cooking/zgbs/digital-text/156202011", "checked": "2026-12-07", "notes": "category top sellers"},
            {"url": "https://us.amazon.com/Budget-Friendly-Weeknight-Dinners-Delicious-Affordable-ebook/dp/B0HDCBJPKQ", "checked": "2026-12-07", "notes": "self-published rank"},
        ],
    }


def cmd_demo(args) -> int:
    """Build the worked example into a temporary folder, so nothing lands in git."""
    import shutil
    import tempfile

    source = Path(__file__).resolve().parent / "example"
    target = Path(args.project).resolve() if args.project else Path(tempfile.mkdtemp()) / "book"
    target.mkdir(parents=True, exist_ok=True)
    (target / "figures").mkdir(exist_ok=True)
    (target / "cover").mkdir(exist_ok=True)
    (target / "drafts").mkdir(exist_ok=True)

    shutil.copy(source / "manuscript.md", target / "manuscript.md")
    (target / "images").mkdir(exist_ok=True)
    (target / "images" / "note-card.png").write_bytes(_demo_photo())
    shutil.copy(source / "figures.json", target / "figures" / "specs.json")
    shutil.copy(source / "cover.json", target / "cover" / "concepts.json")
    # A demo niche dossier, so the research half of the pipeline can be run in
    # the same minute as the build half. It is deliberately not a passing
    # dossier: it shows the gate saying no for a stated reason.
    (target / "niche.json").write_text(
        json.dumps(_demo_niche(), indent=2) + "\n", encoding="utf-8"
    )
    (target / "blueprint.json").write_text(
        json.dumps(_demo_blueprint(), indent=2) + "\n", encoding="utf-8"
    )
    # The demo book's two numbers are backed by the fictional author's own
    # timings, so the ledger passes and shows what a clean one looks like.
    (target / "facts.csv").write_text(
        "id,claim,chapter,kind,basis,reference,checked,applies_to,note\n"
        "F001,18 minutes,The one-pan rule,quantity,measured,three timed washes,"
        "2026-12-07,one pan and one plate,\n"
        "F002,4 minutes,The one-pan rule,quantity,measured,same three washes,"
        "2026-12-07,one pan and one plate,\n",
        encoding="utf-8",
    )
    # A complete listing, so the worked example can show the listing gate
    # passing as well as failing.
    (target / "listing.json").write_text(
        json.dumps(
            {
                "keywords": [
                    "one pan cooking",
                    "weeknight dinner ideas",
                    "cooking for beginners",
                    "meal planning for one",
                    "kitchen habits that stick",
                    "small kitchen cooking",
                    "cook once eat twice",
                ],
                "description": {
                    "hook": "Weeknight cooking goes wrong before the pan is hot.",
                    "promise": "Four decisions turn a rushed dinner into a calm one, "
                    "without a new recipe.",
                    "inside": [
                        "The one-pan rule, and the nights it is wrong",
                        "A timer that replaces tasting",
                        "The one-line note that turns a night into a method",
                        "How to repeat a good night without repeating the work",
                    ],
                    "for_who": "Anyone who cooks after work and dreads the cleanup "
                    "more than the cooking.",
                    "not_for": "Readers looking for restaurant technique or a "
                    "two-hundred-recipe collection.",
                    "credibility": "Eleven nights of measured timings in my own "
                    "kitchen, logged and kept.",
                    "action": "Cook tonight's dinner in one pan and write one line "
                    "about it afterwards.",
                },
                "price": 6.99,
                "category": "Cooking, Food & Wine > Methods > Quick & Easy",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (target / "book.json").write_text(
        json.dumps(
            {
                "book": {
                    "title": "Quiet Kitchen",
                    "subtitle": "Four decisions that make weeknight cooking calmer",
                    "author": "Ada Fenwick",
                    "language": "en",
                    "book_code": "KAS-DEMO",
                    "edition": "First edition",
                    "year": 0,
                    "copyright_holder": "Ada Fenwick",
                },
                "disclosure": {"ai_text": "No", "ai_images": "No", "ai_translation": "No"},
                "overrides": {},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (target / "scorecard.json").write_text(
        json.dumps(
            {
                "readability_pass": True,
                "fact_ledger_clean": True,
                "look_inside_pass": True,
                "packaging_pass": True,
                "promise_pass": True,
                "original_assets": 5,
                "voice_profile_pass": True,
                "concrete_detail_pass": True,
                "original_framework": True,
                "filler_check_pass": True,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    # The demo states its own authorship rather than borrowing the blank
    # template: it is a worked example, so the log has to be a worked log. The
    # claims in it are fictional, and they are written here rather than by
    # write_template, which no longer answers questions on the author's behalf.
    (target / "provenance.csv").write_text(
        "component,created_by,how,date,evidence,ai_involvement,disclosure_decision\n"
        + "".join(
            f"chapter {index},author,"
            "\"written by hand from eleven nights of my own timed washes\","
            f"2026-12-01,{evidence},ai-assisted: editing suggestions,"
            "\"No disclosure: my own words; AI used only for spelling and grammar, which KDP does not ask about\"\n"
            for index, evidence in enumerate(
                [
                    "drafts/ch01-timings.csv and voice notes",
                    "drafts/ch02-timings.csv",
                    "drafts/ch03-notes.md",
                    "drafts/ch04-notes.md",
                    "drafts/ch05-notes.md",
                    "drafts/ch06-notes.md",
                    "drafts/ch07-notes.md",
                ],
                start=1,
            )
        )
        + "".join(
            f"figure: {figure},deterministic tool,"
            "\"generated from a figure spec by tools/kindle_studio\","
            f"2026-12-01,figures/specs.json,"
            "none,\"No disclosure: drawn by code, not generated by an AI tool\"\n"
            for figure in ("f-steps", "f-compare", "f-flow", "f-callout")
        )
        + "cover,deterministic tool,"
        "\"typographic cover rendered by tools/kindle_studio from my title and palette\","
        "2026-12-01,cover/concepts.json,"
        "none,\"No disclosure: drawn by code, not generated by an AI tool\"\n",
        encoding="utf-8",
    )
    (target / "LICENCES.md").write_text(
        "# Licences\n\n"
        "Every figure and the cover in this project were drawn by "
        "tools/kindle_studio. There is no third-party image, icon or font.\n",
        encoding="utf-8",
    )
    # The demo's scorecard states judgements; each one now needs a file, so the
    # worked example writes them. They are short and fictional, and they show
    # what "evidence for a judgement" is supposed to look like.
    (target / "drafts" / "voice-profile.md").write_text(
        "# Voice profile\n\n"
        "Derived by hand from three of my own drafts.\n\n"
        "- Sentences run 8 to 22 words; I break a long one with a short one.\n"
        "- I open with the situation, not the principle.\n"
        "- I use one concrete object per paragraph: a pan, a timer, a note.\n"
        "- I avoid the second person plural and the word 'journey'.\n",
        encoding="utf-8",
    )
    (target / "drafts" / "look-inside.md").write_text(
        "# Look Inside review\n\n"
        "Read the first ten percent as a buyer sees it in the sample.\n\n"
        "- The sample ends mid-method, after the first decision is made.\n"
        "- The table lands inside the sample, which is the strongest proof on offer.\n"
        "- No figure appears before the sample ends; consider moving the callout up.\n",
        encoding="utf-8",
    )
    (target / "drafts" / "promise-check.md").write_text(
        "# Promise check\n\n"
        "The cover promises four decisions. The book delivers four.\n\n"
        "- Decision one: the pan. Delivered in chapter two.\n"
        "- Decision two: the timer. Delivered in chapter three.\n"
        "- Decision three: the note. Delivered in chapter four.\n"
        "- Decision four: the repeat. Delivered in chapter six.\n"
        "- Nothing on the cover is left unpaid. One thing is promised and thin: the\n"
        "  shopping list, which gets a paragraph rather than a chapter.\n",
        encoding="utf-8",
    )
    (target / "drafts" / "framework.md").write_text(
        "# The framework\n\n"
        "**Four decisions before the pan.**\n\n"
        "Choosing the pan, setting the timer, writing the note, repeating the night.\n"
        "Three of the four are made before heat. That ordering is the position: most\n"
        "weeknight cooking advice starts at the recipe, and the recipe is the last\n"
        "decision, not the first.\n",
        encoding="utf-8",
    )
    print(f"Example project written to {target}")
    print("The example is a short demonstration, not a book. It will score low on length, on purpose.")
    return 0


def cmd_import(args) -> int:
    """Bring a Word document in as manuscript.md, reporting what was left behind."""
    project = Path(args.project).resolve() if args.project else Path.cwd() / "book"
    try:
        conversion = docsource.convert_to(
            Path(args.file).expanduser(),
            project,
            force=args.force,
            dry_run=args.dry_run,
        )
    except docsource.DocxError as error:
        raise SystemExit(f"cannot import: {error}") from error

    carried = conversion.counts()
    print(f"Imported {Path(args.file).name}")
    if carried:
        for where in sorted(carried):
            print(f"  carried    {where}: {carried[where]}")
    for note in conversion.notes:
        if note.kind != "carried":
            print(f"  {note.mark:<9}  {note.where}: {note.message}")
    if not conversion.parsed:
        print(f"\nFAIL: the converted text was rejected by the toolkit parser: {conversion.parse_error}")
        return 1
    print(
        f"\n{conversion.chapters} chapters, {conversion.words:,} words, "
        f"{len(conversion.images)} image(s)"
    )
    if args.dry_run:
        print("Dry run: nothing was written. The converted text is below.\n")
        print(conversion.markdown)
        return 0 if conversion.ok else 1
    print(f"Wrote {project / 'manuscript.md'} and {project / 'build' / 'import-report.md'}")
    if conversion.errors:
        print(
            f"\n{len(conversion.errors)} item(s) need you before the book is whole: "
            "see build/import-report.md. The words are all there; the gaps are listed."
        )
        return 1
    return 0


def cmd_listing(args) -> int:
    """Check and export the KDP listing metadata: keywords, description, sheet."""
    project = _project(args.project)
    book = _load_json(project / "book.json")
    meta = _meta(book)
    path = project / "listing.json"

    if args.template:
        if path.exists() and not args.force:
            # Rewriting a blank scaffold is harmless; rewriting a listing
            # somebody has actually written is not.
            existing = listing.ListingReport(_load_json(path), meta.title, meta.subtitle)
            if existing.filled_slots() or existing.keywords:
                raise SystemExit(
                    f"{path} already holds a listing ({existing.summary()}); "
                    "pass --force to reset it"
                )
        slots = {name: ([] if name == "inside" else "") for name, _ in listing.SLOTS}
        path.write_text(
            json.dumps(
                {
                    "keywords": [""] * listing.KEYWORD_SLOTS,
                    "description": slots,
                    "price": 0.0,
                    "category": "",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"Wrote {path} with {len(listing.SLOTS)} description slots and seven keyword slots.")
        for name, label in listing.SLOTS:
            print(f"  {name:<12} {label}")
        print("\nThe toolkit assembles these into three descriptions. It cannot write them.")
        return 0

    if not path.exists():
        raise SystemExit(
            f"no {path}; run 'cli.py listing --template' to start one, "
            "or 'cli.py init' to scaffold a project"
        )
    spec = _load_json(path)
    report = listing.ListingReport(spec, meta.title, meta.subtitle)

    price = spec.get("price")
    price = float(price) if isinstance(price, (int, float)) and price > 0 else None
    built = project / "build" / "book.epub"
    file_mb = built.stat().st_size / 1048576 if built.exists() else None
    category = str(spec.get("category") or "").strip()

    print(f"Listing: {report.summary()}")
    missing = report.missing_slots()
    if missing:
        print("  empty description slots:")
        for name in missing:
            label = dict(listing.SLOTS)[name]
            print(f"    {name:<12} {label}")
    variants, problem = report.descriptions()
    if problem and not missing:
        print(f"  description cannot be assembled: {problem}")
    for variant in variants:
        print(
            f"  {variant.label:<16} {variant.words:>4} words  "
            f"{len(variant.html):>5} chars"
            + ("" if not variant.problems else f"  {len(variant.problems)} problem(s)")
        )
        for item in variant.problems:
            print(f"    - {item}")
    for error in report.keyword_errors():
        print(f"  keyword error: {error}")
    for advice in report.keyword_advice():
        print(f"  keyword advice: {advice}")
    if price:
        print()
        print(listing.price_scenarios(price, file_mb if file_mb is not None else 1.0))

    blockers = report.blockers()
    if blockers:
        print(f"\nListing: NOT READY ({len(blockers)} item(s))")
        for item in blockers:
            print(f"  - {item}")
    else:
        print("\nListing: READY. Every slot is filled and no claim breaks the rules.")
        print("  Whether it persuades a buyer is not something this check can tell you.")

    if args.write:
        out = project / "build" / "listing.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            listing.sheet_markdown(
                report, meta, price=price, file_mb=file_mb, category=category
            ),
            encoding="utf-8",
        )
        print(f"\nWrote {out}")
    return 0 if report.ready else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kindle-studio", description=__doc__)
    # --project is accepted before or after the command. SUPPRESS keeps the
    # subparser from overwriting a value given before it.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--project",
        default=argparse.SUPPRESS,
        help="project folder (default: ./book)",
    )
    parser.add_argument("--project", default=None, help="project folder (default: ./book)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="report what this machine can do")

    init = sub.add_parser("init", help="scaffold a project", parents=[common])
    init.add_argument("--code", help="book code, for example KAS-001")
    init.add_argument("--title", help="working title")
    init.add_argument("--author", help="pen name")
    init.add_argument("--force", action="store_true", help="write into a non-empty folder")

    sub.add_parser("figures", parents=[common], help="render figure specs to PNG")
    sub.add_parser("cover", parents=[common], help="render cover concepts to PNG")
    sub.add_parser("build", parents=[common], help="assemble and validate the EPUB")
    sub.add_parser("check", parents=[common], help="validate the manuscript without building")
    sub.add_parser(
        "demo",
        parents=[common],
        help="write the worked example to a folder and try the pipeline",
    )
    sub.add_parser("score", parents=[common], help="score the book and print the publish gate")
    sub.add_parser(
        "prose",
        parents=[common],
        help="measure reading level, sentence length and stock phrasing",
    )
    sub.add_parser("report", parents=[common], help="write build/report.html")

    sub.add_parser(
        "handoff",
        parents=[common],
        help="assemble the numbered deliverable set into handoff/",
    )

    listing_parser = sub.add_parser(
        "listing",
        parents=[common],
        help="check the KDP keywords and description and export a metadata sheet",
    )
    listing_parser.add_argument(
        "--template", action="store_true", help="write a blank listing.json to fill in"
    )
    listing_parser.add_argument(
        "--force", action="store_true", help="overwrite an existing listing.json with --template"
    )
    listing_parser.add_argument(
        "--write",
        "--open",
        dest="write",
        action="store_true",
        help="write build/listing.md, the copy-paste metadata sheet",
    )

    importer = sub.add_parser(
        "import",
        parents=[common],
        help="convert a Word .docx into manuscript.md",
    )
    importer.add_argument("--file", required=True, help="the .docx to convert")
    importer.add_argument(
        "--force", action="store_true", help="overwrite an existing manuscript.md"
    )
    importer.add_argument(
        "--dry-run", action="store_true", help="print the converted text, write nothing"
    )

    pre = sub.add_parser(
        "preflight",
        parents=[common],
        help="run every gate in order against a dated KDP policy snapshot",
    )
    pre.add_argument(
        "--snapshot", default=None, help="policy snapshot JSON to use instead of the bundled one"
    )

    facts_parser = sub.add_parser(
        "facts",
        parents=[common],
        help="audit the fact ledger against every checkable claim in the manuscript",
    )
    facts_parser.add_argument(
        "--template", action="store_true", help="write facts.csv from the claims found"
    )
    facts_parser.add_argument("--force", action="store_true", help="overwrite an existing file")

    plan_parser = sub.add_parser(
        "blueprint",
        parents=[common],
        help="check a chapter blueprint and write the author interview sheet",
    )
    plan_parser.add_argument("--file", default=None, help="path to blueprint.json")
    plan_parser.add_argument(
        "--template", action="store_true", help="write a blank blueprint.json"
    )
    plan_parser.add_argument("--book", default=None, help="book title for --template")
    plan_parser.add_argument("--force", action="store_true", help="overwrite an existing file")
    plan_parser.add_argument(
        "--interview", action="store_true", help="write drafts/interview-sheet.md"
    )
    plan_parser.add_argument(
        "--harvest", action="store_true", help="count concrete detail in the draft"
    )

    niche_parser = sub.add_parser(
        "niche",
        parents=[common],
        help="score a niche dossier against the evidence you collected",
    )
    niche_parser.add_argument(
        "--niche-file", default=None, help="path to niche.json (default: PROJECT/niche.json)"
    )
    niche_parser.add_argument(
        "--template", action="store_true", help="write a blank niche.json to fill in"
    )
    niche_parser.add_argument("--name", default=None, help="niche name for --template")
    niche_parser.add_argument("--force", action="store_true", help="overwrite an existing file")

    prov = sub.add_parser("provenance", parents=[common], help="authorship log and disclosure answers")
    prov.add_argument("--template", action="store_true", help="rewrite provenance.csv as a template")

    args = parser.parse_args(argv)
    handlers = {
        "doctor": cmd_doctor,
        "init": cmd_init,
        "figures": cmd_figures,
        "cover": cmd_cover,
        "build": cmd_build,
        "check": cmd_check,
        "demo": cmd_demo,
        "score": cmd_score,
        "prose": cmd_prose,
        "report": cmd_report,
        "niche": cmd_niche,
        "blueprint": cmd_blueprint,
        "facts": cmd_facts,
        "handoff": cmd_handoff,
        "preflight": cmd_preflight,
        "provenance": cmd_provenance,
        "import": cmd_import,
        "listing": cmd_listing,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
