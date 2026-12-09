# Kindle Author Studio

A deterministic ebook-production toolkit for a Kindle launch, built into
Novalist's `tools/` so an author already writing in Novalist can take a
manuscript all the way to a KDP-ready EPUB, a cover, a validated package, a
scored publish gate and the exact AI-disclosure answers.

It does the parts of publishing that can be computed. It does not write the
book.

```bash
python tools/kindle_studio/cli.py doctor
python tools/kindle_studio/cli.py init --code KAS-001 --title "Your Title" --author "Your Pen Name"
# write manuscript.md yourself, describe figures and a cover
python tools/kindle_studio/cli.py figures
python tools/kindle_studio/cli.py cover
python tools/kindle_studio/cli.py build
python tools/kindle_studio/cli.py score
python tools/kindle_studio/cli.py report
```

`report` writes `build/report.html`: one file with the manuscript table, the
figure gallery, the cover concepts at full size with a 100 px thumbnail, the
validation findings, both scorecards, the disclosure answer sheet and the
listing kit.

---

## What it is for

An unknown author sells a book on the strength of the sample, the cover and the
listing, not on the name. Those three are exactly the parts a first-time author
gets wrong and an experienced one gets right by habit. This toolkit encodes the
habits:

| The part that fails silently | What the toolkit does |
| --- | --- |
| A cover that reads at 1600 px and disappears at 100 px | Renders three typographic concepts at KDP's 1.6:1 and a 100 px thumbnail of each, plus a grayscale copy for e-ink |
| Diagrams that look like clip art or do not exist | Six figure kinds drawn by code, contrast-checked at build time, never AI-generated imagery |
| An EPUB that opens in one reader and breaks in another | EPUB 3 with NCX, a two-level nav document, one file per chapter, alt text on every image |
| Broken internal links and missing images | A validator that opens the built zip and follows every href and src |
| A thin book that reviewers punish | A scorecard that will not let a 384-word stub through the gate |
| A disclosure answer guessed at publish time | Answers derived from a provenance log you keep as you write |
| Descriptions with claims that get a book pulled | A claim audit against the phrases KDP and consumer law punish |

---

## The authorship rule this toolkit is built around

Amazon requires disclosure of content **generated** by an AI tool: text, images,
and translations. Content you wrote yourself and only *edited, brainstormed or
researched* with AI is AI-assisted, and needs no disclosure.

So the toolkit is built to make the honest answer easy to give:

- **It never writes manuscript prose.** `manuscript.md` is yours. The generator
  produces front matter, back matter and navigation from your metadata, and fixed
  templates for the copyright page, which you can override.
- **Every visual it makes is drawn by code** from a JSON spec: geometry, rules
  and your words. That is not AI-generated imagery, and `provenance.py` logs it
  as a deterministic tool, which is why the image disclosure can honestly be
  "No".
- **It cannot answer the disclosure questions for you.** `provenance.csv` must
  have a row per component with who created it and how. The answer sheet is
  derived from those rows. If a row says `ai-generated`, the answer becomes
  "Yes", and the toolkit will not soften it.

Verify the current wording on KDP's own help pages before you publish, because
policies change. The toolkit reports the date its royalty figures were checked
(`listing.ROYALTY_CHECKED`) for the same reason.

---

### Unfilled text is refused

A placeholder is valid text and a valid EPUB, so the structural validator cannot
see it: a chapter titled `[title]` passed `build` and `check` with `Verdict: PASS`
and still earned 10/10 for packaging. That is now a blocking error,
`content.placeholder`, in headings and body text alike:

| Text | Verdict |
| --- | --- |
| `[title]`, `[Author Name]`, `[chapter]` | error |
| `{{book title}}` | error |
| `Lorem ipsum`, `TBD`, `TBC`, `TODO` | error |
| "insert your name", "your name here", `xxx` | error |
| `[sic]`, `[emphasis added]`, `[translated from …]` | not flagged |

The check runs on headings and body paragraphs, tables included.

### One title per chapter, and no blank chapters

Two chapters called *The one-pan rule* used to build without complaint. The
book's table of contents is keyed by a slug of the title, so both entries
pointed at the first chapter and the second one was unreachable from the
navigation — reachable only by paging through. `blueprint.json` already refused
duplicate titles when planning; the manuscript itself did not, and the
manuscript is the file that actually becomes the book.

`manuscript.md` now refuses them at parse time, naming both positions: *"chapters
3 and 5 are both titled 'The one-pan rule'"*. The builder keeps its own guard as
a backstop, because a `Document` can be assembled by other code.

A heading with nothing under it was the same class of problem: a chapter that
opens to a blank page and passes every structural check, since an empty chapter
is valid XHTML. It is now an error, `body.empty-chapter`, in `check`, `score` and
`preflight`, and `build` prints it as a note.

### File size is a cost, and a limit

An illustrated book grows fast. Each image is stored as it is, so forty plates at
a couple of megabytes each make an EPUB that KDP charges delivery on for every
single sale — at $0.15 per MB on the 70% plan, a 32 MB book costs **$4.80 in
delivery** before the royalty on a $6.99 title.

`build` and `preflight` now treat that as more than a note:

| Size | Verdict |
| --- | --- |
| under 3 MB | silent |
| over 3 MB | warning `package.size`, naming the three heaviest files and the delivery cost per sale |
| over 650 MB | **error** `package.too-large` — KDP will not accept the upload |

