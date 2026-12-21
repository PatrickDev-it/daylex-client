import 'dart:io';

import 'package:file_selector/file_selector.dart';
import 'package:flutter/foundation.dart';

import '../../core/platform/browser_runtime.dart' as browser;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show ProviderException;

import '../../core/platform/files.dart';
import '../../core/platform/user_dirs.dart';
import '../../l10n/l10n.dart';
import '../../l10n/labels.dart';

import '../document/export/document_export.dart';
import '../document/model/document.dart';
import '../document/model/document_review.dart';
import '../document/render/page_fit.dart';
import '../document/render/pdf_renderer.dart';
import '../storage/local_store.dart';
import 'workspace_state.dart';
import 'document_review.dart';

final pdfFontsProvider = FutureProvider<PdfFontSet>((_) => PdfFontSet.load());

class RenderedPdf {
  RenderedPdf(this.documentId, this.bytes, this.pageIds) : revision = _next++;

  static int _next = 0;

  final String documentId;
  final Uint8List bytes;
  final List<String> pageIds;

  /// Follow the same sheet when a page is inserted or removed above it.
  int pageShiftFrom(RenderedPdf previous, int page) {
    if (previous.documentId != documentId || page < 1 || page > previous.pageIds.length) return 0;
    final next = pageIds.indexOf(previous.pageIds[page - 1]);
    return next < 0 ? 0 : next - (page - 1);
  }

  /// Unique per render; used to reload the viewer.
  final int revision;
}

/// A document as PDF bytes, with the app's fonts, on a background isolate: the preview, the chat's page
/// cards and the export all render through it.
final pdfRenderProvider = Provider<Future<Uint8List> Function(PaperDocument)>(
  (ref) =>
      (doc) async =>
          PdfRenderer(await ref.read(pdfFontsProvider.future))
              .renderInBackground(doc),
);

/// Never retried: the same document always renders the same way, so a failed render ([PdfLayoutException])
/// only fails again — and every attempt would re-run what depends on it, the server's language review included.
final documentPdfBytesProvider = FutureProvider.autoDispose
    .family<Uint8List, PaperDocument>(
      (ref, doc) => ref.watch(pdfRenderProvider)(doc),
      retry: (_, _) => null,
    );

/// A document with its overlong pages split so the PDF can hold them ([PageFitter]), on a background isolate.
final pageFitProvider =
    Provider<Future<FittedDocument> Function(PaperDocument)>(
      (ref) =>
          (doc) async =>
              PageFitter(PdfRenderer(await ref.read(pdfFontsProvider.future)))
                  .fitInBackground(doc),
    );

/// How long the preview waits for the document to stop changing before rendering it again: an agent run
/// applies its edits in bursts, and each render is the whole document on an isolate that cannot be stopped.
const previewSettle = Duration(milliseconds: 300);

/// PDF bytes for the active document. A document just opened renders at once; one being edited renders
/// again once its edits settle, the previous bytes staying available meanwhile (and after a failed render,
/// which the preview then shows as out of date).
final renderedPdfProvider =
    AsyncNotifierProvider<RenderedPdfNotifier, RenderedPdf?>(
      RenderedPdfNotifier.new,
    );

class RenderedPdfNotifier extends AsyncNotifier<RenderedPdf?> {
  @override
  Future<RenderedPdf?> build() async {
    // This build's own ref: the notifier's `ref` is always the latest build's, so it would stay mounted.
    final ref = this.ref;
    final doc = ref.watch(activeDocumentProvider);
    if (doc == null) return null;
    if (state.value?.documentId == doc.id) {
      await Future<void>.delayed(previewSettle);
      if (!ref.mounted) {
        return null; // a later edit took over: its build renders
      }
    }
    return RenderedPdf(
      doc.id,
      await ref.watch(documentPdfBytesProvider(doc).future),
      [for (final page in doc.pages) page.id],
    );
  }
}

/// Where the preview stands, as both the preview and its status bar tell it.
enum PreviewStatus { rendering, outdated, upToDate }

extension RenderedPdfView on AsyncValue<RenderedPdf?> {
  /// [documentId]'s own pages, or null: another document's, kept from before a switch, are never shown for it.
  RenderedPdf? pagesOf(String? documentId) =>
      value?.documentId == documentId ? value : null;

  /// A render is running; or the last one failed, so the pages shown are older than the document; or neither.
  PreviewStatus get status => isLoading
      ? PreviewStatus.rendering
      : hasError
      ? PreviewStatus.outdated
      : PreviewStatus.upToDate;
}

/// What the lawyer reads when the PDF cannot be made, by preview or export: what to do about it, never a stack
/// trace.
String describePdfFailure(AppLocalizations l, Object? error) =>
    switch (exportFailure(error)) {
      PdfLayoutException(:final page) => l.pdfPageTooLong(page),
      ExportStopped(:final stop) => l.exportStop(stop),
      _ => l.failureUnexpected,
    };

/// [error] as its source threw it: a provider that failed because one it reads failed passes the first one's on
/// wrapped ([ProviderException]).
Object? exportFailure(Object? error) =>
    error is ProviderException ? exportFailure(error.exception) : error;

/// The files this app exported on this computer, oldest first: the only paths an export card looks at, opens or
/// shows in their folder. A path a chat carries from anywhere else — the server, the model's text, a chat saved
/// by an older version — is never touched. Kept across launches, the oldest dropped past [ExportedFiles.kept].
final exportedFilesProvider = NotifierProvider<ExportedFiles, List<String>>(
  ExportedFiles.new,
);

class ExportedFiles extends Notifier<List<String>> {
  static const kept = 200;

