import 'package:embedded_browser/embedded_browser.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('where there is no engine (Linux, the web, a test)', () {
    test('the engine says so and clears nothing', () async {
      const engine = ExternalBrowser();
      expect(await engine.support(), BrowserSupport.external);
      await engine.clearData();
    });

    test('a page asked for anyway is a page that failed, not an exception', () async {
      final page = const ExternalBrowser().create(const PageOptions());
      expect(page.state.value.problem, PageProblem.engine);
      expect(page.state.value.loading, isFalse);
      expect(page.state.value.title, isEmpty);
      await page.load(Uri.parse('https://a.example/'));
      await page.back();
      await page.forward();
      await page.reload();
      await page.stop();
      await page.setZoom(1.5);
      await page.focus();
      expect(await page.events.isEmpty, isTrue);
      expect(page.state.value.url, isNull, reason: 'it shows nothing, and says so');
      expect(page.view(), isA<Widget>());
      await expectLater(
        page.capture(),
        throwsA(isA<CaptureFailed>().having((e) => e.problem, 'problem', CaptureProblem.noPage)),
      );
      await page.dispose();
    });

    test('Flutter\'s tests get no native engine: the platform choice is the explicit fallback, and asks for no profile', () async {
      final engine = platformEngine(profileDirectory: () => throw StateError('no profile is needed here'));
      expect(engine, isA<ExternalBrowser>());
      expect(await engine.support(), BrowserSupport.external);
    });
  });

  test('a failed capture says what failed in words of its own, never the user\'s', () {
    expect(const CaptureFailed(CaptureProblem.noAnswer).toString(), 'CaptureFailed: noAnswer');
    expect(const CaptureFailed(CaptureProblem.notPdf, 'HTTP 404 text/html').toString(), 'CaptureFailed: notPdf (HTTP 404 text/html)');
  });
}
