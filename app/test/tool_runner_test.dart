import 'dart:convert';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/agent/approvals.dart';
import 'package:daylex/features/agent/chat_cards.dart';
import 'package:daylex/features/agent/chat_log.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/features/agent/domain/assistant_actions.dart';
import 'package:daylex/features/agent/domain/document_tools.dart';
import 'package:daylex/features/agent/session_state.dart';
import 'package:daylex/features/agent/tool_runner.dart';
import 'package:daylex/features/agent/turn_tracker.dart';
import 'package:daylex/features/document/model/document.dart';
import 'package:daylex/features/document/render/page_images.dart';
import 'package:daylex/l10n/l10n.dart';

import 'agent_test.dart' show FakeHost;
import 'demo_fixture.dart';

class Surface implements ToolSurface {
  @override
  final chat = ChatLog();
  @override
  bool live = true;
  @override
  final l10n = lookupAppLocalizations(const Locale('it'));
  final results = <ToolResult>[];
  final converted = <String>[];
  @override
  Future<String?> convertPdf(String sha) async {
    converted.add(sha);
    return 'copy.pdf';
  }
  @override
  void phase(AgentPhase phase, String activity) {}
  @override
  void log(String kind, String summary, [Object? payload]) {}
  @override
  void show(String kind, Map<String, dynamic> props) {}
  @override
  void reveal(String documentId, int page) {}
  @override
  Future<void> report(AgentToolCall call, ToolResult result) async {
    results.add(result);
  }
}

/// The chat's host as the controller gives it: documents and the assistant's actions in the app.
class ActionHost extends FakeHost implements AppActionHost {
  ActionHost(super.activeDocument);

  @override
  bool onScreen = true;

  @override
  int get pages => activeDocument?.pages.length ?? 0;

  @override
  void newDocument() => openNewDocument(
    PaperDocument.fromJson({
      'metadata': {'title': 'Documento senza titolo'},
      'pages': [
        {'title': 'Pagina 1', 'blocks': <Object>[]},
      ],
    }),
  );

  @override
  void showArea(String area, bool visible) {}

  @override
  void openBrowser(Uri? address) {}
}

ToolRunner _runner(Surface surface, ActionHost host) {
  final clock = ChatClock();
  return ToolRunner(
    surface,
    clock,
    host,
    RunningTurn('t', 'modifica'),
    Approvals('s', surface.chat, clock, (_, _) {}),
    SnapshotStore(),
    host,
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('a replayed Office conversion saves once and leaves the editor alone', () async {
    final surface = Surface();
    addTearDown(surface.chat.dispose);
    final original = buildQ3Proposal();
    final host = ActionHost(original);
    final runner = _runner(surface, host);
    final sha = 'b' * 64;
    final call = AgentToolCall(id: 'copy', name: AssistantActions.convertiPdf, arguments: {'sha': sha});
    await runner.run(call);
    await runner.run(call);
    expect(surface.converted, [sha]);
    expect(surface.results.first.data?['path'], 'copy.pdf');
    expect(host.activeDocument, same(original));
  });

  test('manual edits after admission stop an obsolete mutation', () async {
    final surface = Surface();
    addTearDown(surface.chat.dispose);
    final host = ActionHost(buildQ3Proposal());
    final runner = _runner(surface, host);
    host.activeDocument = host.activeDocument!.copyWith(
      metadata: host.activeDocument!.metadata.copyWith(
        title: 'Titolo modificato manualmente',
      ),
    );
    await runner.run(
      const AgentToolCall(
        id: 'a',
        name: 'insert_block',
        arguments: {
          'page': 1,
          'block': 1,
          'content': {'type': 'paragraph', 'text': 'Testo da non applicare'},
        },
      ),
    );
    expect(surface.results.single.ok, isFalse);
    expect(host.labels, isEmpty);
    expect(
      host.activeDocument!.metadata.title,
      'Titolo modificato manualmente',
    );
  });

  test('a document the assistant opened is the one the turn goes on to change', () async {
    // rfc/113: «apri un documento nuovo e scrivi…» is nuovo_documento, then the 9B's writing on it.
    final surface = Surface();
    addTearDown(surface.chat.dispose);
    final host = ActionHost(buildQ3Proposal());
    final runner = _runner(surface, host);
    await runner.run(const AgentToolCall(id: 'a', name: AssistantActions.nuovoDocumento, arguments: {}));
    await runner.run(
      const AgentToolCall(
        id: 'b',
        name: 'insert_block',
        arguments: {
          'page': 1,
          'block': {'type': 'paragraph', 'text': 'Primo paragrafo'},
        },
      ),
    );
    expect(surface.results.map((r) => r.ok), [true, true]);
    expect(surface.results.first.focusPage, 1);
    expect(jsonEncode(host.activeDocument!.toJson()), contains('Primo paragrafo'));
  });
}
