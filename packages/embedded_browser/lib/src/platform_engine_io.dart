import 'dart:io';

import 'browser_page.dart';
import 'webkit_page.dart';
import 'windows_page.dart';

/// WebView2 on Windows, with its profile (every sign-in) in [profileDirectory]; WebKit on the Mac, whose store is the
/// system's; none elsewhere. None in Flutter's tests either: a test that opens a page brings its own engine.
BrowserEngine platformEngine({required String Function() profileDirectory}) {
  if (Platform.environment['FLUTTER_TEST'] == 'true') return const ExternalBrowser();
  if (Platform.isWindows) return WindowsBrowser(profileDirectory());
  if (Platform.isMacOS) return WebKitBrowser();
  return const ExternalBrowser();
}