  @override
  List<String> build() => [
    for (final path
        in ref.read(localStoreProvider)?.readExports()?['paths'] as List? ??
            const [])
      if (path is String) path,
  ];

  void add(String path) {
    final paths = [...state.where((p) => p != path), path];
    state = paths.length > kept ? paths.sublist(paths.length - kept) : paths;
    final store = ref.read(localStoreProvider);
    if (store == null) return;
    try {
      store.writeExports({'paths': state});
    } on FileSystemException catch (e) {
      store.saveFailed(e);
    }
  }
}

final exportServiceProvider = Provider((ref) => ExportService(ref));

/// The documents being exported now: one is never exported twice at once, and its export buttons say it is under way.
final exportingProvider = NotifierProvider<Exporting, Set<String>>(Exporting.new);

class Exporting extends Notifier<Set<String>> {
  @override
  Set<String> build() => const {};

  /// Marks [documentId] as being exported; false when it already is.
  bool start(String documentId) {
    if (state.contains(documentId)) return false;
    state = {...state, documentId};
    return true;
  }

  void end(String documentId) => state = {...state}..remove(documentId);
}

/// The size of [path], a file this app exported ([exportedFilesProvider]), read off the interface thread; null when
/// it is gone or is no file this app wrote, which is never looked at.
final exportedFileSizeProvider = FutureProvider.autoDispose.family<int?, String>((ref, path) async {
  if (kIsWeb || !ref.watch(exportedFilesProvider).contains(path)) return null;
  try {
    final file = File(path);
    return await file.exists() ? await file.length() : null;
  } on FileSystemException {
    return null;
  }
}, retry: (_, _) => null);

/// The bytes of a document in a format other than the PDF, off the interface thread ([compute]).
Uint8List _encode((PaperDocument, ExportFormat) job) =>
    encodeDocument(job.$1, job.$2);

class ExportService {
  ExportService(this._ref);

  final Ref _ref;

  /// Writes [doc] — this version, the one the user or the assistant asked for — in [format]: the PDF the renderer
  /// draws, or a file written from the same document (rfc/051), once its review allows it (made on that same PDF).
  /// With [ask] the user chooses where, first, before anything is prepared; without, the file goes to the downloads
  /// folder (and where there is none, the user is asked). A file is never written over unless the user chose to
  /// replace it in the dialog. Returns the path, or null when the user cancelled; throws [ExportStopped] when the
  /// review does not allow it or the document is being exported already.
  Future<String?> export(
    PaperDocument doc, {
    ExportFormat format = ExportFormat.pdf,
    bool ask = true,
  }) async {
    final exporting = _ref.read(exportingProvider.notifier);
    if (!exporting.start(doc.id)) throw const ExportStopped(ExportStop.busy);
    try {
      final name = format.fileNameOf(doc);
      final path = await _destination(name, format, ask);
      if (!kIsWeb && path == null) return null;
      final pdf = await _ref.read(documentPdfBytesProvider(doc).future);
      (await _review(doc)).requireExport(_ref.read(confirmedTermsProvider));
      final bytes = format == ExportFormat.pdf
          ? pdf
          : await compute(_encode, (doc, format));
      return await _save(path, name, format, bytes);
    } finally {
      exporting.end(doc.id);
    }
  }

  /// An Office original converted by the server, independent of the editor and its review.
  Future<String?> saveConversion(Uint8List bytes) async {
    const name = 'Documento.pdf';
    final path = await _destination(name, ExportFormat.pdf, false);
    if (!kIsWeb && path == null) return null;
    return _save(path, name, ExportFormat.pdf, bytes);
  }

  /// Keep an attachment independent from the editor, including its review and history.
  Future<String?> exportSource(
    String name,
    ExportFormat format,
    Future<Uint8List> Function() prepare,
  ) async {
    final path = await _destination(name, format, true);
    if (!kIsWeb && path == null) return null;
    return _save(path, name, format, await prepare());
  }

  Future<String?> _destination(String name, ExportFormat format, bool ask) async {
    if (kIsWeb) return null;
    final folder = ask ? null : downloadsDir();
    if (folder == null) return _choose(name, format);
    return freePath('$folder${Platform.pathSeparator}$name');
  }

  Future<String> _save(String? path, String name, ExportFormat format, Uint8List bytes) async {
    if (path == null) {
      browser.download(bytes, name, format.mimeType);
      return name;
    }
    await File(path).writeAsBytes(bytes, flush: true);
    _ref.read(exportedFilesProvider.notifier).add(path);
    return path;
  }

  /// Where the user saves the file. A name typed without the extension gets it, and then never names a file that
  /// is there already: the dialog asked to replace the name as typed, not that one.
  Future<String?> _choose(String name, ExportFormat format) async {
    final location = await getSaveLocation(
      suggestedName: name,
      acceptedTypeGroups: [
        XTypeGroup(
          label: _ref.read(l10nProvider).exportFormatLabel(format),
          extensions: [format.extension],
        ),
      ],
    );
    if (location == null) return null;
    return location.path.toLowerCase().endsWith('.${format.extension}')
        ? location.path
        : freePath('${location.path}.${format.extension}');
  }

  /// The review of exactly [doc] (the version is its identity): the one kept for every version of every document,
  /// so an export never waits for the server to review again what it reviewed already. One that failed — the server
  /// out of reach — is asked once more.
  Future<DocumentReview> _review(PaperDocument doc) async {
    try {
      return await _ref.read(documentReviewProvider(doc).future);
    } on Object catch (e) {
      if (exportFailure(e) is ExportStopped) rethrow;
      _ref.invalidate(documentReviewProvider(doc));
      return _ref.read(documentReviewProvider(doc).future);
    }
  }
}
