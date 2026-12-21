import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/features/agent/run_stream.dart';
import 'package:daylex/ui/panel/draft_preview.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'test_app.dart';

void main() {
  testWidgets('typing below the viewport keeps the same paragraph at the same pixel', (tester) async {
    final draft = LiveDraft();
    addTearDown(draft.dispose);
    final text = List.generate(45, (i) => 'Riga $i del documento.').join('\n\n');
    draft.add(AgentDraftEvent('create_document', text));
    await tester.pumpWidget(testApp(Scaffold(body: DraftLayer(
      draft: draft, occupied: false, child: const SizedBox(),
    ))));
    await tester.pumpAndSettle();
    final scroller = find.byType(SingleChildScrollView);
    await tester.drag(scroller, const Offset(0, -320));
    await tester.pumpAndSettle();
    final marker = find.text('Riga 12 del documento.', findRichText: true);
    final position = tester.getTopLeft(marker);
    expect(position.dy, inInclusiveRange(0, 600));
    for (var i = 0; i < 10; i++) {
      draft.add(AgentDraftEvent('create_document', '\n\nNuovo paragrafo $i'));
      await tester.pump(const Duration(milliseconds: 60));
      expect(tester.getTopLeft(marker), position);
    }
    await tester.tap(find.byTooltip(itL10n.chatToEnd));
    await tester.pumpAndSettle();
    expect(tester.getTopLeft(marker).dy, lessThan(position.dy));
    draft.end();
    await tester.pump();
    expect(find.byType(DraftPreview), findsNothing);
  });

  testWidgets('a reader stays mounted and a draft opens only on request', (tester) async {
    final draft = LiveDraft();
    addTearDown(draft.dispose);
    final scroll = ScrollController();
    addTearDown(scroll.dispose);
    await tester.pumpWidget(testApp(Scaffold(body: DraftLayer(
      draft: draft, occupied: true,
      child: ListView.builder(controller: scroll, itemCount: 70, itemBuilder: (_, i) => Text('Pagina $i')),
    ))));
    scroll.jumpTo(112.5);
    draft.add(const AgentDraftEvent('update_page', 'In corso'));
    await tester.pump();
    expect(find.byType(DraftPreview), findsNothing);
    await tester.tap(find.byTooltip(itL10n.draftEditing));
    await tester.pumpAndSettle();
    expect(find.byType(DraftPreview), findsOneWidget);
    draft.end();
    await tester.pump();
    expect(scroll.offset, 112.5);
  });
}
