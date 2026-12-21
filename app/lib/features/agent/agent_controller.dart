import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:file_selector/file_selector.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_gen_ai_chat_ui/flutter_gen_ai_chat_ui.dart'
    hide AgentRequest, AgentState;
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../l10n/l10n.dart';
import '../../l10n/labels.dart';
import '../document/model/document.dart';
import '../document/render/page_images.dart';
import '../storage/local_store.dart';
import '../workspace/chat_thread.dart';
import '../workspace/pdf_export.dart';
import '../workspace/ui_state.dart';
import '../workspace/viewer_state.dart';
import '../workspace/workspace_state.dart';
import 'approvals.dart';
import 'attachment_files.dart';
import 'case_file_uploads.dart';
import 'chat_archive.dart';
import 'chat_cards.dart';
import 'chat_log.dart';
import 'data/http_agent_client.dart';
import 'data/mock_agent_client.dart';
import 'domain/agent_protocol.dart';
import 'domain/document_tools.dart';
import 'history.dart';
import 'navigation.dart';
import 'presentation/ui_components.dart';
import 'presentation/conversation_presentation.dart';
import 'run_stream.dart';
import 'session_state.dart';
import 'thread_tool_host.dart';
import 'tool_runner.dart';
import 'turn_tracker.dart';
import 'turn_progress.dart';
import 'turn_sources.dart';

export 'attachment_files.dart' show LeftOut;
export 'session_state.dart';

/// The self-hosted agent server (see [AgentServerConfig]). The scripted mock
/// only in tests or when asked for (`DAYLEX_MOCK=1`): a missing or broken
/// configuration is said, never covered by the mock's answers.
final agentClientProvider = Provider<AgentClient>((ref) {
  final env = kIsWeb ? const <String, String>{} : Platform.environment;
  if (!kReleaseMode && (env['FLUTTER_TEST'] == 'true' || env['DAYLEX_MOCK'] == '1')) {
    return MockAgentClient();
  }
  final AgentServerConfig config;
  try {
    config = AgentServerConfig.load(ref.read(l10nProvider));
  } on AgentConfigException catch (e) {
    return UnavailableAgentClient(e.message);
  }
  final client = HttpAgentClient(config, l10n: () => ref.read(l10nProvider));
  ref.onDispose(client.close);
  return client;
});

final agentProvider = NotifierProvider<AgentController, AgentState>(
  AgentController.new,
);

final sessionProvider = Provider.family<SessionState, String>(
  (ref, id) => ref.watch(agentProvider.select((s) => s.of(id))),
);

/// Controller-side objects of one chat that are not plain state.
class _Session {
  _Session(
    String id,
    ChatClock clock,
    void Function(String status, String title) onApproval,
  ) {
    approvals = Approvals(id, chat, clock, onApproval);
  }

  final chat = ChatLog();
  late final Approvals approvals;

  /// Attachments being read into the case file; a send waits for them.
  final uploads = CaseFileUploads();

  /// A send waiting for its attachments before its turn starts: another one is not taken meanwhile.
  var sending = false;
  RunStream? run;
  List<AgentAttachment> runAttachments = const [];

  /// The turn running now, so a stop can close its progress card.
  RunningTurn? turn;
  TurnProgress? progress;
  StreamedReply? reply;
  final draft = LiveDraft();
  bool offeredDraft = false;
  TurnSources? sources;

  /// The chat is written this long after its last change (a streamed reply changes it many times).
  Timer? save;

  void dispose() {
    save?.cancel();
    run?.stop();
    uploads.close();
    draft.dispose();
    chat.dispose();
  }
}

/// Bridges the chat UI, the [AgentClient] and the document tools.
///
/// The agent only emits events. This controller runs each turn: the request, the events in order (text into the
/// chat, tool calls through [ToolRunner], components as cards), the turn's record for the Review tab. It keeps one
/// session per chat so several chats can run at once; saving, uploads, approvals and the cards are their own
/// units.
class AgentController extends Notifier<AgentState> {
  static const user = lawyer;
  static const agent = daylexAgent;

  /// Session key of the new-chat screen (attachments picked before sending).
  static const draftId = '_draft';

