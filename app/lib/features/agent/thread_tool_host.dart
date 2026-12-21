import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../l10n/l10n.dart';
import '../browser/browser_state.dart';
import '../document/data/doc_templates.dart';
import '../document/export/document_export.dart';
import '../document/model/document.dart';
import '../document/model/operations.dart';
import '../document/render/page_fit.dart';
import '../workspace/pdf_export.dart';
import '../workspace/chat_thread.dart';
import '../workspace/studio_style.dart';
import '../workspace/ui_state.dart';
import '../workspace/workspace_state.dart';
import 'domain/agent_protocol.dart';
import 'domain/assistant_actions.dart';
import 'domain/document_tools.dart';

/// Tool host bound to one chat: tools act on that chat's document, even
/// while the user looks at another chat, and the assistant's actions in the
/// app open what belongs to that chat.
class ThreadToolHost implements ToolHost, AppActionHost {
  ThreadToolHost(this._ref, this.threadId, this._attachments);

  final Ref _ref;
  final String threadId;
  final List<AgentAttachment> Function() _attachments;
  String? _workingCopy;

  @override
  PaperDocument? get activeDocument {
    final ws = _ref.read(workspaceProvider);
    final id = _workingCopy ?? ws.threads[threadId]?.documentId;
    return id == null ? null : ws.documents[id];
  }

  @override
  void applyOperations(List<DocOperation> ops, {required String label}) =>
      _ref.read(workspaceProvider.notifier).apply(
        ops,
        documentId: activeDocument?.id,
        label: _ref.read(l10nProvider).agentHistoryLabel(label),
      );

  @override
  void openNewDocument(PaperDocument doc) {
    final thread = _ref.read(workspaceProvider).threads[threadId];
    final tab = thread?.activeTab?.kind;
    final reading = _ref.read(uiProvider).panelShown &&
        (tab == PanelTabKind.preview || tab == PanelTabKind.source);
    // Keep subsequent reads, edits and exports on the newly created file even
    // while the user continues reading a different document in this thread.
    _workingCopy = reading ? doc.id : null;
    _ref.read(workspaceProvider.notifier).addDocument(doc, threadId: threadId, background: reading);
  }

  @override
  Future<FittedDocument> fitPages(PaperDocument doc) =>
      _ref.read(pageFitProvider)(doc);

  /// To the downloads folder, without a dialog: the chat may not be the one on screen, and a dialog the user did
  /// not ask for would hold the turn until answered.
  @override
  Future<String?> exportActiveDocument({
    ExportFormat format = ExportFormat.pdf,
  }) async {
    final doc = activeDocument;
    return doc == null
        ? null
        : _ref.read(exportServiceProvider).export(doc, format: format, ask: false);
  }

  @override
  AgentAttachment? attachment(String name) =>
      _attachments().where((a) => a.name == name).firstOrNull;

  @override
  DocTheme get defaultTheme => _ref.read(studioStyleProvider);

  @override
  void saveDefaultTheme(DocTheme theme) =>
      _ref.read(studioStyleProvider.notifier).save(theme);

  @override
  void newDocument() {
    final ws = _ref.read(workspaceProvider);
    final blank = docTemplates.firstWhere((t) => t.id == 'blank');
    openNewDocument(
      blank.build(
        ws.threads[threadId]?.projectId ?? ws.projects.first.id,
        defaultTheme,
      ),
    );
  }

  @override
  bool get onScreen => _ref.read(workspaceProvider).activeThreadId == threadId;

  @override
  void showArea(String area, bool visible) {
    final ui = _ref.read(uiProvider);
    final notifier = _ref.read(uiProvider.notifier);
    if (area == AssistantActions.areaConversazioni) {
      if (ui.sidebarOpen != visible) notifier.toggleSidebar();
    } else if (visible) {
      notifier.showPanel();
    } else if (ui.panelShown) {
      notifier.togglePanel();
    }
  }

  @override
  void openBrowser(Uri? address) {
    _ref.read(browserProvider.notifier).open(url: address?.toString());
    if (!onScreen) return;
    _ref.read(uiProvider.notifier)
      ..show(AppSection.chat)
      ..showPanel();
  }

  @override
  int get pages => activeDocument?.pages.length ?? 0;
}
