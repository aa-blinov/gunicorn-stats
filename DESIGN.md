---
name: gunicorn-stats
description: A metrics readout with no design system behind it. One HTML page, one inline stylesheet, and the colours the operating system already has.
colors:
  primary: "#d0d0d0"
  neutral-bg: "#ffffff"
typography:
  body:
    fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: normal
  title:
    fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "32px"
    fontWeight: 700
    lineHeight: normal
    letterSpacing: normal
rounded:
  md: "8px"
spacing:
  sm: "4px"
  md: "16px"
---

# Design system: gunicorn-stats

## Overview

**Creative North Star: "The readout of an instrument"**

This project has no visual identity of its own. There is no logo, no brand
colour, no icon and no chart. The whole interface is one HTML page rendered
by `statsd-listener/listener.py`, and its stylesheet is the twenty lines of
CSS inside the `REALTIME_TEMPLATE` string. The table it produces is a
readout: the reader wants the number, the type, the raw packet and the
timestamp, and everything else is in the way.

The personality follows from that. The page has no JavaScript, so the reload
is a `<meta http-equiv="refresh">`, and the refresh interval is a radio
button the reader picks rather than a setting the page imposes. There are no
web fonts, so the type is whatever the operating system uses for interface
text. The colour scheme is the reader's: the stylesheet declares
`color-scheme: light dark` and the browser picks the pair.

The confirmed rejections, each one a decision rather than an omission:

- No brand palette. The only literal colours in the stylesheet are the two
  table border values, and both exist to make a row visible.
- No chart, no graph, no sparkline. A row of numbers is the whole readout.
- No iconography and no images. Nothing on the page is drawn.
- No animation. The page changes by being reloaded.
- No JavaScript. The only behaviour is a form that submits and a refresh
  meta tag.

Key characteristics:

- One column, one table, five columns in the table.
- Density over comfort: the row height is set by `0.4rem 0.6rem` of padding
  and a `0.95rem` font.
- The system owns the palette and the type. The stylesheet owns the layout.

## Colors

There is no primary, secondary or tertiary colour. The palette has three
roles and the browser supplies two of them.

### Neutral

- **Table rule** (`#d0d0d0`): the `1px solid` border around every cell in
  the light scheme. It is the only literal colour in the page that is not a
  wash.
- **Dark table rule** (`#555`): the same border under
  `prefers-color-scheme: dark`, so the grid keeps its contrast when the
  reader's system is dark.
- **Panel wash** (`rgba(0, 0, 0, 0.05)`): the background of the control
  panel and of every odd row in the table. It is a translucent black, so it
  sits on whatever surface the browser has chosen.
- **Dark panel wash** (`rgba(255, 255, 255, 0.05)`): the same two
  backgrounds in the dark scheme, a translucent white instead.
- **Page background** (`#ffffff`): the default surface of the browser in
  the light scheme. The stylesheet never names it, and neither should
  anything else.
- **Text**: the browser default foreground on that background. The
  stylesheet sets no colour for text anywhere, which is why the page reads
  correctly in both schemes without a single extra rule.

### Named rules

**The System Owns the Colour Rule.** A colour in this page comes from the
browser's own foreground and background pair, or from one of the two
washes. The only exceptions are the two table border values, and they
exist so that a grid is visible at all.

**The Wash Rule.** A surface is separated from its background with a
translucent overlay, never with a border and never with a shadow. The
control panel and the striped rows use the same wash, which is what makes
them read as one family.

## Typography

**Display Font:** none. There is no display type in the project, and there
is no image of the product that would need one.

**Body Font:** `system-ui, -apple-system, "Segoe UI", sans-serif`. The
stack is the browser's interface font, and it is set on `body` so that
everything inherits it.

The hierarchy, with the values the stylesheet has:

- **Page title.** The `h1` "StatsD live metrics". The stylesheet sets no
  size or weight, so the browser's default heading applies: 32px, bold.
  The only rule is `margin-bottom: 0.2rem`, which pulls it close to the
  control panel below it.
- **Control panel heading.** The `h3` "Refresh interval", at `1rem`
  (16px), with `margin: 0 0 0.5rem 0`.
- **Table text.** Every `th` and `td` is at `0.95rem` (15.2px), left
  aligned, with `0.4rem 0.6rem` of padding.
- **Control labels.** The radio labels are at `0.9rem` (14.4px).
- **Raw packets.** The `code` element is the only monospace on the page:
  `"SFMono-Regular", Consolas, monospace` at `0.9rem`. It carries the raw
  StatsD packet, so that a reader can see the difference between `4|g` and
  `4|c` without reading the format.
- **Body.** 16px, the browser default. The line height is left at
  `normal`, because the page has no paragraph of prose to set it for.

No line height, no letter spacing and no weight other than the browser's
bold heading are declared anywhere in the stylesheet.

## Layout

One column, no container, no grid.

- The body has `margin: 1.5rem`, which is the only measure the page sets.
- The order down the page is fixed: the `h1`, the control panel, the line
  that says when the page was generated, the table.
