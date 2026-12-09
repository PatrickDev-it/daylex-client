/// What a browser tab accepts as an address, once for the address bar, the portals and the links a page opens: the
/// rules of the `embedded_browser` package, with the search this app sends free text to.
library;

import 'package:embedded_browser/embedded_browser.dart' as browser;

export 'package:embedded_browser/embedded_browser.dart'
    show Navigation, displayHost, displayRest, isSecure, navigationFor, typedAddress, wwwAlternative;

/// Where a tab goes for free text: a Google search.
const searchAddress = 'https://www.google.com/search?q={query}';

/// Where a tab goes for what the user typed: [typedAddress], anything else a Google search. Null for blank input.
Uri? addressFor(String input) => browser.addressFor(input, search: searchAddress);
