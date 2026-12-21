import 'dart:async';
import 'dart:convert';
import '../../../core/platform/http_transport.dart';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';

import '../../../core/platform/user_dirs.dart';
import '../../../l10n/app_localizations.dart';
import '../../access/desktop_credentials.dart';
import '../../document/model/document.dart';
import '../../document/model/document_review.dart';
import '../domain/agent_protocol.dart';
import 'server_endpoint.g.dart';
import '../../storage/local_store.dart';
import 'multipart.dart';

/// Where the agent server lives and how to authenticate to it.
///
/// The server is [publicServerUrl], built in from the server's deploy
/// configuration. The access key is the one the lawyer entered in the settings,
/// kept in the OS credential vault. On a developer's
/// machine `DAYLEX_URL` / `DAYLEX_TOKEN`, or a `"url"` in the legacy config,
/// name another server (a tunnel, the host's own token).
class AgentServerConfig {
  const AgentServerConfig({required this.url, required this.token});

  final Uri url;
  final String token;

  /// Optional endpoint override. Credentials belong only to DesktopCredentials.
  static File? get file {
    if (kIsWeb) return null;
    return serverConfigFile();
  }

  /// The configured server. Throws [AgentConfigException] with what is wrong,
  /// in words the lawyer can pass on, when there is none or it cannot be used:
  /// a lawyer must never get the offline mock's answers believing they are the
  /// agent's.
  static AgentServerConfig load(AppLocalizations l) {
    final (url, token, source) = _read(l);
    if (token == null || token.isEmpty) {
      throw AgentConfigException(l.serverKeyMissing);
    }
    return AgentServerConfig(
      url: validateAddress(url, source, l),
      token: token,
    );
  }

  /// The server the app talks to, whether or not a key was entered.
  static Uri server(AppLocalizations l) {
    final (url, _, source) = _read(l);
    return validateAddress(url, source, l);
  }

  static (String?, String?, String) _read(AppLocalizations l) {
    final env = kIsWeb ? const <String, String>{} : Platform.environment;
    var url = kIsWeb ? Uri.base.origin : kReleaseMode ? null : env['DAYLEX_URL'];
    var token = kReleaseMode ? null : env['DAYLEX_TOKEN'];
    var source = 'DAYLEX_URL / DAYLEX_TOKEN';
    final file = AgentServerConfig.file;
    if (url == null && token == null && file != null && file.existsSync()) {
      source = file.path;
      try {
        final json = jsonDecode(file.readAsStringSync());
        url = json is Map ? json['url'] as String? : null;
      } on Object {
        throw AgentConfigException(l.serverConfigUnreadable(source));
      }
    }
    return (url, token ?? DesktopCredentials.instance.key, source);
  }

  static Uri validateAddress(String? url, String source, AppLocalizations l) {
    final address = url == null || url.isEmpty ? publicServerUrl : url;
    if (address == null) {
      throw AgentConfigException(l.serverAddressMissing(source));
    }
    final uri = Uri.tryParse(address);
    if (uri == null ||
        !(uri.isScheme('http') || uri.isScheme('https')) ||
        uri.host.isEmpty) {
      throw AgentConfigException(l.serverAddressInvalid(source, address));
    }
    final loopback =
        uri.host == 'localhost' || uri.host == '127.0.0.1' || uri.host == '::1';
    if (uri.isScheme('http') && !loopback) {
      throw AgentConfigException(l.serverAddressInvalid(source, address));
    }
    return uri;
  }

