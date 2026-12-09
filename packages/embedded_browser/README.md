# embedded_browser

Web pages inside a Flutter app's own window on desktop, behind one small interface that does not change with the
engine.

| Platform | Engine | `BrowserSupport` |
| --- | --- | --- |
| Windows | WebView2, drawn into a Flutter texture (`webview_flutter_windows`) | `embedded`, or `missingRuntime` when the WebView2 runtime is not installed |
| macOS | WebKit (`webview_flutter_wkwebview`) | `embedded` |
| Linux, web | none | `external`: the app shows the address and opens it in the system browser |
| Flutter's own tests | none (`FLUTTER_TEST=true`) | `external`; a test brings `FakeBrowserEngine` |

Nothing in the package throws where there is no engine. `ExternalBrowser` is the explicit "no engine" answer, and a
page it creates is an `UnavailablePage`: every call is a no-op, `state.problem` is `PageProblem.engine`, and `capture()`
fails with `CaptureFailed(CaptureProblem.noPage)`. The package has no state management and no localised text: it reports
codes (`BrowserSupport`, `PageProblem`, `CaptureProblem`, `PagePermission`) and the app words them.

## Install

```yaml
dependencies:
  embedded_browser:
    path: packages/embedded_browser   # wherever the package sits in your repository
```

The three engines are pinned to exact versions in this package's `pubspec.yaml` (`webview_flutter` 4.14.1,
`webview_flutter_windows` 1.3.1, `webview_flutter_wkwebview` 3.27.2), so a resolver never moves them: a newer engine is a
deliberate change here, with the tests below. Tested with Flutter 3.47.2 / Dart 3.13.2 (`flutter: '>=3.47.0'`).

A consuming app imports no webview plugin; the package is the only place that does.

## Use

```dart
import 'package:embedded_browser/embedded_browser.dart';
import 'package:flutter/widgets.dart';

/// A warehouse app's panel for a carrier's tracking pages.
class TrackingPanel {
  TrackingPanel(this.engine);

  final BrowserEngine engine;
  BrowserPage? _page;

  /// What the panel shows for [typed]: a tracking page, or the reason there is none.
  Future<Widget> show(String typed) async {
    final address = addressFor(typed, search: 'https://tracking.example/find?number={query}');
    if (address == null || navigationFor(address) != Navigation.web) return const Text('Not a tracking address');
    switch (await engine.support()) {
      case BrowserSupport.embedded:
        final page = _page ??= engine.create(const PageOptions());
        await page.load(address);
        return page.view();
      case BrowserSupport.missingRuntime:
        return const Text('Install the WebView2 runtime to see tracking pages here.');
      case BrowserSupport.external:
        return Text('Open $address in your browser.'); // the app's own "open" button goes here
    }
  }

  /// The tracking page as a file, to attach to the order.
  Future<PageFile> proofOfDelivery(DateTime at) async =>
      pageFile(await _page!.capture(), at, note: 'Tracking page kept from:', metaPrefix: 'warehouse');
}
```

The app gets its engine from `platformEngine(profileDirectory: () => ...)` (Windows keeps the browser profile, that is
every sign-in, in that folder) and passes it to `TrackingPanel`. This example runs as `test/example_use_test.dart`.

## Public API

Import `package:embedded_browser/embedded_browser.dart`.

- **Engine.** `BrowserEngine` (`support()`, `create(PageOptions)`, `clearData()`), `platformEngine({required String
  Function() profileDirectory})`, `ExternalBrowser`, `BrowserSupport { embedded, missingRuntime, external }`.
- **Page.** `BrowserPage`: `state` (`ValueListenable<PageState>`), `events` (`Stream<PageEvent>`), `load`, `back`,
  `forward`, `reload`, `stop`, `setZoom`, `capture`, `focus`, `view`, `dispose`. `PageState` is immutable (`url`, `title`,
  `icon`, `loading`, `canGoBack`, `canGoForward`, `problem`, `zoom`, `download`) with `copyWith`. `PageProblem {
  unreachable, timeout, certificate, engine, other }`. `zoomSteps` and `zoomStep(zoom, step)`.
