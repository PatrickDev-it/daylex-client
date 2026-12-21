import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:isolate';
import 'dart:math';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart';
import 'package:cryptography/dart.dart';

import '../domain/agent_protocol.dart';

typedef Json = Map<String, dynamic>;
typedef Transport = Future<(int, String)> Function(
  String verb,
  String path,
  Map<String, String> query,
  List<int> bytes,
  Json? body,
);

String _hex(List<int> data) =>
    data.map((n) => n.toRadixString(16).padLeft(2, '0')).join();
Future<String> _digest(List<int> bytes) async =>
    _hex((await const DartSha256().hash(bytes)).bytes);
Future<String> fileDigest(String path) => Isolate.run(() async {
  final sink = const DartSha256().newHashSink();
  await for (final bytes in File(path).openRead()) {
    sink.add(bytes);
  }
  sink.close();
  return _hex((await sink.hash()).bytes);
});
Future<String> partDigest(Uint8List bytes) => Isolate.run(() => _digest(bytes));

class Outbox {
  Outbox(this.root, this.account);
  final Directory root;
  final String account;
  final _cipher = AesGcm.with256bits();
  Future<SecretKey> get _key async => SecretKey(
    (await Sha256().hash(utf8.encode('daylex-outbox-v1/$account'))).bytes,
  );
  Future<Directory> get directory async =>
      Directory('${root.path}/outbox/${await _digest(utf8.encode(account))}');
  Future<File> file(String session, String path) async => File(
    '${(await directory).path}/${await _digest(utf8.encode(jsonEncode([session, path])))}.box',
  );
  Future<void> put(Json value) async {
    final dst = await file(value['session'], value['path']);
    await dst.parent.create(recursive: true);
    final box = await _cipher.encrypt(
      utf8.encode(jsonEncode(value)),
      secretKey: await _key,
    );
    final tmp = File('${dst.path}.${Random.secure().nextInt(1 << 32)}.new');
    await tmp.writeAsBytes(box.concatenation(), flush: true);
    await tmp.rename(dst.path);
  }

  Future<void> remove(String session, String path) async {
    final f = await file(session, path);
    if (await f.exists()) await f.delete();
  }

  Future<List<Json>> pending() async {
    final dir = await directory;
    if (!await dir.exists()) return [];
    final result = <Json>[];
    await for (final f in dir.list(followLinks: false)) {
      if (f is! File || !f.path.endsWith('.box')) continue;
      final decoded = await _read(f);
      if (decoded != null) result.add(decoded);
    }
    return result;
  }

  Future<Json?> _read(File f) async {
    try {
      final box = SecretBox.fromConcatenation(
        await f.readAsBytes(),
        nonceLength: 12,
        macLength: 16,
      );
      final raw = await _cipher.decrypt(box, secretKey: await _key);
      return jsonDecode(utf8.decode(raw)) as Json;
    } on PathNotFoundException {
      return null;
    }
  }
}

class UploadPaused implements Exception {}

class _Transient implements Exception {}

class MultipartUpload {
  MultipartUpload(
    this.outbox,
    this.send, {
    this.budget = const Duration(minutes: 90),
    this.failureLimit = 5,
  });
  final Outbox outbox;
  final Transport send;
  final Duration budget;
  final int failureLimit;
  final _random = Random();
  final _clock = Stopwatch();
  int window = 2, lanes = 2, failures = 0;
  bool cancelled = false;

  Future<Json?> _request(
    String verb,
    String path, {
    Map<String, String> query = const {},
    List<int> bytes = const [],
    Json? body,
    bool fallback = false,
  }) async {
    if (cancelled || _clock.elapsed >= budget) throw UploadPaused();
    final (code, raw) = await send(
      verb,
      path,
      query,
      bytes,
      body,
    ).timeout(budget - _clock.elapsed);
    if (code == 404 && fallback) return null;
    if (code == 408 || code == 429 || code >= 500) throw _Transient();
    if (code != 200) throw StateError('Trasferimento HTTP $code');
    return jsonDecode(raw) as Json;
  }

  Future<Json> status(String session, String id) async => (await _request(
    'GET',
    '/v1/sessions/${Uri.encodeComponent(session)}/documents/$id/manifest',
  ))!;

