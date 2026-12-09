import 'browser_page.dart';

/// The web: the browser the app runs in is the user's browser.
BrowserEngine platformEngine({required String Function() profileDirectory}) => const ExternalBrowser();