  /// Asks the server whether it takes [key]: [KeyCheck.unverified], with why,
  /// when it cannot say (unreachable, or off for now).
  static Future<(KeyCheck, String?)> check(
    String key,
    AppLocalizations l,
  ) async {
    final Uri url;
    try {
      url = server(l);
    } on AgentConfigException catch (e) {
      return (KeyCheck.unverified, e.message);
    }
    final http = _newHttpClient();
    try {
      final request = _authorize(
        await http.getUrl(url.resolve('/v1/tools')),
        key,
      );
      final response = await request.close().timeout(
        const Duration(seconds: 20),
      );
      final bytes = <int>[];
      await for (final chunk in response.timeout(const Duration(seconds: 20))) {
        bytes.addAll(chunk);
        if (bytes.length > 1024 * 1024) throw const FormatException('key check response');
      }
      final body = utf8.decode(bytes);
      return switch (response.statusCode) {
        HttpStatus.ok => (KeyCheck.accepted, null),
        HttpStatus.unauthorized ||
        HttpStatus.forbidden ||
        426 => (KeyCheck.rejected, _serverDetail(l, body, response.statusCode)),
        final status => (KeyCheck.unverified, _serverDetail(l, body, status)),
      };
    } on Object catch (e) {
      return (KeyCheck.unverified, connectionProblem(l, e, url));
    } finally {
      http.close(force: true);
    }
  }

  /// Keeps [key] as the app's access key, and a server address the file
  /// already names.
  static Future<void> saveKey(String key, AppLocalizations l) =>
      DesktopCredentials.instance.save(key, accepted: true, disclosure: true);

  /// Discards a saved server override while retaining the lawyer's access key.
  /// Environment overrides are managed by the operator, not by this setting.
  static void resetAddress(AppLocalizations l, {File? configFile}) {
    if (kIsWeb) return;
    if (Platform.environment['DAYLEX_URL'] case final String override
        when override.isNotEmpty) {
      throw AgentConfigException(l.serverAddressEnvironmentOverride);
    }
    final file = configFile ?? AgentServerConfig.file;
    if (file == null || !file.existsSync()) return;
    try {
      final saved = jsonDecode(file.readAsStringSync());
      if (saved is! Map<String, dynamic>) {
        throw const FormatException('server.json');
      }
      if (!saved.containsKey('url')) return;
      saved.remove('url');
      file.writeAsStringSync(const JsonEncoder.withIndent('  ').convert(saved));
    } on Object {
      throw AgentConfigException(l.serverConfigUnreadable(file.path));
    }
  }
}

/// One connection kept across messages: Dart drops an idle one after 15 s, and a lawyer reading the reply takes
/// longer, so the next message paid a new TLS handshake (~100 ms). Two minutes stays under Caddy's 5-minute idle
/// timeout, so the server never closes a connection the app still counts as reusable.
HttpClient _newHttpClient() => serverHttpClient()
  ..connectionTimeout = const Duration(seconds: 10)
  ..idleTimeout = const Duration(minutes: 2);

/// The token, and the protocol version: a server that speaks another one
/// refuses the request instead of misreading it.
HttpClientRequest _authorize(HttpClientRequest request, String token) {
  DesktopCredentials.instance.authorize(request);
  request.headers
    ..set(HttpHeaders.authorizationHeader, 'Bearer $token')
    ..set(protocolHeader, '$protocolVersion');
  return request;
}

/// What the server said of an access key before the app keeps it: a rejected
/// key is not activated; an unavailable service must be retried before activation.
enum KeyCheck { accepted, rejected, unverified }

/// Why the server could not be reached, in words for the lawyer. No address in
/// it: a socket error names the server's IP.
String connectionProblem(AppLocalizations l, Object e, Uri server) {
  if (e is SocketException) {
    final refused =
        e.osError?.errorCode == 10061 || e.osError?.errorCode == 111;
    final local = server.host == 'localhost' || server.host == '127.0.0.1';
    return refused && local ? l.connectionLocalOff : l.connectionUnreachable;
  }
  if (e is TlsException) return l.connectionTls;
  if (e is TimeoutException) return l.connectionTimeout;
  if (e is HttpException) return l.failureUnreachable;
  // Not a network problem: say so, so a bug is not mistaken for an outage.
  return l.failureUnexpected;
}

class AgentConfigException implements Exception {
  const AgentConfigException(this.message);
  final String message;

