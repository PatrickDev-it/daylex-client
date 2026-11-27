import 'package:embedded_browser/embedded_browser.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('zoom steps as a desktop browser, held at both ends', () {
    expect(zoomStep(1, 1), 1.1);
    expect(zoomStep(1, -1), 0.9);
    expect(zoomStep(1.05, 1), 1.1);
    expect(zoomStep(3, 1), 3);
    expect(zoomStep(0.5, -1), 0.5);
    expect(zoomSteps, contains(1.0));
  });

  group('PageState', () {
    test('a page that did not open has no title: the one it shows is the engine\'s own error page', () {
      const shown = PageState(title: 'Your clock is behind');
      final failed = shown.copyWith(problem: () => PageProblem.certificate);
      expect(failed.title, isEmpty);
      expect(failed.copyWith(title: 'Your clock is behind').title, isEmpty, reason: 'it stays out while the problem lasts');
      final retried = failed.copyWith(problem: () => null, title: 'Fresh');
      expect(retried.title, 'Fresh');
      expect(retried.problem, isNull);
    });

    test('a change keeps what it does not name, and clears what it is asked to clear', () {
      final first = PageState(
        url: Uri.parse('https://a.example/'),
        title: 'A',
        icon: 'https://a.example/i.png',
        download: '/tmp/a.pdf',
        canGoBack: true,
        zoom: 1.25,
      );
      final next = first.copyWith(loading: true);
      expect((next.url, next.title, next.icon, next.download, next.canGoBack, next.zoom), (
        first.url,
        'A',
        'https://a.example/i.png',
        '/tmp/a.pdf',
        true,
        1.25,
      ));
      expect(next.loading, isTrue);
      expect(first.copyWith(icon: () => null, download: () => null).icon, isNull);
      expect(first.copyWith(download: () => null).download, isNull);
    });
  });

  test('by default no request of a page is granted, a capture waits 30 s, and no hook takes mail or phone', () {
    const options = PageOptions();
    expect(options.allowedPermissions, isEmpty);
    expect(options.captureTimeout, const Duration(seconds: 30));
    expect(options.openSystem, isNull);
    expect(options.appKeys, isEmpty);
    expect(options.dialogs, isNull);
  });
}
