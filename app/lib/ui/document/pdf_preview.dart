import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:syncfusion_flutter_core/theme.dart';
import 'package:syncfusion_flutter_pdfviewer/pdfviewer.dart';

import '../../core/theme/app_theme.dart';
import '../../features/document/render/pdf_renderer.dart';
import '../../features/workspace/viewer_state.dart';
import '../../features/workspace/pdf_export.dart';
import '../../features/workspace/workspace_state.dart';
import '../../l10n/l10n.dart';
import '../app_actions.dart';
import '../common/widgets.dart';
import '../shortcuts.dart';

/// Live PDF preview of the active document.
///
/// The viewer belongs to the document. Revisions never imply a navigation request.
class PdfPreview extends ConsumerWidget {
  const PdfPreview({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final tokens = AppTokens.of(context);
    final l = context.l10n;
    final rendered = ref.watch(renderedPdfProvider);
    final active = ref.watch(activeDocumentProvider.select((d) => d?.id));

    ref.listen(viewerProvider.select((v) => v.revealRequest), (_, _) {
      final page = ref.read(viewerProvider).page;
      final controller = ref.read(readerHandleProvider).current;
      if (controller != null && controller.pageCount >= page) controller.jumpToPage(page);
    });

    final pdf = rendered.pagesOf(active);
    final failure = rendered.hasError ? describePdfFailure(l, rendered.error) : '';
    // A page too long for A4 is the one failure the lawyer can fix in one step.
    final split = active != null && rendered.error is PdfLayoutException
        ? FilledButton.icon(
            onPressed: () => AppActions(ref).fitPages(active),
            icon: const Icon(LucideIcons.split, size: 16),
            label: Text(l.pdfSplitPages),
          )
        : null;
    final Widget body;
    if (pdf == null) {
      body = rendered.hasError
          ? EmptyState(icon: LucideIcons.alertTriangle, title: l.previewRenderFailed, message: failure, actions: [?split])
          : _PageSkeleton(
              aspectRatio: ref.watch(activeDocumentProvider.select((d) => d == null ? kA4AspectRatio : pageAspectRatio(d))),
            );
    } else {
      body = SfPdfViewerTheme(
        data: SfPdfViewerThemeData(
          backgroundColor: tokens.canvas,
          progressBarColor: Theme.of(context).colorScheme.primary,
        ),
        child: _Reader(key: ValueKey(pdf.documentId), pdf: pdf),
      );
    }

    return ColoredBox(
      color: tokens.canvas,
      child: Stack(
        children: [
          Positioned.fill(
            child: AnimatedSwitcher(
              duration: AppTheme.normal,
              child: KeyedSubtree(key: ValueKey(pdf == null ? 'loading' : 'ready'), child: body),
            ),
          ),
          if (pdf != null && rendered.status == PreviewStatus.rendering)
            Positioned(top: 12, right: 16, child: Pill(l.previewRendering, busy: true, outlined: true))
          else if (pdf != null && rendered.status == PreviewStatus.outdated)
            Positioned(
              top: 12,
              right: 16,
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Tooltip(
                    message: failure,
                    child: Pill(l.previewOutdated, icon: LucideIcons.alertTriangle, color: tokens.warning, outlined: true),
                  ),
                  if (split != null) ...[const SizedBox(width: 8), split],
                ],
              ),
            ),
          if (pdf != null) const Positioned(left: 0, right: 0, bottom: 16, child: Center(child: _ViewerControls())),
        ],
      ),
    );
  }
}

/// Changing bytes resets Syncfusion's scroll position during loading. Prepare the
/// next revision behind the current one and hand off only after layout settles.
class _Reader extends ConsumerStatefulWidget {
  const _Reader({super.key, required this.pdf});
  final RenderedPdf pdf;

  @override
  ConsumerState<_Reader> createState() => _ReaderState();
}

class _ReaderState extends ConsumerState<_Reader> {
  late RenderedPdf _visible = widget.pdf;
  late final ReaderHandle _handle = ref.read(readerHandleProvider);
  final _pressed = <int>{};
  Completer<void>? _released;

  void _release(PointerEvent event) {
    _pressed.remove(event.pointer);
    if (_pressed.isEmpty) {
      _released?.complete();
      _released = null;
    }
  }

  @override
  void dispose() {
    _released?.complete();
    super.dispose();
  }

