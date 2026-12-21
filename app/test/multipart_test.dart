import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/agent/data/multipart.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';
import 'package:daylex/features/agent/data/mock_agent_client.dart';
import 'package:daylex/features/agent/case_file_uploads.dart';
import 'package:daylex/l10n/app_localizations.dart';

class _Scan extends MockAgentClient {
  @override
  Future<AttachmentCard?> uploadAttachment(
    String sessionId,
    AgentAttachment attachment,
  ) async => AttachmentCard.fromJson({
    'sourceId': 'a',
    'pages': 286,
    'readable': false,
    'chars': 0,
    'coverage': {'resumable': true},
  });
}

void main() {
  test('zero initial text is not a failed transfer', () async {
    final q = CaseFileUploads();
    final states = <AttachmentStatus>[];
    q.upload(
      _Scan(),
      's',
      AgentAttachment(
        name: 'a.pdf',
        mimeType: 'application/pdf',
        bytes: Uint8List(1),
      ),
      l10n: lookupAppLocalizations(const Locale('it')),
      show: (a) => states.add(a.status),
      log: (_) {},
    );
    await q.settled();
    expect(states, [AttachmentStatus.uploading, AttachmentStatus.ready]);
  });

  test('two lost acknowledgements, process restart, and duplicate never resend a confirmed range', () async {
    final dir = await Directory.systemTemp.createTemp('dx-test');
    addTearDown(() => dir.delete(recursive: true));
    const unit = 256 * 1024;
    final file = await File('${dir.path}/test.pdf')
        .writeAsBytes(Uint8List(10 * unit + 17));
    final a = AgentAttachment(
      name: 'test.pdf',
      mimeType: 'application/pdf',
      localPath: file.path,
      bytes: Uint8List(0),
    );
    final parts = <int>{};
    var drops = 2, duplicates = 0, puts = 0;
    final remote = <String, dynamic>{
      'document_id': await fileDigest(file.path),
      'upload_id': 'u',
      'size': await file.length(),
      'chunk_bytes': unit,
      'parts': [],
      'storage_state': 'verifying',
      'upload_state': 'uploading',
      'ocr_state': 'pending',
    };
    Future<(int, String)> send(
      String verb,
      String path,
      Map<String, String> query,
      List<int> bytes,
      Json? body,
    ) async {
      if (verb == 'PUT') {
        puts++;
        final start = int.parse(path.split('/').last);
        final added = <int>[];
        for (int n = 0; n < bytes.length; n += unit) {
          final i = start + n ~/ unit;
          if (!parts.add(i)) duplicates++;
          added.add(i);
        }
        remote['parts'] = parts.toList();
        if (drops-- > 0) throw const SocketException('ack lost');
        return (200, jsonEncode({'confirmed': added}));
      }
      if (path.endsWith('/complete')) {
        remote['upload_state'] = 'uploaded';
        remote['storage_state'] = 'persisted';
      }
      return (200, jsonEncode(remote));
    }

    Outbox box() => Outbox(dir, 'tenant');
    await expectLater(
      MultipartUpload(box(), send, failureLimit: 1).upload('s', a, (_) {}),
      throwsA(isA<UploadPaused>()),
    );
    expect(drops, 0);
    expect((await box().pending()).single['upload_id'], 'u');
    expect(await Outbox(dir, 'other').pending(), isEmpty);
    final stored = await MultipartUpload(box(), send).upload('s', a, (_) {});
    expect(stored!['storage_state'], 'persisted');
    expect(parts.length, 11);
    expect(duplicates, 0);
    final count = puts;
    await MultipartUpload(box(), send).upload('s', a, (_) {});
    expect(puts, count);
    expect(await box().pending(), isEmpty);
  });
}