  /// What the case file reads: documents, signed copies (.p7m) and scans.
  static final attachable = attachableTypes;

  /// How long an approval card waits for the lawyer.
  static final approvalWindow = Approvals.window;

  /// The conversation so far, oldest first, as the server reads it.
  static List<AgentTurn> historyOf(Iterable<ChatMessage> messages) =>
      conversationOf(messages);

  final _sessions = <String, _Session>{};
  final _clock = ChatClock();
  late final _cards = ChatCards(_clock);
  ChatArchive? _archive;

  AppLocalizations get _l => ref.read(l10nProvider);

  @override
  AgentState build() {
    ref.onDispose(() {
      for (final s in _sessions.values) {
        s.dispose();
      }
    });
    final store = ref.read(localStoreProvider);
    _archive = store == null ? null : ChatArchive(store);
    final restored = _restoreChats();
    if(HttpAgentClient.multipart && !kIsWeb) unawaited(Future.microtask(_resumeUploads));
    return AgentState(restored);
  }

  Future<void> _resumeUploads() async {
    if(!ref.mounted)return;
    final client=ref.read(agentClientProvider);
    if(client is! HttpAgentClient)return;
    for(final entry in await client.outbox.pending()){
      if(!ref.mounted)return;
      final id=entry['session'] as String;
      if(!ref.read(workspaceProvider).threads.containsKey(id))continue;
      if(_state(id).attachments.any((a)=>a.localPath==entry['path']))continue;
      final a=AgentAttachment(name:entry['name'],mimeType:entry['mimeType'],bytes:Uint8List(0),localPath:entry['path']);
      _update(id,(s)=>s.copyWith(attachments:[...s.attachments,a]));
      _upload(id,a);
    }
  }

  void retryUpload(String threadId,AgentAttachment a) => _upload(threadId,a,priority:1);

  // -- sessions -----------------------------------------------------------------

  _Session _session(String id) =>
      _sessions.putIfAbsent(id, () => _watch(id, _newSession(id)));

  _Session _newSession(String id) => _Session(
    id,
    _clock,
    (status, title) => _log(id, LogKind.approval, title, {'status': status}),
  );

  /// Saves the chat a moment after each change to its messages.
  _Session _watch(String id, _Session session) {
    if (id != draftId) session.chat.addListener(() => _scheduleSave(id));
    return session;
  }

  /// Every saved chat of the workspace, read back at start: messages into their controllers, turns
  /// (the Review tab) into the returned state.
  Map<String, SessionState> _restoreChats() {
    final archive = _archive;
    if (archive == null) return const {};
    final states = <String, SessionState>{};
    final threads = ref.read(workspaceProvider).threads.keys;
    archive.deleteDroppedDemo(threads);
    for (final id in threads) {
      final saved = archive.read(id);
      if (saved == null) continue;
      final (messages, turns, values) = saved;
      final session = _newSession(id);
      session.chat.setMessages(messages);
      _sessions[id] = _watch(id, session);
      for (final m in messages) {
        _clock.saw(m.createdAt);
      }
      if (turns.isNotEmpty || values.isNotEmpty) {
        states[id] = SessionState(turns: turns, values: values);
      }
    }
    return states;
  }

  void _scheduleSave(String id) {
    final session = _sessions[id];
    if (session == null || _archive == null) return;
    session.save?.cancel();
    session.save = Timer(LocalStore.saveDelay, () => _saveChat(id));
  }

  void _saveChat(String id) {
    final archive = _archive;
    final session = _sessions[id];
    session?.save?.cancel();
    // A deleted chat is not written back by a save that was still pending.
    if (archive == null ||
        session == null ||
        !ref.read(workspaceProvider).threads.containsKey(id)) {
      return;
    }
    archive.write(id, session.chat.messages, _state(id).turns, _state(id).values);
  }

  /// Writes every chat with a save still pending: the window is closing.
  void flush() {
    for (final entry in _sessions.entries) {
      // Also retry a failed timer write: its timer is no longer active.
      _saveChat(entry.key);
    }
  }

