import 'package:flutter/material.dart';
import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart'
    hide AgentRequest;
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/agent/chat_cards.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/features/agent/history.dart';
import 'package:daylex/features/agent/presentation/ui_components.dart';
import 'package:daylex/features/agent/turn_progress.dart';
import 'package:daylex/features/agent/presentation/conversation_presentation.dart';
import 'package:daylex/ui/chat/components/agent_markdown.dart';
import 'package:daylex/ui/chat/components/chat_values.dart';
import 'package:daylex/ui/chat/components/progress_timeline.dart';

import 'test_app.dart';

/// The assistant's plan (rfc/113) and what the app sends back of a turn.
void main() {
  test('the history carries the prompt as the lawyer wrote it, never the line naming its files', () {
    final cards = ChatCards(ChatClock());
    final turns = conversationOf([
      cards.prompt(AttachmentsLine.add('Riassumi le fatture.', '`fattura_rossi.pdf` `fattura_bianchi.pdf`')),
      ChatCards.reply('a1', DateTime(2026, 12, 10, 10), 'Ho letto le fatture.', streaming: false),
    ]);
    expect([for (final t in turns) (t.role, t.text)], [
      ('user', 'Riassumi le fatture.'),
      ('assistant', 'Ho letto le fatture.'),
    ]);
    expect(AttachmentsLine.marker, attachmentsMarker, reason: 'one marker, the one the server takes off');
  });

  test('the plan is part of the turn\'s one progress message; a step left running is not done', () {
    final chat = ChatMessagesController();
    addTearDown(chat.dispose);
    TurnProgress(chat, ChatClock(), 'Avvio della richiesta')
      ..plan([(text: 'Leggo {DOC_1}', state: PlanStates.running), (text: 'Scrivo la diffida', state: PlanStates.pending)])
      ..plan([(text: 'Leggo {DOC_1}', state: PlanStates.done), (text: 'Scrivo la diffida', state: PlanStates.running)])
      ..finish(CardStatus.done)
      ..plan([(text: 'Tardi', state: PlanStates.running)]);
    final message = chat.messages.single;
    expect(message.customProperties?['resultKind'], UiComponents.progress);
    expect((message.customProperties?['resultData'] as Map)['plan'], [
      {'text': 'Leggo {DOC_1}', 'state': PlanStates.done},
      {'text': 'Scrivo la diffida', 'state': PlanStates.pending},
    ], reason: 'the text as written: the card shows the values; nothing changes once the turn is over');
  });

  Widget progress(Map<String, dynamic> props) => testApp(Scaffold(
    body: ChatValues(
      values: const {'DOC_1': 'fattura_rossi.pdf'},
      child: ProgressCard(props: props),
    ),
  ));

  const plan = [
    {'text': 'Leggo {DOC_1}', 'state': PlanStates.done},
    {'text': 'Scrivo la diffida', 'state': PlanStates.running},
    {'text': 'Controllo {ALTRO_1}', 'state': 'unknown'},
  ];

  testWidgets('while it runs, the line says the step being done and the plan shows its values', (tester) async {
    await tester.pumpWidget(progress({
      'steps': [
        {'label': 'Avvio della richiesta', 'at': 0},
        {'label': 'Leggo gli allegati', 'at': 2},
      ],
      'plan': plan,
      'running': true,
      'startedAt': DateTime.now().toIso8601String(),
    }));
    expect(find.text('Scrivo la diffida'), findsNWidgets(2), reason: 'the line and its step in the plan');
    expect(find.text('Leggo gli allegati'), findsOneWidget, reason: 'the latest step, under the line');
    expect(find.text('Leggo fattura_rossi.pdf'), findsOneWidget);
    expect(find.text('Controllo {ALTRO_1}'), findsOneWidget);
  });

  testWidgets('once over, the work is one closed line that opens onto the plan and the operations', (tester) async {
    await tester.pumpWidget(progress({
      'steps': [
        {'label': 'Avvio della richiesta', 'at': 0},
        {'label': 'Leggo gli allegati', 'at': 2},
      ],
      'plan': [...plan.take(2), {'text': 'Controllo {DOC_1}', 'state': PlanStates.done}],
      'running': false,
      'seconds': 86,
      'status': CardStatus.done,
    }));
    expect(find.textContaining('Fatto in'), findsOneWidget);
    expect(find.text('2 di 3 passi'), findsOneWidget);
    expect(find.text('Leggo fattura_rossi.pdf'), findsNothing, reason: 'closed until opened');
    await tester.tap(find.textContaining('Fatto in'));
    await tester.pump();
    expect(find.text('Leggo fattura_rossi.pdf'), findsOneWidget);
    expect(find.text('Leggo gli allegati'), findsOneWidget);
  });

  test('a short value is marked for the chat, a passage is put in as written', () {
    final values = {'IMPORTO_1': '18.450 €', 'NOME_1': 'Rossi_*srl*', 'TESTO_1': 'Riga uno\nRiga due'};
    expect(markedValues('Totale {IMPORTO_1} a {NOME_1}.', values), r'Totale ==18.450 €== a ==Rossi\_\*srl\*==.');
    expect(markedValues('{TESTO_1}', values), 'Riga uno\nRiga due');
    expect(markedValues('{ALTRO_1}', values), '{ALTRO_1}');
    expect(withValues('Totale {IMPORTO_1}', values), 'Totale 18.450 €', reason: 'what is copied is plain');
  });

  testWidgets('a marked value reads inside its sentence, without its marks', (tester) async {
    await tester.pumpWidget(testApp(Scaffold(
      body: AgentMarkdown(markedValues('Totale **dovuto**: {IMPORTO_1}, a {NOME_1}.', {
        'IMPORTO_1': '18.450 €',
        'NOME_1': 'Rossi_*srl*',
      })),
    )));
    final paragraph = find.byWidgetPredicate(
      (w) =>
          switch (w) {
            RichText(:final text) => text.toPlainText(),
            SelectableText(:final textSpan?) => textSpan.toPlainText(),
            _ => null,
          } ==
          'Totale dovuto: 18.450 €, a Rossi_*srl*.',
    );
    expect(paragraph, findsWidgets);
  });

  test('a turn reads as its work, its words, its result and its sources, newest turn first', () {
    final clock = ChatClock();
    final cards = ChatCards(clock);
    final ask = cards.prompt('Correggi la bozza');
    final norms = ChatCards.rich(UiComponents.norms, clock.id('n'), clock.stamp(), text: 'n', data: {'norms': []});
    final doc = ChatCards.rich(UiComponents.documentCard, clock.id('d'), clock.stamp(), text: 'd', data: {'documentId': 'doc'});
    final tool = ChatCards.rich(UiComponents.toolCall, clock.id('t'), clock.stamp(), text: 't', data: {'status': CardStatus.done});
    final failed = ChatCards.rich(UiComponents.toolCall, clock.id('t'), clock.stamp(), text: 't', data: {'status': CardStatus.error});
    final diff = ChatCards.rich(UiComponents.pdfDiff, clock.id('p'), clock.stamp(), text: 'p', data: {ChatProps.workflowDetail: true});
    final words = ChatCards.reply('r', clock.stamp(), 'Ho corretto la bozza.', streaming: false);
    final summary = ChatCards.rich(UiComponents.changeSummary, clock.id('s'), clock.stamp(), text: 's', data: {'documentId': 'doc'});
    final work = ChatCards.progress(clock.id('w'), clock.stamp(), const [], running: false, seconds: 3);
    final next = cards.prompt('Grazie');
    final shown = ConversationPresentation.arrange([next, work, summary, words, diff, failed, tool, doc, norms, ask]);
    expect(shown, [next, norms, summary, words, failed, work, ask],
        reason: 'the operations that went well, the page diff and a document its summary shows are left out');
  });
}