- **Events.** `PageEvent` is sealed: `OpenInNewTab(uri)`, `OpenOutside(uri)`, `PageKey(KeyCombo)`, `PageZoom(step)`.
- **Options.** `PageOptions({appKeys, outsideFieldKeys, dialogs, openSystem, allowedPermissions = {}, captureTimeout =
  30 s})`. `PageDialogs` (alert, confirm, prompt) is what WebKit needs the app to draw. `PagePermission { camera,
  microphone, location, notifications, clipboard, other }`.
- **Capture.** `capture()` returns `HtmlCapture(url, title, body)` (the body without scripts, styles and frames) or
  `PdfCapture(url, title, bytes)`, or throws `CaptureFailed(problem, [detail])` with `CaptureProblem { noPage, noAnswer,
  empty, closed, script, notPdf }`. `pageFile(capture, at, {required note, language = 'en', metaPrefix = 'page'})`
  turns a capture into a named file (`PageFile`: `name`, `bytes`); `pageFileName` is its naming rule.
- **Addresses.** `addressFor(input, {required search})` (an address as typed, otherwise `search` with `{query}`
  replaced, `null` for blank input), `typedAddress`, `navigationFor(uri)` (`Navigation { web, system, refused }`),
  `isSecure`, `displayHost`, `displayRest`, `wwwAlternative`.
- **Tabs.** `LivePages(engine, options, {required onChanged, limit = 6})`: pages by tab id, at most `limit` alive (each
  is a browser process of 100 to 200 MB); the one shown longest ago is released first and loads its address again when
  shown. `pageOf`, `pageFor(id, {address})`, `release`, `keepOnly`, `clearData`, `dispose`.
- **Engines on their own.** `package:embedded_browser/windows.dart` exports `WindowsBrowser`;
  `package:embedded_browser/webkit.dart` exports `WebKitBrowser`. They are for integration tests of the engine itself;
  an app uses `platformEngine`.
- **Tests.** `package:embedded_browser/testing.dart` exports `FakeBrowserEngine` and `FakeBrowserPage`: pages that load
  nothing, record what was asked of them (`loaded`, `reloads`, `focuses`, `disposed`) and can be told to report a state
  or emit an event. Use them in an app's own tests.

## What it will and will not do

- The top level of a page only navigates to `http` and `https`. `mailto:` and `tel:` go to `PageOptions.openSystem`
  (or are reported as `OpenOutside` when there is none); `file:`, `data:`, `javascript:` and anything else are refused.
- Camera, microphone, location, notifications and clipboard requests are refused unless named in
  `allowedPermissions`. A certificate error shows no page (`PageProblem.certificate`) and cannot be bypassed. DevTools
  are off.
- The page script that reports shortcuts, links, zoom, capture and the icon is injected by the package; shortcuts are the
  ones in `PageOptions.appKeys` and `outsideFieldKeys`.
- A PDF is fetched again with the page's own session and returned as its bytes; a page that is not a PDF is returned
  as HTML.
- Where `BrowserSupport` is not `embedded`, ask the engine for no page: the app shows the address and its own "open in the
  browser" action. The package does not launch the system browser itself.

## Tests

```
flutter pub get
flutter analyze
flutter test
```

None of the tests needs a webview: the engine mapping (error codes to `PageProblem`, permissions to
`PagePermission`), the address rules, the file naming, the page script and its messages, the shared page template with a
mocked HTTP client for the PDF fetch, the tab limit, the fallback on platforms without an engine, and the README example.
What only a real engine can show (WebView2 or WebKit drawing a page) is not tested here: an app runs it as an
integration test against `WindowsBrowser` or `WebKitBrowser`.
