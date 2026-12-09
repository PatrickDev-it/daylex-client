import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import 'browser_page.dart';
import 'page_script.dart';
import 'web_address.dart';

/// What every engine's page shares: the state the chrome watches, the page script's messages, the capture. An
/// engine adds how to run a script, how to open an address and how to draw the page.
abstract class ScriptedPage implements BrowserPage {
  ScriptedPage(PageOptions options) : _captureWait = options.captureTimeout;

  final Duration _captureWait;
  final _state = ValueNotifier(const PageState());
  final _events = StreamController<PageEvent>.broadcast();
  final _captures = <String, Completer<CaptureMessage>>{};
  var _captureCount = 0;
  var _closed = false;

  @override
  ValueListenable<PageState> get state => _state;

  @override
  Stream<PageEvent> get events => _events.stream;

  PageState get current => _state.value;

  @protected
  set current(PageState value) {
    if (!_closed) _state.value = value;
  }

  @protected
  void emit(PageEvent event) {
    if (!_closed) _events.add(event);
  }

  /// Runs [script] in the page and returns its value as JSON would carry it.
  @protected
  Future<Object?> evaluate(String script);

  /// The cookies the page would send to [url], as a header, for a PDF fetched outside the page.
  @protected
  Future<String?> cookiesFor(Uri url) async => null;

  /// Opens [uri] in the engine: a web address, already shown as the page's own by [load].
  @protected
  Future<void> open(Uri uri);

  /// Only a web page opens at the top level (http and https): any other address is left alone.
  @override
  Future<void> load(Uri uri) {
    if (navigationFor(uri) != Navigation.web) return Future.value();
    current = current.copyWith(url: uri, loading: true, problem: () => null);
    return open(uri);
  }

  /// What the page script sent.
  @protected
  void onMessage(Object? message) {
    switch (readPageMessage(message)) {
      case KeyMessage(:final combo):
        emit(PageKey(combo));
      case NewTabMessage(:final uri):
        emit(OpenInNewTab(uri));
      case OutsideLinkMessage(:final uri):
        emit(OpenOutside(uri));
      case ZoomMessage(:final step):
        emit(PageZoom(step));
      case IconMessage(:final url):
        current = current.copyWith(icon: () => url);
      case final CaptureMessage m:
        _captures.remove(m.id)?.complete(m);
      case null:
        break;
    }
  }

  @override
  Future<PageCapture> capture() async {
    final url = current.url;
    if (url == null) throw const CaptureFailed(CaptureProblem.noPage);
    if (await evaluate('!!window.__embeddedBrowser') != true) return _fetchPdf(url);
    final id = 'capture-${++_captureCount}';
    final answer = _captures[id] = Completer<CaptureMessage>();
    await evaluate('window.__embeddedBrowser.capture(${jsonEncode(id)})');
    final m = await answer.future.timeout(
      _captureWait,
      onTimeout: () {
        _captures.remove(id);
        throw const CaptureFailed(CaptureProblem.noAnswer);
      },
    );
    final data = m.data;
    if (m.error != null) throw CaptureFailed(CaptureProblem.script, m.error);
    if (data == null) throw const CaptureFailed(CaptureProblem.empty);
    final title = m.title.trim().isEmpty ? current.title : m.title.trim();
    return m.kind == 'pdf'
        ? PdfCapture(url: url, title: title, bytes: base64Decode(data))
        : HtmlCapture(url: url, title: title, body: data);
  }

  /// A page the script does not reach (an engine's own PDF viewer): fetched again with the page's cookies, and
  /// taken only if it is a PDF.
  Future<PageCapture> _fetchPdf(Uri url) async {
    final cookie = await cookiesFor(url);
    final http.Response response;
    try {
      response = await http.get(url, headers: {'cookie': ?cookie}).timeout(_captureWait);
    } on Object catch (e) {
      throw CaptureFailed(CaptureProblem.notPdf, '$e');
    }
    final type = response.headers['content-type'] ?? '';
    if (response.statusCode != 200 || !type.toLowerCase().startsWith('application/pdf')) {
      throw CaptureFailed(CaptureProblem.notPdf, 'HTTP ${response.statusCode} $type');
    }
    return PdfCapture(url: url, title: current.title, bytes: response.bodyBytes);
  }

  /// Ends what the page started: a capture still waiting fails, the chrome stops listening.
  @protected
  Future<void> close() async {
    if (_closed) return;
    for (final c in _captures.values) {
      c.completeError(const CaptureFailed(CaptureProblem.closed));
    }
    _captures.clear();
    _closed = true;
    await _events.close();
  }
}
