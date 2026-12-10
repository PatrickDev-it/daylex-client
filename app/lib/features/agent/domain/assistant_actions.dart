import 'agent_protocol.dart';
import 'document_tools.dart';

/// What the app does for the actions the assistant takes in it (rfc/113, [AssistantActions]): each one the lawyer
/// could take by hand, on the chat the turn belongs to. A page to show is the result's [ToolResult.focusPage].
abstract interface class AppActionHost {
  /// Opens a blank document in the chat's editor.
  void newDocument();

  /// Whether the chat is the one on screen: the areas are the app's, not the chat's.
  bool get onScreen;

  /// Shows or hides the list of chats (`conversazioni`) or the side panel (`pannello`).
  void showArea(String area, bool visible);

  /// The app's browser in the side panel, on [address] or on its start page.
  void openBrowser(Uri? address);

  /// The pages of the chat's document; 0 when none is open.
  int get pages;
}

/// Carries out [call], one of [AssistantActions.all], on [host]. The server learns only whether it was done.
ToolResult runAssistantAction(AppActionHost host, AgentToolCall call) {
  final args = call.arguments;
  switch (call.name) {
    case AssistantActions.nuovoDocumento:
      host.newDocument();
      return const ToolResult.ok('Documento nuovo aperto', focusPage: 1);
    case AssistantActions.mostra:
      final area = args['area'];
      final visible = args['visibile'];
      if (area is! String || !AssistantActions.areas.contains(area) || visible is! bool) {
        return const ToolResult.error('Argomenti non validi: area e visibile.');
      }
      if (!host.onScreen) {
        return const ToolResult.error('La conversazione non è quella sullo schermo.');
      }
      host.showArea(area, visible);
      return ToolResult.ok(visible ? 'Area mostrata' : 'Area nascosta');
    case AssistantActions.apriBrowser:
      final written = args['indirizzo'] is String ? (args['indirizzo'] as String).trim() : '';
      final address = written.isEmpty ? null : Uri.tryParse(written);
      if (written.isNotEmpty &&
          (address == null || !const {'http', 'https'}.contains(address.scheme) || address.host.isEmpty)) {
        return const ToolResult.error('Indirizzo non valido: serve un indirizzo web completo (https://…).');
      }
      host.openBrowser(address);
      return const ToolResult.ok('Browser aperto');
    case AssistantActions.vaiAPagina:
      final page = args['pagina'];
      if (host.pages == 0) return const ToolResult.error('Nessun documento aperto.');
      if (page is! int || page < 1 || page > host.pages) {
        return ToolResult.error('Pagina non valida: il documento ha ${host.pages} pagine.');
      }
      return ToolResult.ok('Pagina $page mostrata', focusPage: page);
  }
  return ToolResult.error('Azione sconosciuta "${call.name}".');
}
