import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart'
    show ChatMessage;

import '../../../l10n/l10n.dart';
import '../chat_cards.dart';
import '../domain/agent_protocol.dart';
import 'ui_components.dart';

/// Where a message of the assistant's sits in its turn, top to bottom.
enum TurnPart {
  /// The one line of the turn's work: its plan and steps.
  activity,

  /// What the assistant says, the questions it asks and what went wrong, as they came.
  words,

  /// What the turn produced: a document, a change, a file, an analysis.
  result,

  /// What the words rest on: norms and sources, closed until opened.
  sources,
}

/// How a chat reads: each turn of the assistant as its work, its words, its result and its sources, whatever
/// order the events came in. Messages stay as they were saved; only what is shown, and where, is decided here.
abstract final class ConversationPresentation {
  static const _sources = {UiComponents.norms, UiComponents.evidence};

  /// [messages] newest first, as the chat controller keeps them, to show newest first: per turn the
  /// [TurnPart]s in order, the operations that went well and the pages behind a change left to its summary
  /// and to Review.
  static List<ChatMessage> arrange(List<ChatMessage> messages) {
    final ordered = [...messages]..sort((a, b) => a.createdAt.compareTo(b.createdAt));
    final out = <ChatMessage>[];
    var turn = <ChatMessage>[];
    void close() {
      out.addAll(_turn(turn));
      turn = [];
    }

    for (final m in ordered) {
      if (m.user.id == lawyer.id) {
        close();
        out.add(m);
      } else {
        turn.add(m);
      }
    }
    close();
    return out.reversed.toList();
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
    return [for (final p in TurnPart.values) ...parts[p]!];
  }

  static TurnPart partOf(ChatMessage message) => switch (_kind(message)) {
    null || UiComponents.toolCall || UiComponents.approval => TurnPart.words,
    UiComponents.progress => TurnPart.activity,
    final kind when _sources.contains(kind) => TurnPart.sources,
    _ => TurnPart.result,
  };

  static bool _shown(ChatMessage message, Set<Object?> summarized) {
    final data = _data(message);
    return switch (_kind(message)) {
      UiComponents.progress => data['operational'] == true,
      // An operation shows in the turn's activity; only one that failed, or whose outcome is unknown, is said.
      UiComponents.toolCall => data['status'] == CardStatus.error || data['status'] == CardStatus.interrupted,
      // A document the turn then changed is shown by its change summary.
      UiComponents.documentCard => !summarized.contains(data['documentId']),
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
