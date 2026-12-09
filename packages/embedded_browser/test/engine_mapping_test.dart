import 'package:embedded_browser/embedded_browser.dart';
import 'package:embedded_browser/src/webkit_page.dart';
import 'package:embedded_browser/src/windows_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:webview_flutter/webview_flutter.dart' show WebViewPermissionResourceType;
import 'package:webview_flutter_windows/webview_flutter_windows.dart' show WebErrorStatus, WebviewPermissionKind;

void main() {
  test('WebKit: a network failure is named by its code, and a refused certificate is not a page left behind', () {
    PageProblem? url(int code, {String? at, String? refused}) =>
        webKitProblem(code, domain: 'NSURLErrorDomain', url: at == null ? null : Uri.parse(at), refusedHost: refused);
    expect(url(-1003), PageProblem.unreachable, reason: 'the name of the site is unknown');
    expect(url(-1004), PageProblem.unreachable, reason: 'the site does not answer');
    expect(url(-1009), PageProblem.unreachable, reason: 'no network');
    expect(url(-1001), PageProblem.timeout);
    expect(url(-1202), PageProblem.certificate);
    expect(url(-1201), PageProblem.certificate);
    expect(url(-1100), PageProblem.other);
    expect(url(-999, at: 'https://a.example/', refused: 'a.example'), PageProblem.certificate);
    expect(url(-999, at: 'https://a.example/', refused: 'cdn.b.example'), isNull, reason: 'another site, refused alone');
    expect(url(-999, at: 'https://a.example/'), isNull, reason: 'the user went elsewhere');
    expect(webKitProblem(102, domain: 'WebKitErrorDomain'), isNull);
    expect(webKitProblem(204, domain: 'WebKitErrorDomain'), isNull);
    expect(webKitProblem(2, domain: 'WKErrorDomain'), PageProblem.other, reason: 'the page process ended');
  });

  test('WebView2: a site that refused the connection is unreachable, a load left for another is no failure', () {
    expect(webView2Problem(WebErrorStatus.unknown), PageProblem.unreachable, reason: 'WebView2 names no refused port');
    expect(webView2Problem(WebErrorStatus.hostNameNotResolved), PageProblem.unreachable);
    expect(webView2Problem(WebErrorStatus.timeout), PageProblem.timeout);
    expect(webView2Problem(WebErrorStatus.certificateIsInvalid), PageProblem.certificate);
    expect(webView2Problem(WebErrorStatus.certificateExpired), PageProblem.certificate);
    expect(webView2Problem(WebErrorStatus.operationCanceled), isNull);
    expect(webView2Problem(WebErrorStatus.redirectFailed), PageProblem.other);
  });

  group('permissions', () {
    test('every kind of request WebView2 reports is one of ours, and the ones it cannot name are "other"', () {
      expect({for (final k in WebviewPermissionKind.values) k: windowsPermission(k)}, {
        WebviewPermissionKind.unknown: PagePermission.other,
        WebviewPermissionKind.microphone: PagePermission.microphone,
        WebviewPermissionKind.camera: PagePermission.camera,
        WebviewPermissionKind.geoLocation: PagePermission.location,
        WebviewPermissionKind.notifications: PagePermission.notifications,
        WebviewPermissionKind.otherSensors: PagePermission.other,
        WebviewPermissionKind.clipboardRead: PagePermission.clipboard,
      });
    });

    test('WebKit grants a request only when every resource it asks for is allowed; by default none is', () {
      const camera = WebViewPermissionResourceType.camera, microphone = WebViewPermissionResourceType.microphone;
      expect(webKitGrants({camera}, const {}), isFalse);
      expect(webKitGrants({microphone}, const {}), isFalse);
      expect(webKitGrants({camera}, {PagePermission.camera}), isTrue);
      expect(webKitGrants({camera, microphone}, {PagePermission.camera}), isFalse, reason: 'half a grant is a refusal');
      expect(webKitGrants({camera, microphone}, {PagePermission.camera, PagePermission.microphone}), isTrue);
      expect(webKitGrants({camera}, {PagePermission.location, PagePermission.other}), isFalse);
    });

    test('a page is refused everything unless the options say otherwise', () {
      expect(const PageOptions().allowedPermissions, isEmpty);
    });
  });
}