  Future<void> _ready(RenderedPdf pdf, PdfViewerController controller, int count) async {
    if (!mounted) return;
    if (pdf == _visible) {
      ref.read(viewerProvider.notifier).onLoaded(count);
      return;
    }
    // A scroll or zoom while rendering takes precedence over the original anchor.
    final binding = WidgetsBinding.instance;
    await binding.endOfFrame;
    while (mounted && widget.pdf == pdf && pdf != _visible) {
      if (_pressed.isNotEmpty) {
        await (_released ??= Completer<void>()).future;
        continue;
      }
      final current = _handle.current!;
      final position = current.scrollOffset;
      final zoom = current.zoomLevel;
      await binding.endOfFrame;
      if (!mounted || widget.pdf != pdf || _visible == pdf) return;
      if (_pressed.isNotEmpty || position != current.scrollOffset || zoom != current.zoomLevel) continue;
      if (controller.zoomLevel != zoom) {
        controller.zoomLevel = zoom;
        continue;
      }
      final shift = pdf.pageShiftFrom(_visible, current.pageNumber);
      var target = position;
      if (shift != 0 && count > 1) {
        // All generated sheets share the same dimensions. Measure the actual
        // page stride in the hidden viewer, including its zoom and spacing.
        controller.jumpToPage(2);
        await binding.endOfFrame;
        if (!mounted || widget.pdf != pdf || _visible == pdf) return;
        target = position.translate(0, shift * controller.scrollOffset.dy);
      }
      if (controller.scrollOffset != target) {
        controller.jumpTo(xOffset: target.dx, yOffset: target.dy.clamp(0, double.infinity));
        await binding.endOfFrame;
        if (!mounted || widget.pdf != pdf || _visible == pdf) return;
        if (_pressed.isNotEmpty || position != current.scrollOffset || zoom != current.zoomLevel) continue;
      }
      _handle.current = controller;
      setState(() => _visible = pdf);
      final viewer = ref.read(viewerProvider.notifier);
      viewer.onLoaded(count);
      if (controller.pageNumber > 0) viewer.onPageChanged(controller.pageNumber);
      return;
    }
  }

  @override
  Widget build(BuildContext context) => Listener(
    onPointerDown: (e) => _pressed.add(e.pointer),
    onPointerUp: _release,
    onPointerCancel: _release,
    child: Stack(fit: StackFit.expand, children: [
      for (final pdf in [if (widget.pdf != _visible) widget.pdf, _visible])
        _Revision(
          key: ValueKey(pdf.revision),
          pdf: pdf,
          visible: pdf == _visible,
          handle: _handle,
          ready: _ready,
        ),
    ]),
  );
}

class _Revision extends ConsumerStatefulWidget {
  const _Revision({super.key, required this.pdf, required this.visible, required this.handle, required this.ready});
  final RenderedPdf pdf;
  final bool visible;
  final ReaderHandle handle;
  final void Function(RenderedPdf, PdfViewerController, int) ready;

  @override
  ConsumerState<_Revision> createState() => _RevisionState();
}

class _RevisionState extends ConsumerState<_Revision> {
  final _controller = PdfViewerController();
  late final Offset _offset;
  late final int _page;
  late final double _zoom;

  @override
  void initState() {
    super.initState();
    final state = ref.read(viewerProvider);
    final old = widget.visible ? null : widget.handle.current;
    _offset = old?.scrollOffset ?? Offset.zero;
    _page = _offset == Offset.zero ? state.page : 1;
    _zoom = old?.zoomLevel ?? state.zoom;
    if (widget.visible) widget.handle.current = _controller;
  }

  @override
  void dispose() {
    if (identical(widget.handle.current, _controller)) widget.handle.current = null;
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final viewer = ref.read(viewerProvider.notifier);
    return ExcludeSemantics(
      excluding: !widget.visible,
      child: IgnorePointer(
        ignoring: !widget.visible,
        child: SfPdfViewer.memory(
          widget.pdf.bytes,
          controller: _controller,
          initialPageNumber: _page,
          initialScrollOffset: _offset,
          initialZoomLevel: _zoom,
          pageSpacing: 16,
          canShowScrollHead: false,
          canShowScrollStatus: false,
          canShowPaginationDialog: false,
          canShowPageLoadingIndicator: false,
          onDocumentLoaded: (d) {
            if (mounted) widget.ready(widget.pdf, _controller, d.document.pages.count);
          },
          onPageChanged: (d) {
            if (mounted && widget.visible) viewer.onPageChanged(d.newPageNumber);
          },
          onZoomLevelChanged: (d) {
            if (mounted && widget.visible) viewer.onZoomChanged(d.newZoomLevel);
          },
        ),
      ),
    );
  }
}

