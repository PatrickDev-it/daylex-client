import 'package:flutter/foundation.dart' show mapEquals;
import 'package:flutter/widgets.dart';

/// The values of the chat's variables (rfc/113), for the cards that show the
/// assistant's words: a card keeps `{NAME}` as written and shows the value in
/// its place, as the chat's text does.
class ChatValues extends InheritedWidget {
  const ChatValues({super.key, required this.values, required super.child});

  final Map<String, String> values;

  static Map<String, String> of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<ChatValues>()?.values ??
      const {};

  @override
  bool updateShouldNotify(ChatValues oldWidget) =>
      !mapEquals(oldWidget.values, values);
}
