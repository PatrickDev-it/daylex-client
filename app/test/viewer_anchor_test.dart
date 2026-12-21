import 'package:daylex/features/workspace/pdf_export.dart';
import 'package:daylex/features/workspace/viewer_state.dart';
import 'package:daylex/features/workspace/workspace_state.dart';
import 'package:daylex/ui/document/pdf_preview.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pdf/widgets.dart' as pw;
import 'package:syncfusion_flutter_pdfviewer/pdfviewer.dart';

import 'demo_fixture.dart';
import 'test_app.dart';

Future<Uint8List> document(int pages) async {
  final pdf = pw.Document();
  for (var i = 1; i <= pages; i++) {
    pdf.addPage(pw.Page(build: (_) => pw.Text('Pagina $i della revisione $pages')));
  }
  return pdf.save();
}

void main() {
  test('the same page stays anchored when a sheet is inserted or removed above it', () {
    RenderedPdf pdf(List<String> ids) => RenderedPdf('doc', Uint8List(0), ids);
    final old = pdf(['a', 'b', 'c']);
    expect(pdf(['a', 'b', 'c', 'd']).pageShiftFrom(old, 2), 0);
    expect(pdf(['a', 'x', 'b', 'c']).pageShiftFrom(old, 2), 1);
    expect(pdf(['b', 'c']).pageShiftFrom(old, 2), -1);
    expect(pdf(['a', 'c']).pageShiftFrom(old, 2), 0);
  });

  testWidgets('a revised PDF keeps the reader and offset across pages', (tester) async {
    var count = 5;
    final original = buildQ3Proposal();
    final bytes = {5: await document(5), 6: await document(6)};
    final container = ProviderContainer(overrides: [
      activeDocumentProvider.overrideWithValue(original),
      pdfRenderProvider.overrideWithValue((doc) async => bytes[count]!),
    ]);
    addTearDown(container.dispose);
    final messenger = tester.binding.defaultBinaryMessenger;
    const channel = MethodChannel('syncfusion_flutter_pdfviewer');
    messenger.setMockMethodCallHandler(channel, (call) async {
      switch (call.method) {
        case 'loadPdfFromFile':
        case 'initializePdfRenderer':
          return count.toString();
        case 'getPagesWidth':
          return List<double>.filled(count, 595);
        case 'getPagesHeight':
          return List<double>.filled(count, 842);
        default:
          return null;
      }
    });
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    await tester.pumpWidget(UncontrolledProviderScope(container: container,
        child: testApp(const Scaffold(body: PdfPreview()))));
    PdfViewerController current() => container.read(readerHandleProvider).current!;
    final samples = <Offset>[];
    Future<void> waitForLoad() async {
      for (var i = 0; i < 50; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 12)));
        await tester.pump(const Duration(milliseconds: 40));
        if (count > 5) samples.add(current().scrollOffset);
        if (current().pageCount == count && i > 8) break;
      }
      expect(current().pageCount, count);
    }
    await waitForLoad();
    final viewer = find.byType(SfPdfViewer);
    expect(viewer, findsOneWidget);
    current().zoomLevel = 1.5;
    await tester.pumpAndSettle();
    current().jumpTo(xOffset: 40, yOffset: 1650);
    await tester.pumpAndSettle();
    final offset = current().scrollOffset;
    expect(offset.dy, greaterThan(1000));
    count++;
    container.invalidate(documentPdfBytesProvider(original));
    await tester.pump();
    await tester.pump(previewSettle);
    await waitForLoad();
    await tester.pump();
    expect(viewer, findsOneWidget);
    expect(current().scrollOffset.dy, closeTo(offset.dy, 1));
    expect(current().zoomLevel, 1.5);
    expect(current().scrollOffset.dx, closeTo(offset.dx, 1));
    expect(samples.map((e) => e.dx), everyElement(closeTo(offset.dx, 1)));
    expect(samples.map((e) => e.dy), everyElement(closeTo(offset.dy, 1)));
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  });
}
