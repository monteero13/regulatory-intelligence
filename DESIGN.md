---
name: Regulatory Changes
description: An analyst's register of regulatory changes, each drawn as a spectrum-allocation band of its workflow.
colors:
  paper: "#fbfbf8"
  paper-sunk: "#f2f1ec"
  paper-raised: "#ffffff"
  ink: "#1d2430"
  ink-2: "#4a5263"
  ink-3: "#6b7383"
  rule-soft: "#d5d3cb"
  focus: "#2b5fd9"
  relevant: "#1f7a4d"
  review: "#a86f00"
  review-key: "#c98a12"
  not-relevant: "#3d6fb6"
  error: "#c2412d"
  noise: "#7b8494"
  relevant-tint: "#e3f1e8"
  review-tint: "#fbf0d9"
  not-relevant-tint: "#e6edf7"
  error-tint: "#f8e4df"
  noise-tint: "#ebedf0"
  band-intake: "#e3ddcc"
  band-classify: "#b9cde8"
  band-investigate: "#f0c3d3"
  band-documents: "#f3df98"
  band-reassess: "#c3e0cb"
  band-close: "#d6cdea"
typography:
  display:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "clamp(1.25rem, 1.05rem + 0.8vw, 1.625rem)"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.015em"
  headline:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.01em"
  title:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.005em"
  body:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.55
    fontFeature: "tnum"
  small:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.55
    fontFeature: "tnum"
  label:
    fontFamily: "Public Sans, system-ui, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "0.05em"
  mono:
    fontFamily: "ui-monospace, SFMono-Regular, Cascadia Mono, DejaVu Sans Mono, monospace"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  none: "0px"
  control: "3px"
  field: "4px"
spacing:
  hair: "2px"
  xs: "0.25rem"
  sm: "0.5rem"
  md: "0.75rem"
  lg: "1rem"
  xl: "1.5rem"
  2xl: "2.5rem"
  gutter: "clamp(1rem, 2.5vw, 2rem)"
components:
  topbar:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    padding: "0.75rem clamp(1rem, 2.5vw, 2rem)"
  search-field:
    backgroundColor: "#2a3240"
    textColor: "{colors.paper}"
    rounded: "{rounded.field}"
    padding: "0 0.75rem"
  band-mini:
    backgroundColor: "{colors.paper-raised}"
    rounded: "{rounded.none}"
    height: "0.5rem"
  band-large-segment:
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "0.5rem 0.5rem 0.4rem"
  verdict-panel:
    backgroundColor: "{colors.paper-raised}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "1rem 1.25rem"
  verdict-panel-relevant:
    backgroundColor: "{colors.relevant-tint}"
  verdict-panel-review:
    backgroundColor: "{colors.review-tint}"
  verdict-panel-not-relevant:
    backgroundColor: "{colors.not-relevant-tint}"
  verdict-panel-error:
    backgroundColor: "{colors.error-tint}"
  status-option:
    textColor: "{colors.ink}"
    typography: "{typography.small}"
    rounded: "{rounded.control}"
    padding: "0.375rem 0.5rem"
  status-option-hover:
    backgroundColor: "{colors.paper-sunk}"
  select:
    backgroundColor: "{colors.paper-raised}"
    rounded: "{rounded.control}"
    padding: "0.5rem 2rem 0.5rem 0.625rem"
  table-header:
    backgroundColor: "{colors.paper-sunk}"
    typography: "{typography.small}"
    padding: "0.625rem 0.75rem"
  tab:
    textColor: "{colors.ink-2}"
    typography: "{typography.small}"
    padding: "0.5rem 0.875rem"
  tab-selected:
    backgroundColor: "{colors.paper-raised}"
    textColor: "{colors.ink}"
  tag:
    backgroundColor: "{colors.paper-raised}"
    rounded: "{rounded.none}"
    padding: "0.125rem 0.5rem"
  evidence-card:
    backgroundColor: "{colors.paper-raised}"
    rounded: "{rounded.none}"
    padding: "0.75rem 1rem"
---

# Design System: Regulatory Changes

## Overview

**Creative North Star: "The Spectrum Allocation Chart"**

The interface is printed chart stock. Every regulatory change is drawn as a band: its trip through the workflow as one horizontal strip of flat, pastel segments separated by black hairlines, the way a frequency allocation chart shows who owns each slice of spectrum. Segment width is time spent; segment colour is the kind of step. The register is a ruled table of these bands; the detail view enlarges the band into a labelled strip across the page, with the verdict and its evidence above it.

Density is high and calm. One body size carries almost all reading, figures are tabular everywhere, and columns are fixed so a change of state restyles a row without moving it. Colour does two separate jobs that never mix: saturated keys say what the system decided, pastel bands say how it got there. Depth comes from hairlines and paper tone, not shadow. The stock admin template (sidebar navigation, KPI tiles, rounded pill badges) is refused.

