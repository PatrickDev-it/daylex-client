import 'package:embedded_browser/embedded_browser.dart';
import 'package:embedded_browser/testing.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('at most [limit] pages stay, the one shown longest ago released first', () async {
    final engine = FakeBrowserEngine();
    final changed = <String>[];
    final pages = LivePages(engine, const PageOptions(), onChanged: (id, _) => changed.add(id), limit: 2);
    final a = pages.pageFor('a', address: Uri.parse('https://a.example/'));
    pages.pageFor('b', address: Uri.parse('https://b.example/'));
    pages.pageFor('a', address: Uri.parse('https://a.example/'));
    pages.pageFor('c', address: Uri.parse('https://c.example/'));
    expect(engine.pages, hasLength(3));
    expect(engine.pages[1].disposed, isTrue, reason: 'b was shown longest ago');
    expect(identical(pages.pageOf('a'), a), isTrue);
    expect(engine.pages.first.loaded, [Uri.parse('https://a.example/')], reason: 'a live page is not loaded again');
    await Future<void>.delayed(Duration.zero);
    expect(changed, containsAll(['a', 'c']));

    pages.keepOnly(['c']);
    expect(engine.pages.first.disposed, isTrue);
    expect(pages.pageOf('a'), isNull);
    await pages.clearData();
    expect(engine.cleared, 1);
    expect(engine.pages.last.reloads, 1, reason: 'an open page shows itself signed out');
    pages.dispose();
    expect(engine.pages.last.disposed, isTrue);
  });

  test('six pages stay unless the app says otherwise', () {
    final engine = FakeBrowserEngine();
    final pages = LivePages(engine, const PageOptions(), onChanged: (_, _) {});
    for (var i = 0; i < 8; i++) {
      pages.pageFor('tab $i');
    }
    expect(engine.pages.where((p) => !p.disposed), hasLength(6));
    expect(engine.pages.take(2).every((p) => p.disposed), isTrue);
    pages.dispose();
  });

  test('a tab with no address starts its page without loading anything, and one with no scheme loads nothing', () {
    final engine = FakeBrowserEngine();
    final pages = LivePages(engine, const PageOptions(), onChanged: (_, _) {});
    pages.pageFor('blank');
    pages.pageFor('bare', address: Uri.parse('example.org/page'));
    expect(engine.pages.map((p) => p.loaded), [isEmpty, isEmpty]);
    pages.dispose();
  });

  test('the page is made with the options the pool was given', () {
    final engine = FakeBrowserEngine();
    const options = PageOptions(allowedPermissions: {PagePermission.camera});
    final pages = LivePages(engine, options, onChanged: (_, _) {});
    pages.pageFor('a');
    expect(engine.pages.single.options, same(options));
    pages.dispose();
  });

  test('a released page is no longer heard', () async {
    final engine = FakeBrowserEngine();
    final changed = <String>[];
    final pages = LivePages(engine, const PageOptions(), onChanged: (id, _) => changed.add(id));
    final page = pages.pageFor('a', address: Uri.parse('https://a.example/')) as FakeBrowserPage;
    pages.release('a');
    changed.clear();
    page.report(const PageState(title: 'later'));
    await Future<void>.delayed(Duration.zero);
    expect(changed, isEmpty);
    pages.release('a');
  });
}
