import 'dart:math' as math;

import 'package:flutter/rendering.dart';
import 'package:flutter/widgets.dart';

/// The scrolling of a chat whose view is anchored at its end ([CustomScrollView.center] on the turns after the
/// opening, `anchor: 1`): what was there at opening is laid out upwards from the center, whatever comes after it
/// downwards, so nothing added below ever moves what the reader is looking at above.
///
/// While the end is in view ([following]) it is kept in view: what grows or is added there is followed in the very
/// layout that shows it, never a frame behind, and the chat opens on its end. Scrolling away stops it, coming back
/// to the end resumes it. A chat shorter than its view sits at the bottom and does not scroll.
class TranscriptScroll extends ScrollController {
  TranscriptScroll() : super(keepScrollOffset: false);

  /// Goes on the sliver of what was there at opening, laid out upwards: its extent says where the chat's top is.
  final history = GlobalKey();

  /// Whether the end is in view, as of the last scroll.
  final following = ValueNotifier(true);

  /// How near the end still counts as being at it.
  static const slack = 32.0;

  @override
  ScrollPosition createScrollPosition(ScrollPhysics physics, ScrollContext context, ScrollPosition? oldPosition) =>
      _Position(this, physics: physics, context: context, oldPosition: oldPosition);

  /// For a [NotificationListener] around the chat: each scroll of its own says whether the end is in view. A
  /// table or a field scrolling inside a message is not the chat scrolling.
  bool observe(ScrollNotification notification) {
    if (notification.depth == 0 &&
        (notification is ScrollUpdateNotification || notification is ScrollEndNotification)) {
      following.value = notification.metrics.extentAfter <= slack;
    }
    return false;
  }

  /// Back to the end, and following again.
  void toEnd() {
    following.value = true;
    if (hasClients) position.jumpTo(position.maxScrollExtent);
  }

  double get _historyExtent =>
      (history.currentContext?.findRenderObject() as RenderSliver?)?.geometry?.scrollExtent ?? 0;

  @override
  void dispose() {
    following.dispose();
    super.dispose();
  }
}

class _Position extends ScrollPositionWithSingleContext {
  _Position(this._scroll, {required super.physics, required super.context, super.oldPosition})
    : super(keepScrollOffset: false);

  final TranscriptScroll _scroll;

  @override
  bool applyContentDimensions(double minScrollExtent, double maxScrollExtent) {
    // The viewport stops the top at the center when what is above it is shorter than the view, and the chat would
    // scroll its whole self out of the bottom: its top is where the history's top meets the top of the view.
    final top = math.min(maxScrollExtent, math.max(minScrollExtent, viewportDimension - _scroll._historyExtent));
    // It opens on its end: before the first layout is shown.
    if (!haveDimensions && _scroll.following.value && pixels != maxScrollExtent) {
      correctPixels(maxScrollExtent);
      return false;
    }
    return super.applyContentDimensions(top, maxScrollExtent);
  }

  @override
  bool correctForNewDimensions(ScrollMetrics oldPosition, ScrollMetrics newPosition) {
    if (_scroll.following.value && !activity!.isScrolling && pixels != newPosition.maxScrollExtent) {
      correctPixels(newPosition.maxScrollExtent);
      return false;
    }
    return super.correctForNewDimensions(oldPosition, newPosition);
  }
}