An oversized package loses technical-polish points and **blocks the gate**,
because it cannot be published at all. The delivery cost is also deducted from
polish, so a book that would earn twenty cents a sale does not read as
technically finished.

### Two vocabularies, now cross-referenced

Figures and covers have separate palettes — `slate ink warm forest jade` against
`midnight paper jade graphite cobalt` — and only `jade` is in both. Writing a
cover palette into a figure used to fail with `unknown palette 'midnight'`, which
did not tell you what to write instead. Both now name the list you want and say
whether the name belongs to the other one.

## Honest scope

This is what the code actually does, checked from inside this sandbox.

**Available and working**

- EPUB 3 build, validation, scorecards, gate, disclosure answers, listing kit.
- Figure engine: six kinds, four palettes, contrast guard, alt-text requirement.
- Cover forge: three concepts, exact KDP ratio, thumbnail, grayscale.
- A deterministic stroke typeface (`strokes.py`), so nothing depends on a font
  licence or an external file.

**Not available here, and what to do instead**

- **No Amazon or KDP network access from this sandbox.** Niche research, Best
  Sellers Rank, review mining and the live policy text cannot be fetched by this
  toolkit. `doctor` reports it as `blocked`. Do that research by hand; every
  number in `listing.py` carries the date it was checked.
- **No `epubcheck`** (needs Java) and no **Kindle Previewer**. The built-in
  validator covers the structural failures that matter: mimetype position and
  storage, container and rootfile, manifest and spine agreement, missing images,
  broken internal links, missing alt text. It is not a substitute for epubcheck's
  schema validation. Before publishing: run the EPUB through epubcheck if you can
  install Java, and open it in Kindle Previewer on phone, tablet and e-reader
  settings.
- **PNG only.** JPEG would need an imaging library; figures and flat covers are
  smaller and sharper as PNG anyway. A photographic cover should be exported by
  you from your own editor.
- **The typeface covers Western Europe, not the world.** Accented Latin
  letters are composed from a base glyph plus a mark, so Spanish, French,
  Portuguese, German, Italian, Dutch, Swedish, Polish and Croatian titles all
  set correctly — including ß, ł, ø and ñ. Greek, Cyrillic, Arabic and CJK are
  not drawn, and `strokes.covers()` reports them rather than rendering boxes.
  A book in those scripts needs a different toolchain, and the validator will
  not stop you from trying: check the cover visually before you publish.
- **The cover forge is a concept engine, not a designer.** It gives a first-time
  author a credible typographic cover with no licence and no AI imagery, and the
  two tests that predict cover failure. If you have any budget, the best money
  after editing is a human cover designer, briefed with the three concepts, the
  category research and the thumbnail test this toolkit prints for you.

---

## Bringing in a Word document

You probably did not write your book in Markdown. Export it from Word, LibreOffice
or Google Docs as **.docx**, then:

```
python3 tools/kindle_studio/cli.py init --project book/ --title "..." --author "..."
python3 tools/kindle_studio/cli.py import --file draft.docx --project book/
```

`import` writes `book/manuscript.md`, copies the document's images into
`book/images/`, and writes `book/build/import-report.md` describing what moved.
Add `--dry-run` to see the converted text without writing anything.

A `.docx` is a zip of XML, so this needs no library and no Word installation.
It carries across:

| In Word | In manuscript.md |
| --- | --- |
| Heading 1 / 2 / 3 | `#` / `##` / `###` |
| Title and Subtitle | front matter, `# Title` |
| Body paragraphs | plain paragraphs |
| Bullet lists | `- item` |
| Numbered lists | `1. item`, restarting per list |
| Tables | a Markdown table |
| Block quotes | `> quote` |
| Inline images | `![](images/...)` plus the bytes |
| Bold and italic | the words, without the emphasis |

**Chapters are found by heading, not by guessing.** The shallowest heading level
in the document becomes the chapter level: a manuscript that uses only Heading 2
works, and the report says the level was relocated. If no paragraph uses a
heading style at all, the import **fails** and names the fix (apply Heading 1 to
your chapter titles) rather than inventing chapters from blank lines.

### What it will not carry, and says so

These are reported per occurrence in `build/import-report.md`, never dropped
silently:

- **Bold and italic**, because the manuscript format carries no inline styling:
  emphasis belongs to the stylesheet. The words are kept; the formatting is not.
- **Comments, footnotes, endnotes, text boxes and equations**, which sit outside
  the paragraph flow.
- **Tracked changes**: the text is converted as Word shows it with changes
  accepted, so insertions stay and deletions go.
- **Merged table cells**, padded to a rectangular grid, because a Markdown table
  is a grid.

It also refuses, with a specific reason rather than a stack trace: `.doc` (the
old binary format — re-save it), `.pdf` (stores pages, not paragraphs), a `.docx`
that is really a renamed `.doc`, and a zip that is not a Word document.

### Two rules it follows

**It never writes prose.** It moves your text and inserts one heading only when
front matter would otherwise have nowhere to sit, and flags that heading in the
report. An image with no alt text is an **error**, not filled in with a
description the tool made up — the build will block until you write one.

**It checks its own output.** The converted Markdown is parsed by the toolkit's
parser before it is written. If the parser rejects it, that is a bug in the
converter, and you are told rather than handed a project that fails later.

`import` exits `1` when something needs you (a missing alt text, an image format
EPUB cannot use), `2` when the file cannot be read at all. It will not overwrite
an existing `manuscript.md` without `--force`.

## A project on disk

