"""One self-contained HTML readout of a book project.

Everything the toolkit knows about a project rendered into a single file an
author can open, print or send to a collaborator: manuscript stats, figure
gallery, cover concepts at thumbnail and grayscale, validation findings,
scorecards, disclosure answers and the listing kit.
"""

from __future__ import annotations

import base64
import datetime
import html

from . import prose as prose_mod
from . import scorecards, validate

STYLE = """
:root {
  --ground: #12151c; --panel: #1b2029; --panel-2: #232a35;
  --text: #ece8dd; --muted: #a3a094; --faint: #6f6d63;
  --accent: #d8a33c; --good: #7fb389; --bad: #d9786c; --warn: #d8bb6a;
  --line: rgba(236, 232, 221, 0.12);
  --serif: Georgia, 'Times New Roman', serif;
  --sans: -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--ground); color: var(--text);
       font: 15px/1.6 var(--serif); }
.wrap { max-width: 1040px; margin: 0 auto; padding: 56px 32px 96px; }
header { border-bottom: 1px solid var(--line); padding-bottom: 24px; margin-bottom: 36px; }
.eyebrow { font: 600 11px/1 var(--sans); letter-spacing: 0.18em;
           text-transform: uppercase; color: var(--accent); }
h1 { font-size: 34px; line-height: 1.15; margin: 12px 0 8px; font-weight: 600; }
h2 { font-size: 21px; margin: 48px 0 6px; font-weight: 600;
     border-top: 1px solid var(--line); padding-top: 28px; }
h3 { font-size: 15px; font-family: var(--sans); margin: 26px 0 8px;
     letter-spacing: 0.04em; text-transform: uppercase; color: var(--muted); }
p, li { max-width: 74ch; }
.meta { color: var(--muted); font-size: 14px; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 12px; margin: 28px 0 8px; }
.kpi { background: var(--panel); border: 1px solid var(--line); border-radius: 8px;
       padding: 16px 18px; }
.kpi .value { font: 600 30px/1.1 var(--serif); }
.kpi .label { font: 500 11px/1.4 var(--sans); text-transform: uppercase;
              letter-spacing: 0.1em; color: var(--faint); margin-top: 6px; }
.verdict { display: inline-block; font: 600 12px/1 var(--sans); letter-spacing: 0.08em;
           text-transform: uppercase; padding: 7px 12px; border-radius: 4px; }
.pass { background: rgba(127, 179, 137, 0.16); color: var(--good); }
.fix { background: rgba(216, 187, 106, 0.16); color: var(--warn); }
.fail { background: rgba(217, 120, 108, 0.16); color: var(--bad); }
table { width: 100%; border-collapse: collapse; margin: 14px 0; font-size: 14px; }
th, td { text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--line);
         vertical-align: top; }
th { font: 600 11px/1.4 var(--sans); letter-spacing: 0.08em;
     text-transform: uppercase; color: var(--faint); }
td.num { font-variant-numeric: tabular-nums; white-space: nowrap; }
.bar { display: inline-block; width: 90px; height: 8px; background: var(--panel-2);
       border-radius: 4px; overflow: hidden; vertical-align: middle; margin-right: 10px; }
.bar span { display: block; height: 100%; background: var(--accent); }
.gallery { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
           gap: 16px; margin: 16px 0; }
figure.card { margin: 0; background: #fff; border: 1px solid var(--line);
              border-radius: 8px; padding: 12px; }
figure.card img { width: 100%; height: auto; display: block; border-radius: 4px; }
figure.card figcaption { font: 12px/1.5 var(--sans); color: #444;
                         background: #fff; margin-top: 8px; }
.covers { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
          gap: 18px; margin: 16px 0; }
.coverbox { background: var(--panel); border: 1px solid var(--line);
            border-radius: 8px; padding: 14px; text-align: center; }
.coverbox > img { width: 100%; max-width: 220px; height: auto; border-radius: 3px; }
.coverbox .thumbs { display: flex; gap: 14px; justify-content: center;
                    align-items: flex-end; margin-top: 14px; }
.coverbox .thumbs img { width: 64px; height: auto; border-radius: 2px; }
.coverbox .thumbs img.gray { filter: grayscale(1); }
.coverbox .caption { font: 12px/1.5 var(--sans); color: var(--muted); margin-top: 10px; }
.findings { list-style: none; padding: 0; margin: 10px 0; }
.findings li { border-left: 2px solid var(--faint); padding: 6px 0 6px 14px;
               margin: 0 0 6px; font-size: 14px; }
.findings li.error { border-color: var(--bad); }
.findings li.warning { border-color: var(--warn); }
.findings li.note { border-color: var(--faint); color: var(--muted); }
code { font: 12px/1.5 ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
       background: var(--panel-2); padding: 1px 5px; border-radius: 3px; }
pre { background: var(--panel); border: 1px solid var(--line); border-radius: 8px;
      padding: 14px 16px; overflow-x: auto; font: 12px/1.6 ui-monospace, Menlo, monospace; }
.answers { display: grid; gap: 10px; margin: 14px 0; }
.answer { background: var(--panel); border: 1px solid var(--line);
          border-radius: 8px; padding: 14px 16px; }
.answer .q { font: 600 12px/1 var(--sans); letter-spacing: 0.06em;
             text-transform: uppercase; color: var(--faint); }
.answer .a { font: 600 20px/1.2 var(--serif); margin: 8px 0 4px; }
.answer .why { font-size: 14px; color: var(--muted); }
footer { margin-top: 56px; padding-top: 24px; border-top: 1px solid var(--line);
         color: var(--faint); font-size: 13px; }
@media print {
  body { background: #fff; color: #111; }
  .wrap { max-width: none; padding: 0; }
  header, h2, footer { border-color: #ccc; }
  .kpi, .answer, .coverbox, pre { background: #f6f6f4; border-color: #ddd; }
  figure.card figcaption { color: #333; }
}
"""


