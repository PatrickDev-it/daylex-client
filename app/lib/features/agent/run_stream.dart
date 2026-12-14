import 'dart:async';

import 'chat_cards.dart';
import 'chat_log.dart';
import 'domain/agent_protocol.dart';
import 'presentation/ui_components.dart';

/// The events of one run, handled one at a time and in order: a tool call is awaited before the next event is
/// read. Once [stop]ped nothing more is handled, an error included. A handler that throws ends the run the
/// same way a broken stream does: its error goes to `onError` and nothing after it is handled.
class RunStream {
  RunStream(Stream<AgentEvent> events, {required Future<void> Function(AgentEvent) onEvent,
      required void Function(Object error) onError}) {
    _subscription = events.listen(
      (event) => _queue = _queue.then((_) async {
        if (!_stopped) await onEvent(event);
      }).catchError((Object e) {
        if (_stopped) return;
        onError(e);
        stop();
      }),
      // With cancelOnError, onDone is not called after an error.
      onError: (Object e) => _queue = _queue.then((_) {
        if (!_stopped) onError(e);
      }).whenComplete(_finish),
      onDone: () => _queue.whenComplete(_finish),
      cancelOnError: true,
    );
  }

  late final StreamSubscription<AgentEvent> _subscription;
  var _queue = Future<void>.value();
  final _done = Completer<void>();
  var _stopped = false;

  /// Completes when the run ends, fails or is stopped.
  Future<void> get done => _done.future;

  bool get stopped => _stopped;

  void stop() {
    _stopped = true;
    unawaited(_subscription.cancel());
    _finish();
  }

  void _finish() {
    if (!_done.isCompleted) _done.complete();
  }
}

/// The agent's reply streamed into the chat: one message, rewritten as each piece arrives, closed when something
/// else (a tool call, a card, the end) comes in between. [onClosed] gets the whole text of each reply.
class StreamedReply {
  StreamedReply(this._chat, this._clock, this._onClosed);

  final ChatLog _chat;
  final ChatClock _clock;
  final void Function(String text) _onClosed;
  final _text = StringBuffer();
  String? _id;
  DateTime? _at;

  void add(String piece) {
    _text.write(piece);
    final isNew = _id == null;
    final id = _id ??= _clock.id('a');
    final at = _at = isNew ? _clock.stamp() : _at!;
    final message = ChatCards.reply(id, at, _text.toString(), streaming: true);
    isNew ? _chat.addMessage(message) : _chat.updateMessage(message);
  }

  void close() {
    if (_id case final id?) {
      _chat.updateMessage(ChatCards.reply(id, _at!, _text.toString(), streaming: false));
      _onClosed(_text.toString());
    }
    _id = null;
    _text.clear();
  }
}

/// The documents the model is writing, streamed into the chat (rfc/114): a card for each call of the generation
/// (rfc/117), rewritten as each piece arrives, pinned where its writing started. A tool call applies the first card
/// open under its own name and leaves the rest to its own card; a card no call came for is left, once the turn is
/// over, as one line, «Bozza non applicata». A settled card keeps no text: the document is in the editor, and the
/// chat stays light.
class LiveDraft {
  LiveDraft(this._chat, this._clock);

  final ChatLog _chat;
  final ChatClock _clock;
  final _open = <int, _Draft>{}; // by the call writing it, in the order they started

  void add(AgentDraftEvent event) {
    final open = _open[event.call];
    final draft = open ?? (_open[event.call] = _Draft(_clock.id('d'), _clock.stamp()));
    if (event.reset) draft.text.clear();
    draft
      ..name = event.name
      ..text.write(event.text);
    final message = ChatCards.draft(draft.id, draft.at, draft.name, draft.text.toString(), CardStatus.running);
    open == null ? _chat.addMessage(message) : _chat.updateMessage(message);
  }

  /// The call [name] came: the first draft open under that name is the one it applies.
  void applied(String name) {
    final call = _open.entries.where((e) => e.value.name == name).firstOrNull?.key;
    if (call != null) _close(call, CardStatus.done);
  }

  /// The turn is over: a draft no call came for was not applied.
  void end() {
    for (final call in [..._open.keys]) {
      _close(call, CardStatus.rejected);
    }
  }

  void _close(int call, String status) {
    final draft = _open.remove(call)!;
    _chat.updateMessage(ChatCards.draft(draft.id, draft.at, draft.name, '', status));
  }
}

class _Draft {
  _Draft(this.id, this.at);
  final String id;
  final DateTime at;
  final text = StringBuffer();
  var name = '';
}
