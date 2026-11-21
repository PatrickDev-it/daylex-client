# RFC 052 — Browser integrato: le banche dati dell'avvocato in schede a destra, con il suo accesso

> Status: **ACCEPTED** (user, 21-11: shared tabs, agent reads a page only on request, ready-made Italian portals) ·
> **RELEASED** with the user's OK (21-11): app v0.1.0-b2901 since 21-11 15:02 UTC, daylex-client main 816c721
> (PR #3), root src/client 7329e5c. No server change.

## Release criterion
Observable behaviour (browser tabs in the side panel), a new dependency (one webview per desktop OS), a data model
(`browser.json`: tabs and portals) and changed shortcuts (Ctrl+T, Library).

## Context
A lawyer works across Gazzetta Ufficiale, Normattiva, Cassazione, PST Giustizia, DeJure, OneLegale and Il Sole 24
Ore, each behind a subscription already paid and a login already made, in a separate browser beside Daylex.
Daylex's purpose is one place for the work: the portals belong in its right panel, with the lawyer's own access.
Reference: the Codex app's browser (tabs beside the chat, split or full view, Ctrl+T). Its open issues are what to
avoid: tabs left behind by a new chat (openai/codex#46885) and one visible tab only (#23314).
The panel already holds browser-like tabs per chat (preview, source, review, library, log), resizable by drag only.

## Proposal
1. **Engine.** Windows: `webview_flutter_windows` 1.3.1 (maintained fork of `webview_windows`, WebView2 drawn into a
   Flutter `Texture`: menus and dialogs stay above the page). macOS: `webview_flutter` 4.14.1 with the official
   `webview_flutter_wkwebview` 3.27.2. Linux and the web app have no embedded engine: a web tab shows the address and
   «Apri nel browser». One interface, `BrowserPage`, in `features/browser/`, one implementation per engine and a fake
   for tests; nothing outside that folder imports a webview package.
2. **Model.** `WebTab {id, url, title}` and the active one are global, not per chat, saved in `browser.json` with the
   portals. The panel shows either the chat's active tab or a web tab; a web tab survives chat switches and the
   new-chat screen. Tabs restored at start load only when shown; at most 6 stay live, older ones are released and
   reload their address when shown again.
3. **Access.** Windows keeps cookies and cache in `<appData>/browser` (WebView2 user data); macOS uses WebKit's
   persistent store. A login therefore survives a restart. Settings gets «Esci da tutti i portali» (cookies and
   cache cleared). Daylex never reads, stores or sends a credential; DevTools are off.
4. **Panel.** One strip: the chat's tabs, a divider, the web tabs (favicon or globe, page title). «+» menu: «Nuova
   scheda web», the portals. Shortcuts: Ctrl+T new web tab (Library moves to Ctrl+Shift+O, Firefox's Library), Ctrl+L
   address, Ctrl+Shift+T reopen closed, Ctrl+Tab / Ctrl+Shift+Tab next/previous tab, Ctrl+Shift+J full view (the
   panel takes the chat's place; again or Esc returns), F5 reload, Alt+←/→ history while a web tab is shown. The
   resize handle gains a non-drag path (full/split toggle, double click resets) and the width is saved.
5. **Page chrome.** Back, forward, reload/stop, address (host first, lock for https, «Non sicuro» for http),
   «Allega alla chat», «Apri nel browser», menu (copy address, add to portals, zoom). A thin progress line appears
   after 150 ms. Errors show their reason with «Riprova» and «Apri nel browser»; a missing WebView2 runtime shows how
   to install it. Text not shaped like an address is searched on Google, from the page itself.
6. **New tab.** The portals, in two groups: official sources (Gazzetta Ufficiale, Normattiva, Cassazione —
   Italgiure, PST Giustizia) and databases and press (DeJure, OneLegale, Il Sole 24 Ore), then «I tuoi portali». The
   lawyer adds the current page, renames or removes any. Leggi d'Italia is left out: on 21-11 `leggiditalia.it`
   redirected to `one.it`, which is OneLegale; DeJure is `dejure.lefebvregiuffre.it` (its own redirect).
7. **The page to the chat, on request.** «Allega alla chat» makes the page a file: HTML with a header (address, date
   and time captured), scripts, styles and frames removed; a PDF shown in the tab goes as its own bytes, fetched by
   the page with its own session. It enters through `AgentController.addFiles`, like a dropped file: same type
   check, same chunked upload, same case file. No server change, no tool or prompt change. A Windows download shows
   «Scaricato …» with «Allega alla chat» and «Mostra nella cartella».
8. **New windows.** A link with `target=_blank` opens a Daylex tab (a page script posts its http(s) address, only
   right after a click). `window.open` popups, used by some logins, keep working: their own WebView2 window on
   Windows, the same view on macOS.
9. **Boundaries.** Tabs navigate http and https only; mailto and tel go to the system; file, data and javascript
   at the top level are refused. Camera, microphone, location and notifications are denied. Certificate errors
   cannot be bypassed.

## Alternatives
- `flutter_inappwebview`: one API for both, but the last stable is 6.1.5 (2024-10); Linux exists only in a 6.2 beta
  on WPE WebKit. Too stale for a decade.
- Floating native windows (`webview_win_floating`, `desktop_webview_window`): a native surface above Flutter hides
  menus and dialogs, or a separate window leaves the panel. Rejected.
- Tabs per chat: rejected by the user (Codex #46885).
- The agent reading pages on its own, or a server tool fetching them: a new outbound flow per page. The explicit
  attachment reuses the case file and needs no measurement of a prompt change.

## Decision
Proposal 1-9, as accepted on 21-11.

## Consequences
- macOS: no download API (a PDF opens in the tab; «Allega alla chat» still takes it); smart-card (client
  certificate) logins such as PST may fail in WebKit: «Apri nel browser» is the way out.
- macOS, measured in CI (the real engines run in `integration_test/browser_engine_test.dart` on every PR): App
  Transport Security blocks http pages unless Info.plist sets `NSAllowsArbitraryLoadsInWebContent` (web content
  only, §9's http); WebKit names network failures only by their NSURLErrorDomain code (`webKitProblem`) and ends a
  refused certificate as cancelled (-999), told apart by the host `onSslAuthError` reported; its URL change after a
  failed load carries no address.
- Windows: 10 1809 or later with the WebView2 runtime (built into 11 and current 10). WebView2 reports a refused
  connection as `unknown` status, read as unreachable (`webView2Problem`).
- Memory: each live tab is a browser process (100-200 MB); hence the cap of 6 live tabs.
- The test that would prove it wrong: log into a portal, restart, open it again logged in; attach the page and see
  the server read it; switch chats and open a new chat with the tabs still there.
