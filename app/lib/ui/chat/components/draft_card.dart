import 'package:flutter/material.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../../../core/theme/app_theme.dart';
import '../../../features/agent/presentation/ui_components.dart';
import '../../../l10n/l10n.dart';
import 'card_chrome.dart';
import 'card_props.dart';
import 'typed_reply.dart';

/// The document the model is writing, as it writes it (rfc/114): a card that types itself out, held to its last
/// line, under a header that says what is being written. A draft that no call applied is one quiet line; one a
/// call applied is not shown at all, the call's own card takes its place.
class DraftCard extends StatelessWidget {
  const DraftCard({super.key, required this.props});
  final Map<String, dynamic> props;

  /// The most of the draft in view; what is above it scrolls.
  static const height = 320.0;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    final tokens = AppTokens.of(context);
    if (propStr(props['status'], CardStatus.running) != CardStatus.running) {
      return Padding(
        padding: const EdgeInsets.fromLTRB(10, 2, 8, 2),
        child: Row(
          children: [
            Icon(LucideIcons.fileX, size: 14, color: tokens.textFaint),
            const SizedBox(width: 10),
            Text(
              l.draftDropped,
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: tokens.textFaint),
            ),
          ],
        ),
      );
    }
    return CardWidth(
      maxWidth: CardWidth.wide,
      child: ComponentFrame(
        icon: LucideIcons.penLine,
        title: propStr(props['name']) == 'create_document' ? l.draftWriting : l.draftEditing,
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: 4),
            child: SizedBox.square(
              dimension: 12,
              child: CircularProgressIndicator(
                strokeWidth: 1.6,
                color: Theme.of(context).colorScheme.primary,
              ),
            ),
          ),
        ],
        child: _Pinned(propStr(props['text'])),
      ),
    );
  }
}

/// [text] typed out, its newest line always in view: the start scrolls away under a fade once it is taller than
/// [DraftCard.height].
class _Pinned extends StatefulWidget {
  const _Pinned(this.text);
  final String text;

  @override
  State<_Pinned> createState() => _PinnedState();
}

class _PinnedState extends State<_Pinned> {
  var _overflows = false;

  @override
  Widget build(BuildContext context) {
    final view = NotificationListener<ScrollMetricsNotification>(
      onNotification: (n) {
        if (n.depth != 0 || n.metrics.axis != Axis.vertical) return false;
        final overflows = n.metrics.maxScrollExtent > 0;
        if (overflows != _overflows) setState(() => _overflows = overflows);
        return false;
      },
      child: SingleChildScrollView(
        reverse: true, // grows from its last line, which stays in view
        child: TypedReply(widget.text, streaming: true),
      ),
    );
    return ConstrainedBox(
      constraints: const BoxConstraints(maxHeight: DraftCard.height),
      // Inserting a wrapper at overflow would remount TypedReply, restarting the
      // animation and shrinking the draft until it overflows again.
      child: ShaderMask(
        blendMode: _overflows ? BlendMode.dstIn : BlendMode.dst,
        shaderCallback: (bounds) => const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Colors.transparent, Colors.black],
          stops: [0, 0.18],
        ).createShader(bounds),
        child: view,
      ),
    );
  }
}