**Key Characteristics:**
- Warm off-white chart stock, near-black ink, 1px black hairlines around every band, table and verdict panel.
- Two colour vocabularies: saturated verdict keys and pastel workflow bands.
- Square corners everywhere except form controls (3-4px).
- Public Sans throughout, tabular numerals, a single uppercase register reserved for band segment labels.
- Fixed three-step confidence mark, the same in every context.

## Colors

A neutral paper-and-ink chart with two strictly separated colour families: saturated verdict keys and pastel allocation bands.

### Primary
- **Ink Navy** (`ink`): text, the top bar ground, every structural hairline (tables, bands, verdict panel, section underlines) and the selected-segment underline. It is the chart's line colour as much as its text colour.

### Secondary (verdict keys)
- **Relevant Green** (`relevant`): RELEVANT keys and verdict text; its tint `relevant-tint` fills the verdict panel and diff additions.
- **Review Amber** (`review` for text, `review-key` for the swatch): PENDING_REVIEW and AMBIGUOUS. The darker `review` exists because `review-key` fails as text on paper; AMBIGUOUS uses `review-key` hatched with white at 135deg. Tint `review-tint`.
- **Slate Blue** (`not-relevant`): NOT_RELEVANT keys and text, diff hunk headers. Tint `not-relevant-tint`.
- **Signal Red** (`error`): ERROR keys, failed outcomes, error notices, and the hatched failed-step segment (`error` over `error-tint`, 135deg, 3px). Tint `error-tint` also marks diff deletions and failed model messages.
- **Noise Grey** (`noise`): TECHNICAL_NOISE keys; its text falls back to `ink-3`. Tint `noise-tint`.

### Tertiary (workflow bands)
- **Intake Sand** (`band-intake`): load change, noise filter, context retrieval.
- **Classify Blue** (`band-classify`): initial assessment.
- **Investigate Rose** (`band-investigate`): browser investigation.
- **Documents Straw** (`band-documents`): document discovery and screening; also the text-selection highlight.
- **Reassess Mint** (`band-reassess`): final assessment.
- **Close Lilac** (`band-close`): decision and persistence.

### Neutral
- **Chart Stock** (`paper`): page ground.
- **Sunk Stock** (`paper-sunk`): table headers, filter-row hover, conversation wells.
- **Raised Stock** (`paper-raised`): tables, evidence cards, panels, inputs; pure white lifted one step off the page by tone and hairline.
- **Ink 2** (`ink-2`) and **Ink 3** (`ink-3`): secondary text and meta/caption text respectively.
- **Soft Rule** (`rule-soft`): inner row dividers, card borders, tabs, tags.
- **Focus Blue** (`focus`): 2px focus outlines only.

### Named Rules
**The Two Inks Rule.** Verdict keys are saturated and say what was decided; band pastels say which step ran. A verdict colour never fills a band segment and a band pastel never signals a verdict. The only crossover is the error hatch, which marks a failed step.

**The Key Plus Word Rule.** A verdict is always a bordered square key followed by its label text, never colour alone.

## Typography

**Display Font:** Public Sans (variable, self-hosted, with system-ui fallback)
**Body Font:** Public Sans
**Label/Mono Font:** system monospace stack for diffs, extracted text and model messages

**Character:** A plain civic grotesque set like a government data sheet: bold, slightly tightened headings, regular text with tabular figures, and nothing decorative.

### Hierarchy
- **Display** (700, clamp 1.25rem to 1.625rem, 1.2): the change title on the detail view, max 60ch, balanced wrap.
- **Headline** (700, 1.375rem, 1.2): the register page heading.
- **Title** (700, 1.0625rem, 1.2): detail section headings, underlined by an ink hairline with a band chip.
- **Body** (400, 0.9375rem, 1.55): all reading text; prose and summaries capped at 72ch.
- **Small** (400 to 700, 0.8125rem, 1.55): the working size for table cells, filters, meta lines, tabs, verdict labels.
- **Label** (700, 0.6875rem, 0.05em, uppercase): band segment names in the enlarged band only.
- **Mono** (400, 0.8125rem, 1.55): diffs, extracted text, model conversation bodies.

### Named Rules
**The One Reading Size Rule.** Text that is read sits at body or small. Larger sizes are only for the three heading roles; nothing is set large for emphasis.

**The Band Label Rule.** Uppercase tracked type belongs to band segment labels, the chart's own annotation. It is not used for headings, section intros or categories elsewhere.

## Layout

Full-width, gutter-padded (`gutter`, clamp 1rem to 2rem) with no max container: the band and the register table use the whole width because width is the chart's measure. The register is a two-column grid, a 15rem sticky filter column beside a fluid table, 2rem apart. The detail head is a two-column grid (verdict panel 18-28rem on the left; title, meta and the enlarged band on the right), closed by an ink hairline, followed by sections spaced 2.75rem apart. Evidence and comparisons sit in auto-fit two-column grids (min 22rem).

Rhythm is a 0.25rem ladder (0.25, 0.5, 0.75, 1, 1.5, 2.5rem); table cells pad 0.875rem by 0.75rem. Below 60rem the filters stack into an auto-fit row above the table and the detail head becomes one column. Below 44rem the filters and legend collapse behind a "Filters and legend" disclosure, the table rows become two-column cards (date and status on top, summary full-width, site and confidence beneath), the search drops under the brand, and the enlarged band scrolls horizontally rather than shrinking its segments below 5.75rem.

