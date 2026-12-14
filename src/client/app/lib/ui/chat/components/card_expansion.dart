import 'package:flutter/material.dart';

import '../../../core/theme/app_theme.dart';

/// The collapsible row the cards share: a title (and a faint subtitle) that opens onto its details. Opened or closed
/// by the user, it stays so when the chat scrolls it away and back.
class CardExpansion extends StatefulWidget {
  const CardExpansion({
    super.key,
    required this.title,
    required this.children,
    this.subtitle,
    this.leading,
    this.dense = false,
    this.open = false,
  });

  final Widget title;
  final String? subtitle;
  final Widget? leading;
  final List<Widget> children;
  final bool dense;

  /// Open when first shown.
  final bool open;

  @override
  State<CardExpansion> createState() => _CardExpansionState();
}

class _CardExpansionState extends State<CardExpansion> with AutomaticKeepAliveClientMixin {
  late var _open = widget.open;

  /// Kept only once the user changed it: a row as it was first shown is drawn again the same.
  @override
  bool get wantKeepAlive => _open != widget.open;

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final subtitle = widget.subtitle;
    final dense = widget.dense;
    final tokens = AppTokens.of(context);
    final text = Theme.of(context).textTheme;
    // Its own Material: the card's coloured frame would hide the ink otherwise.
    return Material(
      type: MaterialType.transparency,
      child: Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          dense: true,
          visualDensity: VisualDensity.compact,
          tilePadding: EdgeInsets.symmetric(horizontal: 12, vertical: dense ? 0 : 2),
          childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
          expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
          minTileHeight: dense ? AppTheme.controlHeight : AppTheme.toolbarHeight,
          initiallyExpanded: widget.open,
          onExpansionChanged: (open) {
            _open = open;
            updateKeepAlive();
          },
          leading: widget.leading,
          iconColor: tokens.textMuted,
          collapsedIconColor: tokens.textFaint,
          title: widget.title,
          subtitle: subtitle == null || subtitle.isEmpty
              ? null
              : Text(
                  subtitle,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: text.bodySmall?.copyWith(color: tokens.textMuted),
                ),
          children: widget.children,
        ),
      ),
    );
  }
}
