import 'package:flutter/material.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../../core/theme/app_theme.dart';
import '../../features/document/export/document_export.dart';
import '../../l10n/l10n.dart';
import '../../l10n/labels.dart';
import '../chat/components/card_expansion.dart';

class ExportButton extends StatelessWidget {
  const ExportButton({super.key, required this.onPressed, this.busy = false, this.tooltip});

  final VoidCallback? onPressed;
  final bool busy;
  final String? tooltip;

  @override
  Widget build(BuildContext context) {
    final l = context.l10n;
    return Tooltip(
      message: busy ? l.exportInProgress : (tooltip ?? l.exportAsTitle),
      child: FilledButton.icon(
        style: FilledButton.styleFrom(
          backgroundColor: AppTheme.actionGreen,
          foregroundColor: Colors.white,
          visualDensity: VisualDensity.compact,
          padding: const EdgeInsets.symmetric(horizontal: 12),
        ),
        onPressed: busy ? null : onPressed,
        icon: busy
            ? const SizedBox.square(dimension: 14, child: CircularProgressIndicator(strokeWidth: 1.5))
            : const Icon(LucideIcons.download, size: 15),
        label: Text(l.previewExport),
      ),
    );
  }
}

/// One tap chooses the actual writer, not just a filename extension.
Future<ExportFormat?> chooseExportFormat(
  BuildContext context, {
  required String title,
  List<ExportFormat> formats = ExportFormat.values,
  bool extracted = false,
  bool originalPdf = false,
}) => showDialog<ExportFormat>(
  context: context,
  builder: (context) {
    final l = context.l10n;
    Widget option(ExportFormat format) {
      final hint = switch (format) {
        ExportFormat.pdf => originalPdf ? l.exportOriginalPdf : extracted ? l.exportConvertPdf : l.exportKeepLayout,
        ExportFormat.docx => extracted ? l.exportExtractedText : l.exportEditable,
        _ => null,
      };
      return ListTile(
        leading: Icon(switch (format) {
          ExportFormat.pdf => LucideIcons.fileText,
          ExportFormat.docx => LucideIcons.filePenLine,
          ExportFormat.xlsx || ExportFormat.ods || ExportFormat.csv => LucideIcons.table,
          _ => LucideIcons.file,
        }),
        title: Text(l.exportFormatLabel(format)),
        subtitle: hint == null ? null : Text(hint),
        trailing: const Icon(LucideIcons.chevronRight, size: 16),
        onTap: () => Navigator.pop(context, format),
      );
    }
    final more = formats.skip(2);
    return AlertDialog(
      scrollable: true,
      title: Text(l.exportAsTitle),
      content: SizedBox(
        width: AppTheme.dialogWidth,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: Theme.of(context).textTheme.bodySmall, maxLines: 2, overflow: TextOverflow.ellipsis),
            const SizedBox(height: 8),
            for (final format in formats.take(2)) option(format),
            if (more.isNotEmpty) CardExpansion(
              title: Text(l.exportMoreFormats),
              children: [for (final format in more) option(format)],
            ),
          ],
        ),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: Text(l.cancel))],
    );
  },
);
