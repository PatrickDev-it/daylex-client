import 'dart:io';

import 'package:embedded_browser/embedded_browser.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../storage/local_store.dart';

// The package is the one place a web engine is imported (rfc/052): no file here or elsewhere imports a webview
// plugin. Its address rules reach the app through `web_address.dart` only, with the search this app uses.
export 'package:embedded_browser/embedded_browser.dart'
    hide Navigation, addressFor, displayHost, displayRest, isSecure, navigationFor, typedAddress, wwwAlternative;

/// The engine this computer draws web tabs with; tests put a fake in its place. Where WebView2 is the engine, its
/// profile (the user's sign-ins) is `browser`, beside the user's work.
final browserEngineProvider = Provider<BrowserEngine>(
  (_) => platformEngine(
    profileDirectory: () => '${Directory(LocalStore.dataPath()).parent.path}${Platform.pathSeparator}browser',
  ),
);

final browserSupportProvider = FutureProvider<BrowserSupport>((ref) => ref.watch(browserEngineProvider).support());
