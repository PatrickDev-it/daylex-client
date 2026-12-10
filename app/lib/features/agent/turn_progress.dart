import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart'
    show ChatMessagesController;

import 'chat_cards.dart';
import 'domain/agent_protocol.dart';
import 'presentation/ui_components.dart';

/// The work of one turn, persisted as one message replaced whole at each change: the steps observed, and the
/// assistant's plan (rfc/113) as the to-do list its calls tick off.
class TurnProgress {
  TurnProgress(this.chat, ChatClock clock, String label)
    : id = clock.id('progress'),
      at = clock.stamp() {
    add('initializing', label);
  }

  final ChatMessagesController chat;
  final String id;
  final DateTime at;
  final _steps = <Map<String, dynamic>>[];
  var _plan = <Map<String, String>>[];
  var _now = '';
  var _inserted = false;
  var _status = CardStatus.running;

  void observe(AgentStatusEvent event) {
    if (event.quiet) return;
    add(event.kind, event.label, event.detail);
  }

  void add(String kind, String label, [String detail = '']) {
    if (_status != CardStatus.running || label.trim().isEmpty) return;
    final step = {
      'kind': kind,
      'label': label,
      'detail': detail,
      'at': _seconds,
    };
    if (_steps.isNotEmpty &&
        _steps.last['kind'] == kind &&
        _steps.last['label'] == label) {
      step['at'] = _steps.last['at']!;
      _steps[_steps.length - 1] = step;
    } else {
      _steps.add(step);
    }
    _publish();
  }

  /// The plan as the server sent it last: its text as written, `{NAME}` shown with its value by the card.
  void plan(List<({String text, String state})> items) {
    if (_status != CardStatus.running) return;
    _plan = [for (final i in items) {'text': i.text, 'state': i.state}];
    _publish();
  }

  /// What is being done at this moment ("Esamino la richiesta"), which is not a step of its own.
  void now(String label) {
    if (_status != CardStatus.running || label == _now) return;
    _now = label;
    _publish();
  }

  int get _seconds => DateTime.now().difference(at).inSeconds.clamp(0, 86400);

  /// The turn is over: a step of the plan still running did not finish.
  void finish(String status) {
    if (_status != CardStatus.running) return;
    _status = status;
    _plan = [
      for (final i in _plan)
        i['state'] == PlanStates.running ? {...i, 'state': PlanStates.pending} : i,
    ];
    _publish();
  }

  void _publish() {
    final message = ChatCards.progress(
      id,
      at,
      _steps,
      plan: _plan,
      now: _now,
      running: _status == CardStatus.running,
      seconds: _seconds,
      status: _status,
    );
    if (_inserted) {
      chat.updateMessage(message);
    } else {
      chat.addMessage(message);
      _inserted = true;
    }
  }
}