```
book/
  book.json          title, author, series, disclaimers, disclosure answers
  manuscript.md      the author's own writing, plus [[figure: id]] markers
  figures/specs.json the diagrams, as data
  cover/concepts.json three cover concepts and which one was chosen
  images/            your own photographs or licensed art
  drafts/            your raw drafts and voice notes, your provenance evidence
  scorecard.json     the judgements only a human can make
  listing.json       description slots and the seven keyword slots
  provenance.csv     one row per component: who made it, how, disclosure
  LICENCES.md        every asset you did not make yourself
  build/             book.epub, report.html, validation.txt, disclosure-answers.txt
```

`.epub` files and a scratch `.projects/` folder are ignored by git. A book
project holds your manuscript and drafts: keep it in your own Drive or on disk,
not in this repository.

### manuscript.md

```markdown
{front}
# How to use this book
Front matter chapters are listed first.

{/front}

# Chapter title
Plain paragraphs, in your voice.

## A section
- a bullet
- another

| Option | Cost |
| --- | --- |
| A | Low |

[[figure: fig-01-method]]
[[note: A key idea, set as a box.]]
[[try: One action, time-boxed.]]
> A pull quote.

---

{back}
# About the author
```

Rules the parser enforces rather than guessing:

- The file must open with a heading, or with a `{front}` block.
- `# ` starts a chapter; `## ` and `### ` are sections.
- A `{front}`, `{/front}`, `{back}`, `{/back}` marker governs what follows it.
- A table needs a `---` separator row and the same number of cells in every row.
- `[[toc]]` is refused; the toolkit builds the table of contents itself.
- A line that opens with `[[` must be a marker the parser knows, or the build
  stops and says so. A capitalised `[[Note: …]]`, an unknown name like
  `[[tip: …]]`, a missing closing bracket and a figure id containing a space
  are all refused.
- A line opening with `!` must be an image, `![alt](path)`. `!note` is not a
  marker.
- An empty box, `[[note:]]`, is refused: it renders as a label over nothing.
- Text that really is brackets is written with a leading backslash,
  `\[[note: literal]]`, and reaches the page with the backslash removed.

The last five used to be silent. Anything the parser did not recognise fell
through to the paragraph case, so the author's markup shipped to the reader
verbatim — `[[Note: A key idea]]` printed with its brackets, on the page of a
book the build had called `PASS`. Only `[[toc]]` was ever caught. A parser that
looks like it accepts a syntax and then prints it instead is worse than one
that refuses it.

### Navigation goes two levels deep

A chapter with sections gives the reader a contents list that can jump to a
section, not just to the chapter that contains it. Each `##` heading carries an
id, and both the nav document and the NCX nest those sections under their
chapter. `###` headings stay out: three levels is more than a phone shows, and a
nav that is longer than it is useful is its own problem.

`build()` accepted a `nav_depth` argument for its whole life and never read it.
Every book therefore shipped a flat list of chapter titles, and the sections
inside a chapter were unreachable from the reader's navigation. It is read now,
and defaults to 2. A book without sections looks the same as before.

This also closed a hole in the validator. It followed a link's path but ignored
its fragment: `text/c000.xhtml#some-section` passed as long as `c000.xhtml`
existed, whatever the fragment said. So a contents entry pointing at a section
id that had been renamed or deleted validated cleanly, and the reader's jump went
nowhere. The fragment is checked against the target document now.

### Your own photographs and art

Put a file in `images/` and point at it from any chapter:

```markdown
![A card on a counter with one line written on it](images/note-card.png)
```

The path may be written `images/note-card.png` or just `note-card.png`; both
resolve to the file. Assets are renamed on the way into the EPUB, so the
filename the reader downloads is not yours: keep the original in `images/`.

The alt text is not optional. It is what a screen reader says, and an empty
`![...]()` is an error, not a decoration.

Two things are checked before the book ships, and both changed after a bug
found in testing: a photo the text refers to and `images/` does not contain used
to be dropped from the EPUB while the build printed `PASS`. It no longer can:

| Problem | `check`, `score` and `preflight` | `build` |
| --- | --- | --- |
| `![alt](images/x.png)` with no such file | error `image.unresolved` | exits 1, names the reference |
| empty alt text | error `image.alt` | — |
| a file in `images/` nothing mentions | warning `image.unused` | warning |
| a file that is not really a picture | error `image.not-an-image` | exits 1, writes nothing |
| a picture that stops before the end | error `image.truncated` | exits 1, writes nothing |
| a zero-byte file | error `image.empty` | exits 1, writes nothing |

The build still writes the EPUB when it exits 1, because you may want to inspect
what it produced. Do not upload it: the exit code means a photograph is missing
from the book.

The last three rows are newer. `images/` was a copy of whatever bytes were in
it, so a half-finished download — or a JPEG saved as `.png` — went into the
archive intact. The package then validated cleanly, because a broken picture is
still a well-formed file reference, and the reader got a grey box. Nothing in
the toolkit read the picture's own bytes, so nothing could notice.

It reads them now. Each file must start with the signature its extension
promises and end with that format's terminator, which is how a truncated file is
caught: a 96-byte PNG is perfectly valid, so no size threshold would have
worked — an early attempt at one rejected real artwork.

### Nothing on the cover is cut off

The cover is 1600x2560 and every line of type is fitted before it is drawn. It
was not always: the tagline and the author line were set at a fixed size with
nothing measuring them, so a long tagline ran off the right edge and was cut
mid-word — the author's own words, silently truncated, on the cover of the
product. A long pen name ran off the same way.

Both are measured now:

