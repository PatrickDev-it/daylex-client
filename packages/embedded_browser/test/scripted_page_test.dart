import 'dart:async';
import 'dart:convert';

import 'package:embedded_browser/embedded_browser.dart';
import 'package:embedded_browser/src/scripted_page.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// A page of no engine: it records what it was asked to open, and answers scripts as a test says.
class _Page extends ScriptedPage {
  _Page([super.options = const PageOptions()]);

  final opened = <Uri>[];
  final scripts = <String>[];

  /// What the page's script says to [evaluate]; by default the script is installed and says nothing back.
  FutureOr<Object?> Function(String script) answer = (_) => true;
  Future<String?> Function(Uri url) cookies = (_) async => null;

  void send(Object? message) => onMessage(message);
  Future<void> end() => close();
  set shown(PageState value) => current = value;

  @override
  Future<void> open(Uri uri) async => opened.add(uri);

  @override
  Future<Object?> evaluate(String script) async {
    scripts.add(script);
    return answer(script);
  }

  @override
  Future<String?> cookiesFor(Uri url) => cookies(url);

  @override
  Future<void> back() async {}

  @override
  Future<void> forward() async {}

  @override
  Future<void> reload() async {}

  @override
  Future<void> stop() async {}

  @override
  Future<void> setZoom(double zoom) async {}

  @override
  Future<void> focus() async {}

  @override
  Widget view() => const SizedBox.shrink();

  @override
  Future<void> dispose() => close();
}

/// The page script's answer to `capture(id)`, as the engine would hand it over.
String _captured(String script, Map<String, Object?> fields) {
  final id = RegExp(r'capture\("(.*?)"\)').firstMatch(script)!.group(1)!;
  return jsonEncode({'type': 'capture', 'id': id, ...fields});
}