  /// Deletes a chat: its messages here and its case file on the agent server.
  void deleteChat(String threadId) {
    cancel(threadId);
    // Not disposed: the chat view may still be listening this frame. Its pending save just never runs.
    _sessions[threadId]?.uploads.close();
    _sessions[threadId]?.save?.cancel();
    _archive?.delete(threadId);
    ref.read(workspaceProvider.notifier).deleteThread(threadId);
    // The chat is gone, so no chat log to write to; the server drops an orphan case file at its expiry anyway.
    unawaited(
      ref
          .read(agentClientProvider)
          .deleteCaseFile(threadId)
          .catchError(
            (Object e) => debugPrint(
              'Daylex: could not delete case file $threadId: $e',
            ),
          ),
    );
  }

  ValueListenable<DraftFrame?> draftFor(String threadId) => _session(threadId).draft;

  ChatLog chatFor(String threadId) => _session(threadId).chat;

  SessionState _state(String id) => state.of(id);

  void _update(String id, SessionState Function(SessionState) f) {
    final next = f(_state(id));
    state = AgentState({...state.sessions, id: next});
    // What the assistant is doing now is said once, on the line of the turn's work in the chat.
    if (next.activity case final activity?) _sessions[id]?.progress?.now(activity);
  }

  /// The newest entries of a chat's log that are kept.
  static const _logLimit = 500;

  void _log(String id, String kind, String summary, [Object? payload]) {
    final detail = payload == null
        ? null
        : payload is String
        ? payload
        : const JsonEncoder.withIndent('  ').convert(payload);
    // One copy of the log, its oldest entries past [_logLimit] left out.
    _update(id, (s) => s.copyWith(
      log: [
        ...s.log.skip(s.log.length < _logLimit ? 0 : s.log.length + 1 - _logLimit),
        AgentLogEntry(DateTime.now(), kind, summary, detail),
      ],
    ));
  }

  // -- attachments ----------------------------------------------------------------

  Future<LeftOut> pickAttachments(String threadId) async =>
      addFiles(threadId, await pickAttachable(_l.attachmentTypeGroup));

  /// Files picked or dropped on the window, folders opened: all of them read at once. A file on disk stays there
  /// until it is sent in chunks, up to [maxFileBytes]; only a file held in memory counts against the
  /// [maxAttachmentBytes] the chat holds. Returns what was left out, and why.
  Future<LeftOut> addFiles(String threadId, List<XFile> files) async {
    final held = _state(threadId).attachments
        .fold(0, (n, a) => n + a.bytes.length);
    final (picked, refused) = await readAttachable(
      files,
      room: maxAttachmentBytes - held,
      deferBytes: true,
      maxFiles: maxCaseDocuments - _state(threadId).attachments.length,
    );
    final paths=_state(threadId).attachments.map((a)=>a.localPath).whereType<String>().toSet();
    final selected=picked.where((a)=>a.localPath==null || paths.add(a.localPath!)).toList();
    if (selected.isEmpty) return refused;
    _update(
      threadId,
      (s) => s.copyWith(attachments: [...s.attachments, ...selected]),
    );
    // An open chat reads them now, all at once, while the request is being written. The new-chat
    // screen has no chat yet: its files go with the first run, which reads them the same way.
    if (threadId == draftId) return refused;
    for (final a in selected) {
      _upload(threadId, a);
    }
    return refused;
  }

  void removeAttachment(String threadId, AgentAttachment a) {
    _session(threadId).uploads.cancel(a);
    if(a.localPath!=null && !a.isUploaded && HttpAgentClient.multipart){
      final c=ref.read(agentClientProvider);
      if(c is HttpAgentClient)unawaited(c.outbox.remove(threadId,a.localPath!));
    }
    final current =
        _state(threadId).attachments
            .where((x) => x.sameSelection(a))
            .firstOrNull ??
        a;
    final name = current.serverName;
    if (current.isUploaded &&
        name != null &&
        _session(threadId).uploads.release(name)) {
      unawaited(
        ref
            .read(agentClientProvider)
            .deleteAttachment(threadId, name)
            .catchError(
              (Object e) => _log(
                threadId,
                LogKind.error,
                _l.logRemoveAttachmentFailed(name, '$e'),
              ),
            ),
      );
    }
    _update(
      threadId,
      (s) => s.copyWith(
        attachments: s.attachments.where((x) => !x.sameSelection(a)).toList(),
      ),
    );
  }