| Text | Rule |
| --- | --- |
| Tagline | wraps to at most three lines, shrinks to 20px, and must clear the graphic's closing rule above and the author's rule below |
| Author | shrinks from 44px to fit one line, never below 28px, where it stops being legible in a thumbnail |

Text that cannot fit at those minimums is an error naming the concept, not a
truncated cover. The tagline lane also sits between two drawn rules, so the
check reserves both: an earlier version of this fix cleared the author's rule
and still printed the tagline over the graphic's bottom edge.

### figures/specs.json

```json
{
  "figures": [
    {
      "id": "fig-01-method",
      "kind": "steps",
      "title": "Four stages",
      "subtitle": "Each stage removes work from the next.",
      "palette": "slate",
      "width": 1200,
      "caption": "Figure 1. The method, stage by stage.",
      "alt": "A four-stage numbered list from clearing the counter to writing one note.",
      "items": [
        {"title": "Clear the counter", "body": "Remove what is not used in the next hour."},
        {"title": "Choose one pan", "body": "One pan forces a decision."}
      ]
    }
  ]
}
```

Kinds: `steps`, `flow`, `compare`, `matrix`, `callout`, `cycle`.
Palettes: `slate`, `ink`, `warm`, `forest`, `jade`.

Every kind of figure wraps its text inside the box that holds it, and the box
grows to fit. That was not true of two of them: `matrix` drew every cell on one
line at a fixed size and a fixed 64 px row height, so a cell longer than its
column ran straight through the next column's text and off the edge of the
image; `compare` did the same with its column headings. Both now measure,
wrap, and size the row to the tallest cell in it.

`cycle` had a worse fault. Its node titles wrapped to two lines and then drew
both at the same baseline, so any title long enough to wrap printed on top of
itself and the node became a smear. Titles now stack, the node is tall enough
for two lines, and a title that needs a third is an error naming the node.

One measurement was also wrong in a way that showed as uneven panels: row
heights were estimated from a character count at an assumed 0.47 em per glyph,
while the text was drawn using real per-glyph advances. A panel holding narrow
letters came out too short for its own text. The estimator now runs the same
wrapper the renderer does.

The renderer **refuses** a figure rather than shipping a bad one: missing alt
text, an unknown kind or palette, more items than the layout holds, a title too
long for the width, or any text that falls under a 4.5:1 contrast ratio.

### cover/concepts.json

```json
{
  "concepts": [
    {
      "concept": "quiet-kitchen-bar",
      "layout": "bar",
      "palette": "midnight",
      "title_lines": ["Quiet", "Kitchen"],
      "subtitle": "Four decisions that make weeknight cooking calmer",
      "author": "Ada Fenwick",
      "kicker": "A practical guide"
    }
  ],
  "chosen": "quiet-kitchen-bar"
}
```

Layouts: `bar`, `frame`, `stack`, `grid`, `band`. Palettes: `midnight`,
`paper`, `jade`, `graphite`, `cobalt`. `author` must match the KDP metadata
exactly, and a title line over 24 characters is refused because it cannot read
in a thumbnail.

### The answer sheet cannot contradict the log

A row logged `ai-assisted: editing suggestions` whose decision reads
"author-written" used to produce the answer `ai_text: No` with no error anywhere.
Two columns said opposite things and the disclosure sheet believed the flattering
one.

Now:

- a decision that asserts authorship while the involvement column records AI
  assistance is an **error on load**, naming the row;
- an **empty answer is not an answer**: with no text rows logged, or a row with no
  decision, the sheet leaves the question blank and tells you to fill the log,
  rather than answering `No` on your behalf;
- the `ai_text: No` explanation names the components and the kind of assistance,
  and says plainly that over-disclosing costs nothing while Amazon removes
  listings for the opposite.

### provenance.csv

| column | meaning |
| --- | --- |
| `component` | `chapter 1`, `figure: fig-01-method`, `cover`, `translation` |
| `created_by` | `author`, `human contractor`, `deterministic tool`, `ai tool` |
| `how` | one line on how it was made |
| `date` | when |
| `evidence` | the draft, voice note or file that proves it |
| `ai_involvement` | `none`, `ai-assisted: research`, `ai-assisted: editing suggestions`, `ai-assisted: brainstorming`, `ai-generated` |
| `disclosure_decision` | the decision, in your own words |

Keep your raw drafts and voice notes. They are the evidence column, and they are
what protects you if a question ever arises. Never fabricate drafts or
timestamps: a fabricated log is worse than no log.

**The template asks; it does not answer.** `provenance --template` writes a row
per component with the answer columns blank, and `load` reports each blank as an
error. An earlier version pre-filled `author`, `ai-assisted: editing suggestions`
and a no-disclosure decision on every chapter — three claims about your process
the toolkit cannot know. The cheapest route to a passing log was to leave the
toolkit's own words in place, which is the opposite of what the log is for.

**First-hand material is counted from the log, not from a box.** `original_assets`
in `scorecard.json` is not trusted when a log exists. A component counts only
when it was made by the author, names evidence, and says in `how` that the author
did work a reader could not repeat from the same sources — a test, a measurement,
a timing, an interview, a survey, an observation, your own photograph. Writing
your own prose is authorship, not first-hand material, and does not count. The
scorecard names which components earned the points.

### Every judgement needs its file

`scorecard.json` holds decisions only a person can make. A claim there used to be
worth its points on its own, so `"voice_profile_pass": true` earned 15 points for
a voice profile that no command produced and no file contained — the box was the
evidence.

