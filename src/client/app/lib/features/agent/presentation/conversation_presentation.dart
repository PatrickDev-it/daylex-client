import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart'
    show ChatMessage;

import '../../../l10n/l10n.dart';
import '../chat_cards.dart';
import '../domain/agent_protocol.dart';
import 'ui_components.dart';

/// Where a message of the assistant's sits in its turn, top to bottom (rfc/114).
enum TurnPart {
  /// What the assistant says and does, as it came: its words, its plan's steps, its work, its results.
  flow,

  /// What the words rest on: norms and sources, one card of each, closed until opened.
  sources,

  /// The turn's line: what is being done now while it runs, then «Fatto in …».
  activity,
}

/// How a chat reads: each turn of the assistant top to bottom, as a coding agent's does — every new piece under the
/// last, its sources once over and its live line at the bottom. Messages stay as they were saved; only what is
/// shown, and where, is decided here.
abstract final class ConversationPresentation {
  static const _sources = {UiComponents.norms, UiComponents.evidence};

  /// [messages], in any order, as turns oldest first, each to show top to bottom: its prompt, then the
  /// [TurnPart]s in order, the operations that went well, the drafts a call applied and the pages behind a change
  /// left to their own cards and to Review. What the assistant wrote before any prompt is a turn of its own.
  static List<List<ChatMessage>> turns(List<ChatMessage> messages) {
    final ordered = [...messages]..sort((a, b) => a.createdAt.compareTo(b.createdAt));
    final out = <List<ChatMessage>>[];
    ChatMessage? prompt;
    var turn = <ChatMessage>[];
    void close() {
      final shown = [?prompt, ..._turn(turn)];
      if (shown.isNotEmpty) out.add(shown);
      prompt = null;
      turn = [];
    }

    for (final m in ordered) {
      if (m.user.id == lawyer.id) {
        close();
        prompt = m;
      } else {
        turn.add(m);
      }
    }
    close();
    return out;
  }

  static List<ChatMessage> _turn(List<ChatMessage> messages) {
    final summarized = {
      for (final m in messages)
        if (_kind(m) == UiComponents.changeSummary) _data(m)['documentId'],
    };
    final parts = {for (final p in TurnPart.values) p: <ChatMessage>[]};
    for (final m in messages) {
      if (!_shown(m, summarized)) continue;
      parts[partOf(m)]!.add(m);
    }
    // The sources come once the turn is over: while it runs, the newest piece is always just above its line.
    final running = parts[TurnPart.activity]!.any((m) => _data(m)['running'] == true);
    return [
      for (final p in TurnPart.values)
        if (!(running && p == TurnPart.sources)) ...parts[p]!,
    ];
  }

  static TurnPart partOf(ChatMessage message) => switch (_kind(message)) {
    UiComponents.progress => TurnPart.activity,
    final kind when _sources.contains(kind) => TurnPart.sources,
    _ => TurnPart.flow,
  };

  static bool _shown(ChatMessage message, Set<Object?> summarized) {
    final data = _data(message);
    return switch (_kind(message)) {
      UiComponents.progress => data['operational'] == true,
      // An operation shows in the turn's activity; only one that failed, or whose outcome is unknown, is said.
      UiComponents.toolCall => data['status'] == CardStatus.error || data['status'] == CardStatus.interrupted,
      // A document the turn then changed is shown by its change summary.
      UiComponents.documentCard => !summarized.contains(data['documentId']),
      // A draft its call applied gives way to that call's card.
      UiComponents.draft => data['status'] != CardStatus.done,
      _ => data[ChatProps.workflowDetail] != true,
    };
  }

  static String? _kind(ChatMessage message) => message.customProperties?['resultKind'] as String?;

  static Map<dynamic, dynamic> _data(ChatMessage message) =>
      message.customProperties?['resultData'] as Map? ?? const {};

  static String activity(AppLocalizations l, String kind) =>
      switch (statusActivities[kind]) {
        'reading' => l.agentReadingAttachments,
        'comparing' => l.agentComparingDocuments,
        'sources' => l.agentConsultingSources,
        'drafting' => l.agentDraftingDocument,
        'checking' => l.agentCheckingResult,
        'waiting' => l.agentQueued,
        'warning' => l.agentMaterialWarning,
        _ => l.agentThinking,
      };
}