  /// Reads [a] into the chat's case file; its chip shows what the server read.
  void _upload(String threadId, AgentAttachment a,{int priority=0}) =>
      _session(threadId).uploads.upload(
        ref.read(agentClientProvider),
        threadId,
        a,
        priority: priority,
        l10n: _l,
        show: (next) => _update(
          threadId,
          (s) => s.copyWith(
            attachments: [
              for (final x in s.attachments) x.sameSelection(a) ? next : x,
            ],
          ),
        ),
        log: (line) => _log(threadId, LogKind.attachment, line),
      );

  // -- turns --------------------------------------------------------------------

  void clearConversation(String threadId) {
    if (_state(threadId).isRunning) return;
    chatFor(threadId).clearMessages();
    _update(threadId, (s) => const SessionState());
  }

  /// Starts a chat from the new-chat screen and sends its first prompt.
  Future<void> startChat({
    required String projectId,
    required String prompt,
    String? documentId,
  }) async {
    final ws = ref.read(workspaceProvider.notifier);
    final thread = ws.createThread(
      projectId: projectId,
      title: titleFromPrompt(prompt),
      documentId: documentId,
    );
    final draft = _state(draftId).attachments;
    _update(draftId, (s) => s.copyWith(attachments: const []));
    _update(thread.id, (s) => s.copyWith(attachments: draft));
    ref.read(uiProvider.notifier).openThread(thread.id);
    for (final a in draft) {
      _upload(thread.id, a);
    }
    await send(thread.id, prompt);
  }

  /// Whether a prompt sent to [threadId] now is taken: no turn is running, and none is waiting to start.
  bool canSend(String threadId) => !_state(threadId).isRunning && !(_sessions[threadId]?.sending ?? false);

  /// Sends [text] to the agent of [threadId] with any pending attachments; nothing when it cannot ([canSend]).
  Future<void> send(String threadId, String text) async {
    final prompt = text.trim();
    if (prompt.isEmpty || !canSend(threadId)) return;
    final session = _session(threadId);
    final chat = session.chat;
    ref.read(workspaceProvider.notifier).touchThread(threadId);

    if (session.uploads.busy) {
      // A long scan may still be in OCR: the run starts once every file is in the case file.
      _update(
        threadId,
        (s) => s.copyWith(activity: () => _l.agentReadingAttachments),
      );
      session.sending = true;
      try {
        await session.uploads.settled();
      } finally {
        session.sending = false;
      }
      if (_state(threadId).isRunning) return;
    }
    final attachments = _state(threadId).attachments;
    if (attachments.any((a) => a.localPath != null && !a.isUploaded)) {
      _fail(
        threadId,
        _l.agentAttachmentsNotUploaded,
      );
      return;
    }
    final names = attachments.map((a) => '`${a.name}`').join(' ');
    // Before the new message: the server gets the prompt on its own.
    final history = recentConversation(chat.messages);
    chat.addMessage(_cards.prompt(AttachmentsLine.add(prompt, names)));
    if (prompt.length > maxPromptChars) {
      // The text stays in the chat to copy from; the attachments stay for the next send.
      _fail(threadId, _l.agentPromptTooLong(prompt.length, maxPromptChars));
      return;
    }

    final host = ThreadToolHost(ref, threadId, () => session.runAttachments);
    session.runAttachments = attachments;
    final request = _requestFor(
      threadId,
      prompt,
      host.activeDocument,
      attachments,
      history,
    );

    final turn = session.turn = RunningTurn(_clock.id('turn'), prompt);
    session.progress = TurnProgress(chat, _clock, _l.progressStarting);
    session.offeredDraft = false;
    session.sources = TurnSources(chat);
    _update(
      threadId,
      (s) => s.copyWith(
        phase: AgentPhase.thinking,
        activity: () => _l.agentThinking,
        attachments: const [],
        error: () => null,
        startedAt: () => turn.startedAt,
        activityDetail: '',
      ),
    );
    _log(threadId, LogKind.request, prompt, {
      'sessionId': threadId,
      'document': request.document?.title,
      'currentPage': request.currentPage,
      'attachments': [for (final a in attachments) a.name],
      'history': request.history.length,
    });

    // The run answers to the server with the key it started with, to its end: the server keeps it under that
    // key, and a key changed meanwhile in the settings applies from the next run.
    final client = ref.read(agentClientProvider);
    final tools = ToolRunner(
      _TurnSurface(this, ref, threadId, turn, client),
      _clock,
      host,
      turn,
      session.approvals,
      ref.read(snapshotStoreProvider),
      host,
    );
    final reply = session.reply = StreamedReply(
      chat,
      _clock,
      (text) => _log(threadId, LogKind.text, clip(text), text),
    );
    final run = session.run = RunStream(
      client.run(request),
      onEvent: (event) =>
          _onEvent(threadId, event, reply, tools, host, turn, client),
      onError: (e) {
        reply.close();
        _fail(threadId, describeFailure(ref.read(l10nProvider), e));
      },
    );

    await run.done;
    if (!identical(session.turn, turn)) {
      return; // another turn or explicit cancellation owns the state
    }
    reply.close();
    session.draft.end();
    session.progress?.finish(
      _state(threadId).phase == AgentPhase.error
          ? CardStatus.error
          : CardStatus.done,
    );
    session.progress = null;
    session.reply = null;
    session.sources = null;
    session.turn = null;
    session.run = null;
    session.runAttachments = const [];
    _finishTurn(threadId, turn);
    if (_state(threadId).phase != AgentPhase.error) {
      _update(
        threadId,
        (s) => s.copyWith(phase: AgentPhase.idle, activity: () => null),
      );
    }
  }

