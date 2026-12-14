import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';

import 'agent_markdown.dart';

/// The agent's reply as if typed. The server sends it a verified sentence at a time (rfc/040), which would
/// otherwise land in jumps: what has arrived is shown a word at a time, at least [minCharsPerSecond] and fast
/// enough never to lag more than [catchUp] behind what has arrived. A reply already complete when first shown
/// (an earlier turn, a reopened chat) appears whole, and so does every reply when the system asks for less
/// motion. Nothing is ever invented ahead of the text: only what the server sent is revealed.
class TypedReply extends StatefulWidget {
  const TypedReply(this.text, {super.key, required this.streaming});

  final String text;

  /// True while the server is still sending this reply.
  final bool streaming;

  static const minCharsPerSecond = 90.0;
  static const catchUp = Duration(milliseconds: 1200);

  @override
  State<TypedReply> createState() => _TypedReplyState();
}

class _TypedReplyState extends State<TypedReply>
    with SingleTickerProviderStateMixin {
  late final Ticker _ticker = createTicker(_tick);
  late double _shown = widget.streaming ? 0 : widget.text.length.toDouble();
  Duration _last = Duration.zero;

  /// The [_atomic] spans of the text, found once per text rather than on every frame.
  late List<Match> _spans = _atomic.allMatches(widget.text).toList();

  /// Where the text shown ends ([revealCut]): it moves a word at a time, and only then is the reply drawn again.
  late int _cut = revealCut(widget.text, _shown.floor(), _spans);

  bool get _behind => _shown < widget.text.length;

  @override
  void initState() {
    super.initState();
    _follow();
  }

  @override
  void didUpdateWidget(TypedReply old) {
    super.didUpdateWidget(old);
    if (old.text != widget.text) _spans = _atomic.allMatches(widget.text).toList();
    // Shown text is never taken back (rfc/040); a shorter text only clamps what is revealed.
    _shown = math.min(_shown, widget.text.length.toDouble());
    _cut = revealCut(widget.text, _shown.floor(), _spans);
    _follow();
  }

  void _follow() {
    if (_behind && !_ticker.isActive) {
      _last = Duration.zero;
      _ticker.start();
    }
  }

  void _tick(Duration elapsed) {
    final seconds =
        (elapsed - _last).inMicroseconds / Duration.microsecondsPerSecond;
    _last = elapsed;
    final backlog = widget.text.length - _shown;
    final rate = math.max(
      TypedReply.minCharsPerSecond,
      backlog /
          (TypedReply.catchUp.inMicroseconds / Duration.microsecondsPerSecond),
    );
    _shown = math.min(widget.text.length.toDouble(), _shown + rate * seconds);
    if (!_behind) _ticker.stop();
    // Within the word already shown nothing changes on screen: no rebuild until the next one is reached.
    if (_shown.floor() <= _cut && _behind) return;
    final cut = revealCut(widget.text, _shown.floor(), _spans);
    if (cut != _cut) setState(() => _cut = cut);
  }

  @override
  void dispose() {
    _ticker.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.disableAnimationsOf(context)) {
      return AgentMarkdown(widget.text, streaming: widget.streaming);
    }
    return AgentMarkdown(
      widget.text.substring(0, _cut),
      streaming: widget.streaming || _cut < widget.text.length,
    );
  }
}

/// Spans shown whole or not at all, so a half-revealed one never flashes as raw markup: a source reference
/// `[atto, p. 3]` or a link `[testo](url)`, bold, inline code, inline math, a marked value `==18.450 €==`.
final _atomic = RegExp(
  r'\[[^\[\]\n]*\](?:\([^()\n]*\))?|\*\*[^*\n]+\*\*|`[^`\n]+`|\$[^$\n]+\$|==(?:\\.|[^=\\\n])+==',
);

/// Where to cut [text] to reveal about [count] characters: at the end of the word reached, and past any
/// [_atomic] span the cut would fall inside ([spans], when the caller found them already).
int revealCut(String text, int count, [Iterable<Match>? spans]) {
  if (count >= text.length) return text.length;
  if (count <= 0) return 0;
  var cut = count;
  while (cut < text.length && !_isSpace(text.codeUnitAt(cut))) {
    cut++;
  }
  for (final span in spans ?? _atomic.allMatches(text)) {
    if (span.start >= cut) break;
    if (span.end > cut) {
      cut = span.end;
      while (cut < text.length && !_isSpace(text.codeUnitAt(cut))) {
        cut++;
      }
    }
  }
  return cut;
}

bool _isSpace(int unit) =>
    unit == 0x20 || unit == 0x0A || unit == 0x09 || unit == 0x0D;
