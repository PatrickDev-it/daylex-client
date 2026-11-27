import 'dart:convert';
import 'dart:typed_data';

import 'package:embedded_browser/embedded_browser.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final at = DateTime(2026, 11, 21, 9, 30);

  test('a kept page is named by its title and when it was taken, without characters files refuse', () {
    final url = Uri.parse('https://www.example.org/x');
    expect(pageFileName('Report: "Q3" <final>', url, at, 'html'), 'Report Q3 final 2026-11-21 09.30.html');
    expect(pageFileName('  ', url, at, 'pdf'), 'example.org 2026-11-21 09.30.pdf');
    expect(pageFileName('a' * 200, url, at, 'html'), '${'a' * 80} 2026-11-21 09.30.html');
    expect(pageFileName('a' * 200, url, at, 'html', maxTitle: 5), 'aaaaa 2026-11-21 09.30.html');
    // A PDF opened in a tab is titled by its file name: the extension is not written twice.
    expect(pageFileName('Report.PDF', url, at, 'pdf'), 'Report 2026-11-21 09.30.pdf');
    expect(pageFileName('note.pdf', url, at, 'html'), 'note.pdf 2026-11-21 09.30.html');
  });

  test('a web page becomes HTML that says where and when it was taken', () {
    final file = pageFile(
      HtmlCapture(url: Uri.parse('https://a.example/x?a=1&b=2'), title: 'Page <12>', body: '<p>Text</p>'),
      at,
      note: 'Page taken on 21 November 2026 at 09:30 from:',
      language: 'fr',
      metaPrefix: 'shop',
    );
    final html = utf8.decode(file.bytes);
    expect(file.name, 'Page 12 2026-11-21 09.30.html');
    expect(html, contains('<html lang="fr">'));
    expect(html, contains('<title>Page &lt;12&gt;</title>'));
    expect(html, contains('<meta name="shop-source" content="https://a.example/x?a=1&amp;b=2">'));
    expect(html, contains('<meta name="shop-captured" content="2026-11-21T09:30:00.000">'));
    expect(html, contains('href="https://a.example/x?a=1&amp;b=2"'));
    expect(html, contains('Page taken on 21 November 2026 at 09:30 from:'));
    expect(html, contains('<p>Text</p>'));
  });

  test('without options the HTML is plain English and its facts are page-source and page-captured', () {
    final file = pageFile(HtmlCapture(url: Uri.parse('https://a.example/'), title: 'T', body: ''), at, note: '');
    final html = utf8.decode(file.bytes);
    expect(html, contains('<html lang="en">'));
    expect(html, contains('name="page-source"'));
    expect(html, contains('name="page-captured"'));
  });

  test('the title, the note and the options cannot break out of their places', () {
    final file = pageFile(
      HtmlCapture(url: Uri.parse('https://a.example/'), title: '"><script>x</script>', body: ''),
      at,
      note: '<b>',
      language: '"><i>',
      metaPrefix: '"><u>',
    );
    final html = utf8.decode(file.bytes);
    expect(html, isNot(contains('<script>')));
    expect(html, isNot(contains('<i>')));
    expect(html, isNot(contains('<u>')));
    expect(html, isNot(contains('<b>')));
  });

  test('a PDF stays its own bytes', () {
    final bytes = Uint8List.fromList([0x25, 0x50, 0x44, 0x46]);
    final file = pageFile(
      PdfCapture(url: Uri.parse('https://a.example/s.pdf'), title: 'Report', bytes: bytes),
      at,
      note: '',
    );
    expect(file.name, 'Report 2026-11-21 09.30.pdf');
    expect(file.bytes, bytes);
  });
}