  Future<Json?> upload(
    String session,
    AgentAttachment item,
    void Function(Json) progress,
  ) async {
    _clock.start();
    final path = item.localPath!;
    final file = File(path);
    final size = await file.length();
    if (size < 1 || size > maxFileBytes) {
      throw const FileSystemException('Dimensione non valida');
    }
    final record = <String, dynamic>{
      'upload_state': 'queued',
      'path': path,
      'session': session,
      'size': size,
      'name': item.name,
      'mimeType': item.mimeType,
      'updated': DateTime.now().toUtc().toIso8601String(),
    };
    final checkpoint = await outbox._read(await outbox.file(session, path));
    final modified = (await file.lastModified()).microsecondsSinceEpoch;
    record['modified'] = modified;
    if (checkpoint == null) await outbox.put(record);
    final id = await fileDigest(path);
    if ((checkpoint?['document_id'] != null && checkpoint!['document_id'] != id) ||
        (checkpoint?['modified'] != null && checkpoint!['modified'] != modified) ||
        (await file.lastModified()).microsecondsSinceEpoch != modified) {
      throw const FileSystemException('File modificato. Rimuovi e seleziona nuovamente il file.');
    }
    record['document_id'] = id;
    final base = '/v1/sessions/${Uri.encodeComponent(session)}/documents';
    final doc = '$base/$id';
    Json? state;
    var acknowledged = 0;
    while (true) {
      try {
        if (state == null) {
          state = await _request('GET', '$doc/manifest', fallback: true);
          if (state?['storage_state'] == 'corrupt') state = null;
          state ??= await _request(
            'POST',
            '$base/pre-upload',
            fallback: true,
            body: {
              'name': item.name,
              'mimeType': item.mimeType,
              'sha256': id,
              'size': size,
            },
          );
          if (state == null) {
            await outbox.remove(session, path);
            return null;
          }
        }
        if (state['document_id'] != id || state['size'] != size) {
          throw const FormatException('Manifest incoerente');
        }
        if (state['upload_state'] == 'uploaded' &&
            const [
              'persisted',
              'deduplicated',
            ].contains(state['storage_state'])) {
          await outbox.remove(session, path);
          progress(state);
          return state;
        }
        final upload = state['upload_id'] as String;
        final unit = state['chunk_bytes'] as int;
        final count = (size + unit - 1) ~/ unit;
        final have = (state['parts'] as List).cast<int>().toSet();
        final received = have.fold<int>(
          0,
          (n, i) => n + min(unit, size - i * unit),
        );
        if (received > acknowledged) {
          failures = 0;
          acknowledged = received;
        }
        record.addAll({
          ...state,
          'updated': DateTime.now().toUtc().toIso8601String(),
        });
        await outbox.put(record);
        if (cancelled) throw UploadPaused();
        progress({...state, 'received': received});
        if (have.length == count) {
          state = await _request(
            'POST',
            '$doc/complete',
            query: {'upload': upload},
          );
          continue;
        }
        final wave = <Future<List<int>>>[];
        final timer = Stopwatch()..start();
        for (int i = 0; i < count && wave.length < lanes;) {
          if (have.contains(i)) {
            i++;
            continue;
          }
          final start = i;
          while (i < count && !have.contains(i) && i - start < window) {
            i++;
          }
          final length = min(size, i * unit) - start * unit;
          wave.add(() async {
            final input = await file.open();
            late Uint8List data;
            try {
              await input.setPosition(start * unit);
              data = await input.read(length);
              if (data.length != length) {
                throw const FileSystemException('File modificato');
              }
            } finally {
              await input.close();
            }
            final res = await _request(
              'PUT',
              '$doc/parts/$start',
              query: {'upload': upload, 'sha256': await partDigest(data)},
              bytes: data,
            );
            return (res!['confirmed'] as List).cast<int>();
          }());
        }
        for (final confirmed in await Future.wait(wave)) {
          have.addAll(confirmed);
        }
        state['parts'] = have.toList()..sort();
        if (timer.elapsedMilliseconds < 1600) {
          window = min(8, window + 1);
          lanes = min(3, lanes + 1);
        }
        if (timer.elapsedMilliseconds > 6000) {
          window = max(1, window ~/ 2);
          lanes = 2;
        }
      } catch (e) {
        if (e is! _Transient && e is! IOException && e is! TimeoutException) {
          rethrow;
        }
        window = 1;
        lanes = 1;
        if (++failures >= failureLimit ||
            _clock.elapsed >= budget ||
            cancelled) {
          record['upload_state'] = 'paused_offline';
          record['updated'] = DateTime.now().toUtc().toIso8601String();
          await outbox.put(record);
          throw UploadPaused();
        }
        await Future<void>.delayed(
          Duration(
            milliseconds: 250 + _random.nextInt(min(8000, 250 << failures)),
          ),
        );
        state = null;
      }
    }
  }
}
