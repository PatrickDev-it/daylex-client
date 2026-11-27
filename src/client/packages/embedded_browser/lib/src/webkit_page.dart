import 'dart:async';
import 'dart:convert';

import 'package:flutter/widgets.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:webview_flutter_wkwebview/webview_flutter_wkwebview.dart';

import 'browser_page.dart';
import 'page_script.dart';
import 'scripted_page.dart';
import 'web_address.dart';

/// WebKit on the Mac. Its default data store is persistent and shared by every tab, so a login holds in the
/// others and after a restart. WebKit has no download API (a PDF opens in the tab) and draws no dialog of its own.
class WebKitBrowser implements BrowserEngine {
  @override
  Future<BrowserSupport> support() async => BrowserSupport.embedded;

  @override
  BrowserPage create(PageOptions options) => WebKitPage._(options);

  @override
  Future<void> clearData() async {
    await WebViewCookieManager().clearCookies();
    // Local storage and caches of every site go with the data store's records.
    await WebViewController().clearLocalStorage();
  }
}

/// What a failed load of the page means to the user, from what WebKit reports; null when nothing failed. WebKit
/// names a network failure only by its code in NSURLErrorDomain, and ends a load whose certificate was refused
/// ([refusedHost], the site that presented it) as cancelled (-999), as it does when the user goes elsewhere.
@visibleForTesting
PageProblem? webKitProblem(int code, {String? domain, Uri? url, String? refusedHost}) {
  if (domain == 'NSURLErrorDomain') {
    return switch (code) {
      -999 => refusedHost != null && url?.host == refusedHost ? PageProblem.certificate : null,
      -1001 => PageProblem.timeout,
      // The site's name unknown, no connection to it, the connection lost, no network at all.
      -1003 || -1004 || -1005 || -1006 || -1009 => PageProblem.unreachable,
      // No secure connection: the certificate expired, untrusted, of an unknown root, not yet valid, or one of ours
      // refused or required.
      <= -1200 && >= -1206 => PageProblem.certificate,
      _ => PageProblem.other,
    };
  }
  // A policy took the load over (102, a download or the system), or a plug-in shows it (204, a PDF): nothing failed.
  if (code == 102 || code == 204) return null;
  return PageProblem.other;
}

/// Whether a request of a page is granted: every resource it asks for is one the options allow. WebKit names two,
/// the camera and the microphone; the other requests never reach the app, and are WebKit's to refuse.
@visibleForTesting
bool webKitGrants(Set<WebViewPermissionResourceType> types, Set<PagePermission> allowed) =>
    types.every(
      (t) => allowed.contains(
        t == WebViewPermissionResourceType.camera
            ? PagePermission.camera
            : t == WebViewPermissionResourceType.microphone
            ? PagePermission.microphone
            : PagePermission.other,
      ),
    );

class WebKitPage extends ScriptedPage {
  WebKitPage._(this._options)
    : _script = pageScript(appKeys: _options.appKeys, outsideFieldKeys: _options.outsideFieldKeys, post: _post),
      // Camera, microphone and the rest: no site gets them, unless the options name them.
      _controller = WebViewController(
        onPermissionRequest: (request) =>
            webKitGrants(request.types, _options.allowedPermissions) ? request.grant() : request.deny(),
      ),
      super(_options) {
    final dialogs = _options.dialogs;
    _controller
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..addJavaScriptChannel(_channel, onMessageReceived: (m) => onMessage(m.message))
      ..setNavigationDelegate(
        NavigationDelegate(
          onNavigationRequest: _decide,
          // WebKit hands the start over only after asking for the address, so it can come after the failure: a load
          // that failed stays failed. The address is empty until the page answers: the one asked for stays.
          onPageStarted: (url) {
            if (_failed == _decided) return;
            final uri = Uri.tryParse(url);
            current = current.copyWith(
              url: uri != null && uri.hasScheme ? uri : null,
              loading: true,
              problem: () => null,
              icon: () => null,
            );
          },
          // The page script has no "before the page's own" slot here: it goes in as early as the page lets it.
          onProgress: (_) => unawaited(_install()),
          onPageFinished: (_) async {
            await _install();
            final title = await _controller.getTitle();
            final (back, forward) = await _history();
            current = current.copyWith(
              loading: false,
              title: title ?? current.title,
              canGoBack: back,
              canGoForward: forward,
            );
          },
          // No address: the load failed before the page answered. The one asked for stays.
          onUrlChange: (change) async {
            final uri = Uri.tryParse(change.url ?? '');
            if (uri == null || !uri.hasScheme) return;
            final (back, forward) = await _history();
            current = current.copyWith(url: uri, canGoBack: back, canGoForward: forward);
          },
          onWebResourceError: (e) {
            if (e.isForMainFrame == false) return;
            final domain = e is WebKitWebResourceError ? e.domain : null;
            final problem = webKitProblem(
              e.errorCode,
              domain: domain,
              url: Uri.tryParse(e.url ?? ''),
              refusedHost: _refusedHost,
            );
            if (problem == null) return;
            debugPrint('embedded_browser: the page did not load: $domain ${e.errorCode} ${e.description}');
            _failed = _decided;
            current = current.copyWith(loading: false, problem: () => problem);
          },
          // A certificate that is not valid is never accepted. WebKit reports the refused load only as cancelled: the
          // site that presented it is kept to tell the two apart.
          onSslAuthError: (e) {
            final error = e.platform;
            if (error is WebKitSslAuthError) _refusedHost = error.host;
            unawaited(e.cancel());
          },
        ),
      );
    if (dialogs != null) {
      _controller
        ..setOnJavaScriptAlertDialog((r) => dialogs.alert(r.message))
        ..setOnJavaScriptConfirmDialog((r) => dialogs.confirm(r.message))
        ..setOnJavaScriptTextInputDialog((r) async => await dialogs.prompt(r.message, r.defaultText) ?? '');
    }
    final platform = _controller.platform;
    if (platform is WebKitWebViewController) {
      // Not inspectable is already WebKit's default; before macOS 13.3 the setting does not exist and the call fails.
      platform.setInspectable(false).ignore();
      unawaited(platform.setAllowsBackForwardNavigationGestures(true));
    }
  }

