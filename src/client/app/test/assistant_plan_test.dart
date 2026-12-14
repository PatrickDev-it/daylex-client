import 'package:flutter/material.dart';
import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart'
    hide AgentRequest;
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/agent/chat_cards.dart';
import 'package:daylex/features/agent/chat_log.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/features/agent/history.dart';
import 'package:daylex/features/agent/presentation/ui_components.dart';
import 'package:daylex/features/agent/turn_progress.dart';
import 'package:daylex/features/agent/turn_sources.dart';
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
      ChatCards.reply('a1', cards.clock.stamp(), 'Ho letto le fatture.', streaming: false),
    ]);
    expect([for (final t in turns) (t.role, t.text)], [
      ('user', 'Riassumi le fatture.'),
      ('assistant', 'Ho letto le fatture.'),
    ]);
    expect(AttachmentsLine.marker, attachmentsMarker, reason: 'one marker, the one the server takes off');
  });

  Map<dynamic, dynamic> data(ChatMessage m) => m.customProperties?['resultData'] as Map;
  String? kind(ChatMessage m) => m.customProperties?['resultKind'] as String?;

  test('each step of the plan is a row of its own once it starts; a step left running is not done', () {
    final chat = ChatLog();
    addTearDown(chat.dispose);
    final progress = TurnProgress(chat, ChatClock(), 'Avvio della richiesta')
      ..plan([(text: 'Leggo {DOC_1}', state: PlanStates.pending), (text: 'Scrivo la diffida', state: PlanStates.pending)]);
    expect(chat.messages.map(kind), [UiComponents.progress], reason: 'a step not started has no row yet');
    progress
      ..plan([(text: 'Leggo {DOC_1}', state: PlanStates.running), (text: 'Scrivo la diffida', state: PlanStates.pending)])
      ..plan([(text: 'Leggo {DOC_1}', state: PlanStates.done), (text: 'Scrivo la diffida', state: PlanStates.running)])
      ..finish(CardStatus.done)
      ..plan([(text: 'Tardi', state: PlanStates.running)]);
    final line = chat.messages.singleWhere((m) => kind(m) == UiComponents.progress);
    expect(data(line)['rows'], isTrue);
    expect(data(line)['plan'], [
      {'text': 'Leggo {DOC_1}', 'state': PlanStates.done},
      {'text': 'Scrivo la diffida', 'state': PlanStates.pending},
    ], reason: 'the text as written: the card shows the values; nothing changes once the turn is over');
    final rows = chat.messages.where((m) => kind(m) == UiComponents.planStep).toList()
      ..sort((a, b) => a.createdAt.compareTo(b.createdAt));
    expect([for (final r in rows) (data(r)['text'], data(r)['state'])], [
      ('Leggo {DOC_1}', PlanStates.done),
      ('Scrivo la diffida', PlanStates.pending),
    ]);
    expect(data(rows.first)['seconds'], isA<int>(), reason: 'a step over says how long it took');
    expect(data(rows.last).containsKey('seconds'), isFalse);
    expect(rows.first.createdAt.isAfter(line.createdAt), isTrue, reason: 'a row sits where its step started');
  });

  test('a step a new plan drops stops turning at once, and none is left turning once the turn is over', () {
    final chat = ChatLog();
    addTearDown(chat.dispose);
    String? state(String text) => chat.messages
        .where((m) => kind(m) == UiComponents.planStep && data(m)['text'] == text)
        .map((m) => data(m)['state'] as String)
        .singleOrNull;
    final progress = TurnProgress(chat, ChatClock(), 'Avvio della richiesta')
      ..plan([(text: 'Leggo {DOC_1}', state: PlanStates.done), (text: 'Scrivo la diffida', state: PlanStates.running)])
      ..plan([(text: 'Leggo {DOC_1}', state: PlanStates.done), (text: 'Scrivo il ricorso', state: PlanStates.running)]);
    expect(state('Scrivo la diffida'), PlanStates.pending, reason: 'replaced by a new plan, it did not finish');
    expect(state('Leggo {DOC_1}'), PlanStates.done, reason: 'a step done stays done');
    progress
      ..plan([(text: 'Leggo {DOC_1}', state: PlanStates.done)])
      ..finish(CardStatus.error);
    expect(state('Scrivo il ricorso'), PlanStates.pending);
    expect(chat.messages.where((m) => kind(m) == UiComponents.planStep && data(m)['state'] == PlanStates.running),
        isEmpty);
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

  testWidgets('with rows, the line says what is being done now and lists only the steps not started', (tester) async {
    await tester.pumpWidget(progress({
      'steps': [
        {'label': 'Avvio della richiesta', 'at': 0},
      ],
      'plan': [...plan.take(2), {'text': 'Controllo {DOC_1}', 'state': PlanStates.pending}],
      'now': 'Consulto le fonti',
      'running': true,
      'rows': true,
      'startedAt': DateTime.now().toIso8601String(),
    }));
    expect(find.text('Consulto le fonti'), findsOneWidget);
    expect(find.text('Poi'), findsOneWidget);
    expect(find.text('Controllo fattura_rossi.pdf'), findsOneWidget);
    expect(find.text('Scrivo la diffida'), findsNothing, reason: 'a step under way has its own row in the turn');
    expect(find.text('Leggo fattura_rossi.pdf'), findsNothing);
  });

  testWidgets('a step\'s row shows its values and, once over, how long it took', (tester) async {
    await tester.pumpWidget(testApp(Scaffold(
      body: ChatValues(
        values: const {'DOC_1': 'fattura_rossi.pdf'},
        child: const PlanStepCard(props: {'text': 'Leggo {DOC_1}', 'state': PlanStates.done, 'seconds': 75}),
      ),
    )));
    expect(find.text('Leggo fattura_rossi.pdf'), findsOneWidget);
    expect(find.textContaining('1 min'), findsOneWidget);
  });

  test('a short value is marked for the chat, a passage is put in as written', () {
    final values = {'IMPORTO_1': '18.450 €', 'NOME_1': 'Rossi_*srl*', 'TESTO_1': 'Riga uno\nRiga due'};
    expect(markedValues('Totale {IMPORTO_1} a {NOME_1}.', values), r'Totale ==18.450 €== a ==Rossi\_\*srl\*==.');
    expect(markedValues('{TESTO_1}', values), 'Riga uno\nRiga due');
    expect(markedValues('{ALTRO_1}', values), '{ALTRO_1}');
    expect(withValues('Totale {IMPORTO_1}', values), 'Totale 18.450 €', reason: 'what is copied is plain');
    expect(withoutOpenVariable('Totale {IMPO'), 'Totale ', reason: 'a name still being written is not shown');
    expect(withoutOpenVariable('Totale {IMPORTO_1}'), 'Totale {IMPORTO_1}');
    expect(withoutOpenVariable('Totale {'), 'Totale ');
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

  test('a turn reads top to bottom as it came, its sources once over and its line last, oldest turn first', () {
    final clock = ChatClock();
    final cards = ChatCards(clock);
    final ask = cards.prompt('Correggi la bozza');
    final work = ChatCards.progress(clock.id('w'), clock.stamp(), const [], running: false, seconds: 3, rows: true);
    final norms = ChatCards.rich(UiComponents.norms, clock.id('n'), clock.stamp(), text: 'n', data: {'norms': []});
    final step = ChatCards.planStep(clock.id('s'), clock.stamp(), 'Correggo la bozza', PlanStates.done, seconds: 2);
    final applied = ChatCards.draft(clock.id('d'), clock.stamp(), 'create_document', '', CardStatus.done);
    final doc = ChatCards.rich(UiComponents.documentCard, clock.id('d'), clock.stamp(), text: 'd', data: {'documentId': 'doc'});
    final tool = ChatCards.rich(UiComponents.toolCall, clock.id('t'), clock.stamp(), text: 't', data: {'status': CardStatus.done});
    final failed = ChatCards.rich(UiComponents.toolCall, clock.id('t'), clock.stamp(), text: 't', data: {'status': CardStatus.error});
    final dropped = ChatCards.draft(clock.id('d'), clock.stamp(), 'update_page', '', CardStatus.rejected);
    final diff = ChatCards.rich(UiComponents.pdfDiff, clock.id('p'), clock.stamp(), text: 'p', data: {ChatProps.workflowDetail: true});
    final words = ChatCards.reply('r', clock.stamp(), 'Ho corretto la bozza.', streaming: false);
    final summary = ChatCards.rich(UiComponents.changeSummary, clock.id('s'), clock.stamp(), text: 's', data: {'documentId': 'doc'});
    final next = cards.prompt('Grazie');
    final all = [next, summary, words, diff, dropped, failed, tool, doc, applied, step, norms, work, ask];
    expect(ConversationPresentation.turns(all), [
      [ask, step, failed, dropped, words, summary, norms, work],
      [next],
    ], reason: 'the operations that went well, the page diff, an applied draft and a document its summary shows are '
        'left out');
    final running = ChatCards.progress(work.customProperties!['id'] as String, work.createdAt, const [],
        running: true, seconds: 3, rows: true);
    expect(ConversationPresentation.turns([...all]..[all.indexOf(work)] = running).first.reversed.take(2),
        [running, summary],
        reason: 'while the turn runs its newest piece sits right above its line, the sources come once it is over');
  });

  test('the norms and the sources of a turn are one card of each, each source and norm once', () {
    final evidence = TurnSources.merged(UiComponents.evidence, {
      'claims': [{'claim': 'A', 'source_ids': ['s1']}],
      'pack': {'sources': [{'source_id': 's1'}], 'citations': [{'id': 'c1', 'source_id': 's1'}]},
    }, {
      'claims': [{'claim': 'A', 'source_ids': ['s1']}, {'claim': 'B', 'source_ids': ['s2']}],
      'pack': {'sources': [{'source_id': 's1'}, {'source_id': 's2'}], 'citations': [{'id': 'c2', 'source_id': 's2'}]},
    });
    expect([for (final c in evidence['claims'] as List) (c as Map)['claim']], ['A', 'B']);
    expect([for (final s in (evidence['pack'] as Map)['sources'] as List) (s as Map)['source_id']], ['s1', 's2']);
    expect([for (final c in (evidence['pack'] as Map)['citations'] as List) (c as Map)['id']], ['c1', 'c2']);
    final norms = TurnSources.merged(UiComponents.norms, {
      'title': 'Norme utilizzate', 'norms': [{'ref': 'art. 1218 c.c.'}], 'discarded': [{'ref': 'art. 1223 c.c.'}],
      'digest': 'art. 1218 c.c.',
    }, {
      'title': 'Altre', 'norms': [{'ref': 'art. 1223 c.c.'}, {'ref': 'art. 1218 c.c.'}], 'discarded': [],
      'digest': 'art. 1223 c.c.',
    });
    expect(norms['title'], 'Norme utilizzate');
    expect([for (final n in norms['norms'] as List) (n as Map)['ref']], ['art. 1218 c.c.', 'art. 1223 c.c.']);
    expect(norms['discarded'], isEmpty, reason: 'a norm one task set aside and another relied on is relied on');
    expect(norms['digest'], 'art. 1218 c.c.\n\nart. 1223 c.c.');
  });
}