  /// What one event of the run does: text and cards go to the chat, a tool call is executed and answered.
  Future<void> _onEvent(
    String threadId,
    AgentEvent event,
    StreamedReply reply,
    ToolRunner tools,
    ThreadToolHost host,
    RunningTurn turn,
    AgentClient client,
  ) async {
    switch (event) {
      case AgentStatusEvent(
        :final kind,
        :final label,
        :final detail,
        :final quiet,
      ):
        // Which step is a heartbeat is the server's word (QUIET_STEPS), never guessed here.
        final operational = !quiet;
        _update(
          threadId,
          (s) => s.copyWith(
            activity: () => operational
                ? label
                : _state(threadId).activity ??
                      ConversationPresentation.activity(_l, kind),
            activityDetail: operational ? detail : null,
          ),
        );
        if (operational) _session(threadId).progress?.observe(event);
        _log(
          threadId,
          LogKind.status,
          operational ? label : ConversationPresentation.activity(_l, kind),
          {'label': label, 'detail': detail},
        );
        if (kind == 'degraded' &&
            detail.isNotEmpty &&
            turn.notices.add(detail)) {
          _session(threadId).chat.addMessage(
            _cards.note('**${_l.agentMaterialWarning}**\n\n$detail'),
          );
        }
      case AgentTextDelta(:final text):
        reply.add(text);
      case AgentDraftEvent():
        reply.close();
        final session = _session(threadId);
        if (!session.offeredDraft) {
          session.offeredDraft = true;
          final ui = ref.read(uiProvider);
          if (ref.read(workspaceProvider).activeThreadId == threadId &&
              ui.section == AppSection.chat && ui.panelFits && !ui.panelShown) {
            ref.read(uiProvider.notifier).showPanel();
          }
        }
        session.draft.add(event);
      case AgentToolCall():
        reply.close();
        _session(threadId).progress?.add(
          'operation:${event.id}',
          describeToolCall(_l, event.name, event.arguments),
        );
        try {
          await tools.run(event);
        } catch (e, stack) {
          // The server waits for every call's result: an app bug here must not leave the run hanging.
          debugPrint('Daylex: tool ${event.name} crashed: $e\n$stack');
          _log(threadId, LogKind.error, _l.operationFailed, {
            'tool': event.name,
            'error': '$e',
          });
          await _submit(
            client,
            threadId,
            event,
            ToolResult.error("Errore interno dell'app: $e"),
          );
        } finally {
          if (identical(_sessions[threadId]?.turn, turn)) _session(threadId).draft.applied(event.name);
        }
      case AgentUiEvent(:final component, :final props):
        reply.close();
        _addComponent(
          threadId,
          component,
          props,
          fallback: host.activeDocument,
          allowed: UiComponents.fromAgent,
        );
      case AgentPlanEvent(:final items):
        reply.close(); // what the assistant understood is a message of its own, before its reply
        _session(threadId).progress?.plan(items);
      case AgentDone():
        reply.close();
        _session(threadId).draft.end();
        _log(threadId, LogKind.done, _l.logRunFinished);
      case AgentEvidenceEvent(:final audit):
        reply.close();
        _addComponent(threadId, UiComponents.evidence, audit);
      case AgentVariablesEvent(:final values):
        _update(threadId, (s) => s.copyWith(values: {...s.values, ...values}));
        _scheduleSave(threadId);
      case AgentFailure(:final message):
        reply.close();
        _session(threadId).draft.end();
        _fail(threadId, message);
    }
  }

