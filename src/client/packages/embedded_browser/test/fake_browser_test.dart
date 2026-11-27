import 'package:embedded_browser/embedded_browser.dart';
import 'package:embedded_browser/testing.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('the fake engine says what it is told it supports, and counts the sign-outs', () async {
    expect(await FakeBrowserEngine().support(), BrowserSupport.embedded);
    expect(await FakeBrowserEngine(supportAs: BrowserSupport.missingRuntime).support(), BrowserSupport.missingRuntime);
    final engine = FakeBrowserEngine();
    await engine.clearData();
    expect(engine.cleared, 1);
  });

  test('a fake page keeps a history and titles each address as the engine was told', () async {
    final engine = FakeBrowserEngine(titleOf: (u) => 'Page of ${u.host}');
    final page = engine.create(const PageOptions());
    await page.load(Uri.parse('https://a.example/'));
    await page.load(Uri.parse('https://b.example/'));
    expect(page.state.value.title, 'Page of b.example');
    expect(page.state.value.canGoBack, isTrue);
    expect(page.state.value.canGoForward, isFalse);
    await page.back();
    expect(page.state.value.url, Uri.parse('https://a.example/'));
    expect(page.state.value.canGoForward, isTrue);
    await page.forward();
    expect(page.state.value.url, Uri.parse('https://b.example/'));
    await page.back();
    await page.load(Uri.parse('https://c.example/'));
    expect(page.state.value.canGoForward, isFalse, reason: 'a new address ends the way forward');
    expect(engine.pages.single.loaded, hasLength(3));
  });

  test('a fake page can be made to fail, to wait, and to ask the app something', () async {
    final engine = FakeBrowserEngine(capturedBody: '<p>Body</p>');
    final page = engine.create(const PageOptions());
    await expectLater(
      page.capture(),
      throwsA(isA<CaptureFailed>().having((e) => e.problem, 'problem', CaptureProblem.noPage)),
    );
    await page.load(Uri.parse('https://a.example/'));
    expect(((await page.capture()) as HtmlCapture).body, '<p>Body</p>');
    page.captureFails = true;
    await expectLater(page.capture(), throwsA(isA<CaptureFailed>()));

    final heard = <PageEvent>[];
    page.events.listen(heard.add);
    page.emit(const PageZoom(1));
    await Future<void>.delayed(Duration.zero);
    expect(heard.single, isA<PageZoom>());
    page.report(page.state.value.copyWith(problem: () => PageProblem.timeout));
    expect(page.state.value.problem, PageProblem.timeout);
    await page.reload();
    expect(page.state.value.problem, isNull);
    expect(page.reloads, 1);
    await page.dispose();
    expect(page.disposed, isTrue);
  });
}