  @override
  String toString() => message;
}

/// What runs when no server can be used: every request ends at once with
/// [problem], and the app says it is not connected.
class UnavailableAgentClient implements AgentClient {
  const UnavailableAgentClient(this.problem);

  @override
  final String problem;

  @override
  String get displayName => 'Non collegato';

  @override
  bool get isMock => false;

  @override
  Stream<AgentEvent> run(AgentRequest request) =>
      Stream.value(AgentFailure(problem));

  @override
  Future<void> submitToolResult(
    String sessionId,
    String callId,
    Map<String, dynamic> result,
  ) async {}

  /// Nothing to upload to: the attachment stays on the chat, sent with the
  /// run once a server is configured.
  @override
  Future<AttachmentCard?> uploadAttachment(
    String sessionId,
    AgentAttachment attachment,
  ) async => null;

  @override
  Future<void> deleteAttachment(String sessionId, String name) async {}

  @override
  Future<void> deleteCaseFile(String sessionId) async {}

  @override
  Future<SourceDocument?> readSource(
    String sessionId,
    String name,
    int page, {
    bool includeOriginal = true,
  }) async => throw HttpException(problem);
}

/// A failure of a request to the server, in words for the lawyer: the server's
/// own message (as it wrote it) without the exception's type before it.
String describeFailure(AppLocalizations l, Object e) => switch (e) {
  HttpException(:final message) => message,
  SocketException() => l.failureUnreachable,
  TlsException() => l.failureTls,
  TimeoutException() => l.failureTimeout,
  _ => l.failureUnexpected,
};

/// The longest a run's stream may stay silent. The server pings every 15 s
/// while a run waits (for a model slot, a check, a tool result) and streams
/// while the model writes; only reading a long request is quiet, for a minute
/// at worst under load. Silence this long is a connection that died without
/// closing, and the lawyer would otherwise wait forever.
const streamIdleLimit = Duration(minutes: 3);

/// The wait before the try [attempt] to read again a run whose connection dropped: 1, 2, 4, 8 seconds, then every 15,
/// for as long as the server keeps the run ([resumeGrace]).
Duration resumeRetryDelay(int attempt) =>
    Duration(seconds: attempt >= 5 ? 15 : 1 << (attempt - 1));

/// How many times one step of an upload is tried while the server is busy or the network drops it: about three
/// minutes of waits in all, beyond the minute the server itself waits for room before it answers busy.
const uploadAttempts = 9;

/// The wait after the failed try [attempt] of a step of an upload: 1, 2, 4… seconds, at most a minute.
Duration uploadRetryDelay(int attempt) =>
    Duration(seconds: attempt >= 7 ? 60 : 1 << (attempt - 1));

/// [AgentClient] for the self-hosted agent server (`daylex_server`).
///
/// A run is one `POST /v1/agent/runs` whose response is NDJSON, one event per
/// line, kept open while the app executes tool calls; a dropped connection is
/// read again where it stopped (rfc/117). Cancelling the stream stops the run.
class HttpAgentClient implements AgentClient, DocumentReviewer {
  /// [l10n] is read at each use, so a language change reaches the next message.
  HttpAgentClient(this.config, {required this.l10n}) : _http = _newHttpClient();

  final AgentServerConfig config;
  final AppLocalizations Function() l10n;
  final HttpClient _http;
  static const multipart = bool.fromEnvironment('DAYLEX_MULTIPART', defaultValue: kReleaseMode);
  bool get progressive => multipart && !kIsWeb;
  late final outbox=Outbox(Directory(LocalStore.dataPath()),jsonEncode([config.url.toString(),config.token]));
  MultipartUpload transfer() => MultipartUpload(outbox,_transfer);
  Future<(int,String)> _transfer(String verb,String path,Map<String,String> query,List<int> bytes,Json? body) async {
    return _send(verb,path,query:query,bytes:bytes,json:body,deadline:Duration(seconds:verb=='POST'?120:45));
  }