Each flagged judgement now needs the file that shows you did the work:

| Flag | Needs |
| --- | --- |
| `voice_profile_pass` | `drafts/voice-profile.md`, written from your own drafts |
| `look_inside_pass` | `drafts/look-inside.md`, your review of the sample a buyer sees |
| `packaging_pass` | a completed `listing.json` |
| `promise_pass` | `drafts/promise-check.md`, whether the book delivers its cover |
| `original_framework` | `drafts/framework.md`, the framework or position, named |

Without the file the criterion scores **zero**, the evidence line says which file
is missing, and the claim becomes a **blocking reason** on the gate. `filler_check_pass`
is no longer read at all: `prose` already runs the stock-phrase list over every
chapter, so the measurement is the evidence and the box was a worse one.

### A stale build is not a pass

The package validator only sees the archive. Text edited after `build` validates
perfectly and is simply not the book you wrote, so `preflight` used to print
`Built EPUB: package PASS` for an EPUB missing a chapter you had just added.

`preflight` and `score` now compare modification times against the built EPUB. If
`manuscript.md`, `book.json`, a figure spec, the cover concepts or any image in
`images/` is newer, the build is **stale**: the pre-flight fails that row and `score`
refuses to award packaging points, with the instruction to build again.

### scorecard.json

These are the judgements code cannot measure. Leave one `false` and the score
reflects it honestly.

```json
{
  "readability_pass": false,
  "fact_ledger_clean": false,
  "look_inside_pass": false,
  "packaging_pass": false,
  "promise_pass": false,
  "original_assets": 0,
  "voice_profile_pass": false,
  "concrete_detail_pass": false,
  "original_framework": false,
  "filler_check_pass": false
}
```

`original_assets` is a count from 0 to 5: true stories, a documented experiment,
real interviews with consent, an original survey, your own photographs or
sketches, a framework you built. Treat 5 as the target, because first-hand
material is the only thing a competitor cannot copy.

---

## The publish gate

`score` exits non-zero until every hard gate passes:

- Book Quality Index **at least 90**, with no criterion under 70% of its maximum.
  The criteria sum to 110, so the figure is written `93/110`, not `93/100`.
- Human Authenticity Index **at least 90**, out of 100.
- Package validation **PASS**.
- A `LICENCES.md` exists, so every asset you did not make is logged.
- Provenance log **clean**.

The denominators are printed from the card, not hard-coded. They were not: the
HTML report and the pre-flight row both printed `93/100` for a Book Quality
Index scored out of 110, so the author was shown a different number from the one
the gate reads, with seven points of headroom that did not exist.

A book at 84 with a precise fix list is worth more than an inflated 95, so the
scores are computed from files and counts, never from opinion. The authenticity
index deliberately gives no credit for running a text through a "humanizer", and
this toolkit never does: detector scores are unreliable in both directions and
are not what KDP's rules are based on.

Exit codes: `0` clean, `1` blocked, `2` usage.

---

### If the book is not in English

The reading grade is Flesch-Kincaid, fitted to English school texts, and the
syllable counter is an English vowel-group approximation. It has no idea that
`Spülmaschinenbeladungsstrategie` is one word with eleven syllables.

So for a manuscript whose `language` is not English, `prose` still measures and
still reports, but it says so:

- the summary carries the caveat, naming the language;
- the reading-level finding says "by an English formula; treat it as a relative
  measure between chapters";
- the scorecard **applies no band** rather than failing one that does not
  measure this text. A German manuscript is not deducted four points for a
  number that was never calibrated for it.

Relative evidence is still real evidence: a chapter that reads harder than its
neighbours usually does. What is refused is treating an uncalibrated number as an
absolute verdict.

The sentence splitter also handles the punctuation that made the numbers wrong
before: `18.30 Uhr` and `2.5 kg` are not sentence breaks, and a French closing
`»` stays with the sentence it closes instead of becoming one of its own.

## Prose quality

`prose` measures the manuscript and changes nothing. It counts syllables,
splits sentences (guarding the usual false stops in "Dr.", "e.g.", "Fig."),
and reports a Flesch reading ease and grade per chapter and for the whole book.

```
python3 tools/kindle_studio/cli.py prose --project book/
```

It flags seven things, each with the count and an example: stock phrases that
appear in almost every AI-drafted manuscript (`prose.generic`), template
constructions such as "not just X but Y" (`prose.crutch`), sentences that open
with the same two words (`prose.repeated-openers`), sentences over 28 words,
paragraphs over 140 words, a reading grade outside the 7–9 band, and, when you
ask for them, adverb density and em-dash density.

Two measurements see different text, on purpose. The filler and crutch passes
read code fences too, because a model's clichés turn up in code comments and a
reader reads those comments. The reading grade does not, because a
`configuration_parameters` argument is one enormous word to a syllable counter:
including code took a sample chapter from grade 6.6 to grade 15.3. Code fences
were previously skipped by both, so a stock phrase inside one scored as invisible.

Two design choices matter:

- **The phrase list is short and specific.** A linter that flags every adverb
  teaches you to ignore it; one that flags "in today's fast-paced world" does
  not. The adverbs and em dashes are reported as counts, not as faults.
- **It never rewrites a sentence.** The words stay the author's. The output is a
  list of places to look, which is the only honest thing a program can offer
  about prose.

The reading grade feeds the "Readability and voice" criterion in the Book
Quality Index, so a book written at grade 4 loses points against the 7–9 target
until it is either rewritten or the target is consciously abandoned. Inside the
band, the score still depends on the author's own read-aloud confirmation in
`scorecard.json`.

