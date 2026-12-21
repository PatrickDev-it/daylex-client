import 'package:flutter/material.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../../../core/theme/app_theme.dart';
import '../../../l10n/l10n.dart';

/// Old archives may contain a draft whose turn stopped before it was applied.
class DraftCard extends StatelessWidget {
  const DraftCard({super.key, required this.props});
  final Map<String, dynamic> props;

  @override
  Widget build(BuildContext context) {
    final tokens = AppTokens.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(10, 2, 8, 2),
      child: Row(children: [
        Icon(LucideIcons.fileX, size: 14, color: tokens.textFaint),
        const SizedBox(width: 10),
        Text(context.l10n.draftDropped, style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: tokens.textFaint)),
      ]),
    );
  }
}