- The control panel is a block with `margin: 1rem 0` and `padding: 1rem`.
  Inside it the form is a flex row with `gap: 0.5rem` and
  `flex-wrap: wrap`, so the radio options stay on one line until they do
  not fit.
- The table is `width: 100%` with `border-collapse: collapse` and
  `margin-top: 1rem`. It takes the whole width of the viewport, which
  means the metric name column stretches on a wide screen.
- Nothing reflows. There is no breakpoint and no media query except the
  colour scheme, so on a narrow screen the table keeps its five columns.
  The table sits in a `.table-wrap` container that scrolls horizontally,
  so the page itself does not scroll sideways. The table also carries a
  visually hidden `<caption>` for screen readers, and `/favicon.ico`
  answers an empty `204` so the console stays clean without an icon.

The density is set by two values: `0.4rem 0.6rem` of cell padding and
`0.95rem` of cell text. A metric table with twenty names has to stay
readable on a laptop screen, and those two numbers are what buy it.

## Elevation & Depth

Flat. There is no shadow, no gradient, no overlay and no z-index anywhere in
the stylesheet.

Depth comes from one thing: the wash. The control panel and the odd table
rows are separated from the page by a translucent background rather than by
a border or a shadow, and the table grid is drawn with `1px` rules on the
cells themselves. Nothing floats above anything.

## Shapes

- **Radius.** The control panel has the only radius in the page,
  `border-radius: 0.5rem` (8px). The table, the buttons and the radio
  inputs keep the browser's own shapes.
- **Borders.** One border exists: `1px solid` on `th` and `td`. It changes
  colour under the dark scheme and nothing else about it changes.
- **Clipping.** The only overflow is horizontal, inside `.table-wrap`,
  which is keyboard-focusable (`tabindex="0"`) so the columns stay
  reachable on narrow viewports. No border radius on the table and no
  image to clip.
- **Recurring form.** The panel is the only rounded rectangle, and it
  appears once.

## Components

### The control panel

- **Shape:** the only rounded rectangle on the page, `0.5rem`, with
  `padding: 1rem` and the panel wash behind it.
- **Contents:** an `h3` at `1rem`, then a form.
- **Behaviour:** the form is `method="get"`, so the chosen interval travels
  in the query string and the page can be bookmarked at a given interval.

### The refresh option

- **Shape:** a flex pair, the radio button and its label, `gap: 0.25rem`.
- **Label:** `0.9rem`, in English, and the unit is written into the label
  itself: `1s`, `2s`, `3s`, `5s`, `7s`, `10s`.
- **States:** the checked radio is the browser's, and the interval is one of
  1, 2, 3, 5, 7 and 10 seconds. A request for any other value falls back
  to 5.

### The submit button

- **Style:** the browser's own button, with `margin-left: 1rem` and
  `padding: 0.25rem 0.75rem` from a stylesheet rule. Its label is
  "Apply".
- **Hover / Focus:** hover is the browser's. Focus is a `2px solid
  currentColor` outline with offset via `:focus-visible`, in both
  colour schemes.

### The metric table

- **Shape:** five columns, `Metric`, `Type`, `Value`, `Raw` and
  `Recorded at`, with the header row above the data rows.
- **Colour assignment:** no colour on the text. The odd rows carry the
  panel wash and the even rows sit on the page background.
- **Order:** the rows are sorted by metric name, lowercased, so the order
  is the same on the page and in `/api/latest`.
- **Raw column:** the raw StatsD packet in monospace, next to the parsed
  value, so a reader can check the parser against the packet it parsed.

### The empty state

- **Shape:** one row with `colspan="5"`, carrying the text "No data yet —
  waiting for StatsD packets."
- **Colour assignment:** none. It is an ordinary row.

## Do's and Don'ts

### Do:

- **Do** keep the palette to the two washes and the two border values. A
  third literal colour has to earn its place against a rule that already
  draws the grid.
- **Do** keep the five columns in the order they are in: the name, the
  type, the value, the raw packet, the timestamp. The raw packet next to
  the value is what makes the page a diagnostic and not a dashboard.
- **Do** keep the page free of JavaScript. The refresh meta tag and the
  form are enough for what the page does.
- **Do** let the reader pick the refresh interval, and keep the choice in
  the URL, so that a page at `?refresh=3` can be shared.

### Don't:

- **Don't** add a brand colour, a web font or a chart. The readout is the
  product, and the demo has to look the same on every machine.
- **Don't** add a second language to the page. The documents and the page
  are both English, and keeping one language is a rule rather than an
  oversight. (The labels were Russian until 2026-12-12, when the owner
  switched the page to English.)
- **Don't** add a column to the table without a metric that needs it. Five
  columns fit a laptop screen without scrolling sideways.
- **Don't** rely on the stylesheet for the light scheme alone. Every rule
  that names a colour has a counterpart under `prefers-color-scheme: dark`.