  AgentRequest _requestFor(
    String threadId,
    String prompt,
    PaperDocument? doc,
    List<AgentAttachment> attachments,
    List<AgentTurn> history,
  ) {
    final viewer = ref.read(viewerProvider);
    final onScreen =
        doc != null && ref.read(activeDocumentProvider)?.id == doc.id;
    return AgentRequest(
      sessionId: threadId,
      prompt: prompt,
      document: doc,
      currentPage: onScreen && viewer.pageCount > 0 ? viewer.page : null,
      attachments: attachments,
      history: history,
    );
  }

  void cancel(String threadId) {
    final session = _sessions[threadId];
    final run = session?.run;
    if (session == null || run == null) return;
    run.stop();
    session.reply?.close();
    session.reply = null;
    session.draft.end();
    session.sources = null;
    session.progress?.finish(CardStatus.rejected);
    session.progress = null;
    if (session.turn case final turn?) _finishTurn(threadId, turn);
    session.run = null;
    for (final id in session.approvals.pending) {
      resolveApproval(threadId, id, approved: false);
    }
    session.runAttachments = const [];
    session.turn = null;
    session.chat.addMessage(_cards.note('_${_l.agentStopped}._'));
    _log(threadId, LogKind.error, _l.logStoppedByUser);
    _update(
      threadId,
      (s) => s.copyWith(phase: AgentPhase.idle, activity: () => null),
    );
  }

  /// Answers an [UiComponents.approval] card. [expired]: nobody answered while the server still waited.
  void resolveApproval(
    String threadId,
    String approvalId, {
    required bool approved,
    bool expired = false,
  }) => _sessions[threadId]?.approvals.resolve(
    approvalId,
    approved: approved,
    expired: expired,
  );

  /// Reverts the changes a turn made to [documentId], as an undoable step.
  /// Takes [documentId] back to before [turnId], only while it is still what the turn left ([canUndoTurn]): a
  /// later change, the user's or another turn's, is never undone with it. The turn's summary then says it was
  /// undone, for good.
  void undoTurn(String threadId, String turnId, String documentId) {
    final change = _state(threadId).turns.where((t) => t.id == turnId).firstOrNull?.changes[documentId];
    final current = ref.read(workspaceProvider).documents[documentId];
    if (change == null || current == null || !canUndoTurn(change.$2, current)) return;
    final doc = ref.read(snapshotStoreProvider).get(change.$1);
    if (doc == null) return;
    ref.read(workspaceProvider.notifier).restore(doc, label: _l.agentUndoTurn);
    final chat = _session(threadId).chat;
    for (final m in chat.messages) {
      final data = m.customProperties?['resultData'];
      if (m.customProperties?['resultKind'] == UiComponents.changeSummary &&
          data is Map &&
          data['turnId'] == turnId &&
          data['documentId'] == documentId) {
        chat.updateMessage(ChatCards.rich(UiComponents.changeSummary, ChatLog.idOf(m), m.createdAt,
            text: m.text, data: {...data.cast<String, dynamic>(), 'reverted': true}));
      }
    }
    _log(threadId, LogKind.result, _l.logReverted(doc.title));
  }

  /// Whether [current] is still the version a turn left ([after], its snapshot id), so that undoing the turn
  /// undoes nothing else.
  static bool canUndoTurn(String? after, PaperDocument current) => after == SnapshotStore.idOf(current);

