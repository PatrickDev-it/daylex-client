import 'dart:convert';

import 'package:embedded_browser/embedded_browser.dart';
import 'package:embedded_browser/src/page_script.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('the page script carries each key with whether a text field keeps it', () {
    final script = pageScript(
      appKeys: const [KeyCombo('t', ctrl: true)],
      outsideFieldKeys: const [KeyCombo('b', ctrl: true)],
      post: 'post(m)',
    );
    final keys = jsonDecode(RegExp(r'var keys = (\[.*?\]);', dotAll: true).firstMatch(script)!.group(1)!) as List;
    expect(keys, [
      {...const KeyCombo('t', ctrl: true).toJson(), 'field': true},
      {...const KeyCombo('b', ctrl: true).toJson(), 'field': false},
    ]);
    expect(script, contains(r'submit)$/i'), reason: 'the regular expression ends where JavaScript expects');
    // WebView2 would open mail and other apps itself, then call the page unreachable: the app decides instead.
    expect(script, contains("send({type: 'outside', url: a.href})"));
    expect(script, contains('post(m)'));
  });

  test('the script is installed once per page, under its own name', () {
    final script = pageScript(appKeys: const [], post: 'post(m)');
    expect(script, contains('if (window.__embeddedBrowser) return;'));
    expect(script, contains('window.__embeddedBrowser = {send: send, capture: capture};'));
    expect(script, contains('window.top.__embeddedBrowser.send(m)'));
  });

  test('what a page sends is read back, and anything else is dropped', () {
    expect((readPageMessage('{"type":"key","key":"t","ctrl":true}') as KeyMessage).combo, const KeyCombo('t', ctrl: true));
    expect((readPageMessage({'type': 'newTab', 'url': 'https://a.example/'}) as NewTabMessage).uri, Uri.parse('https://a.example/'));
    expect(
      (readPageMessage({'type': 'outside', 'url': 'mailto:someone@a.example'}) as OutsideLinkMessage).uri,
      Uri.parse('mailto:someone@a.example'),
    );
    expect((readPageMessage({'type': 'zoom', 'step': -3}) as ZoomMessage).step, -1);
    expect((readPageMessage({'type': 'zoom', 'step': 2}) as ZoomMessage).step, 1);
    expect((readPageMessage({'type': 'meta', 'icon': 'https://a.example/i.png'}) as IconMessage).url, 'https://a.example/i.png');
    final capture = readPageMessage({'type': 'capture', 'id': 'c1', 'kind': 'html', 'data': '<p>x</p>'}) as CaptureMessage;
    expect((capture.id, capture.kind, capture.data, capture.title, capture.error), ('c1', 'html', '<p>x</p>', '', null));
    for (final junk in [null, 'not json', '[]', {'type': 'key'}, {'type': 'newTab', 'url': 3}, {'type': 'other'}, 7]) {
      expect(readPageMessage(junk), isNull, reason: '$junk');
    }
  });

  test('a key pressed in a page is the same key whatever its case', () {
    expect(const KeyCombo('T', ctrl: true, shift: true), const KeyCombo('t', ctrl: true, shift: true));
    expect(const KeyCombo('t', ctrl: true).hashCode, const KeyCombo('T', ctrl: true).hashCode);
    expect(const KeyCombo('t', ctrl: true), isNot(const KeyCombo('t')));
    expect(KeyCombo.fromJson(const KeyCombo('F5', alt: true).toJson()), const KeyCombo('F5', alt: true));
    expect(KeyCombo.fromJson({'key': 3}), isNull);
  });
}