## Elevation & Depth

Flat. Depth is paper tone (`paper-sunk` below, `paper` ground, `paper-raised` above) plus a 1px border: ink for primary structures (tables, bands, the verdict panel), `rule-soft` for secondary ones (cards, tabs, disclosures). Sticky elements (top bar, table header, filter column) rely on solid fills, not shadows.

### Shadow Vocabulary
- **Segment selection** (`box-shadow: inset 0 -3px 0 var(--ink)`): the only shadow, an inset ink underline on the selected band segment.

### Named Rules
**The Hairline Rule.** Every band, table and verdict panel is outlined by a 1px ink rule; band segments are separated by the same rule. If a structure needs separating, it gets a line, not a shadow.

## Shapes

Square. Bands, tables, panels, cards, tags, keys and screenshots have no radius. Only interactive form controls soften: status filter rows and selects at 3px, the top-bar search at 4px, focus outlines at 2px. Recurring silhouettes are the rectangle family: the 0.75rem square verdict key, the 1.5rem by 0.625rem band swatch and section chip, the three 0.375rem by 0.75rem confidence cells, and the proportional band strip. Icons are 1.6px stroked line SVGs at 1.125rem.

## Components

### Buttons
There are no filled buttons; the product is read-only. Interactive elements are text-styled: sortable table headers (full-cell transparent buttons with a sort icon that darkens to ink when active), band segments (see the band below) and tabs.
- **Hover / Focus:** links thicken their 1px underline to 2px; every focusable element shows a 2px `focus` outline at 2px offset.

### Chips (tags)
- **Style:** square, 1px `rule-soft` border, `paper-raised` fill, 0.75rem text. Used for related technologies and parameters. No pills.

### Cards / Containers
- **Corner Style:** square.
- **Background:** `paper-raised` on the `paper` ground.
- **Shadow Strategy:** none (see Elevation).
- **Border:** 1px `rule-soft`; stacked rows and disclosures collapse their shared border.
- **Internal Padding:** 0.75rem by 1rem for evidence quotes, 0.875rem by 1rem for document rows.

### Inputs / Fields
- **Search (top bar):** dark field on the ink bar, 1px border, 4px radius, leading search icon; focus brightens the border to a light blue.
- **Select:** `paper-raised`, 1px `rule-soft`, 3px radius, custom chevron; hover darkens the border to `ink-3`.
- **Status filter:** each row is a hidden checkbox, verdict key, label and count; unchecked rows fade to `ink-3` and empty their key.

### Navigation
A sticky ink top bar carrying the brand (a four-segment miniature band plus the product name in 700) and the search. No sidebar. Detail views return through a small "All changes" back link. Tabs inside sections are flat text with a `rule-soft` baseline; the selected tab is lifted to `paper-raised` with a bordered top and sides.

### The Band (signature)
- **Mini band:** 0.5rem tall, max 30rem, under each register summary; ink-outlined, segments flexed by duration with a 3px minimum, ink hairlines between them.
- **Large band:** full width, min 4.25rem tall; each segment is a button with its uppercase label and duration, min 5.75rem wide. Hover saturates the pastel; the selected segment gets the inset ink underline and opens a step note below. A scale line under it reads "Detected" to the total time.
- **Failed step:** the red hatch. **No trace:** a dashed `ink-3` outline with a short note.

### Verdict Label and Panel
The verdict label is a key square plus a 600-weight small label in the verdict's text colour; a muted reason line may follow. The verdict panel is ink-outlined and filled with the verdict's tint, with the label enlarged to 1.25rem, the confidence mark, and key evidence quotes as white cards inside it.

### Confidence Mark
Three bordered `ink-2` cells, filled from the left (one for LOW, two for MEDIUM, three for HIGH), followed by the word. It is identical in the register, the panel and the assessment comparison.

## Do's and Don'ts

### Do:
- **Do** draw every workflow trace as a band: ink-outlined, flat pastel segments, widths proportional to duration, 1px ink hairlines between segments.
- **Do** pair every verdict colour with a bordered key square and its word.
- **Do** keep table columns fixed so a state change restyles a row without reflowing it.
- **Do** use the three-cell confidence mark wherever confidence appears.
- **Do** keep reading text at 0.9375rem or 0.8125rem with tabular numerals.
- **Do** mark selection and focus with ink or `focus` lines (inset 3px underline, 2px outline), not with shadows or fills.

### Don't:
- **Don't** add a sidebar, KPI tiles or rounded pill badges; this is a ruled chart, not an admin template.
- **Don't** use verdict colours as band fills or band pastels as verdict signals.
- **Don't** round containers, tags, keys or bands; radius is for form controls only (3-4px).
- **Don't** add drop shadows; depth is paper tone and hairlines.
- **Don't** use uppercase tracked type outside band segment labels.
