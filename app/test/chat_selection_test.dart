import 'dart:ui' show PointerDeviceKind;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/agent/agent_controller.dart';
import 'package:daylex/features/agent/chat_cards.dart';
import 'package:daylex/features/workspace/workspace_state.dart';
import 'package:daylex/ui/chat/chat_view.dart';
import 'package:daylex/ui/chat/transcript_scroll.dart';

import 'test_app.dart';

void main() {
  for (final prefix in ['Compilo il modulo', 'Completa i campi']) {
    testWidgets('click and selection preserve the reading position for $prefix', (tester) async {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      final workspace = container.read(workspaceProvider.notifier);
      final thread = workspace.createThread(projectId: workspace.createProject('Demo').id, title: 'Revisione');
      final chat = container.read(agentProvider.notifier).chatFor(thread.id);
      final cards = ChatCards(ChatClock());
      for (int i = 0; i < 16; i++) {
        chat.addMessage(cards.prompt('Completa i campi del modulo $i con dati di esempio.'));
        chat.addMessage(
          cards.note(
            'Compilo il modulo $i con **dati di prova** coerenti e realistici. Scelgo un unico caso e completo ogni sezione di conseguenza.\n\nUso solo dati di fantasia. Lavoro direttamente sul documento aperto.',
          ),
        );
      }

      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: testApp(Scaffold(body: ChatView(thread: thread))),
        ),
      );
      await tester.pumpAndSettle();
      final scroll = tester
          .widgetList<CustomScrollView>(find.byType(CustomScrollView))
          .map((w) => w.controller)
          .whereType<TranscriptScroll>()
          .single;
      scroll.jumpTo(-900);
      await tester.pumpAndSettle();
      final text = find
          .byWidgetPredicate((w) => w is RichText && w.text.toPlainText().startsWith(prefix))
          .hitTestable()
          .first;
      final paragraph = tester.renderObject<RenderParagraph>(text);
      final point = tester.getTopLeft(text) + const Offset(12, 10);
      final y = scroll.offset;
      final offsets = <double>[];
      scroll.addListener(() => offsets.add(scroll.offset));
      final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
      await mouse.addPointer(location: point);
      addTearDown(mouse.removePointer);
      await mouse.down(point);
      await mouse.up();
      await tester.pumpAndSettle();
      expect(scroll.offset, y, reason: 'click');
      await tester.pump(const Duration(seconds: 1));
      await mouse.down(point);
      await mouse.moveBy(const Offset(72, 0));
      await tester.pumpAndSettle();
      expect(scroll.offset, y, reason: 'drag');
      chat.addMessage(cards.note('Un aggiornamento in arrivo durante la selezione.'));
      await tester.pumpAndSettle();
      await mouse.up();
      await tester.pumpAndSettle();
      expect(scroll.offset, y, reason: 'release');
      expect(paragraph.selections.any((range) => !range.isCollapsed), isTrue);
      expect(offsets, everyElement(y));
      scroll.toEnd();
      await tester.pumpAndSettle();
      expect(scroll.offset, scroll.position.maxScrollExtent);
    });
  }
}