  // -- what a turn shows ----------------------------------------------------------

  Future<void> _submit(
    AgentClient client,
    String threadId,
    AgentToolCall call,
    ToolResult result,
  ) async {
    try {
      await client.submitToolResult(threadId, call.id, result.toJson());
    } catch (e) {
      _log(
        threadId,
        LogKind.error,
        _l.logReportFailed(_l.failureUnexpected),
        '$e',
      );
    }
  }

  /// Adds a rich component, snapshotting the document it shows if needed. A kind outside [allowed] is logged
  /// and dropped.
  void _addComponent(
    String threadId,
    String kind,
    Map<String, dynamic> props, {
    PaperDocument? fallback,
    Set<String> allowed = UiComponents.all,
  }) {
    if (!allowed.contains(kind)) {
      _log(threadId, LogKind.error, _l.logUnknownComponent(kind), props);
      return;
    }
    var data = props;
    if (UiComponents.documentBound.contains(kind) &&
        props['snapshot'] == null) {
      final docId = props['documentId'] is String
          ? props['documentId'] as String
          : null;
      final doc = docId == null
          ? fallback
          : ref.read(workspaceProvider).documents[docId];
      if (doc != null) {
        data = {
          ...props,
          'documentId': doc.id,
          'snapshot': ref.read(snapshotStoreProvider).put(doc),
        };
      }
    }
    final session = _session(threadId);
    final message = _cards.component(kind, data);
    // A turn's norms and sources are one card of each, however many tasks found them (rfc/114).
    if (session.sources case final sources?) {
      sources.show(kind, message);
    } else {
      session.chat.addMessage(message);
    }
    _log(threadId, LogKind.ui, _l.componentLabel(kind), props);
  }

  void _finishTurn(String threadId, RunningTurn turn) {
    final closed = turn.close(ref.read(snapshotStoreProvider).put);
    if (closed == null) return;
    final (record, summaries) = closed;
    for (final summary in summaries) {
      _addComponent(threadId, UiComponents.changeSummary, {
        ...summary,
        'threadId': threadId,
      });
    }
    _update(threadId, (s) => s.copyWith(turns: [...s.turns, record]));
    _scheduleSave(threadId);
  }

  void _fail(String threadId, String message) {
    _session(threadId).chat.addMessage(_cards.failure(message));
    _log(threadId, LogKind.error, message);
    _update(
      threadId,
      (s) => s.copyWith(
        phase: AgentPhase.error,
        activity: () => null,
        error: () => message,
      ),
    );
  }
}

/// What the tool calls of one turn reach of their chat.
class _TurnSurface implements ToolSurface {
  _TurnSurface(
    this._agent,
    this._ref,
    this._threadId,
    this._turn,
    this._client,
  );

  final AgentController _agent;
  final Ref _ref;
  final String _threadId;
  final RunningTurn _turn;
  final AgentClient _client;

  @override
  ChatLog get chat => _agent._session(_threadId).chat;

  @override
  bool get live => identical(_agent._sessions[_threadId]?.turn, _turn);

  @override
  Future<String?> convertPdf(String sha) async {
    final client = _client;
    if (client is! HttpAgentClient || !live) return null;
    final bytes = await client.convertedPdf(_threadId, sha);
    if (!_ref.mounted || !live) return null;
    return _ref.read(exportServiceProvider).saveConversion(bytes);
  }

  @override
  AppLocalizations get l10n => _ref.read(l10nProvider);

  @override
  void phase(AgentPhase phase, String activity) => _agent._update(
    _threadId,
    (s) =>
        s.copyWith(phase: phase, activity: () => activity, activityDetail: ''),
  );

  @override
  void log(String kind, String summary, [Object? payload]) =>
      _agent._log(_threadId, kind, summary, payload);

  @override
  void show(String kind, Map<String, dynamic> props) =>
      _agent._addComponent(_threadId, kind, props);

  @override
  void reveal(String documentId, int page) =>
      revealPage(_ref, _threadId, documentId, page);

  @override
  Future<void> report(AgentToolCall call, ToolResult result) =>
      _agent._submit(_client, _threadId, call, result);
}
