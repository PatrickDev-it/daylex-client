import 'dart:async';

import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart' hide AgentRequest;

import 'chat_cards.dart';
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

  final ChatMessagesController _chat;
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
      _chat.stopStreamingMessage(id);
      _onClosed(_text.toString());
    }
    _id = null;
    _text.clear();
  }
}

/// The document the model is writing, streamed into the chat (rfc/114): one card, rewritten as each piece arrives,
/// pinned where the writing started. The tool call that follows settles it: the call that applies it leaves the
/// rest to its own card, any other or the end of the turn leaves one line, «Bozza non applicata». A settled card
/// keeps no text: the document is in the editor, and the chat stays light.
class LiveDraft {
  LiveDraft(this._chat, this._clock);

  final ChatMessagesController _chat;
  final ChatClock _clock;
  final _text = StringBuffer();
  String? _id;
  DateTime? _at;
  var _name = '';

  void add(AgentDraftEvent event) {
    if (event.reset) _text.clear();
    _text.write(event.text);
    _name = event.name;
    final isNew = _id == null;
    final id = _id ??= _clock.id('d');
    final at = _at = isNew ? _clock.stamp() : _at!;
    final message = ChatCards.draft(id, at, _name, _text.toString(), CardStatus.running);
    isNew ? _chat.addMessage(message) : _chat.updateMessage(message);
  }

  /// The call [name] came, or the turn ended (null): the draft is applied only by a call of its own name.
  void settle(String? name) {
    if (_id case final id?) {
      final status = name == _name ? CardStatus.done : CardStatus.rejected;
      _chat.updateMessage(ChatCards.draft(id, _at!, _name, '', status));
    }
    _id = null;
    _text.clear();
  }
}