  // The lawyer sees the product, never which model or which server runs it.
  @override
  String get displayName => 'Daylex';

  @override
  bool get isMock => false;

  @override
  String? get problem => null;

  @override
  Future<DocumentReview> reviewDocument(
    PaperDocument document, {
    Uint8List? pdf,
  }) async {
    final previous = _reviewTail;
    final released = Completer<void>();
    _reviewTail = released.future;
    await previous;
    _runs++;
    try {
      final request = await _post(documentReviewPath, {
        'document': document.toJson(),
        if (pdf != null) 'pdf': base64Encode(pdf),
      });
      final answer = await _answer(request)
          .timeout(const Duration(seconds: 190));
      return DocumentReview.fromJson(
        jsonDecode(answer) as Map<String, dynamic>,
      );
    } finally {
      released.complete();
      _runOver();
    }
  }

  Future<void> _reviewTail = Future<void>.value();

  /// Runs listened to and not over yet.
  var _runs = 0;
  var _closing = false;

  /// Lets the connections go once the runs already going are over: a run in progress when the settings
  /// replace this client (a new access key) keeps its stream and sends its tool results to its end.
  /// Requests already sent finish too; a new one fails.
  void close() {
    _closing = true;
    if (_runs == 0) _http.close();
  }

  void _runOver() {
    if (--_runs == 0 && _closing) _http.close();
  }

  Uri _endpoint(String path) => config.url.resolve(path);

  /// A JSON request, its length declared: the server refuses one too large before reading it, and keeps for it
  /// only that much of the memory every caller shares.
  Future<HttpClientRequest> _post(
    String path,
    Object body, {
    bool sourceLinks = false,
    bool resumable = false,
  }) async {
    final request = await _http.postUrl(_endpoint(path));
    _authorize(request, config.token).headers.contentType = ContentType.json;
    if (sourceLinks) request.headers.set('X-Source-Links-Version', '1');
    if (resumable) request.headers.set(resumeHeader, '1');
    final data = utf8.encode(jsonEncode(body));
    request.contentLength = data.length;
    request.add(data);
    return request;
  }

  /// Sends [request] and returns the body of the answer. Throws the server's own words when its status is not
  /// [HttpStatus.ok] or one of [also].
  Future<String> _answer(
    HttpClientRequest request, {
    Set<int> also = const {},
  }) async {
    final response = await request.close();
    final body = await utf8.decodeStream(response);
    if (response.statusCode != HttpStatus.ok &&
        !also.contains(response.statusCode)) {
      throw HttpException(_serverDetail(l10n(), body, response.statusCode));
    }
    return body;
  }

  static String _sessionPath(String sessionId, [String rest = '']) =>
      '/v1/sessions/${Uri.encodeComponent(sessionId)}$rest';

