import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart' hide AgentRequest;

import 'chat_cards.dart';
import 'domain/agent_protocol.dart';

/// The conversation so far, oldest first, as the server reads it.
///
/// The chat controller keeps its messages newest first. One agent reply
/// is often several messages (text, cards, more text): its texts become one
/// turn. Cards that carry a `digest` (norms, case analysis) add it as a card
/// turn of its own: the 9B reads it, so a follow-up ("sviluppa la strategia
/// S2") knows what the card showed; Claude never does (rfc/113). A prompt
/// goes back as the lawyer wrote it, without the line naming its files.
List<AgentTurn> conversationOf(Iterable<ChatMessage> messages) {
  final ordered = [...messages]..sort((a, b) => a.createdAt.compareTo(b.createdAt));
  final turns = <AgentTurn>[];
  void add(String role, String text, {bool card = false}) {
    if (text.trim().isEmpty) return;
    final last = turns.isEmpty ? null : turns.last;
    if (last != null && last.role == role && role == 'assistant' && last.card == card) {
      turns.last = AgentTurn(role: role, text: '${last.text}\n\n$text', card: card);
    } else {
      turns.add(AgentTurn(role: role, text: text, card: card));
    }
  }

  for (final m in ordered) {
    if (m.hasError) continue;
    if (m.customProperties?['resultKind'] == null) {
      final user = m.user.id == lawyer.id;
      add(user ? 'user' : 'assistant', user ? AttachmentsLine.promptOf(m.text) : m.text);
    } else if ((m.customProperties?['resultData'] as Map?)?['digest'] case final String digest) {
      add('assistant', digest, card: true);
    }
  }
  return turns;
}

/// The most recent turns the server takes: a long chat's oldest ones go (the server trims further to fit).
List<AgentTurn> recentConversation(Iterable<ChatMessage> messages) {
  final turns = conversationOf(messages);
  return turns.length <= maxHistoryTurns ? turns : turns.sublist(turns.length - maxHistoryTurns);
}
