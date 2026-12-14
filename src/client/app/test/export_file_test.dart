import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/core/platform/files.dart';
import 'package:daylex/core/platform/user_dirs.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/features/agent/domain/document_tools.dart';
import 'package:daylex/features/agent/presentation/ui_components.dart';
import 'package:daylex/features/document/data/doc_templates.dart';
import 'package:daylex/features/document/export/document_export.dart';
import 'package:daylex/features/document/model/document.dart';
import 'package:daylex/features/document/model/document_review.dart';
import 'package:daylex/features/document/model/operations.dart';
import 'package:daylex/features/document/render/page_fit.dart';
import 'package:daylex/features/workspace/pdf_export.dart';
import 'package:daylex/ui/chat/components/action_cards.dart';

import 'test_app.dart';

/// `export_file` (rfc/051): the app writes every format the server's tool names, says so in each run, and saves the
/// open document in the one a call asks for.
void main() {
  test('every run declares the formats of export_file, which are exactly those the server names', () {
    final format = (toolSpec(ToolNames.exportFile)!.parameters['properties'] as Map)['format'] as Map;
    expect(exportFileFormats.keys.toSet(), (format['enum'] as List).toSet());
    expect(exportFileFormats.values, isNot(contains(ExportFormat.pdf)));
    expect(
      const AgentRequest(sessionId: 's', prompt: 'p').toJson()['exportFormats'],
      exportFileFormats.keys.toList(),
    );
  });

  test('a call saves the open document in the format it names; an unknown one or a cancel saves nothing', () async {
    final host = _Host(docTemplates.first.build('p'));
    final tools = DocumentToolExecutor(host);
    Future<ToolResult> call(Map<String, dynamic> args) =>
        tools.execute(AgentToolCall(id: 'c', name: ToolNames.exportFile, arguments: args));

    final saved = await call({'format': 'docx'});
    expect(saved.ok, isTrue);
    expect(saved.summary, 'Salvato in C:/atti/atto.docx');
    expect(saved.data, {'path': 'C:/atti/atto.docx'});
    expect((await call({'format': 'pages'})).ok, isFalse);
    host.cancel = true;
    expect((await call({'format': 'xlsx'})).summary, 'Esportazione annullata.');
    expect(host.asked, [ExportFormat.docx, ExportFormat.xlsx]);
  });

  test('its card names the format, and leaves the pages to the PDF', () {
    final doc = docTemplates.first.build('p');
    List<UiComponent> present(String name, Map<String, dynamic> args) => presentToolResult(
      call: AgentToolCall(id: 'c', name: name, arguments: args),
      result: const ToolResult.ok('Salvato', data: {'path': 'C:/atti/atto.docx'}),
      before: doc,
      after: doc,
      snapshot: (_) => 'v1',
    );
    final file = present(ToolNames.exportFile, {'format': 'docx'}).single.props;
    expect(file, {'path': 'C:/atti/atto.docx', 'documentId': doc.id, 'format': 'docx'});
    final pdf = present(ToolNames.exportPdf, {}).single.props;
    expect(pdf['format'], 'pdf');
    expect(pdf['pages'], doc.pages.length);
  });

  testWidgets('the card shows the format it saved', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        child: testApp(const Scaffold(body: ExportCard(props: {'path': 'C:/atti/atto.xlsx', 'format': 'xlsx'}))),
      ),
    );
    expect(find.text('XLSX'), findsOneWidget);
    expect(find.text('atto.xlsx'), findsOneWidget);
  });

  test('the step names the format in the lawyer’s words', () {
    expect(describeToolCall(itL10n, ToolNames.exportFile, {'format': 'docx'}), 'Esporto in Word (.docx)');
  });

  test('a stopped export tells the assistant why, in words of its own', () async {
    final host = _Host(docTemplates.first.build('p'))..stop = ExportStop.busy;
    final result = await DocumentToolExecutor(
      host,
    ).execute(const AgentToolCall(id: 'c', name: ToolNames.exportFile, arguments: {'format': 'docx'}));
    expect(result.ok, isFalse);
    expect(result.summary, ExportStop.busy.told);
  });

  test('a document is exported once at a time: a second export of it stops at once, another document goes', () {
    final container = ProviderContainer();
    addTearDown(container.dispose);
    final exporting = container.read(exportingProvider.notifier);
    expect(exporting.start('a'), isTrue);
    expect(exporting.start('a'), isFalse);
    expect(exporting.start('b'), isTrue);
    exporting.end('a');
    expect(container.read(exportingProvider), {'b'});
    expect(exporting.start('a'), isTrue);
  });

  test('a busy export writes nothing and leaves the one under way alone', () async {
    final doc = docTemplates.first.build('p');
    final container = ProviderContainer();
    addTearDown(container.dispose);
    container.read(exportingProvider.notifier).start(doc.id);
    await expectLater(
      container.read(exportServiceProvider).export(doc, format: ExportFormat.docx, ask: false),
      throwsA(isA<ExportStopped>().having((e) => e.stop, 'stop', ExportStop.busy)),
    );
    expect(container.read(exportingProvider), {doc.id});
  });

  test('the file is named after the title, a space for what a file system refuses', () {
    final doc = docTemplates.first.build('p');
    String stem(String title) => doc.copyWith(metadata: doc.metadata.copyWith(title: title)).fileStem;
    expect(stem('Diffida a: Rossi / Bianchi?'), 'Diffida a Rossi Bianchi');
    expect(stem('Riga uno\n\triga due'), 'Riga uno riga due');
    expect(stem(' <> '), 'document');
    expect(stem('è' * 200).runes, hasLength(120));
    expect(ExportFormat.docx.fileNameOf(doc.copyWith(metadata: doc.metadata.copyWith(title: 'Atto'))), 'Atto.docx');
  });

  group('a free path', () {
    late Directory dir;
    setUp(() => dir = Directory.systemTemp.createTempSync('daylex-free'));
    tearDown(() => dir.deleteSync(recursive: true));
    String at(String name) => '${dir.path}${Platform.pathSeparator}$name';

    test('is the path itself while nothing is there, then the first numbered name that is free', () {
      expect(freePath(at('atto.docx')), at('atto.docx'));
      File(at('atto.docx')).writeAsStringSync('x');
      expect(freePath(at('atto.docx')), at('atto (2).docx'));
      Directory(at('atto (2).docx')).createSync();
      expect(freePath(at('atto.docx')), at('atto (3).docx'), reason: 'a folder takes the name too');
    });

    test('numbers a name without extension at its end, the dot of a folder being none', () {
      Directory(at('fascicolo.v2')).createSync();
      final bare = at('fascicolo.v2${Platform.pathSeparator}atto');
      File(bare).writeAsStringSync('x');
      expect(freePath(bare), '$bare (2)');
    });
  });

  test('the downloads folder is the one in the home folder, and none when it is not there', () {
    final home = Directory.systemTemp.createTempSync('daylex-home');
    addTearDown(() => home.deleteSync(recursive: true));
    final env = {'HOME': home.path, 'USERPROFILE': home.path};
    expect(downloadsDir(env), isNull);
    Directory('${home.path}${Platform.pathSeparator}Downloads').createSync();
    expect(downloadsDir(env), '${home.path}${Platform.pathSeparator}Downloads');
  });
}

class _Host implements ToolHost {
  _Host(this.activeDocument);

  @override
  PaperDocument? activeDocument;
  final asked = <ExportFormat>[];
  var cancel = false;
  ExportStop? stop;

  @override
  Future<String?> exportActiveDocument({ExportFormat format = ExportFormat.pdf}) async {
    asked.add(format);
    if (stop case final stop?) throw ExportStopped(stop);
    return cancel ? null : 'C:/atti/atto.${format.extension}';
  }

  @override
  void applyOperations(List<DocOperation> ops, {required String label}) {}

  @override
  void openNewDocument(PaperDocument doc) {}

  @override
  Future<FittedDocument> fitPages(PaperDocument doc) async => FittedDocument(doc);

  @override
  AgentAttachment? attachment(String name) => null;

  @override
  DocTheme defaultTheme = DocTheme.legal;

  @override
  void saveDefaultTheme(DocTheme theme) => defaultTheme = theme;
}