  /// A run is resumable (rfc/117): the server names it ([runIdHeader]) and goes on when the connection drops, and the
  /// lines after the last one read are asked for again ([runEventsPath]) as long as the server keeps the run
  /// ([resumeGrace]). Stopping is therefore said ([runStopPath]), never left to the dropped connection.
  @override
  Stream<AgentEvent> run(AgentRequest request) {
    HttpClientRequest? pending;
    StreamSubscription<String>? lines;
    late final StreamController<AgentEvent> events;
    // Every run the server finishes ends with `done` or `error`; a stream closing before either was cut short.
    var ended = false;
    var stopped = false;
    String? runId;
    // The whole lines read: a resumed reading starts after them. A line that does not parse is read once more
    // (the connection may have cut it); twice at the same place, it is the stream that is broken.
    var read = 0;
    int? unreadable;
    DateTime? droppedAt;

    Future<void> fail(String message) async {
      if (events.isClosed) return;
      events.add(AgentFailure(message));
      await events.close();
    }

    late final void Function(HttpClientResponse) follow;

    Future<void> resume(String problem) async {
      final id = runId;
      if (id == null || stopped) return fail(problem);
      final since = droppedAt ??= DateTime.now();
      for (var attempt = 1; ; attempt++) {
        await Future<void>.delayed(resumeRetryDelay(attempt));
        if (stopped || events.isClosed) return;
        if (DateTime.now().difference(since) > resumeGrace) return fail(problem);
        HttpClientRequest? http;
        try {
          http = pending = _authorize(
            await _http.getUrl(
              _endpoint(_runPath(runEventsPath, request.sessionId))
                  .replace(queryParameters: {'run': id, 'after': '$read'}),
            ),
            config.token,
          );
          final response = await http.close().timeout(resumeGrace);
          if (response.statusCode == HttpStatus.ok) return follow(response);
          await response.drain<void>();
          // The server no longer has the run: what it wrote after the drop is lost.
          if (response.statusCode == HttpStatus.notFound) return await fail(problem);
        } on Object {
          // Still unreachable, or no answer in time: tried again, longer after each time, while the grace lasts.
          http?.abort();
        }
      }
    }

    follow = (response) {
      lines = response
          .timeout(streamIdleLimit)
          .transform(utf8.decoder)
          .transform(const LineSplitter())
          .listen(
            (line) {
              final AgentEvent? event;
              try {
                event = _parse(line);
              } on Object catch (e) {
                unawaited(lines?.cancel());
                final again = unreadable != read;
                unreadable = read;
                unawaited(again ? resume(l10n().streamBroken('$e')) : fail(l10n().streamBroken('$e')));
                return;
              }
              read++;
              droppedAt = null;
              if (event == null || events.isClosed) return;
              ended = event is AgentDone || event is AgentFailure;
              events.add(event);
            },
            onError: (Object e) => resume(
              e is TimeoutException
                  ? l10n().streamSilent
                  : l10n().streamBroken('$e'),
            ),
            onDone: () => ended ? events.close() : resume(l10n().streamEnded),
            cancelOnError: true,
          );
    };

    events = StreamController<AgentEvent>(
      onListen: () async {
        _runs++;
        // Done when the run ends, as the server ended it or cut, or when it is cancelled.
        unawaited(events.done.whenComplete(_runOver));
        try {
          final http = pending = await _post(
            runsPath,
            request.toJson(),
            sourceLinks: true,
            resumable: true,
          );
          final response = await http.close();
          if (response.statusCode != HttpStatus.ok) {
            return await fail(
              _serverDetail(
                l10n(),
                await utf8.decodeStream(response),
                response.statusCode,
              ),
            );
          }
          // A server from before rfc/117 names no run: a dropped connection then ends it, as it always did.
          runId = response.headers.value(runIdHeader);
          follow(response);
        } on Object catch (e) {
          await fail(connectionProblem(l10n(), e, config.url));
        }
      },
      onCancel: () async {
        stopped = true;
        pending?.abort();
        await lines?.cancel();
        final id = runId;
        if (id != null && !ended) unawaited(_stopRun(request.sessionId, id));
      },
    );
    return events.stream;
  }

  /// Ends run [runId] of [sessionId] now: nobody waits for the answer, and a server out of reach stops it on its own
  /// once [resumeGrace] has passed with nobody reading it.
  Future<void> _stopRun(String sessionId, String runId) async {
    try {
      await _send('POST', _runPath(runStopPath, sessionId), json: {'run': runId});
    } on Object catch (e) {
      debugPrint('Daylex: could not stop run $runId: $e');
    }
  }

  static String _runPath(String template, String sessionId) =>
      template.replaceFirst('{session_id}', Uri.encodeComponent(sessionId));

  @override
  Future<void> submitToolResult(
    String sessionId,
    String callId,
    Map<String, dynamic> result,
  ) async {
    final request = await _post(
      '/v1/agent/runs/${Uri.encodeComponent(sessionId)}/tool-results',
      {'callId': callId, 'result': result},
    );
    await _answer(request);
  }