---

## Trying it without a book

```
python3 tools/kindle_studio/cli.py demo --project demo/
```

`demo` writes a small complete project — a 381-word illustrated guide, figure
specs, three cover concepts, a full provenance log, a passing scorecard, a
`LICENCES.md` and one image in `images/` referenced from the text — so you can
run `figures`, `cover`, `build`, `prose`, `score` and `report` in order and see
every artefact before you commit your own manuscript. That image is a plain
drawn card, not a photograph and not art: its job is to exercise the one part of
the pipeline a demo used to skip entirely. Delete the folder when you are done
with it.

---

## Niche research, scored honestly

The build half of this toolkit answers "is this book publishable". `niche`
answers the question before it: "is this book worth writing". It scores a
dossier you assemble against the Niche Scorecard, and it will not move a number
because a claim is stated confidently.

```
python3 tools/kindle_studio/cli.py niche --template --name "your niche"
python3 tools/kindle_studio/cli.py niche
```

`niche.json` holds ten criteria — demand, competition, buyer clarity, author
advantage, differentiation, series potential, visual scope, durability,
reachability, compliance — and every claim under them carries an evidence label:

| Label | Worth | Meaning |
| --- | --- | --- |
| `VERIFIED` | 5 | You saw it, and there is a source and a date |
| `ESTIMATED` | 3 | A reasoned judgement from something you read |
| `INFERRED` | 2 | Follows from the evidence but was not observed |
| `SIMULATED` | 0.5 | Modelled. A hypothesis wearing a number |

Three behaviours are deliberate:

- **`VERIFIED` without a source and a date is demoted to `INFERRED`** and the
  demotion is reported. An unsourced number is a guess whether or not it was
  typed in capitals.
- **Two independent estimates beat one confident claim.** The gate asks for
  corroboration, not self-assurance, so a criterion with one strong claim still
  scores only half.
- **Blank claims are allowed and worth nothing.** The template has to be
  readable before it is written, and a blank slot is more honest than a filled-in
  one you did not check.

The gate is the plan's: **75 of 100**, no criterion under half its points, and
**Compliance and risk at 6 or better** — a niche that clears 75 while scoring 3
on compliance is a book that gets pulled. Borrowing a competitor's concept adds
the Transformation Test: at least 15 words on what your book does that theirs
does not.

`niche` writes `niche-report.md` beside the dossier: the scorecard, every claim
with its label and source, the concept card, and what is blocking the gate.

### What it cannot do

It cannot fetch Amazon's Best Seller rank, review counts or search volume for
you, and it does not pretend to. Those are the numbers the research turns on,
and they have to come from your own browsing or a paid tool. What the toolkit
does is refuse to let a guess pass as a finding, keep the date each figure was
checked, and make the difference visible in the total.

Two things worth knowing from doing this research by hand in December 2026:

- **Category "competition" tables age badly.** A beginner-beekeeping niche is
  widely listed as low competition, but five near-identical self-published
  "first year" titles appeared between April and August 2026, all with a
  month-by-month structure and a varroa chapter. The listings were not wrong
  when written; they were stale within months. Check publication dates, not just
  book counts.
- **Celebrity-led categories are closed at the top and open at the bottom.**
  Kindle Quick & Easy is led by named television cooks, while the self-published
  entries in the same category sell at Best Seller Rank 590,000 to 738,000. That
  is not a wall you beat with better prose; it is a bet, and the scorecard is
  designed to make you say so out loud.

---

## The blueprint, and the interview that fills it

A niche decides whether to write. The blueprint decides what the book *is*,
chapter by chapter, before a draft exists. `blueprint.json` gives every chapter
a promise and every section a word budget and a purpose:

```
python3 tools/kindle_studio/cli.py blueprint --template --book "your book"
python3 tools/kindle_studio/cli.py blueprint --harvest --interview
```

A section budget is bounded at **250 to 700 words**. That is the load-bearing
number: a chapter that cannot be planned in sections of that size is not a
chapter, it is a heading with ambitions. The blueprint refuses a chapter with no
promise, a chapter with no sections, and a duplicate title.

### Harvest: is there anything in the draft only you could have written

`--harvest` counts the material that experience produces and advice does not —
numbers, times, money, measurements, dates, names, first-person history and
quoted speech — and reports it as **concrete details per hundred words**, so a
short chapter is not flattered by its length.

It also names the chapters containing *nothing* from that list. Those are the
chapters that read as advice, and they are the reason a short book feels thin:
not too few words, too few facts.

This is a measurement, not a verdict. A paragraph of pure numbers can still be
dishonest, and a paragraph with none can still be true. But a chapter with no
numbers, no times, no names and no quotes is a chapter the reader cannot check,
and the count is the cheapest way to see that before a reviewer does.

### Interview: ask the author, at the right moment

`--interview` writes `drafts/interview-sheet.md`, and it is built from the gaps
rather than from a generic list:

- **Your own questions come first**, in the order you wrote them into the
  blueprint. You thought about your book before the toolkit did.
- **Then the generated questions for that chapter**, chosen by what is missing:
  `specifics` when the draft has little concrete material, `limits` when it has
  no numbers at all, `method` when the section has no questions of its own.
- **Then the draft status** for that chapter and the list of what is absent.

The questions only ever ask. They do not draft, complete or paraphrase an
answer, because the answer is the book. What the toolkit does is remember to ask
the question you would have skipped, at the point where you can still answer it.

