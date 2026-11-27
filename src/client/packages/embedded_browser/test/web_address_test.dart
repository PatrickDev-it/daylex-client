import 'package:embedded_browser/embedded_browser.dart';
import 'package:flutter_test/flutter_test.dart';

const _search = 'https://search.example/find?q={query}';

void main() {
  group('addressFor', () {
    test('a host goes over https, a known scheme as typed, anything else to the search', () {
      expect(addressFor('example.org', search: _search), Uri.parse('https://example.org'));
      expect(addressFor('  www.example.org/page  ', search: _search), Uri.parse('https://www.example.org/page'));
      expect(addressFor('http://intranet.example.org', search: _search), Uri.parse('http://intranet.example.org'));
      expect(addressFor('localhost:8080/x', search: _search), Uri.parse('https://localhost:8080/x'));
      expect(addressFor('example.org:443/x', search: _search), Uri.parse('https://example.org:443/x'));
      expect(addressFor('192.168.1.10', search: _search), Uri.parse('https://192.168.1.10'));
      final search = addressFor('winter coats size 12', search: _search)!;
      expect(search.host, 'search.example');
      expect(search.queryParameters['q'], 'winter coats size 12');
      expect(addressFor('   ', search: _search), isNull);
    });

    test('the typed text is encoded as a search engine reads it, whatever it holds', () {
      for (final text in ['a&b=c', 'naïve résumé', '100% #1 / ? + plus', 'x' * 300]) {
        final address = addressFor(text, search: _search)!;
        expect(address, Uri.https('search.example', '/find', {'q': text}), reason: text);
        expect(address.queryParameters, {'q': text});
      }
    });

    test('a search address that is not a web address finds nothing, and never throws', () {
      expect(addressFor('winter coats', search: 'file:///{query}'), isNull);
      expect(addressFor('winter coats', search: 'mailto:{query}'), isNull);
      expect(addressFor('winter coats', search: 'not a url {query}'), isNull);
      // What the user typed as an address is not sent to the search at all.
      expect(addressFor('example.org', search: 'file:///{query}'), Uri.parse('https://example.org'));
    });

    test('an address of another kind is taken as written, for the caller to refuse', () {
      expect(navigationFor(addressFor('javascript:alert(1)', search: _search)!), Navigation.refused);
      expect(navigationFor(addressFor('mailto:someone@example.org', search: _search)!), Navigation.system);
    });
  });

  test('typedAddress takes only addresses: there is no search to fall back on', () {
    expect(typedAddress('example.org'), Uri.parse('https://example.org'));
    expect(typedAddress('winter coats'), isNull);
    expect(typedAddress('coats'), isNull);
    expect(typedAddress(''), isNull);
  });

  test('only web pages open in a tab; mail and phone go to the system; the rest never opens', () {
    expect(navigationFor(Uri.parse('https://a.example')), Navigation.web);
    expect(navigationFor(Uri.parse('HTTP://a.example')), Navigation.web);
    expect(navigationFor(Uri.parse('mailto:someone@a.example')), Navigation.system);
    expect(navigationFor(Uri.parse('tel:+15550100')), Navigation.system);
    for (final refused in [
      'javascript:alert(1)',
      'file:///C:/x.pdf',
      'data:text/html,x',
      'ftp://a.example',
      'about:blank',
      'blob:https://a.example/1',
      'ws://a.example',
      'https:',
      '',
    ]) {
      expect(navigationFor(Uri.parse(refused)), Navigation.refused, reason: refused);
    }
  });

  test('a bar shows the host first and the rest dimmed', () {
    final uri = Uri.parse('https://www.example.org/docs/page?x=1#a');
    expect(displayHost(uri), 'example.org');
    expect(displayRest(uri), '/docs/page?x=1#a');
    expect(displayRest(Uri.parse('https://a.example/')), '');
    expect(displayHost(Uri.parse('http://localhost:8080/')), 'localhost:8080');
    expect(isSecure(uri), isTrue);
    expect(isSecure(Uri.parse('http://a.example')), isFalse);
  });

  test("a bare domain is offered on its site's www host; any other host is not guessed", () {
    expect(wwwAlternative(Uri.parse('https://example.org/page?x=1')), Uri.parse('https://www.example.org/page?x=1'));
    for (final none in [
      'https://www.example.org/',
      'https://docs.example.org/',
      'http://10.0.0.1/',
      'http://localhost:8080/',
    ]) {
      expect(wwwAlternative(Uri.parse(none)), isNull, reason: none);
    }
  });
}
