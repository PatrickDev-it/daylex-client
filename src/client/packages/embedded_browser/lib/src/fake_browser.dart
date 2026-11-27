import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';

import 'browser_page.dart';

/// An engine with no web behind it, for tests of an app that shows pages: [pages] lists what the app created, and
/// each page records what it was asked. [supportAs] is what [BrowserEngine.support] answers.
class FakeBrowserEngine implements BrowserEngine {
  FakeBrowserEngine({
    this.supportAs = BrowserSupport.embedded,
    this.titleOf = _host,
    this.capturedBody = '<p>Captured page</p>',
  });

  final BrowserSupport supportAs;

  /// The title a page takes when an address loads.
  final String Function(Uri address) titleOf;

  /// What [FakeBrowserPage.capture] hands over, as the body of an [HtmlCapture].
  final String capturedBody;
  final pages = <FakeBrowserPage>[];

  /// How many times [clearData] was asked.
  var cleared = 0;

  static String _host(Uri address) => address.host;

  @override
  Future<BrowserSupport> support() async => supportAs;

  @override
  FakeBrowserPage create(PageOptions options) {
    final page = FakeBrowserPage(options, titleOf: titleOf, capturedBody: capturedBody);
    pages.add(page);
    return page;
  }

  @override
  Future<void> clearData() async => cleared++;
}

/// A page with a history and nothing on the network: an address loads at once, titled by the engine's `titleOf`.
/// Every address is taken as asked: the navigation rule of the real engines is not applied here.
class FakeBrowserPage implements BrowserPage {
  FakeBrowserPage(this.options, {this.titleOf = _host, this.capturedBody = '<p>Captured page</p>'});

  /// What the app asked for when it created the page.
  final PageOptions options;
  final String Function(Uri address) titleOf;
  final String capturedBody;
  final _state = ValueNotifier(const PageState());
  final _events = StreamController<PageEvent>.broadcast();
  final _history = <Uri>[];
  var _at = -1;

  /// The addresses loaded, in order (not the ones reached by back and forward).
  final loaded = <Uri>[];
  var reloads = 0;
  var focuses = 0;
  var disposed = false;

  /// While set, [capture] fails as a page that does not answer would.
  var captureFails = false;

  /// While set, the page is taken only once it completes.
  Completer<void>? captureHeld;

  static String _host(Uri address) => address.host;

  /// The page reports a state of its own, as the engine would.
  void report(PageState state) => _state.value = state;

  /// The page asks something of the app, as the engine would.
  void emit(PageEvent event) => _events.add(event);

  void _show() {
    final uri = _history[_at];
    _state.value = _state.value.copyWith(
      url: uri,
      title: titleOf(uri),
      loading: false,
      canGoBack: _at > 0,
      canGoForward: _at < _history.length - 1,
      problem: () => null,
    );
  }

  @override
  ValueListenable<PageState> get state => _state;

  @override
  Stream<PageEvent> get events => _events.stream;

  @override
  Future<void> load(Uri uri) async {
    loaded.add(uri);
    _history
      ..removeRange(_at + 1, _history.length)
      ..add(uri);
    _at = _history.length - 1;
    _show();
  }

  @override
  Future<void> back() async {
    if (_at > 0) _at--;
    _show();
  }

  @override
  Future<void> forward() async {
    if (_at < _history.length - 1) _at++;
    _show();
  }

  @override
  Future<void> reload() async {
    reloads++;
    _state.value = _state.value.copyWith(problem: () => null);
  }

  @override
  Future<void> stop() async {}

  @override
  Future<void> setZoom(double zoom) async => _state.value = _state.value.copyWith(zoom: zoom);

  @override
  Future<PageCapture> capture() async {
    await captureHeld?.future;
    if (captureFails) throw const CaptureFailed(CaptureProblem.noAnswer);
    final s = _state.value;
    final url = s.url;
    if (url == null) throw const CaptureFailed(CaptureProblem.noPage);
    return HtmlCapture(url: url, title: s.title, body: capturedBody);
  }

  @override
  Future<void> focus() async => focuses++;

  @override
  Widget view() => const SizedBox.expand(key: ValueKey('page'));

  @override
  Future<void> dispose() async {
    disposed = true;
    await _events.close();
  }
}
