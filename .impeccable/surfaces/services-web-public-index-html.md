---
version: 1
slug: "services-web-public-index-html"
primary_target: "services/web/public/index.html"
related_targets: []
---

# Surface: Change register (services/web)

Mode: Operate. Audience: compliance analysts reviewing regulatory changes; job: trust or question each verdict. Read-only (no override actions yet). English UI. Untrusted page/PDF text rendered as text only.

Screens: (1) change register: table of changes with status, filters (status, site, account), search; (2) change detail: verdict + evidence, trace band, PageCrawl details (AI summary, before/after, changed elements, diff), investigation (screenshots, extracted text, detail document, collected documents), model conversations as chat.

## Direction contract

THESIS: Every change reads as a band: its trip through the workflow drawn as one horizontal strip of coloured segments, like an allocation chart shows who owns each slice of spectrum. Refuses the stock admin template (sidebar, KPI tiles, pill soup).

OWN-WORLD: White chart stock ground (#fbfbf8), ink #1d2430, black hairline rules (1px) around every band and table; flat service-colour fills: relevant green #1f7a4d, review amber #c98a12, not relevant slate-blue #3d6fb6, error red #c2412d, noise grey #8a93a3. Tabular figures, small caps band labels. One text size reads (raise from manual board); fixed columns, state restyles rows without reflow (raise from split-flap); confidence always the same three-step mark (raise from star atlas).

STORY: The analyst scans the register, sees which changes are relevant or waiting for review, opens one, reads the verdict with its evidence first, then follows the band to see how the system got there and opens any step.

FIRST VIEWPORT: Top bar (product name, search). Left filter column with status counts as small colour keys. Main: sortable table (detected, site, change summary with its trace band beneath, status, confidence). Detail: verdict block at top-left, band enlarged as a labelled chart strip across the page, sections below.

FORM: grounded candidate 6 (Spectrum allocation chart), seed:f6f83448dc6ef05d

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