  /// A file on disk goes in chunks of [uploadChunkBytes], up to [maxFileBytes]: a scanned court file of
  /// gigabytes is never whole in memory, here or on the server. A file already in memory, or a server without the
  /// chunked routes, sends it whole, up to [maxInlineFileBytes].
  @override
  Future<AttachmentCard?> uploadAttachment(
    String sessionId,
    AgentAttachment attachment,
  ) async {
    final path = attachment.localPath;
    final size = path == null
        ? attachment.bytes.length
        : await File(path).length();
    if (size > maxFileBytes) {
      throw const FileSystemException('Il file supera il limite consentito.');
    }
    if (path != null && size > 0) {
      final card = await _uploadInChunks(sessionId, attachment, File(path), size);
      if (card != null) return card;
    }
    if (size > maxInlineFileBytes) {
      throw const FileSystemException('Il file supera il limite consentito.');
    }
    final bytes = path == null ? attachment.bytes : await File(path).readAsBytes();
    final request = await _post(_sessionPath(sessionId, '/attachments'), {
      'name': attachment.name,
      'mimeType': attachment.mimeType,
      'data': base64Encode(bytes),
    });
    final body = await _answer(request);
    return AttachmentCard.fromJson(jsonDecode(body) as Map<String, dynamic>);
  }

  /// [file] sent a chunk at a time, each resumed from what the server says arrived; then read into the case file.
  /// Null from a server that has no chunked routes yet.
  Future<AttachmentCard?> _uploadInChunks(
    String sessionId,
    AgentAttachment attachment,
    File file,
    int size,
  ) async {
    final uploads = _sessionPath(sessionId, '/uploads');
    final (status, begun) = await _retrying(
      () => _send(
        'POST',
        uploads,
        json: {'name': attachment.name, 'mimeType': attachment.mimeType, 'size': size},
      ),
    );
    if (status == HttpStatus.notFound) return null;
    final start = _expect(status, begun, const {HttpStatus.ok});
    final upload = '$uploads/${start['id']}';
    final limit = (start['chunkBytes'] as num?)?.toInt() ?? uploadChunkBytes;
    if (limit <= 0) throw const FormatException('Dimensione del blocco non valida.');
    // Bound the bytes at risk on a slow link. Grow only after a prompt acknowledgement.
    const first = 512 * 1024;
    final minimum = first.clamp(1, limit);
    var chunk = minimum;
    var offset = (start['received'] as num?)?.toInt() ?? 0;
    final input = await file.open();
    try {
      while (offset < size) {
        await input.setPosition(offset);
        final data = await input.read(size - offset < chunk ? size - offset : chunk);
        if (data.isEmpty) {
          throw const FileSystemException('Il file è cambiato durante l\'invio.');
        }
        final watch = Stopwatch()..start();
        final (status, body) = await _retrying(
          () => _send('PUT', upload, query: {'offset': '$offset'}, bytes: data),
        );
        if (watch.elapsed < const Duration(seconds: 2)) {
          chunk = (chunk * 2).clamp(1, limit);
        } else if (watch.elapsed > const Duration(seconds: 10)) {
          chunk = (chunk ~/ 2).clamp(minimum, limit);
        }
        // 409: a chunk whose answer was lost arrived after all; the server says from where to go on.
        offset = (_expect(status, body, const {HttpStatus.ok, HttpStatus.conflict})['received'] as num)
            .toInt();
      }
    } finally {
      await input.close();
    }
    final (done, card) = await _retrying(() => _send('POST', '$upload/complete'));
    return AttachmentCard.fromJson(_expect(done, card, const {HttpStatus.ok}));
  }