class _ViewerControls extends ConsumerWidget {
  const _ViewerControls();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final tokens = AppTokens.of(context);
    final scheme = Theme.of(context).colorScheme;
    final v = ref.watch(viewerProvider);
    final n = ref.read(viewerProvider.notifier);
    final text = Theme.of(context).textTheme.labelMedium;
    final l = context.l10n;

    Widget divider() =>
        Container(width: 1, height: 18, margin: const EdgeInsets.symmetric(horizontal: 4), color: tokens.border);

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 3),
      decoration: BoxDecoration(
        color: scheme.surface,
        borderRadius: BorderRadius.circular(AppTheme.radiusLg),
        border: Border.all(color: tokens.border),
        boxShadow: [BoxShadow(color: AppTheme.pageShadow, blurRadius: 16, offset: const Offset(0, 4))],
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          ToolbarButton(
            icon: LucideIcons.chevronLeft,
            tooltip: AppShortcut.previousPage.label(l),
            shortcut: AppShortcut.previousPage,
            onPressed: v.page > 1 ? n.previous : null,
          ),
          SizedBox(
            width: 64,
            child: Text(
              v.pageCount == 0 ? '–' : '${v.page} / ${v.pageCount}',
              textAlign: TextAlign.center,
              style: text?.copyWith(fontFeatures: const [FontFeature.tabularFigures()]),
            ),
          ),
          ToolbarButton(
            icon: LucideIcons.chevronRight,
            tooltip: AppShortcut.nextPage.label(l),
            shortcut: AppShortcut.nextPage,
            onPressed: v.page < v.pageCount ? n.next : null,
          ),
          divider(),
          ToolbarButton(
            icon: LucideIcons.zoomOut,
            tooltip: AppShortcut.zoomOut.label(l),
            shortcut: AppShortcut.zoomOut,
            onPressed: v.zoom > 0.5 ? n.zoomOut : null,
          ),
          Tooltip(
            message: '${AppShortcut.zoomReset.label(l)}  ·  ${AppShortcut.zoomReset.keys}',
            child: InkWell(
              borderRadius: BorderRadius.circular(AppTheme.radiusSm),
              onTap: () => n.setZoom(1),
              child: SizedBox(
                width: 52,
                height: 32,
                child: Center(
                  child: Text(
                    '${(v.zoom * 100).round()}%',
                    style: text?.copyWith(fontFeatures: const [FontFeature.tabularFigures()]),
                  ),
                ),
              ),
            ),
          ),
          ToolbarButton(
            icon: LucideIcons.zoomIn,
            tooltip: AppShortcut.zoomIn.label(l),
            shortcut: AppShortcut.zoomIn,
            onPressed: v.zoom < 3 ? n.zoomIn : null,
          ),
        ],
      ),
    );
  }
}

/// A page-shaped placeholder shown before the first render completes.
class _PageSkeleton extends StatelessWidget {
  const _PageSkeleton({required this.aspectRatio});

  /// The document's page, upright or landscape.
  final double aspectRatio;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: AspectRatio(
        aspectRatio: aspectRatio,
        child: Padding(
          padding: const EdgeInsets.all(32),
          child: OutlinedBox(
            padding: const EdgeInsets.all(40),
            radius: AppTheme.radiusXs,
            color: Theme.of(context).colorScheme.surface,
            child: const Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Skeleton(width: 90, height: 8),
                SizedBox(height: 36),
                Skeleton(width: 220, height: 20),
                SizedBox(height: 20),
                Skeleton(height: 8),
                SizedBox(height: 8),
                Skeleton(height: 8),
                SizedBox(height: 8),
                Skeleton(width: 180, height: 8),
                SizedBox(height: 28),
                Row(
                  children: [
                    Expanded(child: Skeleton(height: 56, radius: AppTheme.radiusSm)),
                    SizedBox(width: 10),
                    Expanded(child: Skeleton(height: 56, radius: AppTheme.radiusSm)),
                    SizedBox(width: 10),
                    Expanded(child: Skeleton(height: 56, radius: AppTheme.radiusSm)),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
