import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as img;
import 'package:daylex/features/document/export/document_export.dart';
import 'package:daylex/features/document/export/image_info.dart';
import 'package:daylex/features/document/model/document.dart';

import 'export_fixture.dart';
import 'export_readers.dart';

/// A picture the PDF shows is in every other format too: a PNG, JPEG or GIF as it is, any other image written again
/// as a PNG of its size, and only what is no image at all left as a placeholder.
void main() {
  final bmp = img.encodeBmp(img.Image(width: 3, height: 2));

  test('a PNG goes in as it is, a BMP as a PNG of its size, what is no image not at all', () {
    final png = gradientPng();
    final (kept, header) = carriedImage(png)!;
    expect(identical(kept, png), isTrue);
    expect(header.format, ImageFormat.png);

    final (bytes, made) = carriedImage(bmp)!;
    expect((made.format, made.width, made.height), (ImageFormat.png, 3, 2));
    final read = sniffImage(bytes)!;
    expect((read.format, read.width, read.height), (ImageFormat.png, 3, 2), reason: 'the bytes are a PNG');

    expect(carriedImage(Uint8List.fromList([1, 2, 3])), isNull);
  });

  test('a document with a BMP picture carries it into the Word file, not its placeholder', () {
    final doc = PaperDocument(
      id: 'bmp',
      projectId: 'project-1',
      metadata: DocMetadata(title: 'Planimetria', createdAt: fixtureCreated, updatedAt: fixtureUpdated),
      pages: [
        DocPage(id: 'p', blocks: [ImageBlock(id: 'i', bytes: bmp, caption: 'Rilievo')]),
      ],
    );
    final parts = unzip(encodeDocument(doc, ExportFormat.docx));
    final media = parts.keys.where((k) => k.startsWith('word/media/')).toList();
    expect(media, [endsWith('.png')]);
    expect(sniffImage(parts[media.single]!)?.width, 3);
    expect(textOf(parts, 'word/document.xml'), isNot(contains('[Immagine')));
  });
}
