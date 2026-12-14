import 'chat_cards.dart';
import 'chat_log.dart';
import 'domain/agent_protocol.dart';
import 'presentation/ui_components.dart';

/// The work of one turn, read top to bottom (rfc/114): each step of the assistant's plan (rfc/113) is a row of its
/// own in the turn's flow, added where it starts and ticked off in place; one message, last in the turn, says what is
/// being done now, with the steps observed behind it and the plan's steps not started yet. Each is persisted and
/// replaced whole at each change.
class TurnProgress {
  TurnProgress(this.chat, this._clock, String label)
    : id = _clock.id('progress'),
      at = _clock.stamp() {
    add('initializing', label);
  }

  final ChatLog chat;
  final ChatClock _clock;
  final String id;
  final DateTime at;
  final _steps = <Map<String, dynamic>>[];
  var _plan = <Map<String, String>>[];
  final _rows = <String, _Row>{};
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

  /// The plan as the server sent it last: its text as written, `{NAME}` shown with its value by the card. A step
  /// gets its row once it leaves [PlanStates.pending]; one the new plan no longer has is left unticked.
  void plan(List<({String text, String state})> items) {
    if (_status != CardStatus.running) return;
    _plan = [for (final i in items) {'text': i.text, 'state': i.state}];
    _unfinished({for (final i in items) i.text});
    for (final i in items) {
      _row(i.text, i.state);
    }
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
    _unfinished(const {});
    _publish();
  }

  /// A row still running whose step is not in `kept` did not finish: it stops turning and is left unticked, as the
  /// saved chat restores it (chat_archive.dart).
  void _unfinished(Set<String> kept) {
    for (final MapEntry(key: text, value: row) in [..._rows.entries]) {
      if (row.state == PlanStates.running && !kept.contains(text)) _row(text, PlanStates.pending);
    }
  }

  void _row(String text, String state) {
    final row = _rows[text];
    if (row == null ? state == PlanStates.pending : row.state == state) return;
    final r = row ?? (_rows[text] = _Row(_clock.id('step'), _clock.stamp()));
    if (state == PlanStates.running) r.started ??= DateTime.now();
    r.state = state;
    final over = state == PlanStates.done || state == PlanStates.failed;
    final message = ChatCards.planStep(
      r.id,
      r.at,
      text,
      state,
      seconds: over ? DateTime.now().difference(r.started ?? r.at).inSeconds : null,
    );
    row == null ? chat.addMessage(message) : chat.updateMessage(message);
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
      rows: true,
    );
    if (_inserted) {
      chat.updateMessage(message);
    } else {
      chat.addMessage(message);
      _inserted = true;
    }
  }
}

/// A step's row: its message, when it was added and started, how it stands.
class _Row {
  _Row(this.id, this.at);
  final String id;
  final DateTime at;
  DateTime? started;
  var state = PlanStates.pending;
}