  static const _channel = 'EmbeddedBrowserPage';
  static const _post = 'window.$_channel.postMessage(JSON.stringify(m))';

  final PageOptions _options;
  final WebViewController _controller;
  final String _script;

  /// The site whose certificate this load refused, until the next load is let through.
  String? _refusedHost;

  /// The loads of the page itself let through so far, and the one that failed last.
  var _decided = 0;
  var _failed = -1;

  /// Back and forward as WebKit has them now. Asked before the state is read: a state read first and written after
  /// the answers would undo what the page reported meanwhile, a failed load above all.
  Future<(bool, bool)> _history() async => (await _controller.canGoBack(), await _controller.canGoForward());

  Future<void> _install() async {
    try {
      await _controller.runJavaScript(_script);
    } on Object {
      // A page between two documents: the next progress step installs it.
    }
  }

  /// Web pages open here; mail and phone go to the system ([PageOptions.openSystem]) or to the app ([OpenOutside]);
  /// nothing else opens.
  NavigationDecision _decide(NavigationRequest request) {
    final uri = Uri.tryParse(request.url);
    if (uri == null) return NavigationDecision.prevent;
    if (uri.scheme == 'about' || uri.scheme == 'blob') return _let(request);
    switch (navigationFor(uri)) {
      case Navigation.web:
        return _let(request);
      case Navigation.system:
        final openSystem = _options.openSystem;
        if (openSystem == null) {
          emit(OpenOutside(uri));
        } else {
          unawaited(_handOver(openSystem, uri));
        }
        return NavigationDecision.prevent;
      case Navigation.refused:
        return NavigationDecision.prevent;
    }
  }

  /// The system's own app opens [uri]; if it cannot, the page stays as it was.
  Future<void> _handOver(Future<void> Function(Uri uri) openSystem, Uri uri) async {
    try {
      await openSystem(uri);
    } on Object catch (e) {
      debugPrint('embedded_browser: $uri was not opened: $e');
    }
  }

  /// A load let through: for the page itself, a new one, with no certificate refused yet. WebKit asks before the
  /// load starts, so this always comes before what the load reports.
  NavigationDecision _let(NavigationRequest request) {
    if (request.isMainFrame) {
      _decided++;
      _refusedHost = null;
    }
    return NavigationDecision.navigate;
  }

  @override
  @protected
  Future<void> open(Uri uri) => _controller.loadRequest(uri);

  @override
  Future<void> back() => _controller.goBack();

  @override
  Future<void> forward() => _controller.goForward();

  @override
  Future<void> reload() {
    current = current.copyWith(problem: () => null);
    return _controller.reload();
  }

  @override
  Future<void> stop() => _controller.runJavaScript('window.stop()');

  @override
  Future<void> setZoom(double zoom) async {
    current = current.copyWith(zoom: zoom);
    await _controller.runJavaScript('document.documentElement.style.zoom = ${jsonEncode(zoom)}');
  }

  @override
  Future<void> focus() async {}

  @override
  @protected
  Future<Object?> evaluate(String script) async {
    final result = await _controller.runJavaScriptReturningResult(script);
    // WebKit hands a boolean back as 1 or 0.
    return result is num ? result != 0 : result;
  }

  @override
  Widget view() => WebViewWidget(controller: _controller);

  @override
  Future<void> dispose() async {
    await close();
    await _controller.loadRequest(Uri.parse('about:blank'));
  }
}
