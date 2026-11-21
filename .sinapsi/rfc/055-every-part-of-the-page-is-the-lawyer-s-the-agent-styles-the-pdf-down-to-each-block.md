# RFC 055 — Every part of the page is the lawyer's: the agent styles the PDF down to each block

> Status: **RELEASED**: server f184cf9 (b1cdfe3e0e77) live 21-11 21:46 UTC, app v0.1.0-b3201 (daylex-client main
> cf25b47) 21-11 22:45 UTC · ACCEPTED (user, 21-11: "deve essere tutto completamente customizzabile via AI il PDF in
> maniera ultra granulare", "non possono avere questo vincolo di avere questo blocco celeste in alto sempre fisso") ·
> Classification: **LTS REQUIRED**

## Release criterion
Observable behaviour:
- Nothing on a page is drawn that the document does not say: no fixed band, dot, tint or bar.
- The agent can change every part the PDF shows, alone or together:
  - format, orientation, margins;
  - typeface, size, line spacing, alignment, colours and spacing, per role and per block;
  - bold, italic and underline inside a text;
  - header and footer, a different first page (letterhead) and a logo.
- A lawyer's letterhead and style, once saved as the studio's, start every new document.
- Documents saved before this keep their look, less the band.

## Context
- `pdf_renderer.dart` hard-codes the look:
  - the cover is a 470 pt band in the accent colour, with title, subtitle and «preparato per / a cura di / data»;
  - every page has a header (accent dot, studio name, page title in accent capitals) and a footer
    («titolo · cliente», «n / N»);
  - margins 56/40/36 pt; Inter only, sizes fixed;
  - tables, callouts and metrics are tinted with the accent; `premium` adds a 6 pt accent bar.
- The agent's only levers are `set_theme` (accent, studio name) and `change_layout`. The prompt offers
  `cover`, which is where drafts get the band.
- DM 7 agosto 2023 n. 110 (GU 187, 11-8-2023):
  - art. 2: an atto opens with the *intestazione* (court and type of atto), then parti, parole chiave (≤ 20),
    fatti and motivi in separate headed parts, conclusioni, mezzi di prova and index of documents.
  - art. 4: intestazione, parti, conclusioni, dates and signatures are outside the length limits.
  - art. 6: «caratteri di tipo corrente, preferibilmente» 12 pt, interlinea 1,5, margini 2,5 cm; no footnotes but for
    case law and legal writers.
  - PCT (DGSIA 16-4-2014): a native PDF, text selectable, no active elements. PDF/A-1b already meets it (rfc/051).
- Studio practice:
  - Letters and opinions open with the letterhead on the first page only (studio, address, PEC, phone, CF/P.IVA,
    often a logo), with a slimmer header after it.
  - Pages are numbered («pag. n di N»); contracts carry it on every page.
  - Typefaces: Times New Roman, Garamond, Arial, Calibri; Courier for some offices.

## Proposal
Model (`theme`, the one style object, JSON in the document and on the wire):
1. `base`: `legal` or `report`.
   - `legal`: DM 110 defaults. Times 12 pt, line spacing 1.5, 2.5 cm margins, justified, black. Headings bold;
     level 1 centred in capitals. Bullets «–», tables with a thin grid, footer «{pagina}» centred.
   - `report`: the look before this RFC, without the band, the dot or the bar.
   - A document saved before this RFC has no `base` and reads as `report`; a new one takes the studio's style, or
     `legal`.
2. `page`: `orientation`, `margins` (cm), `header` and `footer` distance from the edge (cm). A header taller than its
   margin pushes the text down, as in Word.
3. `styles`: one patch per role over the base:
   - roles: body, heading1-3, bullets, table, tableHeader, quote, callout, caption, metrics;
   - fields: font, size, bold, italic, underline, caps, color, background, align, lineHeight, spaceBefore,
     spaceAfter, indent, firstLineIndent, border (none/left/top/bottom/box), borderColor, borderWidth, padding,
     marker (bullets: «•», «–», «1.», «a)», none), grid (tables: rows/all/none), stripe (tables).
   - Every block may carry `style`, the same fields, over its role.
4. `header`, `footer`, `firstHeader`, `firstFooter`:
   - each has `left`, `center` and `right` text, a `style`, a `line`, and a `logo` (image, height, alignment);
   - placeholders: {pagina} {pagine} {titolo} {sottotitolo} {cliente} {autore} {data} {studio} {sezione};
   - a missing `firstHeader` repeats `header`; an empty one leaves page 1 bare.
