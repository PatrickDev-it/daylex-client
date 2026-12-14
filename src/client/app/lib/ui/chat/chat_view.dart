import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart' show ChatMessage;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../../core/theme/app_theme.dart';
import '../../features/agent/agent_controller.dart';
import '../../features/agent/chat_cards.dart';
import '../../features/agent/chat_log.dart';
import '../../features/agent/presentation/conversation_presentation.dart';
import '../../features/agent/domain/agent_protocol.dart';
import '../../features/agent/domain/source_reference.dart';
import '../../features/workspace/chat_thread.dart';
import '../../features/workspace/workspace_state.dart';
import '../../l10n/l10n.dart';
import '../shortcuts.dart';
import '../app_actions.dart';
import 'components/agent_markdown.dart';
import 'components/component_registry.dart';
import 'components/chat_values.dart';
import 'components/source_link.dart';
import 'components/typed_reply.dart';
import 'chat_header.dart';
import 'composer.dart';
import 'message_actions.dart';
import 'transcript_scroll.dart';

/// The reading column shared by legal answers and the request composer: it takes the room the window gives,
/// less a margin on each side, from [chatColumnMinWidth] up to [chatColumnMaxWidth] (beyond it a line of
/// prose is too long to read). Below the minimum the window itself is the limit.
double chatColumnWidth(double available) => (available - 2 * chatColumnMargin)
    .clamp(chatColumnMinWidth, chatColumnMaxWidth);

const chatColumnMinWidth = 760.0;
const chatColumnMaxWidth = 1180.0;
const chatColumnMargin = 32.0;

/// Prompts to try on an open document; the first two are also cards on the new-chat screen.
List<String> chatSuggestions(AppLocalizations l) => [
  l.chatSuggestionPolishPage,
  l.chatSuggestionOverview,
  l.chatSuggestionShowPage,
  l.chatSuggestionDeleteLastPage,
  l.chatSuggestionRoi,
];

/// Prompts that create a document, for a chat without one.
List<String> chatCreateSuggestions(AppLocalizations l) => [
  l.chatSuggestionProposal,
  l.chatSuggestionTeamOnePager,
];

/// The agentic conversation of the active chat.
class ChatView extends ConsumerWidget {
  const ChatView({super.key, required this.thread});

  final ChatThread thread;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final agent = ref.read(agentProvider.notifier);
    final chat = agent.chatFor(thread.id);
    final running = ref.watch(
      sessionProvider(thread.id).select((s) => s.isRunning),
    );

