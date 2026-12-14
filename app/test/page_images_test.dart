import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/features/document/model/document.dart';
import 'package:daylex/features/document/render/page_images.dart';
import 'package:daylex/features/storage/local_store.dart';
import 'package:daylex/features/workspace/pdf_export.dart';

import 'demo_fixture.dart';

/// A chat card's page is rendered once while shown, kept a little after it leaves the screen, then let go
/// with its PDF: every edit of a live thumbnail is a new version, and none may stay in memory for good.
void main() {
  late ProviderContainer container;
  late SnapshotStore store;
  late List<String> renders;

  // Inside each test, not in setUp: the container's timers must run on the test's fake clock.
  void start() {
    renders = [];
    store = SnapshotStore();
    container = ProviderContainer(
      overrides: [
        snapshotStoreProvider.overrideWithValue(store),
        pdfRenderProvider.overrideWithValue((doc) async {
          renders.add(doc.title);
          return Uint8List(1);
        }),
        pageRasterProvider.overrideWithValue((pdf, page) async => Uint8List(2)),
      ],
    );
    addTearDown(container.dispose);
  }

  /// Lets [by] pass on the fake clock, and the container's own zero-delay timers with it.
  Future<void> tick(WidgetTester tester, [Duration by = Duration.zero]) =>
      tester.pump(by + const Duration(milliseconds: 1));

  testWidgets('a page nobody shows is let go, its PDF with it, once the cache window has passed', (tester) async {
    start();
    final id = store.put(buildQ3Proposal());
    final page = pageImageProvider((id, 0));
    final shown = container.listen(page, (_, _) {});
    await tick(tester);
    expect(container.read(page).hasValue, isTrue);

    shown.close();
    await tick(tester, pageCacheFor ~/ 2);
    expect(container.exists(snapshotPdfProvider(id)), isTrue, reason: 'kept a while after it leaves the screen');
    await tick(tester, pageCacheFor);
    expect(container.exists(page), isFalse);
    expect(container.exists(snapshotPdfProvider(id)), isFalse);
  });

  testWidgets('a page shown again within the window is not rendered again', (tester) async {
    start();
    final id = store.put(buildQ3Proposal());
    final page = pageImageProvider((id, 0));
    container.listen(page, (_, _) {}).close();
    await tick(tester);
    await tick(tester, pageCacheFor ~/ 2);
    container.listen(page, (_, _) {});
    await tick(tester, pageCacheFor * 2);
    expect(container.read(page).hasValue, isTrue);
    expect(renders, hasLength(1));
  });

  testWidgets('the pages of one version share its single render', (tester) async {
    start();
    final id = store.put(buildQ3Proposal());
    container.listen(pageImageProvider((id, 0)), (_, _) {});
    container.listen(pageImageProvider((id, 1)), (_, _) {});
    await tick(tester);
    expect(renders, hasLength(1));
  });

  group('SnapshotStore', () {
    final base = buildQ3Proposal();
    PaperDocument version(int i) =>
        base.copyWith(metadata: base.metadata.copyWith(updatedAt: base.metadata.updatedAt.add(Duration(seconds: i))));

    test('a version is known by its document and its last edit', () {
      expect(SnapshotStore.idOf(version(1)), SnapshotStore.idOf(version(1)));
      expect(SnapshotStore.idOf(version(1)), isNot(SnapshotStore.idOf(version(2))));
    });

    test('a version a live card shows is never written; one kept is, and is read back after a restart', () {
      final dir = Directory.systemTemp.createTempSync('daylex-snapshots');
      addTearDown(() => dir.deleteSync(recursive: true));
      final disk = LocalStore(dir);
      final store = SnapshotStore(disk);
      final live = store.show(version(1));
      expect(disk.hasSnapshot(live), isFalse);
      final kept = store.put(version(2));
      expect(disk.hasSnapshot(kept), isTrue);
      expect(SnapshotStore(disk).get(kept)?.metadata.updatedAt, version(2).metadata.updatedAt);
      expect(SnapshotStore(disk).get(live), isNull);
    });

    test('memory holds a bounded number of versions; one kept is never lost', () {
      final dir = Directory.systemTemp.createTempSync('daylex-snapshots');
      addTearDown(() => dir.deleteSync(recursive: true));
      final store = SnapshotStore(LocalStore(dir));
      final kept = store.put(version(0));
      final shown = [for (var i = 1; i <= SnapshotStore.held * 2; i++) store.show(version(i))];
      expect(store.get(shown.first), isNull, reason: 'the oldest live version is let go');
      expect(store.get(shown.last), isNotNull);
      expect(store.get(kept), isNotNull, reason: 'read back from disk');
    });

    test('a version shown live and then kept is kept for good', () {
      final store = SnapshotStore();
      final id = store.show(version(0));
      expect(store.put(version(0)), id);
      for (var i = 1; i <= SnapshotStore.held * 2; i++) {
        store.show(version(i));
      }
      expect(store.get(id), isNotNull, reason: 'with no copy on disk it is never let go');
    });
  });
}
