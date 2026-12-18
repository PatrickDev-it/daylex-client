import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/ui/chat/components/card_expansion.dart';
import 'package:daylex/ui/chat/transcript_scroll.dart';

import 'test_app.dart';

/// The chat's scrolling: it opens on its end and follows what is added there in the same frame; scrolled away, what
/// the reader looks at never moves; back at the end, it follows again. A chat shorter than its view does not scroll.
void main() {
  const row = 100.0;
  const view = Size(400, 400);

  /// A chat of [history] rows at opening and [live] rows after it, laid out as the chat view lays it out.
  Widget chat(TranscriptScroll scroll, {required int history, required int live}) {
    const center = ValueKey('live');
    Widget rows(int n, String prefix) => SliverList(
      delegate: SliverChildBuilderDelegate(
        (context, i) => SizedBox(height: row, child: Text('$prefix$i')),
        childCount: n,
      ),
    );
    return MaterialApp(
      home: NotificationListener<ScrollNotification>(
        onNotification: scroll.observe,
        child: CustomScrollView(
          controller: scroll,
          center: center,
          anchor: 1,
          slivers: [
            SliverPadding(key: scroll.history, padding: EdgeInsets.zero, sliver: rows(history, 'h')),
            SliverPadding(key: center, padding: EdgeInsets.zero, sliver: rows(live, 'l')),
          ],
        ),
      ),
    );
  }

  Future<TranscriptScroll> open(WidgetTester tester, {required int history, int live = 1}) async {
    await tester.binding.setSurfaceSize(view);
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final scroll = TranscriptScroll();
    addTearDown(scroll.dispose);
    await tester.pumpWidget(chat(scroll, history: history, live: live));
    return scroll;
  }

  testWidgets('it opens on its end, and follows what is added there in the very frame that shows it', (tester) async {
    final scroll = await open(tester, history: 20);
    expect(scroll.position.pixels, scroll.position.maxScrollExtent);
    expect(find.text('l0'), findsOneWidget);

    await tester.pumpWidget(chat(scroll, history: 20, live: 6));
    expect(scroll.position.pixels, scroll.position.maxScrollExtent);
    expect(find.text('l5'), findsOneWidget);
    expect(scroll.following.value, isTrue);
  });

  testWidgets('scrolled away, what the reader looks at does not move; back at the end it follows again', (
    tester,
  ) async {
    final scroll = await open(tester, history: 20);
    await tester.drag(find.byType(CustomScrollView), const Offset(0, 600));
    await tester.pumpAndSettle();
    expect(scroll.following.value, isFalse);
    final reading = scroll.position.pixels;

    await tester.pumpWidget(chat(scroll, history: 20, live: 6));
    expect(scroll.position.pixels, reading);

    scroll.toEnd();
    await tester.pump();
    expect(scroll.following.value, isTrue);
    expect(scroll.position.pixels, scroll.position.maxScrollExtent);
    await tester.pumpWidget(chat(scroll, history: 20, live: 7));
    expect(find.text('l6'), findsOneWidget);
  });

  testWidgets('a small deliberate scroll away is kept when a row grows', (tester) async {
    final scroll = await open(tester, history: 20);
    final reading = scroll.position.pixels - 20;
    scroll.jumpTo(reading);
    await tester.pumpWidget(chat(scroll, history: 20, live: 2));
    expect(scroll.position.pixels, reading);
  });

  testWidgets('a chat shorter than its view sits at the bottom and does not scroll', (tester) async {
    final scroll = await open(tester, history: 1);
    expect(scroll.position.minScrollExtent, scroll.position.maxScrollExtent);
    final last = find.ancestor(of: find.text('l0'), matching: find.byType(SizedBox)).first;
    expect(tester.getBottomLeft(last).dy, view.height);
  });

  testWidgets('a row the user opened is still open when the chat scrolls it away and back; one left alone is let go', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(view);
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      testApp(
        Scaffold(
          body: ListView.builder(
            itemCount: 60,
            itemBuilder: (context, i) => switch (i) {
              0 => const CardExpansion(title: Text('Aperta'), children: [Text('Dettaglio')]),
              1 => const CardExpansion(title: Text('Lasciata'), children: [Text('Altro')]),
              _ => SizedBox(height: row, child: Text('r$i')),
            },
          ),
        ),
      ),
    );
    await tester.tap(find.text('Aperta'));
    await tester.pumpAndSettle();
    expect(find.text('Dettaglio'), findsOneWidget);

    await tester.drag(find.byType(ListView), const Offset(0, -3000));
    await tester.pumpAndSettle();
    expect(find.text('Aperta', skipOffstage: false), findsOneWidget, reason: 'kept while away');
    expect(find.text('Lasciata', skipOffstage: false), findsNothing, reason: 'drawn again as it was');

    await tester.drag(find.byType(ListView), const Offset(0, 3000));
    await tester.pumpAndSettle();
    expect(find.text('Dettaglio'), findsOneWidget);
    expect(find.text('Altro'), findsNothing);
  });
}