    return CallbackShortcuts(
      bindings: {
        if (running)
          AppShortcut.stopAgent.primary: () => agent.cancel(thread.id),
      },
      child: LayoutBuilder(
        builder: (context, constraints) {
          final column = chatColumnWidth(constraints.maxWidth);
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              ChatHeader(thread: thread),
              Expanded(
                child: ListenableBuilder(
                  listenable: chat,
                  builder: (context, _) => chat.messages.isEmpty
                      ? _EmptyThread(thread: thread)
                      : _Transcript(
                          key: ValueKey(thread.id),
                          chat: chat,
                          threadId: thread.id,
                          column: column,
                        ),
                ),
              ),
              Center(
                child: ConstrainedBox(
                  constraints: BoxConstraints(maxWidth: column),
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(20, 4, 20, 18),
                    child: Composer(
                      sessionId: thread.id,
                      documentId: thread.documentId,
                      projectId: thread.projectId,
                      onPickDocument: (id) {
                        if (id == null) return;
                        ref
                            .read(workspaceProvider.notifier)
                            .openTab(PanelTab.preview(id));
                      },
                      onSend: (prompt) => agent.send(thread.id, prompt),
                    ),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}

/// The chat's turns, top to bottom ([TranscriptScroll]): the turns before the last one at opening above the
/// center, laid out upwards, the last one and those after it below, laid out downwards. Each message is found by
/// its id wherever its turn now puts it, so a card keeps its state as the turn grows, and a message that did not
/// change is the same widget and is not built again.
class _Transcript extends ConsumerStatefulWidget {
  const _Transcript({
    super.key,
    required this.chat,
    required this.threadId,
    required this.column,
  });

  final ChatLog chat;
  final String threadId;
  final double column;

  @override
  ConsumerState<_Transcript> createState() => _TranscriptState();
}

class _TranscriptState extends ConsumerState<_Transcript> {
  final _scroll = TranscriptScroll();
  final _live = UniqueKey();

  /// How many turns were above the center at opening: they stay there.
  int? _above;

  /// The widget of each message shown, while the message, the values and the language are the same.
  final _built = <String, (ChatMessage, Widget)>{};
  (Map<String, String>, AppLocalizations)? _builtWith;
  var _historyIndex = const <String, int>{};
  var _liveIndex = const <String, int>{};

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    // A reply names what the tools found as `{NAME}`: the lawyer reads the value, the message keeps the name.
    final values = ref.watch(sessionProvider(widget.threadId).select((s) => s.values));
    final builtWith = (values, context.l10n);
    if (builtWith != _builtWith) {
      _built.clear();
      _builtWith = builtWith;
    }
    final turns = ConversationPresentation.turns(widget.chat.messages);
    final above = _above ??= math.max(0, turns.length - 1);
    final history = [for (final t in turns.take(above)) ...t].reversed.toList(); // upwards: the newest first
    final live = [for (final t in turns.skip(above)) ...t];
    _historyIndex = {for (final (i, m) in history.indexed) ChatLog.idOf(m): i};
    _liveIndex = {for (final (i, m) in live.indexed) ChatLog.idOf(m): i};
    _built.removeWhere((id, _) => !_historyIndex.containsKey(id) && !_liveIndex.containsKey(id));
    Widget item(ChatMessage m) => _item(m, values);

    return LayoutBuilder(
      builder: (context, constraints) {
        final side = math.max(32.0, (constraints.maxWidth - widget.column) / 2 + 16);
        return SourceCitationScope(
          onOpen: (source) => AppActions(ref).showSource(widget.threadId, source),
          child: ChatValues(
            values: values,
            child: Stack(
              fit: StackFit.expand,
              children: [
                NotificationListener<ScrollNotification>(
                  onNotification: _scroll.observe,
                  child: CustomScrollView(
                    controller: _scroll,
                    center: _live,
                    anchor: 1,
                    slivers: [
                      SliverPadding(
                        key: _scroll.history,
                        padding: EdgeInsets.fromLTRB(side, 20, side, 0),
                        sliver: SliverList(
                          delegate: SliverChildBuilderDelegate(
                            (context, i) => item(history[i]),
                            childCount: history.length,
                            findChildIndexCallback: (key) => key is ValueKey<String> ? _historyIndex[key.value] : null,
                          ),
                        ),
                      ),
                      SliverPadding(
                        key: _live,
                        padding: EdgeInsets.fromLTRB(side, 0, side, 20),
                        sliver: SliverList(
                          delegate: SliverChildBuilderDelegate(
                            (context, i) => item(live[i]),
                            childCount: live.length,
                            findChildIndexCallback: (key) => key is ValueKey<String> ? _liveIndex[key.value] : null,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                Positioned(
                  left: 0,
                  right: 0,
                  bottom: 12,
                  child: Center(child: _ToEnd(_scroll)),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  /// [m]'s widget, keyed by its id: the one built before while [m] is the same.
  Widget _item(ChatMessage m, Map<String, String> values) {
    final id = ChatLog.idOf(m);
    if (_built[id] case (final was, final widget) when identical(was, m)) return widget;
    final built = KeyedSubtree(key: ValueKey(id), child: _message(m, values));
    _built[id] = (m, built);
    return built;
  }

  Widget _message(ChatMessage message, Map<String, String> values) {
    if (message.customProperties?['resultKind'] case final String kind) {
      final props = (message.customProperties?['resultData'] as Map?)?.cast<String, dynamic>() ?? const {};
      final card = buildComponent(context, kind, props);
      return card == null
          ? const SizedBox.shrink()
          : Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: card);
    }
    final isUser = message.user.id == AgentController.user.id;
    final streaming = message.customProperties?[ChatProps.streaming] == true;
    return MessageActions(
      // The prompt as written: the attachments line is the app's, not the user's text.
      text: isUser
          ? AttachmentsLine.promptOf(message.text)
          : SourceReference.readable(
              withValues(message.text, values),
              (s) => sourceLabel(context.l10n, s),
            ),
      time: message.createdAt,
      alignEnd: isUser,
      enabled: !streaming && message.text.trim().isNotEmpty,
      child: isUser
          ? _UserMessage(message)
          : _AgentMessage(
              message,
              markedValues(streaming ? withoutOpenVariable(message.text) : message.text, values),
            ),
    );
  }
}

/// Back to the end of the chat, while the reader is away from it.
class _ToEnd extends StatelessWidget {
  const _ToEnd(this.scroll);

  final TranscriptScroll scroll;

  @override
  Widget build(BuildContext context) {
    final tokens = AppTokens.of(context);
    return ValueListenableBuilder(
      valueListenable: scroll.following,
      builder: (context, following, _) => IgnorePointer(
        ignoring: following,
        child: AnimatedOpacity(
          opacity: following ? 0 : 1,
          duration: AppTheme.fast,
          child: IconButton(
            tooltip: context.l10n.chatToEnd,
            onPressed: scroll.toEnd,
            style: IconButton.styleFrom(
              backgroundColor: Theme.of(context).colorScheme.surface,
              side: BorderSide(color: tokens.borderStrong),
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(AppTheme.radiusSm)),
            ),
            icon: Icon(LucideIcons.arrowDown, size: 16, color: tokens.textMuted),
          ),
        ),
      ),
    );
  }
}

/// The user's prompt: a quiet bubble on the right.
class _UserMessage extends StatelessWidget {
  const _UserMessage(this.message);

  final ChatMessage message;

  @override
  Widget build(BuildContext context) {
    final tokens = AppTokens.of(context);
    return LayoutBuilder(
      builder: (context, constraints) => Padding(
        padding: EdgeInsets.fromLTRB(
          constraints.maxWidth < 480 ? 24 : 72,
          20,
          8,
          12,
        ),
        child: Align(
          alignment: Alignment.centerRight,
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            decoration: BoxDecoration(
              color: tokens.hover,
              borderRadius: BorderRadius.circular(AppTheme.radiusXl),
            ),
            child: SelectableText(
              message.text,
              style: AppText.of(context).chat,
            ),
          ),
        ),
      ),
    );
  }
}

/// Agent text: no bubble, full column width, markdown with fences.
class _AgentMessage extends StatelessWidget {
  const _AgentMessage(this.message, this.text);

  final ChatMessage message;

  /// The message as the lawyer reads it, the values of its variables in place and the short ones highlighted.
  final String text;

  @override
  Widget build(BuildContext context) {
    final tokens = AppTokens.of(context);
    if (message.hasError) {
      return Padding(
        padding: const EdgeInsets.fromLTRB(8, 6, 8, 0),
        child: Container(
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(
            color: tokens.danger.withValues(alpha: AppTheme.tintFaint),
            borderRadius: BorderRadius.circular(AppTheme.radius),
            border: Border.all(
              color: tokens.danger.withValues(alpha: AppTheme.tintBorder),
            ),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(LucideIcons.triangleAlert, size: 15, color: tokens.danger),
              const SizedBox(width: 10),
              Expanded(child: AgentMarkdown(text)),
            ],
          ),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.fromLTRB(8, 8, 8, 12),
      child: TypedReply(
        text,
        streaming: message.customProperties?[ChatProps.streaming] == true,
      ),
    );
  }
}

/// A chat with no messages yet.
class _EmptyThread extends ConsumerWidget {
  const _EmptyThread({required this.thread});

  final ChatThread thread;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final tokens = AppTokens.of(context);
    final text = Theme.of(context).textTheme;
    final doc = ref.watch(
      workspaceProvider.select((s) => s.documents[thread.documentId]),
    );
    final agent = ref.read(agentProvider.notifier);
    final l = context.l10n;
    // Scrolls in a short window instead of overflowing at the bottom.
    return Center(
      child: SingleChildScrollView(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 560),
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  doc == null
                      ? l.chatWhatToWrite
                      : l.chatWhatToDoWith(doc.title),
                  style: text.titleLarge,
                ),
                const SizedBox(height: 16),
                for (final s
                    in doc == null
                        ? chatCreateSuggestions(l)
                        : chatSuggestions(l))
                  InkWell(
                    borderRadius: BorderRadius.circular(AppTheme.radius),
                    onTap: () => agent.send(thread.id, s),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 4,
                        vertical: 8,
                      ),
                      child: Row(
                        children: [
                          Icon(
                            LucideIcons.cornerDownRight,
                            size: 14,
                            color: tokens.textFaint,
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Text(
                              s,
                              style: text.bodyMedium?.copyWith(
                                color: tokens.textMuted,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