  /// One request of an upload, its length declared: its status and its body.
  Future<(int, String)> _send(
    String method,
    String path, {
    Map<String, String>? query,
    Object? json,
    List<int> bytes = const [],
    Duration? deadline,
  }) async {
    final request = _authorize(
      await _http.openUrl(method, _endpoint(path).replace(queryParameters: query)),
      config.token,
    );
    final data = json == null ? bytes : utf8.encode(jsonEncode(json));
    request.headers.contentType = json == null ? ContentType.binary : ContentType.json;
    request.contentLength = data.length;
    request.add(data);
    Future<(int,String)> finish() async {
      final response = await request.close();
      return (response.statusCode, await utf8.decodeStream(response));
    }
    if(deadline==null)return finish();
    return finish().timeout(deadline,onTimeout:(){
      request.abort();
      throw TimeoutException('Tempo di invio esaurito');
    });
  }

  /// [send] again while the server is busy (429, 503: every caller shares its memory and its reading queue) or
  /// the network drops it, waiting longer each time; the last answer or error otherwise.
  static Future<(int, String)> _retrying(
    Future<(int, String)> Function() send, {
    int attempts = uploadAttempts,
  }) async {
    for (var attempt = 1; ; attempt++) {
      try {
        final answer = await send();
        final busy = answer.$1 == HttpStatus.tooManyRequests ||
            answer.$1 == HttpStatus.serviceUnavailable;
        if (!busy || attempt >= attempts) return answer;
      } on IOException {
        if (attempt >= attempts) rethrow;
      }
      await Future<void>.delayed(uploadRetryDelay(attempt));
    }
  }

  /// The JSON of an answer whose status is one of [ok]; the server's own words otherwise.
  Map<String, dynamic> _expect(int status, String body, Set<int> ok) {
    if (!ok.contains(status)) {
      throw HttpException(_serverDetail(l10n(), body, status));
    }
    return jsonDecode(body) as Map<String, dynamic>;
  }

  @override
  Future<void> deleteAttachment(String sessionId, String name) => _delete(
    _sessionPath(sessionId, '/attachments/${Uri.encodeComponent(name)}'),
  );

  @override
  Future<void> deleteCaseFile(String sessionId) =>
      _delete(_sessionPath(sessionId, '/attachments'));

  /// A converted copy of the exact source in this conversation, never an editor snapshot.
  Future<Uint8List> convertedPdf(String sessionId, String sha, {bool original = false}) async {
    final uri = _endpoint(_sessionPath(sessionId, original ? '/source/file' : '/source/converted'))
        .replace(queryParameters: original ? {'name': 'sha256:$sha'} : {'sha': sha});
    final request = _authorize(await _http.getUrl(uri), config.token);
    final response = await request.close().timeout(const Duration(minutes: 2));
    if (response.statusCode != HttpStatus.ok) {
      await response.drain<void>();
      throw const FormatException('Conversione PDF non disponibile.');
    }
    final buffer = BytesBuilder(copy: false);
    await for (final part in response.timeout(const Duration(seconds: 30))) {
      if (buffer.length + part.length > maxInlineFileBytes) throw const FormatException('PDF troppo grande.');
      buffer.add(part);
    }
    final bytes = buffer.takeBytes();
    if (bytes.length < 5 || String.fromCharCodes(bytes, 0, 5) != '%PDF-') {
      throw const FormatException('PDF non valido.');
    }
    return bytes;
  }

