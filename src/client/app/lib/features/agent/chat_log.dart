import 'dart:collection';

import 'package:flutter/foundation.dart';
import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart' show ChatMessage;

/// The messages of one chat, newest first: the one place they are written. A message is known by its id
/// ([idOf]), so writing one whose id is there replaces it where it is. A message is kept as it was written: nothing
/// is added to it on the way in, and what is shown and saved is what the app wrote.
class ChatLog extends ChangeNotifier {
  var _messages = <ChatMessage>[];

  /// Newest first.
  List<ChatMessage> get messages => UnmodifiableListView(_messages);

  /// A message's id: the one it was written with, else (a chat saved by an old version) its author and time.
  static String idOf(ChatMessage message) =>
      message.customProperties?['id'] as String? ??
      '${message.user.id}_${message.createdAt.millisecondsSinceEpoch}';

  /// Adds [message] as the newest, or replaces the one with its id.
  void addMessage(ChatMessage message) => updateMessage(message);

  /// Replaces the message with [message]'s id where it is, or adds it as the newest.
  void updateMessage(ChatMessage message) {
    final id = idOf(message);
    final at = _messages.indexWhere((m) => idOf(m) == id); // the newest are written most, and come first
    if (at < 0) {
      _messages.insert(0, message);
    } else {
      _messages[at] = message;
    }
    notifyListeners();
  }

  /// [messages] in place of those there, newest first and each id once (the last written).
  void setMessages(Iterable<ChatMessage> messages) {
    final byId = <String, ChatMessage>{for (final m in messages) idOf(m): m};
    // Two written at the same instant (a chat saved by an old version) keep the order they came in.
    final ordered = byId.values.indexed.toList()
      ..sort((a, b) => switch (b.$2.createdAt.compareTo(a.$2.createdAt)) { 0 => a.$1 - b.$1, final c => c });
    _messages = [for (final (_, m) in ordered) m];
    notifyListeners();
  }

  void clearMessages() {
    _messages = [];
    notifyListeners();
  }
}
