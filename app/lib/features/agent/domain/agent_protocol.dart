import 'dart:convert';
import 'dart:typed_data';

import '../../../l10n/l10n.dart';
import '../../document/export/document_export.dart';
import '../../document/model/document.dart';

part 'agent_protocol.g.dart';

/// Contract between the app and whatever runs the model.
///
/// [HttpAgentClient] talks to the self-hosted Python server; [MockAgentClient]
/// answers offline for tests and demos. The server only
/// ever *proposes* tool calls: the app validates and executes them against
/// the document model, so the model never touches UI state or PDF bytes.
abstract interface class AgentClient {
  /// Streams the agent's response to [request]. Cancelling the subscription
  /// cancels the run.
  Stream<AgentEvent> run(AgentRequest request);

  /// Name shown in the agent panel header.
  String get displayName;

  /// Whether this client talks to a real model.
  bool get isMock;

  /// Why no request can run (no server configured, a broken configuration),
  /// shown where the agent's state is; null when the agent can be asked.
  String? get problem;

  /// Reports the outcome of [AgentToolCall] `callId` so the model can continue
  /// its loop (`POST /v1/agent/runs/{sessionId}/tool-results`).
  Future<void> submitToolResult(
    String sessionId,
    String callId,
    Map<String, dynamic> result,
  );

  /// Reads [attachment] into the case file of chat [sessionId] right away
  /// (`POST /v1/sessions/{id}/attachments`), so a later run only names it and
  /// every later turn can still query it. Null when this client keeps no
  /// case file: the bytes then travel with the run.
  Future<AttachmentCard?> uploadAttachment(
    String sessionId,
    AgentAttachment attachment,
  );

  /// Takes the document [name] out of the case file of chat [sessionId].
  Future<void> deleteAttachment(String sessionId, String name);

  /// Deletes the whole case file of chat [sessionId]: the chat itself was deleted.
  Future<void> deleteCaseFile(String sessionId);

  /// Reads evidence in this conversation only. Null means it has expired or was removed.
  Future<SourceDocument?> readSource(
    String sessionId,
    String name,
    int page, {
    bool includeOriginal = true,
  });
}

class SourceDocument {
  const SourceDocument({
    required this.name,
    required this.page,
    required this.pages,
    required this.text,
    this.pdfBytes,
    this.sourceId = '',
    this.hasOriginal = false,
    this.unit = 'page',
  });
  final String name;
  final int page;
  final int pages;
  final String text;
  /// The original of [page] alone, a PDF of one page; null when the document has no PDF original.
  final Uint8List? pdfBytes;
  final String sourceId;
  final bool hasOriginal;
  final String unit;
}

class AgentAttachment {
  AgentAttachment({
    required this.name,
    required this.mimeType,
    required this.bytes,
    this.status = AttachmentStatus.local,
    this.serverName,
    this.summary,
    this.localPath,
    Object? selectionId,
  }) : selectionId = selectionId ?? Object();

  final String name;
  final String mimeType;
  final Uint8List bytes;
  final String? localPath;
  final Object selectionId;
  Object get identity => selectionId;
  bool sameSelection(AgentAttachment other) =>
      identical(identity, other.identity);
  final AttachmentStatus status;

  /// The name in the case file: "atto (2).pdf" for a second file called
  /// "atto.pdf", or the earlier copy's name for the same text signed (.p7m).
  final String? serverName;

  /// What the server read ("decreto ingiuntivo · 2 pages"), or why it failed.
  final String? summary;

  bool get isImage => mimeType.startsWith('image/');

  /// Already in the case file: the run names it without sending it again.
  bool get isUploaded => status == AttachmentStatus.ready;

  AgentAttachment withStatus(
    AttachmentStatus status, {
    String? serverName,
    String? summary,
  }) => AgentAttachment(
    name: name,
    mimeType: mimeType,
    bytes: status == AttachmentStatus.ready ? Uint8List(0) : bytes,
    localPath: localPath,
    selectionId: identity,
    status: status,
    serverName: serverName ?? this.serverName,
    summary: summary ?? this.summary,
  );

