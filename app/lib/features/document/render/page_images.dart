import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:printing/printing.dart';

import '../../storage/local_store.dart';
import '../../workspace/pdf_export.dart';
import '../model/document.dart';
import 'pdf_renderer.dart';

/// Immutable document versions referenced by chat components.
///
/// A card in the conversation must keep showing the version it was created
/// for, even after later edits, so components refer to a snapshot id instead
/// of the live document. Documents are immutable and every edit bumps
/// `updatedAt`, which makes `id@updatedAt` a stable content key.
///
/// With a [LocalStore] each version is also written to disk once (it never changes) and read back on
/// demand, so the cards of a chat reopened after a restart still show their version.
class SnapshotStore {
  SnapshotStore([this._disk]);

  final LocalStore? _disk;

  /// The versions held in memory, the most recently used last.
  final _docs = <String, PaperDocument>{};

  /// Versions with a copy on disk, read back on demand once let go.
  final _onDisk = <String>{};

  /// Versions only ever shown live ([show]): whoever shows one puts it back when it needs it again.
  final _live = <String>{};

  /// How many versions memory holds before the least recently used of those it can let go ([_onDisk], [_live]) is
  /// let go; a kept version with no copy on disk is never let go.
  static const held = 48;

  /// The id of [doc]'s version: the same for the same version, another after any edit.
  static String idOf(PaperDocument doc) => '${doc.id}@${doc.metadata.updatedAt.microsecondsSinceEpoch}';

  /// Keeps [doc]'s version for good: a card refers to it after later edits, and after a restart.
  String put(PaperDocument doc) {
    final id = idOf(doc);
    _hold(id, doc);
    _live.remove(id);
    final disk = _disk;
    if (disk == null || _onDisk.contains(id)) return id;
    try {
      if (!disk.hasSnapshot(id)) disk.writeSnapshot(id, doc.toJson());
      _onDisk.add(id);
    } on FileSystemException catch (e) {
      debugPrint('Daylex: could not save version $id: $e');
    }
    return id;
  }

  /// [doc]'s id, held in memory only: the current version a live card shows, which nothing needs once it is gone.
  /// Cheap enough for a build: never the disk.
  String show(PaperDocument doc) {
    final id = idOf(doc);
    if (!_docs.containsKey(id) && !_onDisk.contains(id)) _live.add(id);
    _hold(id, doc);
    return id;
  }

  PaperDocument? get(String id) {
    final known = _docs[id];
    if (known != null) return _hold(id, known);
    final saved = _disk?.readSnapshot(id);
    if (saved == null) return null;
    _onDisk.add(id);
    return _hold(id, PaperDocument.fromJson(saved));
  }

  PaperDocument _hold(String id, PaperDocument doc) {
    _docs
      ..remove(id)
      ..[id] = doc;
    while (_docs.length > held) {
      final spare = _docs.keys.firstWhere((k) => k != id && (_onDisk.contains(k) || _live.contains(k)), orElse: () => '');
      if (spare.isEmpty) break;
      _docs.remove(spare);
      _live.remove(spare);
    }
    return doc;
  }
}

final snapshotStoreProvider = Provider((ref) => SnapshotStore(ref.read(localStoreProvider)));

/// Keeps [ref]'s value for [pageCacheFor] after its last listener has gone, then lets it go.
void _keepAWhile(Ref ref) {
  final link = ref.keepAlive();
  Timer? release;
  ref.onCancel(() => release = Timer(pageCacheFor, link.close));
  ref.onResume(() => release?.cancel());
  ref.onDispose(() => release?.cancel());
}

/// Width over height of a snapshot's pages, upright or landscape as its style says: the shape a card keeps before
/// and after its page is drawn.
final snapshotAspectRatioProvider = Provider.autoDispose.family<double, String>((ref, id) {
  final doc = ref.read(snapshotStoreProvider).get(id);
  return doc == null ? kA4AspectRatio : pageAspectRatio(doc);
});

/// PDF bytes of a snapshot, rendered once on a background isolate and kept while any of its pages is.
final snapshotPdfProvider = FutureProvider.autoDispose.family<Uint8List, String>((ref, id) async {
  _keepAWhile(ref);
  final doc = ref.read(snapshotStoreProvider).get(id);
  if (doc == null) throw StateError('Unknown snapshot $id');
  return ref.read(pdfRenderProvider)(doc);
});

/// One page (0-based) of PDF bytes as PNG, at screen resolution.
final pageRasterProvider = Provider<Future<Uint8List> Function(Uint8List pdf, int page)>(
  (_) =>
      (pdf, page) async => (await Printing.raster(pdf, pages: [page], dpi: 96).first).toPng(),
);

/// How long a page left the screen is kept before it is let go, so a card scrolled out and back is not
/// rendered again.
const pageCacheFor = Duration(minutes: 1);

/// One page of a snapshot as PNG. Key: (snapshot id, 0-based page index).
///
/// Every edit of a live thumbnail is a new snapshot, so a page is let go once nothing has shown it for
/// [pageCacheFor]: kept for good, the versions of a long session would pile up in memory.
final pageImageProvider = FutureProvider.autoDispose.family<Uint8List, (String, int)>((ref, key) async {
  _keepAWhile(ref);
  final (snapshot, page) = key;
  final pdf = await ref.watch(snapshotPdfProvider(snapshot).future);
  return ref.read(pageRasterProvider)(pdf, page);
});
