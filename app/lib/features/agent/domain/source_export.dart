import 'dart:typed_data';

import '../../document/export/document_export.dart';
import '../../document/model/document.dart';
import 'agent_protocol.dart';

Uint8List encodeDocxCopy(PaperDocument doc) => encodeDocument(doc, ExportFormat.docx);

class IncompleteSource implements Exception {
  const IncompleteSource();
}

/// The attachment is always addressed by identity, never by a possibly duplicated file name.
class SourceExport {
  SourceExport(this.source, {String fallbackId = ''})
      : id = source.sourceId.isEmpty ? fallbackId : source.sourceId;

  final SourceDocument source;
  final String id;

  bool get originalPdf => source.hasOriginal || source.pdfBytes != null;

  List<ExportFormat> get formats {
    if (!RegExp(r'^[a-f0-9]{64}$').hasMatch(id)) return const [];
    final ext = source.name.split('.').last.toLowerCase();
    const office = {'doc', 'docx', 'odt', 'rtf', 'xls', 'xlsx', 'ods', 'ppt', 'pptx', 'odp'};
    return [
      if (originalPdf || office.contains(ext)) ExportFormat.pdf,
      if (ext != 'docx' && source.pages > 0) ExportFormat.docx,
    ];
  }

  String key(String thread) => 'source:$thread:$id';

  PaperDocument get document {
    final now = DateTime.now();
    return PaperDocument(
      id: id,
      projectId: '',
      metadata: DocMetadata(
        title: source.name.replaceFirst(RegExp(r'\.[^./\\]+$'), ''),
        createdAt: now,
        updatedAt: now,
      ),
    );
  }

  /// Retrieve text only, in page order. Never save a partial file if OCR is pending
  /// or if the source disappears or changes while it is being read.
  Future<PaperDocument> readText(AgentClient client, String session) async {
    final pages = <DocPage>[];
    if (source.pages < 1) throw const IncompleteSource();
    for (var start = 1; start <= source.pages; start += 4) {
      final batch = await Future.wait([
        for (var n = start; n < start + 4 && n <= source.pages; n++)
          client.readSource(session, 'sha256:$id', n, includeOriginal: false),
      ]);
      for (final page in batch) {
        if (page == null || page.sourceId != id || page.page != pages.length + 1 ||
            page.pages != source.pages || page.text.trim().isEmpty) {
          throw const IncompleteSource();
        }
        // Literal PDF text must not become editor markup (e.g. ** or ==).
        final text = page.text.replaceAllMapped(RegExp(r'[*_=]'), (m) => '\\${m[0]}');
        pages.add(DocPage(id: newId(), blocks: [ParagraphBlock(id: newId(), text: text)]));
      }
    }
    return document.copyWith(pages: pages);
  }
}
