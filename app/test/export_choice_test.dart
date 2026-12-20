import 'package:daylex/core/theme/app_theme.dart';
import 'package:daylex/features/agent/data/mock_agent_client.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/features/agent/domain/source_export.dart';
import 'package:daylex/features/document/export/document_export.dart';
import 'package:daylex/ui/common/export_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:xml/xml.dart';

import 'document_export/export_readers.dart';
import 'test_app.dart';

final sha = 'a' * 64;

SourceDocument source(int page, {String name = 'Memoria.PDF', String? text}) => SourceDocument(
  name: name,
  page: page,
  pages: 35,
  text: text ?? 'Riga $page. **Importo** ==A_B==',
  sourceId: sha,
  hasOriginal: name.endsWith('.PDF'),
);

class _Reader extends MockAgentClient {
  _Reader({this.blank = false, this.wrong = false});
  final bool blank;
  final bool wrong;
  final requested = <int>[];

  @override
  Future<SourceDocument?> readSource(String sessionId, String name, int page, {bool includeOriginal = true}) async {
    expect(sessionId, 'thread');
    expect(name, 'sha256:$sha');
    expect(includeOriginal, isFalse);
    requested.add(page);
    return source(wrong && page == 3 ? 2 : page, text: blank && page == 3 ? '' : null);
  }
}

void main() {
  test('source choices depend on the input and bind to the exact file', () {
    expect(SourceExport(source(2)).formats, [ExportFormat.pdf, ExportFormat.docx]);
    expect(SourceExport(source(1, name: 'Atto.DOCX')).formats, [ExportFormat.pdf]);
    expect(SourceExport(source(1, name: 'Atto.txt')).formats, [ExportFormat.docx]);
    expect(SourceExport(const SourceDocument(name: 'A.pdf', page: 1, pages: 1, text: 'a')).formats, isEmpty);
  });

  test('PDF to DOCX contains all 35 pages in order, preserving literal markers', () async {
    final reader = _Reader();
    final doc = await SourceExport(source(7)).readText(reader, 'thread');
    expect(reader.requested, List.generate(35, (i) => i + 1));
    expect(ExportFormat.docx.fileNameOf(doc), 'Memoria.docx');
    final xml = xmlOf(unzip(encodeDocxCopy(doc)), 'word/document.xml');
    final words = elements(xml, 'w:t').map((t) => t.innerText).join(' ');
    expect(words, contains('Riga 7. **Importo** ==A_B=='));
    expect(words.indexOf('Riga 35.'), greaterThan(words.indexOf('Riga 1.')));
  });

  test('an unread or out-of-order page prevents a partial copy', () async {
    for (final reader in [_Reader(blank: true), _Reader(wrong: true)]) {
      await expectLater(SourceExport(source(1)).readText(reader, 'thread'), throwsA(isA<IncompleteSource>()));
      expect(reader.requested.length, 4);
    }
  });

  for (final dark in [false, true]) {
    testWidgets('green export action, cancel and choose Word on small screens, dark=$dark', (tester) async {
      await tester.binding.setSurfaceSize(const Size(360, 540));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      ExportFormat? result;
      await tester.pumpWidget(testApp(Scaffold(body: Builder(builder: (context) => ExportButton(
        onPressed: () async { result = await chooseExportFormat(context, title: 'Memoria'); },
      ))), dark: dark));
      final button = tester.widget<FilledButton>(find.byWidgetPredicate((w) => w is FilledButton));
      expect(button.style!.backgroundColor!.resolve({}), AppTheme.actionGreen);
      await tester.tap(find.text('Esporta'));
      await tester.pumpAndSettle();
      expect(find.text('PDF'), findsOneWidget);
      await tester.tap(find.text('Altri formati'));
      await tester.pumpAndSettle();
      expect(find.text('Excel (.xlsx)'), findsOneWidget);
      await tester.tap(find.text('Annulla'));
      await tester.pumpAndSettle();
      expect(result, isNull);
      await tester.tap(find.text('Esporta'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Word (.docx)'));
      await tester.pumpAndSettle();
      expect(result, ExportFormat.docx);
    });
  }
}
