import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' show Locale;

import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/agent/data/http_agent_client.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/l10n/app_localizations.dart';

/// A run outlives its connection (rfc/117): the app asks for a resumable run, reads again from the line after the
/// last it parsed when the connection drops, and says Stop to the server instead of leaving it to the drop.
void main() {
  /// A server whose run [answer]s each request but Stop, which it takes and passes to [onStop]; every request is
  /// recorded as `METHOD path?query`.
  Future<(HttpAgentClient, List<String>)> serve(
    Future<void> Function(HttpRequest request) answer, {
    void Function(String body)? onStop,
  }) async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(() => server.close(force: true));
    final seen = <String>[];
    server.listen((request) async {
      final body = await utf8.decoder.bind(request).join();
      seen.add('${request.method} ${request.uri}');
      if (request.uri.path == runStopPath.replaceFirst('{session_id}', 's1')) {
        onStop?.call(body);
        request.response.write('{}');
        return request.response.close();
      }
      await answer(request);
    });
    final client = HttpAgentClient(
      AgentServerConfig(url: Uri.parse('http://127.0.0.1:${server.port}'), token: 'test'),
      l10n: () => lookupAppLocalizations(const Locale('it')),
    );
    addTearDown(client.close);
    return (client, seen);
  }

  /// Answers the run with its id and [lines], then drops the connection before the body it announced is over.
  Future<void> startAndDrop(HttpRequest request, String lines) async {
    expect(request.headers.value(resumeHeader), '1');
    request.response
      ..contentLength = 1 << 20
      ..headers.set(runIdHeader, 'r1');
    final socket = await request.response.detachSocket();
    socket.write(lines);
    await socket.flush();
    socket.destroy();
  }

  Future<void> reply(HttpRequest request, String body, {int status = HttpStatus.ok}) async {
    request.response
      ..statusCode = status
      ..write(body);
    await request.response.close();
  }

  const request = AgentRequest(sessionId: 's1', prompt: 'ciao');
  const a = '{"type":"text","text":"a"}\n';
  const rest = '{"type":"text","text":"b"}\n{"type":"done"}\n';

  test('a dropped connection is read again from the line after the last parsed, and the run ends as written', () async {
    final (client, seen) = await serve(
      (request) => request.method == 'POST' ? startAndDrop(request, a) : reply(request, rest),
    );
    final events = await client.run(request).toList();
    expect([for (final e in events) e is AgentTextDelta ? e.text : e.runtimeType], ['a', 'b', AgentDone]);
    expect(seen, ['POST $runsPath', 'GET /v1/agent/runs/s1/events?run=r1&after=1']);
  });

  test('a run the server no longer has ends with a failure', () async {
    final (client, _) = await serve(
      (request) =>
          request.method == 'POST' ? startAndDrop(request, a) : reply(request, '', status: HttpStatus.notFound),
    );
    final events = await client.run(request).toList();
    expect(events.first, isA<AgentTextDelta>());
    expect(events.last, isA<AgentFailure>());
  });

  /// Answers the run with its id and a line nobody can read, and ends the answer there.
  Future<void> startUnreadable(HttpRequest request) async {
    request.response.headers.set(runIdHeader, 'r1');
    return reply(request, '{"type":"te\n');
  }

  test('a line that cannot be read is asked for once more, from where it was', () async {
    final (client, seen) = await serve(
      (request) => request.method == 'POST' ? startUnreadable(request) : reply(request, a + rest),
    );
    final events = await client.run(request).toList();
    expect([for (final e in events) e is AgentTextDelta ? e.text : e.runtimeType], ['a', 'b', AgentDone]);
    expect(seen.last, 'GET /v1/agent/runs/s1/events?run=r1&after=0');
  });

  test('the same line unreadable twice ends the run', () async {
    final (client, seen) = await serve(
      (request) => request.method == 'POST' ? startUnreadable(request) : reply(request, '{"type":"te\n'),
    );
    final events = await client.run(request).toList();
    expect(events.single, isA<AgentFailure>());
    expect(seen.where((r) => r.startsWith('GET')), hasLength(1));
  });

  test('stopping a run says so to the server, naming the run', () async {
    final stopped = Completer<String>();
    final held = Completer<void>();
    addTearDown(() => held.isCompleted ? null : held.complete());
    final (client, _) = await serve(onStop: stopped.complete, (request) async {
      request.response
        ..bufferOutput = false
        ..headers.set(runIdHeader, 'r1')
        ..write(a);
      await request.response.flush();
      await held.future;
    });
    late StreamSubscription<AgentEvent> run;
    run = client.run(request).listen((_) => run.cancel());
    expect(jsonDecode(await stopped.future.timeout(const Duration(seconds: 10))), {'run': 'r1'});
  });

  test('a server that names no run ends it at the drop, as before', () async {
    final (client, seen) = await serve((request) async {
      request.response.contentLength = 1 << 20;
      final socket = await request.response.detachSocket();
      socket.write(a);
      await socket.flush();
      socket.destroy();
    });
    final events = await client.run(request).toList();
    expect(events.last, isA<AgentFailure>());
    expect(seen, hasLength(1));
  });

  test('a resume is tried again sooner first, then every 15 seconds', () {
    expect([for (var i = 1; i <= 6; i++) resumeRetryDelay(i).inSeconds], [1, 2, 4, 8, 15, 15]);
  });
}
