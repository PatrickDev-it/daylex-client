import 'dart:async';

import '../../l10n/l10n.dart';
import 'data/http_agent_client.dart';
import 'data/multipart.dart';
import 'domain/agent_protocol.dart';

class CaseFileUploads {
  static final _queue = <({int priority, Future<void> Function() run})>[];
  final _jobs = <Future<void>>{};
  static int _active = 0;
  bool _closed = false;
  final _paths = <String>{};
  final _added = <String>{};
  final _cancelled = <Object>{};
  final _transfers = <Object, MultipartUpload>{};
  bool get busy => _jobs.isNotEmpty;
  Future<void> settled() => Future.wait([..._jobs]);
  bool release(String name) => _added.remove(name);
  void _pump() {
    while (_active < 2 && _queue.isNotEmpty) {
      _active++;
      unawaited(
        _queue.removeAt(0).run().whenComplete(() {
          _active--;
          _pump();
        }),
      );
    }
  }

  void close() {
    _closed = true;
    for (final t in _transfers.values) {
      t.cancelled = true;
    }
  }

  void cancel(AgentAttachment attachment) {
    _cancelled.add(attachment.identity);
    _transfers[attachment.identity]?.cancelled = true;
  }

  String _label(Json s) {
    if (s['upload_state'] != 'uploaded') {
      final pct = 100 * (s['received'] as int) ~/ (s['size'] as int);
      return 'Invio $pct%';
    }
    final done = s['ocr_pages_done'] ?? 0, total = s['ocr_pages_total'] ?? 0;
    final ranges = (s['available'] as List? ?? [])
        .map((p) => p[0] == p[1] ? '${p[0]}' : '${p[0]}–${p[1]}')
        .join(', ');
    return [
      'Salvato',
      if (s['pages'] != null) "${s['pages']} pagine",
      if (total != 0) 'OCR $done/$total',
      if (ranges.isNotEmpty) 'Consultabili $ranges',
      switch (s['ocr_state']) {
        'failed' => 'Lettura da riprovare',
        'degraded' => 'Da verificare',
        'ready' => 'Pronto',
        _ => 'In lettura',
      },
    ].join(' · ');
  }

  Future<void> _watch(
    MultipartUpload t,
    String session,
    AgentAttachment a,
    Json state,
    void Function(AgentAttachment) show,
  ) async {
    try {
      while (!_closed &&
          !t.cancelled &&
          const [
            'pending',
            'running',
            'partial_ready',
          ].contains(state['ocr_state'])) {
        await Future<void>.delayed(const Duration(seconds: 3));
        if (t.cancelled || _closed) return;
        state = await t.status(session, state['document_id']);
        if (!t.cancelled && !_closed) {
          show(
            a.withStatus(
              AttachmentStatus.ready,
              serverName: state['name'],
              summary: _label(state),
            ),
          );
        }
      }
    } catch (_) {
      if (!t.cancelled && !_closed) {
        show(
          a.withStatus(
            AttachmentStatus.ready,
            serverName: state['name'],
            summary: 'Salvato · aggiornamento non disponibile',
          ),
        );
      }
    } finally {
      _transfers.remove(a.identity);
    }
  }

  void upload(
    AgentClient client,
    String sessionId,
    AgentAttachment a, {
    int priority = 0,
    required AppLocalizations l10n,
    required void Function(AgentAttachment) show,
    required void Function(String) log,
  }) {
    if (a.localPath != null && !_paths.add(a.localPath!)) return;
    show(a.withStatus(AttachmentStatus.uploading));
    final done = Completer<void>();
    _jobs.add(done.future);
    Future<void> work() async {
      final id = a.identity;
      bool live() => !_closed && !_cancelled.contains(id);
      bool watching = false;
      try {
        if (!live()) return;
        if (client is HttpAgentClient &&
            client.progressive &&
            a.localPath != null) {
          final t = client.transfer();
          _transfers[id] = t;
          final result = await t.upload(sessionId, a, (s) {
            if (live()) {
              show(
                a.withStatus(
                  s['upload_state'] == 'uploaded'
                      ? AttachmentStatus.ready
                      : AttachmentStatus.uploading,
                  summary: _label(s),
                  serverName: s['name'],
                ),
              );
            }
          });
          if (!live()) return;
          if (result != null) {
            log('${a.name} · ${_label(result)}');
            watching = true;
            unawaited(_watch(t, sessionId, a, result, show));
            return;
          }
        }
        final card = await client.uploadAttachment(sessionId, a);
        if (!live()) {
          if (card != null && card.isNew) {
            await client.deleteAttachment(sessionId, card.name);
          }
          return;
        }
        if (card == null) {
          show(a);
          return;
        }
        if (card.isNew) _added.add(card.name);
        show(
          a.withStatus(
            card.readable || card.received
                ? AttachmentStatus.ready
                : AttachmentStatus.failed,
            serverName: card.name,
            summary: card.summary(l10n),
          ),
        );
        log('${card.name}: ${card.summary(l10n)}');
      } on UploadPaused {
        if (live()) {
          show(
            a.withStatus(
              AttachmentStatus.local,
              summary: 'Invio in pausa · riprendi',
            ),
          );
        }
      } catch (e) {
        if (live()) {
          show(
            a.withStatus(
              AttachmentStatus.failed,
              summary: describeFailure(l10n, e),
            ),
          );
        }
      } finally {
        if (!watching) _transfers.remove(id);
        if (_cancelled.remove(id) &&
            client is HttpAgentClient &&
            client.progressive &&
            a.localPath != null) {
          unawaited(client.outbox.remove(sessionId, a.localPath!));
        }
        _paths.remove(a.localPath);
        _jobs.remove(done.future);
        done.complete();
      }
    }

    final next = _queue.indexWhere((e) => e.priority < priority);
    _queue.insert(next < 0 ? _queue.length : next, (
      priority: priority,
      run: work,
    ));
    _pump();
  }
}
