// The example of the README, run: a warehouse app that shows a carrier's tracking pages beside an order. Nothing in
// it is a browser; it only needs a page to show and a file to keep.
import 'dart:io';

import 'package:embedded_browser/embedded_browser.dart';
import 'package:embedded_browser/testing.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';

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

void main() {
  test('a tracking number goes to the carrier, an address opens as written', () async {
    final engine = FakeBrowserEngine();
    final panel = TrackingPanel(engine);
    await panel.show('1Z999AA10123456784');
    await panel.show('carrier.example/track/55');
    expect(engine.pages.single.loaded, [
      Uri.parse('https://tracking.example/find?number=1Z999AA10123456784'),
      Uri.parse('https://carrier.example/track/55'),
    ]);
  });

  test('what the engine cannot show, the panel says in its own words', () async {
    Future<String> said(BrowserSupport support, String typed) async {
      final shown = await TrackingPanel(FakeBrowserEngine(supportAs: support)).show(typed);
      return (shown as Text).data!;
    }

    expect(await said(BrowserSupport.missingRuntime, '55'), contains('WebView2'));
    expect(await said(BrowserSupport.external, '55'), 'Open https://tracking.example/find?number=55 in your browser.');
    expect(await said(BrowserSupport.embedded, 'javascript:alert(1)'), 'Not a tracking address');
  });

  test('the delivered page is kept as a file named after it', () async {
    final engine = FakeBrowserEngine(titleOf: (u) => 'Parcel ${u.pathSegments.last}');
    final panel = TrackingPanel(engine);
    await panel.show('carrier.example/track/55');
    final file = await panel.proofOfDelivery(DateTime(2026, 11, 27, 8, 5));
    expect(file.name, 'Parcel 55 2026-11-27 08.05.html');
    expect(String.fromCharCodes(file.bytes), contains('name="warehouse-source" content="https://carrier.example/track/55"'));
  });

  test('the README shows this very class, not a copy that can drift', () {
    final source = File('test/example_use_test.dart').readAsStringSync();
    final start = source.indexOf('/// A warehouse app');
    final end = source.indexOf('void main()');
    final example = source.substring(start, end).trim();
    expect(File('README.md').readAsStringSync(), contains(example));
  });
}
