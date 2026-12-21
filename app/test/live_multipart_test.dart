import 'package:flutter/foundation.dart' show debugPrint;
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/agent/data/http_agent_client.dart';
import 'package:daylex/features/agent/data/multipart.dart';
import 'package:daylex/features/agent/domain/agent_protocol.dart';

import 'test_app.dart';

class _Network extends HttpOverrides {}

void main() {
  test(
    'desktop multipart local transport',
    () => HttpOverrides.runWithHttpOverrides(() async {
      final client = HttpAgentClient(
        AgentServerConfig(
          url: Uri.parse('http://127.0.0.1:18976'),
          token: 'test-key',
        ),
        l10n: () => itL10n,
      );
      try {
        if (Platform.environment['DX_FIRST'] == 'yes') {
          final first = client.transfer();
          var drops = 0;
          final broken = MultipartUpload(client.outbox, (m, p, q, b, j) async {
            final result = await first.send(m, p, q, b, j);
            if (m == 'PUT' && result.$1 == 200) {
              drops++;
              throw const SocketException('ACK lost');
            }
            return result;
          }, failureLimit: 1);
          final a = AgentAttachment(
            name: 'sample.pdf',
            mimeType: 'application/pdf',
            bytes: Uint8List(0),
            localPath: '${Platform.environment['HOME']}/sample.pdf',
          );
          await expectLater(
            broken.upload('restarted', a, (_) {}),
            throwsA(isA<UploadPaused>()),
          );
          expect(drops, 2);
          debugPrint('two ACK lost after server write');
          return;
        }
        final savedRecord = (await client.outbox.pending()).single;
        expect(savedRecord['upload_state'], 'paused_offline');
        final restarted = client.transfer();
        final known = await restarted.status(
          'restarted',
          savedRecord['document_id'],
        );
        expect(known['parts'], [0, 1, 2, 3]);
        var resumedBytes = 0;
        final resumed = MultipartUpload(client.outbox, (m, p, q, b, j) async {
          if (m == 'PUT') {
            expect(int.parse(p.split('/').last), greaterThanOrEqualTo(4));
            resumedBytes += b.length;
          }
          return restarted.send(m, p, q, b, j);
        });
        final result = await resumed.upload(
          'restarted',
          AgentAttachment(
            name: 'sample.pdf',
            mimeType: 'application/pdf',
            localPath: savedRecord['path'],
            bytes: Uint8List(0),
          ),
          (_) {},
        );
        expect(result!['storage_state'], 'persisted');
        expect(resumedBytes, 47164844 - 4 * 262144);
        debugPrint('restart sent=$resumedBytes confirmed=1048576');
        for (final name in ['sample.pdf', 'large.pdf']) {
          final path = '${Platform.environment['HOME']}/$name';
          final item = AgentAttachment(
            name: name,
            mimeType: 'application/pdf',
            bytes: Uint8List(0),
            localPath: path,
          );
          final timer = Stopwatch()..start();
          final t = client.transfer();
          int progress = 0;
          final receipt = await t.upload('bench', item, (s) {
            if (s['received'] != null) progress++;
          });
          expect(receipt!['storage_state'], 'persisted');
          final saved = timer.elapsedMilliseconds;
          Json state = receipt;
          while (state['ocr_state'] == 'pending' &&
              timer.elapsed.inSeconds < 240) {
            await Future<void>.delayed(const Duration(milliseconds: 100));
            state = await t.status('bench', receipt['document_id']);
          }
          debugPrint(
            '$name saved_ms=$saved indexed_ms=${timer.elapsedMilliseconds} pages=${state['pages']} state=${state['ocr_state']} waves=$progress',
          );
          expect(state['pages'], 286);
          expect(state['ocr_state'], 'ready');
          final second = Stopwatch()..start();
          await client.transfer().upload(
            'bench',
            item,
            (s) => expect(s['upload_state'], 'uploaded'),
          );
          debugPrint('duplicate_ms=${second.elapsedMilliseconds}');
        }
      } finally {
        client.close();
      }
    }, _Network()),
    skip: Platform.environment['DX_LOCAL_SMOKE'] != '1',
    timeout: const Timeout(Duration(minutes: 8)),
  );
}
