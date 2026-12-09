/// What a browser tab accepts as an address, once for an address bar, a list of bookmarks and the links a page opens.
library;

/// Where a tab goes for what the user typed: [typedAddress], anything else a search. [search] is the address of a
/// search with `{query}` where the typed text goes, e.g. `https://search.example/?q={query}`. Null for blank input,
/// and for a [search] that does not make a web address.
Uri? addressFor(String input, {required String search}) {
  assert(search.contains(_queryMark), 'the search address has no $_queryMark for the typed text');
  final text = input.trim();
  if (text.isEmpty) return null;
  final typed = typedAddress(text);
  if (typed != null) return typed;
  final uri = Uri.tryParse(search.replaceAll(_queryMark, Uri.encodeQueryComponent(text)));
  return uri != null && navigationFor(uri) == Navigation.web ? uri : null;
}

/// The address in what the user typed: as written, or a bare host ("example.org", "intranet:8080/x") over https.
/// Null when it is not an address.
Uri? typedAddress(String input) {
  final text = input.trim();
  if (text.isEmpty || text.contains(RegExp(r'\s'))) return null;
  final typed = Uri.tryParse(text);
  final scheme = typed?.scheme.toLowerCase() ?? '';
  // "example.org:443/x" parses with "example.org" as its scheme: a host, not a scheme.
  if (typed != null && _schemes.contains(scheme)) return typed;
  if (!_hostLike.hasMatch(text)) return null;
  final uri = Uri.tryParse('https://$text');
  return uri != null && uri.host.isNotEmpty ? uri : null;
}

/// What a tab does with an address.
enum Navigation {
  /// A web page: the tab opens it.
  web,

  /// Mail and phone numbers: the system's own app opens them.
  system,

  /// Files, scripts, data and every other kind: never opened.
  refused,
}

Navigation navigationFor(Uri uri) => switch (uri.scheme.toLowerCase()) {
  'http' || 'https' when uri.host.isNotEmpty => Navigation.web,
  'mailto' || 'tel' => Navigation.system,
  _ => Navigation.refused,
};

/// Whether the connection to [uri] is encrypted.
bool isSecure(Uri uri) => uri.scheme.toLowerCase() == 'https';

/// The host as an address bar shows it first: "example.org", without "www.", with a port only when it is not the
/// scheme's own.
String displayHost(Uri uri) =>
    '${uri.host.toLowerCase().replaceFirst(RegExp(r'^www\.'), '')}${uri.hasPort ? ':${uri.port}' : ''}';

/// The same address on its site's "www." host, for a bare domain that did not answer: "example.org" may have no
/// server of its own where "www.example.org" has. Null for any other host (a subdomain such as "docs.example.org",
/// an IP address, "localhost"): its "www." would be a guess.
Uri? wwwAlternative(Uri uri) {
  final labels = uri.host.split('.');
  if (labels.length != 2 || labels.any((l) => l.isEmpty)) return null;
  return uri.replace(host: 'www.${uri.host}');
}

/// The rest of the address after the host, as an address bar shows it dimmed: "/path/page?x=1".
String displayRest(Uri uri) {
  final rest = '${uri.path}${uri.hasQuery ? '?${uri.query}' : ''}${uri.hasFragment ? '#${uri.fragment}' : ''}';
  return rest == '/' ? '' : rest;
}

const _queryMark = '{query}';

/// Schemes [addressFor] takes as written; anything else before a colon is a host with its port.
const _schemes = {'http', 'https', 'mailto', 'tel', 'file', 'data', 'javascript', 'about', 'blob', 'ftp', 'ws', 'wss'};

/// A host (with dots, or "localhost", or an IPv4 address), an optional port, then a path, query or fragment.
final _hostLike = RegExp(
  r'^(localhost|\d{1,3}(\.\d{1,3}){3}|[^\s/?#:.]+(\.[^\s/?#:.]+)*\.[^\s/?#:.\d]{2,})(:\d{1,5})?([/?#].*)?$',
  caseSensitive: false,
);