  Map<String, dynamic> toJson() => {
    'name': serverName ?? name,
    'mimeType': mimeType,
    'data': isUploaded ? '' : base64Encode(bytes),
  };
}

/// Where an attachment stands in its chat's case file on the server.
enum AttachmentStatus { local, uploading, ready, failed }

/// The server's card of a document in a chat's case file.
class AttachmentCard {
  const AttachmentCard({
    required this.name,
    required this.pages,
    this.kind = '',
    this.notes = const [],
    this.readable = true,
    this.received = false,
    this.isNew = false,
  });

  factory AttachmentCard.fromJson(Map<String, dynamic> json) => AttachmentCard(
    name: json['name'] as String? ?? '',
    pages: (json['pages'] as num?)?.toInt() ?? 0,
    kind: json['kind'] as String? ?? '',
    notes: [for (final n in json['notes'] as List? ?? const []) '$n'],
    readable: json['readable'] as bool? ?? true,
    received: const ['persisted','deduplicated'].contains(json['storage_state']) ||
      (json['sourceId']!=null && json['coverage'] is Map && (json['coverage'] as Map)['resumable']==true),
    isNew: json['new'] as bool? ?? false,
  );

  final String name;
  final int pages;

  /// "decreto ingiuntivo", "perizia / consulenza tecnica", "" when unknown.
  final String kind;

  /// "3 pagine lette con OCR (cifre e nomi da verificare)", ...
  final List<String> notes;
  final bool readable;
  final bool received;

  /// Read by this upload, not found already in the case file.
  final bool isNew;

  /// What the chip's tooltip says, the page count in [l]'s language (kind and notes are the server's words).
  String summary(AppLocalizations l) =>
      [if (kind.isNotEmpty) kind, l.pageCount(pages), ...notes].join(' · ');
}

class AgentTurn {
  const AgentTurn({required this.role, required this.text, this.card = false});

  /// `user` or `assistant`.
  final String role;
  final String text;

  /// The digest of a card (norms, case analysis): what the tools read. The
  /// server gives it to the 9B for a follow-up, never to Claude (rfc/113).
  final bool card;

  Map<String, dynamic> toJson() => {'role': role, 'text': text, if (card) 'card': true};
}

class AgentRequest {
  const AgentRequest({
    required this.sessionId,
    required this.prompt,
    this.document,
    this.currentPage,
    this.attachments = const [],
    this.history = const [],
  });

  final String sessionId;
  final String prompt;

  /// Snapshot of the document being edited, if any.
  final PaperDocument? document;

  /// 1-based page the user is looking at, used to resolve "this page".
  final int? currentPage;
  final List<AgentAttachment> attachments;
  final List<AgentTurn> history;

  /// Wire format of `POST /v1/agent/runs`.
  Map<String, dynamic> toJson() => {
    'sessionId': sessionId,
    'prompt': prompt,
    'document': document?.toJson(),
    'currentPage': currentPage,
    'attachments': [for (final a in attachments) a.toJson()],
    'history': [for (final t in history) t.toJson()],
    'exportFormats': exportFileFormats.keys.toList(),
    // This app styles its documents (rfc/055): the server offers it set_style, set_header_footer and format_block.
    'documentStyle': 1,
    'bodyStyleBatch': 1,
    'inlineHighlight': 1,
  };
}

/// The formats `export_file` asks for that this app writes, by the name the call uses (rfc/051): every
/// [ExportFormat] but the PDF, which `export_pdf` draws. Every run declares them, so the server never asks this app
/// for a file it cannot write.
final exportFileFormats = {
  for (final format in ExportFormat.values)
    if (format != ExportFormat.pdf) format.extension: format,
};

/// Events streamed back by the agent.
sealed class AgentEvent {
  const AgentEvent();
}

/// Short progress label, e.g. "Reading document", with an optional detail
/// ("pp. 57, 64: 2 ragioni della decisione"). A [quiet] status is a heartbeat
/// for the activity line, never a step of the turn's progress card: the server
/// says which is which, the app does not guess it from the label.
class AgentStatusEvent extends AgentEvent {
  const AgentStatusEvent(
    this.label, {
    this.kind = '',
    this.detail = '',
    this.quiet = false,
  });
  final String label;
  final String kind;
  final String detail;
  final bool quiet;
}