5. Inline: `**grassetto**`, `*corsivo*`, `__sottolineato__` in any text, parsed once (`inline.dart`) for the PDF and
   every export.
6. Fonts, embedded and metric-compatible so a DOCX reflows alike:
   - Tinos = Times New Roman, Arimo = Arial, Cousine = Courier New, Carlito = Calibri, EB Garamond, Inter;
   - four styles each, all under SIL OFL 1.1.
7. Layouts keep their wire names. `cover` is a page without header and footer; it no longer draws anything itself.
   `premium` reads as `standard`. A legacy cover becomes ordinary blocks (title, subtitle, facts) when loaded.

Tools (the server's registry, the app's executor, `docsim.py`, `contract/tool_cases.json`):
8. `set_style`: a patch to base, page, roles, accent. `null` restores the base. `saveAsDefault` also stores it as the
   studio's.
9. `set_header_footer`: one region. Text, style, line, a logo from an attachment, `remove`, `saveAsDefault`.
10. `format_block`: the style of one block. `insert_block`, `update_block`, `update_page` and `add_page` accept
    `style` in a block.
11. A run declares `documentStyle: 1`. Only then are the three tools and the style prompt offered; an older app sees
    the tool list unchanged.

Exports: DOCX and ODT write margins, fonts, sizes, spacing, alignment, inline runs, header and footer with page
fields and a different first page. RTF and HTML write the same, as far as each format allows. MD and TXT write the
text and drop the styling.

## Alternatives
- Keep `cover` drawing a configurable band. Rejected: a fixed structure with knobs is still fixed; a band is now a
  heading with a background, if a lawyer wants one.
- A free-form HTML/CSS page the agent writes. Rejected: no page fitting, no exports, no tool contract, and
  prompt-injected markup in a lawyer's PDF.
- A second document format (templates in DOCX). Rejected: two models of one document.
- System fonts. Rejected: PDF/A needs embedded fonts, and a PC without Garamond would change the page.

## Decision
Proposal 1-11.

## Consequences
- The app grows by about 10 MB of fonts (about 5 MB zipped).
- Page fitting reflows with every style change: a larger font splits pages as text does today.
- Documents in `report` without a band look nearly as before. A page that filled its A4 exactly may need
  «Adatta le pagine», which the preview already offers.
- Each block's `style` reaches the model in the document JSON: a few tokens a block, only when set.
- Follow-ups: a style panel in the editor for the lawyer's own hands; paragraph numbering; footnotes (art. 6 allows
  them for case law).

## Addendum, 21-11: fields in the lawyer's order
- llama-server constrains a tool call with a grammar built from the tool's schema. The grammar lets the model write
  declared properties only in the order they are declared.
- What was lost before the fix:
  - margins: «margini laterali di 3 cm» wrote `left`, and `right` could not follow. stile_documento: 0/6.
  - a style: «allinea a destra e metti in corsivo» the signature wrote `align`, and `italic` could not follow. The
    model filled the style with unasked `lineHeight` or `border` instead. firma_a_destra: 0/6.
  - the page: «piè di pagina a 1 cm e pagina orizzontale» lost the orientation in 2 of 4 runs.
- Fix (server e323105 and f184cf9, client c9e4171 and ef24e5f):
  - `format_block`'s `style` and `set_style`'s `page` declare no properties. Their fields are named in the
    description, generated from `STYLE_FIELDS` and `PAGE_FIELDS`, the margins with their sides and range.
  - The app refuses a field it does not read, by name.
  - `tool_specs.g.dart` carries the fields (`styleFieldSpecs`) for the app's contract test.
- Not changed, measured fine: a tool's own arguments (`set_header_footer` left/right/style/line: 12/12 in reverse
  order).
- Measured with the model on f184cf9 (b1cdfe3e0e77):
  - evals: firma_a_destra 6/6, stile_documento 6/6, carta_intestata 6/6;
  - margins, 5 requests × 4: 20/20; page in reverse order: 12/12.
- Full eval on e323105: 27/29 perfect. Its two misses, crea_diffida and scadenze_excel, use no style tool and had
  also failed before the fix.
- Rejected: reordering the sides to Word's order (top, bottom, left, right). Measured 19/20: «destro 2 e sinistro 3»
  still lost the left margin.
