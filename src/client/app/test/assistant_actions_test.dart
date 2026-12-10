import 'dart:ui' show Locale;

import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/features/agent/domain/assistant_actions.dart';
import 'package:daylex/features/agent/domain/document_tools.dart';
import 'package:daylex/l10n/app_localizations.dart';

/// The app as the actions see it: what each one did, in order.
class _Host implements AppActionHost {
  _Host({this.pages = 3, this.onScreen = true});

  final done = <String>[];

  @override
  int pages;

  @override
  bool onScreen;

  @override
  void newDocument() {
    done.add('new');
    pages = 1;
  }

  @override
  void showArea(String area, bool visible) => done.add('$area $visible');

  @override
  void openBrowser(Uri? address) => done.add('browser ${address ?? '-'}');
}

ToolResult _run(_Host host, String name, [Map<String, dynamic> args = const {}]) =>
    runAssistantAction(host, AgentToolCall(id: 'c1', name: name, arguments: args));

void main() {
  test('each action the assistant takes in the app is carried out on its chat', () {
    final host = _Host();
    expect(_run(host, AssistantActions.nuovoDocumento).focusPage, 1);
    expect(_run(host, AssistantActions.mostra, {'area': AssistantActions.areaConversazioni, 'visibile': false}).ok,
        isTrue);
    expect(_run(host, AssistantActions.apriBrowser, {'indirizzo': ' https://www.normattiva.it '}).ok, isTrue);
    expect(_run(host, AssistantActions.apriBrowser).ok, isTrue);
    expect(host.done, ['new', 'conversazioni false', 'browser https://www.normattiva.it', 'browser -']);
  });

  test('a page is shown through the result, within the open document', () {
    final host = _Host();
    expect(_run(host, AssistantActions.vaiAPagina, {'pagina': 2}).focusPage, 2);
    for (final page in [0, 4, '2']) {
      expect(_run(host, AssistantActions.vaiAPagina, {'pagina': page}).ok, isFalse);
    }
    expect(_run(_Host(pages: 0), AssistantActions.vaiAPagina, {'pagina': 1}).summary, 'Nessun documento aperto.');
    expect(host.done, isEmpty);
  });

  test('what the app cannot do safely is refused, and nothing happens', () {
    final host = _Host(onScreen: false);
    for (final (name, args) in [
      (AssistantActions.mostra, {'area': AssistantActions.areaPannello, 'visibile': true}), // another chat on screen
      (AssistantActions.mostra, {'area': 'impostazioni', 'visibile': true}),
      (AssistantActions.mostra, {'area': AssistantActions.areaPannello}),
      (AssistantActions.apriBrowser, {'indirizzo': 'file:///C:/Windows'}),
      (AssistantActions.apriBrowser, {'indirizzo': 'javascript:alert(1)'}),
      ('cancella_tutto', <String, dynamic>{}),
    ]) {
      expect(_run(host, name, args).ok, isFalse, reason: '$name $args');
    }
    expect(host.done, isEmpty);
  });

  test('the card of each action says what the app does, in the lawyer\'s words', () {
    final l = lookupAppLocalizations(const Locale('it'));
    final operationRunning = l.operationRunning;
    for (final name in AssistantActions.all) {
      expect(describeToolCall(l, name, const {'area': 'pannello', 'visibile': true, 'pagina': 2}),
          isNot(operationRunning), reason: name);
    }
    expect(describeToolCall(l, AssistantActions.vaiAPagina, const {'pagina': 2}), 'Vado a pagina 2');
    expect(describeToolCall(l, AssistantActions.mostra, const {'area': 'conversazioni', 'visibile': false}),
        'Nascondo le conversazioni');
  });
}
