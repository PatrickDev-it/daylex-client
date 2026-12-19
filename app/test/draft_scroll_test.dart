import 'package:daylex/ui/chat/components/draft_card.dart';
import 'package:daylex/ui/chat/components/typed_reply.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'test_app.dart';

void main() {
  testWidgets('a long streaming draft never restarts when the fade appears', (tester) async {
    final text = List.generate(60, (i) => 'Riga $i del documento.').join('\n\n');
    await tester.pumpWidget(testApp(Scaffold(body: DraftCard(props: {'text': text}))));
    final reply = find.byType(TypedReply);
    final initial = tester.state(reply);
    final scroller = find.byType(SingleChildScrollView).first;
    var peak = 0.0;
    for (var frame = 0; frame < 100; frame++) {
      await tester.pump(const Duration(milliseconds: 80));
      final height = tester.getSize(scroller).height;
      expect(height, greaterThanOrEqualTo(peak), reason: 'frame $frame');
      expect(tester.state(reply), same(initial));
      peak = height;
    }
    expect(peak, DraftCard.height);
    expect(find.textContaining('Riga 59', findRichText: true), findsWidgets);
  });
}
