import 'dart:convert';
import 'dart:typed_data';

import 'browser_page.dart';
import 'web_address.dart';

/// A page kept as a file: its name and what is in it.
typedef PageFile = ({String name, Uint8List bytes});

/// The file a page becomes: a PDF as it is; a web page as HTML that opens with where it came from and when, [note]
/// in the app's words, then the page's own text. The HTML declares its [language] and names the two facts it
/// records `$metaPrefix-source` and `$metaPrefix-captured`.
PageFile pageFile(
  PageCapture capture,
  DateTime at, {
  required String note,
  String language = 'en',
  String metaPrefix = 'page',
}) {
  switch (capture) {
    case PdfCapture(:final bytes):
      return (name: pageFileName(capture.title, capture.url, at, 'pdf'), bytes: bytes);
    case HtmlCapture(:final body):
      const escape = HtmlEscape(HtmlEscapeMode.attribute);
      final url = escape.convert(capture.url.toString());
      final title = escape.convert(capture.title);
      final lang = escape.convert(language);
      final prefix = escape.convert(metaPrefix);
      final html =
          '<!DOCTYPE html>\n<html lang="$lang"><head><meta charset="utf-8"><title>$title</title>'
          '<meta name="$prefix-source" content="$url"><meta name="$prefix-captured" content="${at.toIso8601String()}">'
          '</head><body>\n<p>${escape.convert(note)}<br><a href="$url">$url</a></p><hr>\n$body\n</body></html>\n';
      return (name: pageFileName(capture.title, capture.url, at, 'html'), bytes: utf8.encode(html));
  }
}

/// A file name for a page the user keeps: its title (or host), then when it was taken, without the characters no
/// file system accepts. "Article 12 2026-11-21 14.05.html". A title that is already a file name of that kind (a PDF's)
/// leaves its extension to the end. The title is cut at [maxTitle] characters.
String pageFileName(String title, Uri url, DateTime at, String extension, {int maxTitle = 80}) {
  String two(int n) => n.toString().padLeft(2, '0');
  final clean = title
      .replaceAll(RegExp(r'[\\/:*?"<>|\x00-\x1f]'), ' ')
      .replaceAll(RegExp(r'\s+'), ' ')
      .trim()
      .replaceFirst(RegExp('\\.${RegExp.escape(extension)}\$', caseSensitive: false), '');
  final name = clean.isEmpty ? displayHost(url) : clean;
  final short = name.length > maxTitle ? name.substring(0, maxTitle).trimRight() : name;
  return '$short ${at.year}-${two(at.month)}-${two(at.day)} ${two(at.hour)}.${two(at.minute)}.$extension';
}