---

## The fact ledger: is any of this checkable

`scorecard.json` has a `fact_ledger_clean` flag, and on its own that flag is just
a checkbox. `facts` makes it mean something. It extracts every claim a reader can
check — money, percentages, dates, quantities, measurements — into `facts.csv`,
and asks you to record where each one came from.

```
python3 tools/kindle_studio/cli.py facts --template
python3 tools/kindle_studio/cli.py facts
```

Every row needs a **basis**:

| Basis | What you are saying |
| --- | --- |
| `source` | You read it somewhere and can name where |
| `measured` | You measured or counted it yourself |
| `witnessed` | You saw it happen |
| `derived` | It follows arithmetically from other claims in the book |

A `source`, `measured` or `witnessed` row needs a **reference** and a **check
date**. A `derived` row needs no external source, but the arithmetic has to be
in the book for a reader to follow.

The rule is blunt: **a checkable claim with no basis blocks the build.** So does
a claim in the manuscript that never made it into the ledger, a basis with no
reference, and a sourced claim with no date. A row that no longer appears in the
manuscript is reported but does not block — that is an edit, not a hole.

Two columns are checked rather than merely filled. The check date has to be
written `YYYY-MM-DD` and cannot be in the future — a row dated `2099-01-01`
records a check nobody has made. The reference cannot be a phrase that points
nowhere: `see above`, `ibid`, `n/a`, `TBC` and a bare `-` are refused, because a
reference that names no source is a blank cell with better manners. Both used to
pass, and the ledger then reported *"Every checkable claim has a basis, a
reference and a date"* for a row reading `see above` / `soon`.

What it still does not do is judge the source. A reference of `my kitchen log`
and a reference of `a 2019 study I have not opened` are treated alike. The
ledger's claim is narrower than it looks, and deliberately so: it says you named
something, not that the something is good.

Two things this deliberately does not do:

- **It does not decide whether a claim is true.** It records whether you can say
  where it came from and when you checked it. A book of unbacked numbers is not
  necessarily wrong; it is uncheckable, and that is how a reviewer meets it.
- **It does not extract prose.** Only things with a number attached. A sentence
  without a figure is not a fact claim in the sense KDP reviewers act on, and
  treating opinion as fact would make the ledger unusable.

The Book Quality Index reads the ledger rather than the checkbox. A clean ledger
scores 10 on "Accuracy and sourcing"; a ledger with an unbacked claim scores 0
and **names the claim**; a ticked box with no `facts.csv` scores 6, and says why.

---

## The listing: keywords, description and the paste sheet

`listing.py` has always held the description assembler, the keyword audit and the
royalty maths, but nothing surfaced them: `listing.json` could only be written by
hand, so deliverable 07 could never become ready. `listing` is the command.

```
python3 tools/kindle_studio/cli.py listing --template   # seven slots, seven keywords
python3 tools/kindle_studio/cli.py listing              # check it
python3 tools/kindle_studio/cli.py listing --write      # build/listing.md
```

`--write` produces the sheet you actually work from: a table of KDP's metadata
fields — title, subtitle, author, series, language, categories, keywords, price,
delivery size — each showing where its value came from, followed by three
description variants, the keyword audit and royalty arithmetic on the built EPUB's
real size.

**It never writes a claim.** A field the project cannot fill is written as
`[[NEEDED: ...]]`, visible in the file and impossible to paste by accident. The
seven description slots — hook, promise, inside, for who, not for you,
credibility, first action — must hold your words. The toolkit arranges them three
ways; it cannot supply them.

### What blocks, and what only advises

| Problem | Effect |
| --- | --- |
| A description slot is empty | **blocks**, and the slot is named |
| A banned claim (`bestseller`/`bestselling`, `guaranteed`, `cure` or `heals`, `clinically proven`, `doctors recommend`, `award-winning`, manufactured scarcity, a fixed-time result, free in exchange for reviews) | **blocks**, reported once, not once per variant |
| Fewer than seven keywords | **blocks**, because an empty slot is reach given away |
| A keyword using `kindle`, `amazon`, `bestseller`, `free` or `new` | **blocks**: KDP forbids these in metadata |
| A keyword repeating only title words | advises |
| A keyword over 50 characters | advises |

The three variants differ in order and emphasis, never in substance, so passing
one means passing all — which is why a bad claim is reported once rather than
three times.

### One evaluator

`listing`, `preflight` and `handoff` all read the same `ListingReport`. The
pre-flight's "Listing metadata" and "Description claims" rows are that object's
blockers, so the three commands cannot disagree about the same file.

Two distinctions are deliberate. An **empty slot** blocks the listing but is
advisory in the pre-flight — an author may publish with six keywords, and the
pre-flight should not pretend otherwise. A **dishonest claim** blocks in both.

The claim list used to be eleven bare words, and it passed most of what a
self-published health or business book actually says. `Clinically proven`,
`doctors recommend`, `award-winning`, `bestselling`, `only 12 copies left` and
`lose 10 pounds in two weeks` were all accepted without comment. They are
caught now, and the report names the phrase in your text rather than the list
entry — it used to echo the entry, so "doctors recommend this" came back as
containing the word 'cure'.

The cost of a longer list is false positives, so the patterns are written for
precision. `Dinner in 20 minutes` is an honest claim about a recipe; a fixed-time
rule only fires when a result verb is attached to a person's outcome, as in
`fix your sleep in 7 days`. `Trusted by 12,000 home cooks` is measurable and
passes; `clinically proven` is not and does not. A test asserts both directions.