def _esc(text) -> str:
    return html.escape(str(text), quote=True)


def _data_uri(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def _verdict_class(verdict: str) -> str:
    return {"PASS": "pass", "PUBLISH READY": "pass", "PASS WITH FIXES": "fix", "NOT READY": "fail"}.get(
        verdict, "fail"
    )


def _kpi(value, label: str) -> str:
    return f'<div class="kpi"><div class="value">{_esc(value)}</div><div class="label">{_esc(label)}</div></div>'


def build(
    meta: dict,
    document,
    figures: list,
    cover_concepts: list,
    package_report: validate.Report,
    source_report: validate.Report,
    bqi: scorecards.Scorecard,
    hai: scorecards.Scorecard,
    gate_verdict: str,
    gate_blockers: list[str],
    answers: dict,
    listing_html: str,
    provenance_rows: int,
    prose_report=None,
) -> str:
    title = meta.get("title", "Untitled")
    subtitle = meta.get("subtitle", "")
    author = meta.get("author", "")
    code = meta.get("book_code", "")
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    parts: list[str] = []
    parts.append(
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{_esc(title)} — Kindle Author Studio report</title>"
        f"<style>{STYLE}</style></head><body><div class=\"wrap\">"
    )
    parts.append(
        f'<header><div class="eyebrow">Kindle Author Studio · {_esc(code)}</div>'
        f"<h1>{_esc(title)}</h1>"
        f'<div class="meta">{_esc(subtitle)}<br>by {_esc(author)} · report generated {_esc(stamp)}</div>'
        f"</header>"
    )

    words = document.word_count
    parts.append('<div class="kpis">')
    # The denominator comes from the card. It was hard-coded to 100, but the
    # Book Quality Index is out of 110, so the report showed a score the gate
    # was not reading: 93/110 was printed as 93/100.
    parts.append(_kpi(f"{bqi.total}/{bqi.maximum}", "Book quality index"))
    parts.append(_kpi(f"{hai.total}/{hai.maximum}", "Human authenticity index"))
    parts.append(_kpi(f"{words:,}", "Words"))
    parts.append(_kpi(f"{len(document.chapters)}", "Chapters"))
    parts.append(_kpi(f"{len(figures)}", "Figures"))
    parts.append(_kpi(f"{provenance_rows}", "Provenance rows"))
    parts.append("</div>")

    # ── gate ───────────────────────────────────────────────────────────────
    parts.append("<h2>Publish gate</h2>")
    parts.append(
        f'<p><span class="verdict {_verdict_class(gate_verdict)}">{_esc(gate_verdict)}</span></p>'
    )
    if gate_blockers:
        parts.append("<ul>")
        parts.extend(f"<li>{_esc(item)}</li>" for item in gate_blockers)
        parts.append("</ul>")
    else:
        parts.append(
            "<p>Every hard gate passed: quality index, authenticity index, package "
            "validation and the licence log. The final submit is still yours to click.</p>"
        )

    # ── scorecards ─────────────────────────────────────────────────────────
    for card in (bqi, hai):
        parts.append(f"<h2>{_esc(card.name)}</h2>")
        parts.append(
            f'<p class="meta">{card.total} of {card.maximum} points. '
            "Bars show each criterion as a share of its own maximum.</p>"
        )
        parts.append("<table><thead><tr><th>Criterion</th><th>Score</th><th>Evidence</th></tr></thead><tbody>")
        for criterion in card.criteria:
            pct = round(criterion.share * 100)
            parts.append(
                "<tr>"
                f"<td>{_esc(criterion.name)}</td>"
                f'<td class="num"><span class="bar"><span style="width:{pct}%"></span></span>'
                f"{criterion.points}/{criterion.maximum}</td>"
                f"<td>{_esc(criterion.evidence)}</td></tr>"
            )
        parts.append("</tbody></table>")
        parts.append("<h3>What raises it next</h3><ul>")
        for criterion in card.weakest(3):
            parts.append(
                f"<li><b>{_esc(criterion.name)}</b> ({round(criterion.share * 100)}%): "
                f"{_esc(criterion.evidence)}</li>"
            )
        parts.append("</ul>")

    # ── manuscript ─────────────────────────────────────────────────────────
    parts.append("<h2>Manuscript</h2>")
    parts.append("<table><thead><tr><th>Chapter</th><th>Section</th><th>Words</th><th>Figures</th></tr></thead><tbody>")
    for chapter in document.chapters:
        parts.append(
            "<tr>"
            f"<td>{_esc(chapter.title)}</td>"
            f"<td>{_esc(chapter.section)}</td>"
            f'<td class="num">{chapter.word_count:,}</td>'
            f'<td class="num">{len(chapter.figures)}</td></tr>'
        )
    parts.append("</tbody></table>")

    # ── disclosure ─────────────────────────────────────────────────────────
    parts.append("<h2>Disclosure answer sheet</h2>")
    labels = {
        "ai_text": "AI-generated text",
        "ai_images": "AI-generated images",
        "ai_translation": "AI-generated translation",
    }
    parts.append('<div class="answers">')
    for key, (answer, reason) in answers.items():
        parts.append(
            f'<div class="answer"><div class="q">{_esc(labels[key])}</div>'
            f'<div class="a">{_esc(answer)}</div>'
            f'<div class="why">{_esc(reason)}</div></div>'
        )
    parts.append("</div>")
    parts.append(
        '<p class="meta">These answers are derived from provenance.csv. Change how a '
        "component was made, update the log, and regenerate the report before you "
        "answer the questions in KDP.</p>"
    )

    # ── prose ──────────────────────────────────────────────────────────────
    if prose_report is not None:
        parts.append("<h2>Prose quality</h2>")
        parts.append(
            f'<p class="meta">{_esc(prose_report.summary())}</p>'
        )
        parts.append(
            "<table><thead><tr><th>Chapter</th><th>Words</th><th>Avg sentence</th>"
            "<th>Over 28 words</th><th>Grade</th></tr></thead><tbody>"
        )
        for chapter in prose_report.chapters:
            parts.append(
                "<tr>"
                f"<td>{_esc(chapter.title)}</td>"
                f'<td class="num">{chapter.words:,}</td>'
                f'<td class="num">{chapter.avg_sentence:.1f}</td>'
                f'<td class="num">{chapter.long_sentences}</td>'
                f'<td class="num">{chapter.grade:.1f}</td></tr>'
            )
        parts.append("</tbody></table>")
        if prose_report.findings:
            parts.append('<ul class="findings">')
            for finding in prose_report.findings:
                parts.append(
                    f'<li class="warning"><code>{_esc(finding.code)}</code> '
                    f"{_esc(finding.message)}"
                    + "".join(
                        f'<br><span class="meta">"{_esc(example)}"</span>'
                        for example in finding.examples[:2]
                        if example and example not in finding.message
                    )
                    + "</li>"
                )
            parts.append("</ul>")
        else:
            parts.append("<p>Nothing flagged. That is a measurement, not a verdict.</p>")
        parts.append(
            '<p class="meta">These are places to look, not edits to make. The words '
            "stay the author's; rewrite only the ones they agree with.</p>"
        )

    # ── figures ────────────────────────────────────────────────────────────
    parts.append("<h2>Figures</h2>")
    if figures:
        parts.append('<div class="gallery">')
        for figure in figures:
            parts.append(
                f'<figure class="card"><img src="{_data_uri(figure.png)}" '
                f'alt="{_esc(figure.alt)}"/>'
                f'<figcaption><b>{_esc(figure.id)}</b> · {_esc(figure.kind)} · '
                f"{figure.width}×{figure.height} px · contrast {figure.min_contrast:.1f}:1"
                f"<br>{_esc(figure.alt)}</figcaption></figure>"
            )
        parts.append("</div>")
    else:
        parts.append("<p>No figures yet.</p>")

    # ── covers ─────────────────────────────────────────────────────────────
    parts.append("<h2>Cover concepts</h2>")
    if cover_concepts:
        parts.append('<div class="covers">')
        for cover in cover_concepts:
            parts.append(
                f'<div class="coverbox"><img src="{_data_uri(cover.png)}" '
                f'alt="Cover concept {_esc(cover.concept)}"/>'
                f'<div class="caption"><b>{_esc(cover.concept)}</b> · {_esc(cover.layout)} · '
                f"{_esc(cover.palette)} · title set at scale {cover.title_scale} · "
                f"contrast {cover.min_contrast:.1f}:1"
                "</div></div>"
            )
        parts.append("</div>")
        parts.append(
            '<p class="meta">Each concept is drawn at KDP\'s 1600×2560 ratio from type '
            "and geometry only: no font licence, no stock photo, no AI-generated image "
            "to disclose. Judge them at the 64 px thumbnail shown beside the full size, "
            "then in grayscale, which is how an e-ink Kindle shows the cover.</p>"
        )
    else:
        parts.append("<p>No cover concepts rendered.</p>")

    # ── findings ───────────────────────────────────────────────────────────
    for heading, report in (("Package validation", package_report), ("Manuscript checks", source_report)):
        parts.append(f"<h2>{_esc(heading)}</h2>")
        parts.append(
            f'<p><span class="verdict {_verdict_class(report.verdict())}">{_esc(report.verdict())}</span></p>'
        )
        if not report.findings:
            parts.append("<p>No findings.</p>")
            continue
        parts.append('<ul class="findings">')
        for finding in report.findings:
            parts.append(
                f'<li class="{finding.level}"><code>{_esc(finding.code)}</code> '
                f"{_esc(finding.message)}</li>"
            )
        parts.append("</ul>")

    # ── listing ────────────────────────────────────────────────────────────
    if listing_html:
        parts.append("<h2>KDP listing kit</h2>")
        parts.append(listing_html)

    parts.append(
        "<footer>Scores are pre-publish quality estimates, computed from the files in "
        "this project. Amazon sets its own policies and the market sets sales. After "
        "launch, feed real results back into scorecard.json and the next report will be "
        "sharper.</footer></div></body></html>"
    )
    return "".join(parts)
