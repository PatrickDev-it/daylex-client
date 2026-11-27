# Changelog

## 0.1.0

First version, taken out of an application's in-app browser.

- `BrowserEngine`, `BrowserPage`, `PageState`, `PageEvent` and the rest of the interface, with `ExternalBrowser` as the
  explicit answer where there is no engine (Linux, the web, Flutter's tests).
- WebView2 (`WindowsBrowser`) and WebKit (`WebKitBrowser`) engines behind one shared page template.
- `BrowserSupport` (`embedded`, `missingRuntime`, `external`) so an app can word what is missing.
- `PageOptions` carries the shortcuts, the dialogs, the system hook for mail and phone, the permissions a page is
  granted (none by default) and the capture timeout (30 s); `LivePages` takes its tab limit (6) as a parameter.
- `addressFor` takes the search address as a parameter; `pageFile` takes the note, the language and the meta prefix.
- Engines pinned to exact versions: `webview_flutter` 4.14.1, `webview_flutter_windows` 1.3.1,
  `webview_flutter_wkwebview` 3.27.2.
- `package:embedded_browser/testing.dart`: `FakeBrowserEngine` and `FakeBrowserPage`.