  @override
  Future<SourceDocument?> readSource(
    String sessionId,
    String name,
    int page, {
    bool includeOriginal = true,
  }) async {
    final uri = _endpoint(_sessionPath(sessionId, '/source'))
        .replace(queryParameters: {'name': name, 'page': '$page'});
    final request = _authorize(await _http.getUrl(uri), config.token);
    final response = await request.close().timeout(const Duration(seconds: 30));
    final body = await utf8
        .decodeStream(response)
        .timeout(const Duration(seconds: 30));
    if (response.statusCode == HttpStatus.notFound) return null;
    if (response.statusCode != HttpStatus.ok) {
      throw HttpException(_serverDetail(l10n(), body, response.statusCode));
    }
    final data = jsonDecode(body) as Map<String, dynamic>;
    Uint8List? pdf;
    if (includeOriginal && data['hasOriginal'] == true) {
      try {
        // That page of the original alone: a court file of gigabytes is never downloaded to show one page.
        final fileUri = _endpoint(_sessionPath(sessionId, '/source/file'))
            .replace(queryParameters: {'name': name, 'page': '$page'});
        final fileRequest = _authorize(
          await _http.getUrl(fileUri),
          config.token,
        );
        final file = await fileRequest.close().timeout(
          const Duration(seconds: 30),
        );
        final bytes = await file
            .fold(
              BytesBuilder(copy: false),
              (buffer, bytes) => buffer..add(bytes),
            )
            .timeout(const Duration(seconds: 30));
        if (file.statusCode == HttpStatus.ok) pdf = bytes.takeBytes();
      } on Exception {
        // Keep the page's actual extracted text usable when the original cannot be downloaded.
      }
    }
    return SourceDocument(
      name: data['name'] as String,
      page: (data['page'] as num).toInt(),
      pages: (data['pages'] as num).toInt(),
      text: data['text'] as String? ?? '',
      pdfBytes: pdf,
      sourceId: data['sourceId'] as String? ?? '',
      hasOriginal: data['hasOriginal'] == true,
      unit: data['unit'] == 'section' ? 'section' : 'page',
    );
  }

  /// Throws when the server did not delete. A 404 counts as done: what had to
  /// go is not there (never read, or already expired).
  Future<void> _delete(String path) async {
    final request = _authorize(
      await _http.deleteUrl(_endpoint(path)),
      config.token,
    );
    await _answer(request, also: const {HttpStatus.notFound});
  }

  AgentEvent? _parse(String line) {
    if (line.trim().isEmpty) return null;
    final json = jsonDecode(line) as Map<String, dynamic>;
    Map<String, dynamic> map(Object? value) =>
        value is Map ? value.cast<String, dynamic>() : const {};
    return switch (json['type']) {
      'status' => AgentStatusEvent(
        json['label'] as String? ?? '',
        kind: json['kind'] as String? ?? '',
        detail: json['detail'] as String? ?? '',
        quiet: json['quiet'] as bool? ?? false,
      ),
      'text' => AgentTextDelta(json['text'] as String? ?? ''),
      'tool_call' => AgentToolCall(
        id: json['id'] as String,
        name: json['name'] as String,
        arguments: map(json['arguments']),
      ),
      'ui' => AgentUiEvent(json['component'] as String, map(json['props'])),
      'evidence' => AgentEvidenceEvent(map(json['audit'])),
      'draft' => AgentDraftEvent(
        json['name'] as String? ?? '',
        json['text'] as String? ?? '',
        reset: json['reset'] as bool? ?? false,
        call: json['call'] as int? ?? 0,
      ),
      'variables' => AgentVariablesEvent({
        for (final e in map(json['values']).entries)
          if (e.value is String) e.key: e.value as String,
      }),
      'plan' => AgentPlanEvent([
        for (final item in (json['items'] as List? ?? const []).whereType<Map>())
          if (item['text'] case final String text)
            (
              text: text,
              state: PlanStates.all.contains(item['state']) ? item['state'] as String : PlanStates.pending,
            ),
      ]),
      'done' => const AgentDone(),
      'error' => AgentFailure(
        json['message'] as String? ?? l10n().serverUnknownError,
      ),
      _ => null, // heartbeats and event types this app version does not know
    };
  }
}

/// The server's own words for a failed request (its `detail`), or a generic line when it gave none.
String _serverDetail(AppLocalizations l, String body, int status) {
  try {
    final detail = (jsonDecode(body) as Map<String, dynamic>)['detail'];
    if (detail is String) return detail;
    // A request the server will not take (422): which field, not a generic error.
    if (detail case [{'loc': List()}, ...]) {
      return l.serverRejectedRequest(l.requestData);
    }
  } on FormatException {
    // not JSON; fall through
  }
  return l.serverErrorStatus(status);
}