void main() {
  final address = Uri.parse('https://a.example/page');

  group('load', () {
    test('a web address opens, and the page is shown as loading it', () async {
      final page = _Page();
      await page.load(address);
      expect(page.opened, [address]);
      expect(page.state.value.url, address);
      expect(page.state.value.loading, isTrue);
    });

    test('anything else is left alone: files, scripts, data, mail and the rest never open at the top level', () async {
      final page = _Page();
      for (final other in ['file:///C:/x.pdf', 'javascript:alert(1)', 'data:text/html,x', 'mailto:a@a.example', 'about:blank']) {
        await page.load(Uri.parse(other));
      }
      expect(page.opened, isEmpty);
      expect(page.state.value.url, isNull);
      expect(page.state.value.loading, isFalse);
    });

    test('a load clears the problem the page had', () async {
      final page = _Page()..shown = const PageState(problem: PageProblem.timeout);
      await page.load(address);
      expect(page.state.value.problem, isNull);
    });
  });

  group('what the page script sends', () {
    test('each message becomes the event or the state it stands for', () async {
      final page = _Page();
      final events = <PageEvent>[];
      page.events.listen(events.add);
      page
        ..send(jsonEncode({'type': 'key', 'key': 't', 'ctrl': true}))
        ..send({'type': 'newTab', 'url': 'https://b.example/'})
        ..send({'type': 'outside', 'url': 'mailto:a@a.example'})
        ..send({'type': 'zoom', 'step': 1})
        ..send({'type': 'meta', 'icon': 'https://a.example/i.png'})
        ..send('not a message');
      await Future<void>.delayed(Duration.zero);
      expect(events.map((e) => e.runtimeType), [PageKey, OpenInNewTab, OpenOutside, PageZoom]);
      expect((events[0] as PageKey).combo, const KeyCombo('t', ctrl: true));
      expect((events[1] as OpenInNewTab).uri, Uri.parse('https://b.example/'));
      expect((events[2] as OpenOutside).uri, Uri.parse('mailto:a@a.example'));
      expect((events[3] as PageZoom).step, 1);
      expect(page.state.value.icon, 'https://a.example/i.png');
    });

    test('a closed page tells no one anything more', () async {
      final page = _Page();
      var heard = 0;
      page.events.listen((_) => heard++);
      final done = page.events.isEmpty;
      await page.end();
      page
        ..send({'type': 'newTab', 'url': 'https://b.example/'})
        ..send({'type': 'meta', 'icon': 'https://a.example/i.png'});
      expect(await done, isTrue);
      expect(heard, 0);
      expect(page.state.value.icon, isNull);
      await page.end();
    });
  });

  group('capture', () {
    Future<Object?> Function(String) hands(Map<String, Object?> fields, _Page page) => (script) async {
      if (script.contains('.capture(')) scheduleMicrotask(() => page.send(_captured(script, fields)));
      return true;
    };

    test('a page without an address cannot be taken', () async {
      await expectLater(
        _Page().capture(),
        throwsA(isA<CaptureFailed>().having((e) => e.problem, 'problem', CaptureProblem.noPage)),
      );
    });

    test("a web page comes back as the page script hands it, titled by the page's own title", () async {
      final page = _Page();
      await page.load(address);
      page.answer = hands({'kind': 'html', 'data': '<p>Text</p>', 'title': '  Report  '}, page);
      final taken = await page.capture();
      expect(taken, isA<HtmlCapture>());
      expect(taken.url, address);
      expect(taken.title, 'Report');
      expect((taken as HtmlCapture).body, '<p>Text</p>');
    });

    test('a page that names no title is taken under the one the engine shows', () async {
      final page = _Page();
      await page.load(address);
      page.shown = page.state.value.copyWith(title: 'Shown title');
      page.answer = hands({'kind': 'html', 'data': '<p>x</p>', 'title': ''}, page);
      expect((await page.capture()).title, 'Shown title');
    });

    test("a PDF the page script reaches comes back as its own bytes", () async {
      final page = _Page();
      await page.load(address);
      page.answer = hands({'kind': 'pdf', 'data': base64Encode([1, 2, 3])}, page);
      expect((await page.capture() as PdfCapture).bytes, [1, 2, 3]);
    });

    test('each capture is its own: an answer for another one is not taken for this', () async {
      final page = _Page(const PageOptions(captureTimeout: Duration(milliseconds: 20)));
      await page.load(address);
      page.answer = (script) async {
        if (script.contains('.capture(')) {
          scheduleMicrotask(() => page.send({'type': 'capture', 'id': 'capture-9', 'kind': 'html', 'data': 'late'}));
        }
        return true;
      };
      await expectLater(
        page.capture(),
        throwsA(isA<CaptureFailed>().having((e) => e.problem, 'problem', CaptureProblem.noAnswer)),
      );
    });

    test('a page that does not answer in time fails the capture, in the time the options give', () async {
      final page = _Page(const PageOptions(captureTimeout: Duration(milliseconds: 20)));
      await page.load(address);
      await expectLater(
        page.capture(),
        throwsA(isA<CaptureFailed>().having((e) => e.problem, 'problem', CaptureProblem.noAnswer)),
      );
    });

    test('a page that cannot be read says why, and one that hands over nothing says so', () async {
      final page = _Page();
      await page.load(address);
      page.answer = hands({'error': 'SecurityError'}, page);
      await expectLater(
        page.capture(),
        throwsA(
          isA<CaptureFailed>()
              .having((e) => e.problem, 'problem', CaptureProblem.script)
              .having((e) => e.detail, 'detail', 'SecurityError'),
        ),
      );
      page.answer = hands({'kind': 'html'}, page);
      await expectLater(
        page.capture(),
        throwsA(isA<CaptureFailed>().having((e) => e.problem, 'problem', CaptureProblem.empty)),
      );
    });

    test('a capture still waiting when the page closes fails, closed', () async {
      final page = _Page();
      await page.load(address);
      page.answer = (_) => true;
      final taking = page.capture();
      final failed = expectLater(
        taking,
        throwsA(isA<CaptureFailed>().having((e) => e.problem, 'problem', CaptureProblem.closed)),
      );
      await Future<void>.delayed(Duration.zero);
      await page.end();
      await failed;
    });

    group('a page the script does not reach (an engine\'s own PDF viewer)', () {
      Future<T> fetching<T>(Future<T> Function() body, Future<http.Response> Function(http.Request) respond) =>
          http.runWithClient(body, () => MockClient(respond));

      test('is fetched again with the page\'s cookies, and taken as a PDF', () async {
        final page = _Page();
        await page.load(address);
        page.answer = (_) => false;
        page.cookies = (_) async => 'session=1';
        final sent = <http.Request>[];
        final taken = await fetching(page.capture, (request) async {
          sent.add(request);
          return http.Response.bytes([37, 80, 68, 70], 200, headers: {'content-type': 'Application/PDF'});
        });
        expect(sent.single.url, address);
        expect(sent.single.headers['cookie'], 'session=1');
        expect((taken as PdfCapture).bytes, [37, 80, 68, 70]);
      });

      test('is fetched with no cookie header when the page has none', () async {
        final page = _Page();
        await page.load(address);
        page.answer = (_) => false;
        final sent = <http.Request>[];
        await fetching(page.capture, (request) async {
          sent.add(request);
          return http.Response.bytes([1], 200, headers: {'content-type': 'application/pdf'});
        });
        expect(sent.single.headers.containsKey('cookie'), isFalse);
      });

      test('is refused when it is not a PDF, or the site does not answer well', () async {
        final page = _Page();
        await page.load(address);
        page.answer = (_) => false;
        for (final response in [
          http.Response('<html>', 200, headers: {'content-type': 'text/html'}),
          http.Response('', 404, headers: {'content-type': 'application/pdf'}),
        ]) {
          await expectLater(
            fetching(page.capture, (_) async => response),
            throwsA(isA<CaptureFailed>().having((e) => e.problem, 'problem', CaptureProblem.notPdf)),
          );
        }
        await expectLater(
          fetching(page.capture, (_) async => throw http.ClientException('offline')),
          throwsA(isA<CaptureFailed>().having((e) => e.detail, 'detail', contains('offline'))),
        );
      });
    });
  });
}