/// A chunk of assistant markdown.
class AgentTextDelta extends AgentEvent {
  const AgentTextDelta(this.text);
  final String text;
}

/// A request to run one of the document tools in `document_tools.dart`.
class AgentToolCall extends AgentEvent {
  const AgentToolCall({
    required this.id,
    required this.name,
    required this.arguments,
  });

  final String id;
  final String name;
  final Map<String, dynamic> arguments;
}

/// Asks the app to render a rich component in the conversation, e.g.
/// `{"type": "ui", "component": "pdf_page", "props": {"page": 3}}`.
///
/// Components are resolved through the app's component registry; unknown
/// ones are logged and skipped. The model can also embed a component in its
/// markdown as a fenced block: ```` ```ui:pdf_page {"page": 3}``` ````.
class AgentUiEvent extends AgentEvent {
  const AgentUiEvent(this.component, [this.props = const {}]);
  final String component;
  final Map<String, dynamic> props;
}

class AgentDone extends AgentEvent {
  const AgentDone();
}

/// The assistant's plan of the turn as a to-do list (rfc/113): each step's
/// text and where it stands, one of [PlanStates]. Every event carries the
/// whole list, the newest replacing the last.
class AgentPlanEvent extends AgentEvent {
  const AgentPlanEvent(this.items);
  final List<({String text, String state})> items;
}

/// The values of variables the tools found (rfc/113): `{IMPORTO_1}` → the
/// amount. Claude's reply names them; the app shows each value in its place
/// and keeps it in the chat, never in the history sent back.
class AgentVariablesEvent extends AgentEvent {
  const AgentVariablesEvent(this.values);
  final Map<String, String> values;
}

final _variable = RegExp(variablePattern);

/// [text] as the lawyer reads it: each `{NAME}` the chat holds a value for in
/// its place, any other as written.
String withValues(String text, Map<String, String> values) => values.isEmpty
    ? text
    : text.replaceAllMapped(_variable, (m) => values[m[1]] ?? m[0]!);

/// The longest value [markedValues] highlights; a longer one, or one of several lines, is a passage of text.
const markedValueChars = 120;

final _markdownSpecial = RegExp(r'[\\`*_\[\]<>#|~=$]');

/// [withValues] for the chat's markdown: a short value (an amount, a date, a name) is set apart as
/// `==value==`, which the chat shows highlighted; a passage is put in as written, its markdown kept.
String markedValues(String text, Map<String, String> values) => values.isEmpty
    ? text
    : text.replaceAllMapped(_variable, (m) {
        final value = values[m[1]];
        if (value == null) return m[0]!;
        final line = value.trim();
        return line.isEmpty || line.length > markedValueChars || line.contains('\n')
            ? value
            : '==${line.replaceAllMapped(_markdownSpecial, (c) => '\\${c[0]}')}==';
      });

/// The document the model is writing, while it writes it (rfc/114): [text]
/// goes on from the last event's, or starts the draft again when [reset].
/// The tool call that follows, named [name], applies it.
class AgentDraftEvent extends AgentEvent {
  const AgentDraftEvent(this.name, this.text, {this.reset = false, this.call = 0});
  final String name;
  final String text;
  final bool reset;

  /// Which call of the generation writes it (rfc/117): each call is a draft of its own.
  final int call;
}

final _openVariable = RegExp(r'\{[A-Z0-9_]{0,32}$');

/// [text] still being written, without the start of a variable's name at its end (`{IMPO`): it would show as
/// typed until its `}` comes and its value takes its place.
String withoutOpenVariable(String text) => text.replaceFirst(_openVariable, '');

/// Evidence for the reviewed reply, separate from both progress and legal qualification.
class AgentEvidenceEvent extends AgentEvent {
  const AgentEvidenceEvent(this.audit);
  final Map<String, dynamic> audit;
}

class AgentFailure extends AgentEvent {
  const AgentFailure(this.message);
  final String message;
}
