/// Web pages inside an app's own window on desktop, and an explicit external fallback everywhere else.
///
/// [platformEngine] picks the engine of this computer; [BrowserEngine.support] says what it can do; a
/// [BrowserPage] is one tab's page. Nothing here imports Riverpod, a router or an app: the app keeps its own state.
library;

export 'src/browser_page.dart';
export 'src/live_pages.dart';
export 'src/page_file.dart';
export 'src/platform_engine.dart';
export 'src/web_address.dart';