**The publish gate reads this.** It did not. `score` would call a book PUBLISH
READY with a description claiming clinical proof, because the gate only ever
looked at the book's interior. It now takes the listing's honesty blockers —
banned claims and forbidden keyword words — while leaving empty slots to
`preflight`, so an unfinished listing does not masquerade as a dishonest one.

### What this cannot tell you

Whether the listing *sells* the book. It checks that the metadata is complete and
defensible, not that it persuades. Royalty figures are arithmetic on the rates
published on the date in `listing.py`, not a forecast of sales.

## The deliverable set

A project accumulates files in the order the tools wrote them, which is not the
order anyone reads them in. `handoff` assembles the twelve numbered deliverables
into `handoff/`, one document each plus an index:

```
python3 tools/kindle_studio/cli.py handoff
```

| # | Deliverable | Built from |
| --- | --- | --- |
| 01 | Niche research dossier | `niche.json` |
| 02 | Winning book analysis and concept DNA | `niche.json` |
| 03 | Pen name and brand kit | `book.json` |
| 04 | Book blueprint | `blueprint.json` |
| 05 | Fact ledger | `facts.csv` |
| 06 | Formatted EPUB | `build/book.epub` |
| 07 | KDP listing kit | `listing.json` |
| 08 | Cover concepts | `cover/` |
| 09 | Visuals and style guide | `figures/` |
| 10 | Launch plan | `launch.md` |
| 11 | Book tracker | `tracker.md` |
| 12 | Compliance and provenance | `provenance.csv` |

Every document carries one of four status words, and the index counts them:

- **ready** — the source exists and passes the check the toolkit applies to it.
- **draft** — the source exists and does not pass.
- **template** — the file is the blank the toolkit wrote for you.
- **missing** — there is no source at all.

The last one is the point. A folder whose `06_Formatted_EPUB.md` says *not
available yet, run `cli.py build`* is worth more than one where the gap is
papered over, and `handoff` will not invent a section to fill a hole. It exits
non-zero while anything is missing, so the set is also a checklist.

Launch plan and tracker are always `template` rather than `missing`: they are
your files, and the toolkit writes the skeleton and the mechanical checkboxes
without writing the plan. `init` writes those two blanks and `handoff` judges
them against the same constant, so a fresh project reports them as `template`
and the index lists them under *Still blank* — not under *Not finished*, which
is for files that exist and fail a check. Writing anything of your own into
`launch.md` makes it `ready`; leaving the scaffold's note in place does not. The
numbered document owns its `# Launch plan` heading, so the copy of your file
inside it does not repeat the heading, and the set never contains two H1s.

---

## Pre-flight, and the date on the rulebook

Publishing is eight commands in a fixed order, and the order matters more than
any one of them. `preflight` runs them in sequence and prints one verdict:

```
python3 tools/kindle_studio/cli.py preflight
```

It calls the same functions `score`, `check`, `facts` and `provenance` call, so
there is one implementation of each rule and no second opinion to drift. What it
adds is sequencing, a single pass or fail, and `build/preflight.md` — a report
you can hand to someone else.

### The policy snapshot is dated, and it expires

Every check is run against a snapshot of KDP's rules that ships with the
toolkit, carries the date it was assembled, and names the page each rule should
be verified against. **A snapshot older than 120 days fails the pre-flight.**

That failure is deliberate. A compliance check against a rulebook nobody has
read since last year produces confidence without evidence, which is worse than
no check at all — you would ship believing something had been verified. Making
staleness a hard failure means the tool cannot quietly go out of date.

The snapshot's own header says what it is:

> Model knowledge assembled on this date, not a live fetch. Check every rule
> against the linked page before you publish.

You can substitute your own with `--snapshot path/to/snapshot.json`, which is
the intended workflow if you keep policy notes of your own. The pre-flight then
records *your* date and *your* rules in the report.

### What the verdict does not mean

`READY TO UPLOAD` means every check the toolkit can make passed. It does not
mean KDP will accept the book, it does not mean the book is good, and it does
not mean the rules are current. The report says so in its last section, because
a green light that overstates itself is the failure mode this whole toolkit is
built against.

---

## Before you click publish

1. Run `build` and `score`, and fix everything they list.
2. Run the EPUB through **epubcheck** if you can install Java.
3. Open it in **Kindle Previewer** at phone, tablet and e-reader settings, in
   light and dark.
4. Re-read the **disclosure answer sheet** in `build/report.html` and answer
   KDP's three questions exactly as it says.
5. Read the current **KDP help pages** for content guidelines, metadata, cover,
   royalties and KDP Select, and check them against `listing.ROYALTY_CHECKED`.
6. Look at each cover concept at 100 px and in grayscale before choosing.
7. The final submit is yours to click.

No toolkit can guarantee sales, ranking or that a policy will not change. What
this one removes is the class of failures that have nothing to do with the
writing: a cover that cannot be read, a broken file, a thin book, a listing that
overclaims, and a disclosure answer guessed at the last minute.

---

## Tests

```bash
python -m unittest tools/test_kindle_studio.py
```

The suite covers the stroke face, raster and PNG output, all six figure kinds
and every palette, the contrast guard, cover geometry and thumbnails, the
manuscript parser's refusals, EPUB structure, the validator's failure modes,
provenance and disclosure derivation, scorecard maths and the gate, the listing
audit, and an end-to-end `init → build → score → report` run.
