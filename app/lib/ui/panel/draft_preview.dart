import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../../core/theme/app_theme.dart';
import '../../features/agent/domain/document_tools.dart';
import '../../features/agent/run_stream.dart';
import '../../l10n/l10n.dart';

/// Keep the reader mounted even when the user explicitly looks at the live draft.
class DraftLayer extends StatefulWidget {
  const DraftLayer({super.key, required this.draft, required this.occupied, required this.child});
  final ValueListenable<DraftFrame?>? draft;
  final bool occupied;
  final Widget child;

  @override
  State<DraftLayer> createState() => _DraftLayerState();
}

class _DraftLayerState extends State<DraftLayer> {
  bool _requested = false;

  @override
  void didUpdateWidget(DraftLayer oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.child.key != oldWidget.child.key || widget.child.runtimeType != oldWidget.child.runtimeType) {
      _requested = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final draft = widget.draft;
    if (draft == null) return widget.child;
    return ValueListenableBuilder<DraftFrame?>(
      valueListenable: draft,
      child: widget.child,
      builder: (context, frame, child) {
        if (frame == null) _requested = false;
        return Stack(fit: StackFit.expand, children: [
          child!,
          if (frame != null)
            if (!widget.occupied || _requested)
              DraftPreview(
                key: ValueKey(frame.call),
                frame: frame,
                onClose: widget.occupied ? () => setState(() => _requested = false) : null,
              )
            else
              Positioned(
                bottom: 12,
                right: 12,
                child: IconButton.filledTonal(
                  tooltip: _label(context, frame),
                  onPressed: () => setState(() => _requested = true),
                  icon: const Icon(LucideIcons.penLine, size: 18),
                ),
              ),
        ]);
      },
    );
  }
}

String _label(BuildContext context, DraftFrame frame) =>
    frame.name == ToolNames.createDocument ? context.l10n.draftWriting : context.l10n.draftEditing;

/// Top-anchored paper. Only a deliberate user action moves the viewport.
class DraftPreview extends StatefulWidget {
  const DraftPreview({super.key, required this.frame, this.onClose});
  final DraftFrame frame;
  final VoidCallback? onClose;

  @override
  State<DraftPreview> createState() => _DraftPreviewState();
}

class _DraftPreviewState extends State<DraftPreview> {
  final _scroll = ScrollController(keepScrollOffset: false);
  final _blocks = <String, Widget>{};

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _blocks.clear();
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  void _toEnd() {
    final end = _scroll.position.maxScrollExtent;
    if (MediaQuery.disableAnimationsOf(context)) {
      _scroll.jumpTo(end);
    } else {
      _scroll.animateTo(end, duration: AppTheme.slow, curve: Curves.easeOutCubic);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tokens = AppTokens.of(context);
    final theme = Theme.of(context);
    final parts = widget.frame.text.split('\n\n');
    final retained = parts.toSet();
    _blocks.removeWhere((key, _) => !retained.contains(key));
    final motion = !MediaQuery.disableAnimationsOf(context);
    return Material(
      color: tokens.canvas,
      child: Column(children: [
        SizedBox(
          height: AppTheme.toolbarHeight,
          child: Row(children: [
            const SizedBox(width: 16),
            Icon(LucideIcons.penLine, size: 16, color: theme.colorScheme.primary),
            const SizedBox(width: 10),
            Expanded(child: Text(_label(context, widget.frame), style: theme.textTheme.titleSmall)),
            IconButton(tooltip: context.l10n.chatToEnd, onPressed: _toEnd, icon: const Icon(LucideIcons.arrowDown, size: 17)),
            if (widget.onClose != null)
              IconButton(tooltip: MaterialLocalizations.of(context).closeButtonTooltip,
                  onPressed: widget.onClose, icon: const Icon(LucideIcons.x, size: 17)),
            const SizedBox(width: 6),
          ]),
        ),
        const Divider(),
        Expanded(
          child: LayoutBuilder(builder: (context, bounds) {
            final inset = bounds.maxWidth < 480 ? 12.0 : 24.0;
            return SingleChildScrollView(
              controller: _scroll,
              padding: EdgeInsets.all(inset),
              child: Center(
                child: Container(
                  constraints: BoxConstraints(maxWidth: 760, minHeight: (bounds.maxHeight - 2 * inset).clamp(0, double.infinity)),
                  width: double.infinity,
                  padding: EdgeInsets.symmetric(horizontal: inset * 2, vertical: 36),
                  decoration: BoxDecoration(
                    color: theme.brightness == Brightness.dark ? tokens.panel : theme.colorScheme.surface,
                    border: Border.all(color: tokens.border),
                  ),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    for (final part in parts)
                      TweenAnimationBuilder<double>(
                        tween: Tween(begin: motion ? .65 : 1, end: 1),
                        duration: motion ? AppTheme.normal : Duration.zero,
                        curve: Curves.easeOutCubic,
                        builder: (_, opacity, child) => Opacity(opacity: opacity, child: child),
                        child: _blocks.putIfAbsent(part, () => Padding(
                          padding: const EdgeInsets.only(bottom: 14),
                          child: MarkdownBody(
                            data: part,
                            styleSheet: MarkdownStyleSheet.fromTheme(theme).copyWith(
                              p: AppText.of(context).chat.copyWith(height: 1.55),
                              h1: theme.textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w600),
                              h2: theme.textTheme.titleLarge,
                            ),
                          ),
                        )),
                      ),
                  ]),
                ),
              ),
            );
          }),
        ),
      ]),
    );
  }
}
