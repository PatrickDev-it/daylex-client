import 'package:flutter/material.dart';

/// Read-only text in the transcript. A selectable editor would try to reveal
/// its caret in the reverse history sliver on every click.
class ChatText extends StatelessWidget {
  const ChatText(this.data, {super.key, this.style});

  final String data;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) => ChatSelection(child: Text(data, style: style));
}

/// Keep keyboard traversal on links and buttons. Pointer selection can still
/// take focus for copy shortcuts without adding a tab stop to every message.
class ChatSelection extends StatefulWidget {
  const ChatSelection({super.key, required this.child});

  final Widget child;

  @override
  State<ChatSelection> createState() => _ChatSelectionState();
}

class _ChatSelectionState extends State<ChatSelection> {
  final _focus = FocusNode(skipTraversal: true);

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => SelectionArea(focusNode: _focus, child: widget.child);
}
