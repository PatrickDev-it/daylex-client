import 'dart:convert';

import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart'
    show ChatMessage, ChatMessagesController;

import 'chat_cards.dart';
import 'presentation/ui_components.dart';

/// The norms and the sources of one turn, one card of each (rfc/114): a later evidence audit or norms card of the
/// turn is merged into the first, which is rewritten in place. Source, citation and norm ids are content hashes and
/// references, so a union keeps each once.
class TurnSources {
  TurnSources(this._chat);

  static const kinds = {UiComponents.evidence, UiComponents.norms};

  final ChatMessagesController _chat;
  final _first = <String, ChatMessage>{};

  /// Shows [message], a card of [kind]: whole when it is the turn's first of its kind, else merged into that one.
  void show(String kind, ChatMessage message) {
    final first = _first[kind];
    if (!kinds.contains(kind) || first == null) {
      if (kinds.contains(kind)) _first[kind] = message;
      _chat.addMessage(message);
      return;
    }
    final merged = ChatCards.rich(
      kind,
      first.customProperties!['id'] as String,
      first.createdAt,
      text: kind,
      data: TurnSources.merged(kind, _data(first), _data(message)),
    );
    _first[kind] = merged;
    _chat.updateMessage(merged);
  }

  /// The props of two cards of [kind] as one.
  static Map<String, dynamic> merged(String kind, Map<String, dynamic> a, Map<String, dynamic> b) {
    if (kind == UiComponents.norms) {
      final norms = _union(a['norms'], b['norms'], 'ref');
      final kept = {for (final n in norms) n['ref']};
      return {
        ...a,
        'norms': norms,
        'discarded': [
          for (final d in _union(a['discarded'], b['discarded'], 'ref'))
            if (!kept.contains(d['ref'])) d,
        ],
        'digest': [a['digest'], b['digest']]
            .whereType<String>()
            .where((d) => d.trim().isNotEmpty)
            .join('\n\n'),
      };
    }
    final (packA, packB) = (_map(a['pack']), _map(b['pack']));
    return {
      ...a,
      'claims': _union(a['claims'], b['claims'], null),
      'pack': {
        ...packA,
        'sources': _union(packA['sources'], packB['sources'], 'source_id'),
        'citations': _union(packA['citations'], packB['citations'], 'id'),
      },
    };
  }

  /// The maps of [a] then [b], each once by its [key] (by all of it without one).
  static List<Map<String, dynamic>> _union(Object? a, Object? b, String? key) {
    final seen = <Object?>{};
    return [
      for (final item in [..._maps(a), ..._maps(b)])
        if (seen.add(key == null ? jsonEncode(item) : item[key])) item,
    ];
  }

  static Map<String, dynamic> _data(ChatMessage message) =>
      _map(message.customProperties?['resultData']);

  static Map<String, dynamic> _map(Object? value) =>
      value is Map ? value.cast<String, dynamic>() : <String, dynamic>{};

  static List<Map<String, dynamic>> _maps(Object? value) =>
      value is List ? [for (final v in value) if (v is Map) v.cast<String, dynamic>()] : const [];
}
