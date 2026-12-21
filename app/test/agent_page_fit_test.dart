import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/features/agent/domain/document_tools.dart';
import 'package:daylex/features/document/model/document.dart';
import 'package:daylex/features/document/render/page_fit.dart';
import 'package:daylex/features/document/render/pdf_renderer.dart';

import 'agent_test.dart' show FakeHost;
import 'demo_fixture.dart';
import 'pdf_renderer_test.dart' show pdfPageCount;

/// The page an agent wrote on 2026-11-12 for the CEO's appeal, in size: far more than one A4 page.
Map<String, dynamic> longPage() => {
  'title': 'Motivi di appello',
  'blocks': [
    {'type': 'heading', 'text': 'Primo motivo', 'level': 2},
    for (var i = 0; i < 9; i++)
      {
        'type': 'paragraph',
        'text':
            'Il Tribunale ha ritenuto provato il fatto senza alcun riscontro documentale. ' *
            12,
      },
  ],
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late PdfRenderer renderer;
  late PageFitter fitter;

  setUpAll(() async {
    renderer = PdfRenderer(await PdfFontSet.load());
    fitter = PageFitter(renderer);
  });

  Future<ToolResult> call(
    FakeHost host,
    String name,
    Map<String, dynamic> args,
  ) =>
      DocumentToolExecutor(host)
          .execute(AgentToolCall(id: 'c', name: name, arguments: args));

  test('an overlong update_page is split in the same undo step and the agent is told the new numbering', () async {
    final host = FakeHost(buildQ3Proposal(), fitter: fitter);
    final pages = host.activeDocument!.pages.length;

    final result = await call(host, ToolNames.updatePage, {
      'page': 2,
      ...longPage(),
    });

    expect(result.ok, isTrue, reason: result.summary);
    final doc = host.activeDocument!;
    expect(doc.pages.length, greaterThan(pages));
    expect(host.labels, hasLength(1));
    expect(
      result.summary,
      startsWith(
        'Aggiornata la pagina 2. Attenzione: il contenuto della pagina 2 supera',
      ),
    );
    expect(
      result.summary,
      contains('il documento ora ha ${doc.pages.length} pagine'),
    );
    expect(pdfPageCount(await renderer.render(doc)), doc.pages.length);
  });

  test('body style is atomic, revision-bound and leaves emphasis and amounts intact', () async {
    final doc = buildQ3Proposal().copyWith(pages: [
      DocPage(id: 'sheet', title: 'Prova', blocks: [
        for (final id in ['a', 'b'])
          ParagraphBlock(id: id, text: 'Saldo 125,50 euro', style: BlockStyle.of({'size': 14, 'bold': true})),
      ]),
    ]);
    final host = FakeHost(doc, fitter: fitter);
    final args = <String, dynamic>{
      'documentId': doc.id,
      'revision': doc.metadata.updatedAt.toIso8601String(),
      'targets': ['a', 'b'],
    };
    for (final invalid in [
      {'revision': 'stale'},
      {'documentId': 'other'},
      {'targets': ['a']},
      {'targets': ['a', 'a']},
      {'targets': ['a', 'b', 'c']},
      {'targets': List.filled(513, 'a')},
      {'extra': true},
    ]) {
      expect((await call(host, ToolNames.resetBodyStyle, {...args, ...invalid})).ok, isFalse);
      expect(host.activeDocument, same(doc));
      expect(host.labels, isEmpty);
    }
    final result = await call(host, ToolNames.resetBodyStyle, args);
    expect(result.ok, isTrue, reason: result.summary);
    expect(host.labels, hasLength(1));
    for (final block in host.activeDocument!.pages.single.blocks) {
      expect(block.style.toJson(), {'bold': true});
      expect(block.plainText, 'Saldo 125,50 euro');
    }
    expect((await call(host, ToolNames.resetBodyStyle, args)).ok, isFalse);
    expect(host.labels, hasLength(1));
  });

  test('create_document opens a document whose every page renders', () async {
    final host = FakeHost(null, fitter: fitter);

    final result = await call(host, ToolNames.createDocument, {
      'title': 'Atto di appello',
      'pages': [longPage()],
    });

    expect(result.ok, isTrue, reason: result.summary);
    final doc = host.activeDocument!;
    expect(doc.pages.length, greaterThan(1));
    expect(
      result.summary,
      startsWith(
        'Creato un documento di ${doc.pages.length} pagine. Attenzione:',
      ),
    );
    expect(pdfPageCount(await renderer.render(doc)), doc.pages.length);
  });

  for (final tool in [ToolNames.formatBlock, ToolNames.setStyle]) {
    test('$tool preserves A4 pages and refuses a split before committing', () async {
      final host = FakeHost(null, fitter: fitter);
      final created = await call(host, ToolNames.createDocument, {
        'title': 'Accordo',
        'pages': [
          for (var i = 1; i <= 3; i++)
            {
              'title': 'Parte $i',
              'blocks': [
                {'type': 'paragraph', 'text': 'Articolo $i. Non sono dovuti 1.245,67 euro. Scadenza 02/01/2027. ' * 4},
              ],
            },
        ],
      });
      expect(created.ok, isTrue, reason: created.summary);
      Future<ToolResult> style(int size) {
        final values = {'font': 'arial', 'size': size, 'lineHeight': 1.5, 'align': 'justify'};
        return call(host, tool, tool == ToolNames.formatBlock
            ? {'page': 2, 'block': 1, 'style': values}
            : {'styles': {'body': values}});
      }

      final ok = await style(12);
      expect(ok.ok, isTrue, reason: ok.summary);
      final before = host.activeDocument!;
      expect(before.pages, hasLength(3));
      expect(pdfPageCount(await renderer.render(before)), 3);
      final rejected = await style(48);
      expect(rejected.ok, isFalse);
      expect(rejected.summary, contains('Stile non applicato'));
      expect(host.activeDocument, same(before));
      expect(host.labels, hasLength(1));
    });
  }

  test('an edit that fits is reported exactly as before', () async {
    final host = FakeHost(buildQ3Proposal(), fitter: fitter);
    final result = await call(host, ToolNames.updatePage, {
      'page': 2,
      'title': 'Sintesi',
    });
    expect(result.summary, 'Aggiornata la pagina 2');
  });

  test('a block no page can hold is refused and nothing is applied', () async {
    final before = buildQ3Proposal();
    final host = FakeHost(before, fitter: fitter);

    final result = await call(host, ToolNames.addImage, {
      'page': 2,
      'caption': 'Planimetria',
      'height': 2000,
    });

    expect(result.ok, isFalse);
    expect(result.summary, contains('Modifica non applicata: a pagina 2'));
    expect(identical(host.activeDocument, before), isTrue);
    expect(host.labels, isEmpty);
  });
}
