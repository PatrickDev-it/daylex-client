import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:embedded_browser/testing.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/app.dart';
import 'package:daylex/features/agent/agent_controller.dart';
import 'package:daylex/features/browser/browser_state.dart';
import 'package:daylex/features/browser/engine/engine.dart';
import 'package:daylex/features/browser/page_file.dart';
import 'package:daylex/features/browser/portals.dart';
import 'package:daylex/features/browser/web_address.dart';
import 'package:daylex/features/workspace/ui_state.dart';
import 'package:daylex/ui/browser/address_bar.dart';
import 'package:daylex/ui/browser/browser_host.dart';
import 'package:daylex/ui/chat/composer_inputs.dart';
import 'package:daylex/ui/shortcuts.dart';

import 'test_app.dart';

/// The integrated browser (rfc/052): what an address becomes, the shared tabs, the keys a page hands back, the
/// page as a file for the chat, and every path through the panel with a fake engine in place of WebView2.
void main() {
  group('addresses', () {
    test('a host goes over https, a known scheme as typed, anything else to a search', () {
      expect(addressFor('normattiva.it'), Uri.parse('https://normattiva.it'));
      expect(addressFor('  www.gazzettaufficiale.it/atto  '), Uri.parse('https://www.gazzettaufficiale.it/atto'));
      expect(addressFor('http://intranet.studio.it'), Uri.parse('http://intranet.studio.it'));
      expect(addressFor('localhost:8080/x'), Uri.parse('https://localhost:8080/x'));
      expect(addressFor('normattiva.it:443/x'), Uri.parse('https://normattiva.it:443/x'));
      expect(addressFor('192.168.1.10'), Uri.parse('https://192.168.1.10'));
      final search = addressFor('art. 2043 codice civile')!;
      expect(search.host, 'www.google.com');
      expect(search.queryParameters['q'], 'art. 2043 codice civile');
      expect(addressFor('   '), isNull);
    });

    test('free text goes to the same Google search as before, whatever it holds', () {
      for (final text in ['art. 2043 codice civile', 'a&b=c', 'caffè e latte', '100% #1 / ? + plus']) {
        expect(addressFor(text), Uri.https('www.google.com', '/search', {'q': text}), reason: text);
      }
    });
  });

  group('tabs', () {
    late ProviderContainer container;
    late BrowserNotifier browser;
    setUp(() {
      container = ProviderContainer();
      browser = container.read(browserProvider.notifier);
    });
    tearDown(() => container.dispose());
    BrowserState state() => container.read(browserProvider);

    test('a link opened in a new tab lands right after its own; closing the active one shows the one before', () {
      final a = browser.open(url: 'https://a.it/');
      final b = browser.open(url: 'https://b.it/');
      final fromA = browser.open(url: 'https://a.it/2', after: a);
      expect(state().tabs.map((t) => t.id), [a, fromA, b]);
      expect(state().activeId, fromA);
      expect(state().inFront, isTrue);

      browser.close(fromA);
      expect(state().activeId, a);
      browser.close(a);
      expect(state().activeId, b);
      browser.close(b);
      expect(state().tabs, isEmpty);
      expect(state().activeId, isNull);
      expect(state().inFront, isFalse, reason: "with no web tab left the chat's own tab comes back");
    });

    test('closed tabs reopen last first; a tab still on its portals is not remembered', () {
      final a = browser.open(url: 'https://a.it/');
      final blank = browser.open();
      final b = browser.open(url: 'https://b.it/');
      browser
        ..close(a)
        ..close(blank)
        ..close(b);
      expect(state().closed.map((t) => t.url), ['https://a.it/', 'https://b.it/']);
      expect(browser.reopenClosed(), isTrue);
      expect(state().active?.url, 'https://b.it/');
      expect(browser.reopenClosed(), isTrue);
      expect(browser.reopenClosed(), isFalse);
    });

    test('only the last ${BrowserNotifier.closedLimit} closed tabs are kept', () {
      for (var i = 0; i < BrowserNotifier.closedLimit + 5; i++) {
        browser.close(browser.open(url: 'https://a.it/$i'));
      }
      expect(state().closed, hasLength(BrowserNotifier.closedLimit));
      expect(state().closed.first.url, 'https://a.it/5');
    });

    test('a page reporting itself unchanged changes nothing', () {
      final id = browser.open(url: 'https://a.it/');
      browser.pageChanged(id, url: 'https://a.it/', title: 'A', icon: '');
      var notified = 0;
      container.listen(browserProvider, (_, _) => notified++);
      browser.pageChanged(id, url: 'https://a.it/', title: 'A', icon: '');
      expect(notified, 0);
      browser.pageChanged(id, title: 'A2', icon: 'https://a.it/favicon.ico');
      expect(notified, 1);
      expect(state().active?.icon, 'https://a.it/favicon.ico');
      browser.pageChanged(id, icon: '');
      expect(state().active?.icon, isNull);
    });

    test('the web tab shows beside the chat when in front, or when the chat has no tab of its own', () {
      final id = browser.open(url: 'https://a.it/');
      expect(state().shownBeside(chatTab: true)?.id, id);
      browser.yieldToChat();
      expect(state().shownBeside(chatTab: true), isNull);
      expect(state().shownBeside(chatTab: false)?.id, id);
    });

    test('tabs and portals survive a restart; a removed ready portal stays removed, a new one arrives once', () {
      final a = browser.open(url: 'https://a.it/');
      browser
        ..pageChanged(a, title: 'A', icon: 'https://a.it/i.png')
        ..addPortal('Intranet', 'https://intranet.studio.it/')
        ..removePortal('sole24ore');
      final saved = jsonDecode(jsonEncode(BrowserNotifier.toJson(state()))) as Map<String, dynamic>;
      final back = BrowserNotifier.fromJson(saved);
      expect(back.tabs.single.title, 'A');
      expect(back.tabs.single.icon, 'https://a.it/i.png');
      expect(back.activeId, a);
      expect(back.inFront, isTrue);
      expect(back.portals.map((p) => p.id), isNot(contains('sole24ore')));
      expect(back.portals.last.name, 'Intranet');

      // A version that did not know OneLegale yet: the lawyer gets it, once.
      final older = {
        ...saved,
        'portals': [for (final p in saved['portals'] as List) if (p['id'] != 'onelegale') p],
        'builtIns': [for (final p in builtInPortals) if (p.id != 'onelegale') p.id],
      };
      expect(BrowserNotifier.fromJson(older).portals.where((p) => p.id == 'onelegale'), hasLength(1));
    });

    test('a saved list this version cannot read loses only what it cannot read', () {
      final back = BrowserNotifier.fromJson({
        'tabs': [
          {'id': 'x', 'url': 'https://a.it/'},
          'junk',
          {'url': 'https://no-id.it/'},
        ],
        'activeId': 'gone',
        'inFront': true,
        'portals': [
          {'id': 'p', 'name': 'P', 'url': 'https://p.it/', 'group': 'unknown'},
          {'id': 3},
        ],
      });
      expect(back.tabs.map((t) => t.id), ['x']);
      expect(back.activeId, 'x', reason: 'an active id that is gone falls back to the last tab');
      expect(back.portals.first.group, PortalGroup.mine);
      expect(back.portals.map((p) => p.id), containsAll(builtInPortals.map((p) => p.id)));
    });

    test('portals are renamed and removed by id; a blank name keeps the old one', () {
      browser.addPortal('  ', 'https://x.it/');
      final added = state().portals.last;
      expect(added.name, 'https://x.it/');
      browser.renamePortal(added.id, '  Studio  ');
      expect(state().portals.last.name, 'Studio');
      browser.renamePortal(added.id, ' ');
      expect(state().portals.last.name, 'Studio');
      browser.removePortal(added.id);
      expect(state().portals.any((p) => p.id == added.id), isFalse);
    });

    test('the ready list has no Leggi d\'Italia, and every entry opens in a tab', () {
      expect(builtInPortals.map((p) => p.name.toLowerCase()), isNot(contains(contains('leggi d'))));
      for (final p in builtInPortals) {
        expect(navigationFor(Uri.parse(p.url)), Navigation.web, reason: p.name);
        expect(p.group, isNot(PortalGroup.mine));
      }
    });
  });

  group('page keys', () {
    test('every global shortcut reaches the app from inside a page, and comes back as itself', () {
      for (final s in AppShortcut.values.where((s) => s.scope == ShortcutScope.global)) {
        for (final a in s.activators) {
          final combo = comboOf(a);
          expect(combo, isNotNull, reason: '$s ${a.trigger}');
          expect(shortcutFor(combo!), s, reason: '$s ${a.trigger}');
        }
      }
    });

    test("a page's text field keeps the keys a web editor uses (Ctrl+B is bold there); the tab keys never", () {
      final always = pageKeys(always: true), outside = pageKeys(always: false);
      expect(outside, contains(const KeyCombo('b', ctrl: true)));
      expect(outside, contains(const KeyCombo('k', ctrl: true)));
      expect(always, isNot(contains(const KeyCombo('b', ctrl: true))));
      for (final k in [
        const KeyCombo('t', ctrl: true),
        const KeyCombo('w', ctrl: true),
        const KeyCombo('Tab', ctrl: true),
        const KeyCombo('l', ctrl: true),
        const KeyCombo('F5'),
        const KeyCombo('ArrowLeft', alt: true),
      ]) {
        expect(always, contains(k), reason: k.key);
      }
      expect(always.toSet().intersection(outside.toSet()), isEmpty);
      // A page reports "T" with Shift held: the same key.
      expect(shortcutFor(const KeyCombo('T', ctrl: true, shift: true)), AppShortcut.reopenTab);
    });

  });

  group('the page for the chat', () {
    test('kept pages wait on disk for the chat, and only their own folders are swept', () async {
      final temp = await Directory.systemTemp.createTemp('pa_sweep');
      addTearDown(() => temp.delete(recursive: true));
      final page = await Directory('${temp.path}/daylex-page-1').create();
      await File('${page.path}/Pagina.html').writeAsString('x');
      final other = await Directory('${temp.path}/altro').create();

      await sweepPageFiles(temp, DateTime.now().subtract(keptPagesFor));
      expect(page.existsSync(), isTrue, reason: 'a page kept today is still waiting for the chat');
      await sweepPageFiles(temp, DateTime.now().add(const Duration(minutes: 1)));
      expect(page.existsSync(), isFalse);
      expect(other.existsSync(), isTrue);
    });
  });

  group('live pages', () {
    ProviderContainer containerWith(FakeEngine engine) {
      final container = ProviderContainer(overrides: [browserEngineProvider.overrideWithValue(engine)]);
      addTearDown(container.dispose);
      return container;
    }

    test('a tab starts its page on its address, with the keys of the app and no permission granted', () {
      final engine = FakeEngine();
      final pages = containerWith(engine).read(livePagesProvider);
      pages.pageFor('a', address: Uri.parse('https://a.it/'));
      final options = engine.pages.single.options;
      expect(options.appKeys, pageKeys(always: true));
      expect(options.outsideFieldKeys, pageKeys(always: false));
      expect(options.dialogs, isNotNull);
      expect(options.allowedPermissions, isEmpty, reason: 'camera, microphone, location and the rest stay refused');
      expect(engine.pages.single.loaded, [Uri.parse('https://a.it/')]);
    });

    test('at most six pages stay, the one shown longest ago released first', () {
      final engine = FakeEngine();
      final pages = containerWith(engine).read(livePagesProvider);
      for (var i = 0; i < 7; i++) {
        pages.pageFor('tab $i');
      }
      expect(engine.pages.where((p) => !p.disposed), hasLength(6));
      expect(engine.pages.first.disposed, isTrue);
    });

    test('mail and phone a page goes to by itself reach the system, as a clicked link does', () async {
      TestWidgetsFlutterBinding.ensureInitialized();
      final launched = <Object?>[];
      const launcher = MethodChannel('plugins.flutter.io/url_launcher');
      final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(launcher, (call) async {
        launched.add((call.arguments as Map)['url']);
        return true;
      });
      addTearDown(() => messenger.setMockMethodCallHandler(launcher, null));
      final engine = FakeEngine();
      containerWith(engine).read(livePagesProvider).pageFor('a');
      await engine.pages.single.options.openSystem!(Uri.parse('mailto:pec@studio.it'));
      expect(launched, ['mailto:pec@studio.it']);
    });
  });

  group('the panel', () {
    setUpAll(loadAppFonts);

    testWidgets('Ctrl+T opens the portals with the keyboard in the address bar; a portal opens in the tab', (
      tester,
    ) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);

      final tab = container.read(browserProvider).active!;
      expect(tab.url, isNull);
      expect(find.text(itL10n.browserPortalsOfficial), findsOneWidget);
      expect(find.text('Gazzetta Ufficiale'), findsOneWidget);
      expect(container.read(addressFocusProvider).hasFocus, isTrue);
      expect(engine.pages, isEmpty, reason: 'the portals need no browser process');

      await tester.tap(find.text('Normattiva'));
      await _pump(tester);
      expect(engine.pages.single.loaded, [Uri.parse('https://www.normattiva.it/')]);
      expect(container.read(browserProvider).active?.title, 'Pagina www.normattiva.it');
      expect(find.text('Pagina www.normattiva.it'), findsOneWidget, reason: 'the tab is named after its page');
    });

    testWidgets('«Portali» opened by the pointer resting on it stays open under the click that follows', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'a.it');
      await tester.tap(find.byTooltip(itL10n.panelOpenTab));
      await _pump(tester);

      final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
      addTearDown(mouse.removePointer);
      await mouse.addPointer(location: Offset.zero);
      final portals = tester.getCenter(find.text(itL10n.browserPortalsMenu));
      await mouse.moveTo(portals);
      await _pump(tester);
      expect(find.text('Normattiva'), findsOneWidget);
      await mouse.down(portals);
      await mouse.up();
      await _pump(tester);
      expect(find.text('Normattiva'), findsOneWidget, reason: 'the click does not close what the pointer opened');

      await tester.tap(find.text('Normattiva'));
      await _pump(tester);
      expect(container.read(browserProvider).active?.url, 'https://www.normattiva.it/');
    });

    testWidgets('the address bar opens what is typed; back and forward walk the history', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'normattiva.it');
      final page = engine.pages.single;
      await _go(tester, 'art. 2043 codice civile');
      expect(page.loaded.last.host, 'www.google.com');
      expect(container.read(addressFocusProvider).hasFocus, isFalse, reason: 'the page has the keyboard now');
      expect(page.focuses, greaterThan(0));

      await tester.tap(_tip(itL10n.browserBack));
      await _pump(tester);
      expect(page.state.value.url, Uri.parse('https://normattiva.it'));
      expect(container.read(browserProvider).active?.url, 'https://normattiva.it');
      await tester.tap(_tip(itL10n.browserForward));
      await _pump(tester);
      expect(page.state.value.url?.host, 'www.google.com');

      // A typed address that is not a web page never reaches the page.
      await _go(tester, 'javascript:alert(1)');
      expect(page.loaded.where((u) => u.scheme == 'javascript'), isEmpty);
      expect(find.text(itL10n.browserRefused), findsOneWidget);
    });

    testWidgets('a page that did not open says why; Riprova reloads it', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'normattiva.it');
      final page = engine.pages.single;
      expect(find.byTooltip(itL10n.browserSecure), findsOneWidget);
      page.report(page.state.value.copyWith(problem: () => PageProblem.unreachable));
      await _pump(tester);
      expect(find.text(itL10n.browserProblemUnreachableTitle), findsOneWidget);
      expect(find.byTooltip(itL10n.browserSecure), findsNothing, reason: 'no page, no connection to call encrypted');
      await tester.tap(find.text(itL10n.browserRetry));
      await _pump(tester);
      expect(page.reloads, 1);
      expect(find.text(itL10n.browserProblemUnreachableTitle), findsNothing);

      // WebView2 titles its own error page («Errore dell'orologio»): the tab names the site instead.
      page.report(page.state.value.copyWith(problem: () => PageProblem.certificate, title: "Errore dell'orologio"));
      await _pump(tester);
      expect(find.text(itL10n.browserProblemCertificateTitle), findsOneWidget);
      expect(find.text(itL10n.browserOpenOutside), findsNothing, reason: 'an invalid certificate is not worked around');
      expect(find.text("Errore dell'orologio"), findsNothing);
      expect(container.read(browserProvider).active?.title, '', reason: 'the site, not the page before it');
      expect(find.byTooltip(itL10n.browserSecure), findsNothing, reason: 'an https address with a refused certificate');
      expect(find.byTooltip(itL10n.browserNotSecure), findsOneWidget);
      // Trying again does not bring the error page's title back while the page loads.
      await tester.tap(find.text(itL10n.browserRetry));
      await _pump(tester);
      expect(find.text("Errore dell'orologio"), findsNothing);
    });

    testWidgets('a bare domain that did not answer offers its www site first', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'gazzettaufficiale.it');
      final page = engine.pages.single;
      page.report(page.state.value.copyWith(problem: () => PageProblem.unreachable));
      await _pump(tester);
      final www = find.text(itL10n.browserOpenWww('www.gazzettaufficiale.it'));
      expect(www, findsOneWidget);
      expect(find.text(itL10n.browserRetry), findsOneWidget, reason: 'trying again stays one click away');
      await tester.tap(www);
      await _pump(tester);
      expect(page.loaded.last, Uri.parse('https://www.gazzettaufficiale.it'));
      expect(container.read(browserProvider).active?.url, 'https://www.gazzettaufficiale.it');
      expect(find.text(itL10n.browserProblemUnreachableTitle), findsNothing);
    });

    testWidgets('Allega puts the page in the attachments of the chat being written', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'normattiva.it');
      await tester.tap(find.text(itL10n.browserAttachShort));
      await _settleFiles(tester);
      final attached = container.read(sessionProvider(AgentController.draftId)).attachments;
      expect(attached.single.name, endsWith('.html'));
      expect(attached.single.name, startsWith('Pagina normattiva.it '));
      // Read when the chat is sent, as a dropped file: the page waits on disk.
      final path = attached.single.localPath!;
      addTearDown(() => File(path).parent.deleteSync(recursive: true));
      final html = await tester.runAsync(() => File(path).readAsString());
      expect(html, contains('<p>Art. 2043</p>'));
      expect(html, contains('<html lang="it">'));
      expect(html, contains('<meta name="daylex-source" content="https://normattiva.it">'));
      expect(html, contains('<meta name="daylex-captured" content="'));
    });

    testWidgets('a page still reaches the chat when its tab closes while it is taken', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'normattiva.it');
      final page = engine.pages.single..captureHeld = Completer();
      await tester.tap(find.text(itL10n.browserAttachShort));
      await _pump(tester);
      await _press(tester, LogicalKeyboardKey.keyW, ctrl: true);
      expect(container.read(browserProvider).tabs, isEmpty);

      page.captureHeld!.complete();
      await _settleFiles(tester);
      final attached = container.read(sessionProvider(AgentController.draftId)).attachments;
      addTearDown(() => File(attached.single.localPath!).parent.deleteSync(recursive: true));
      expect(attached.single.name, startsWith('Pagina normattiva.it '));
    });

    testWidgets('a page that cannot be taken says so, and nothing is attached', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'normattiva.it');
      engine.pages.single.captureFails = true;
      await tester.tap(find.text(itL10n.browserAttachShort));
      await _settleFiles(tester);
      expect(find.text(itL10n.browserAttachFailed), findsOneWidget);
      expect(container.read(sessionProvider(AgentController.draftId)).attachments, isEmpty);
    });

    testWidgets('what the page asks: a new tab right after it, the app shortcuts, the zoom', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'a.it');
      final first = container.read(browserProvider).active!.id;
      final page = engine.pages.single;

      page.emit(OpenInNewTab(Uri.parse('https://b.it/')));
      page.emit(OpenInNewTab(Uri.parse('file:///C:/segreto.pdf')));
      await _pump(tester);
      final tabs = container.read(browserProvider).tabs;
      expect(tabs.map((t) => t.url), ['https://a.it', 'https://b.it/']);
      expect(engine.pages.last.loaded, [Uri.parse('https://b.it/')]);

      container.read(browserProvider.notifier).activate(first);
      await _pump(tester);
      page.emit(const PageZoom(1));
      await _pump(tester);
      expect(page.state.value.zoom, 1.1);

      // A link to mail goes to the system's app; one to another app, nowhere.
      final launched = <Object?>[];
      const launcher = MethodChannel('plugins.flutter.io/url_launcher');
      final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(launcher, (call) async {
        launched.add((call.arguments as Map)['url']);
        return true;
      });
      addTearDown(() => messenger.setMockMethodCallHandler(launcher, null));
      page.emit(OpenOutside(Uri.parse('mailto:pec@studio.it')));
      await _pump(tester);
      expect(launched, ['mailto:pec@studio.it']);
      expect(find.text(itL10n.browserRefused), findsNothing);
      page.emit(OpenOutside(Uri.parse('ms-word:ofe|u|https://a.it/atto.docx')));
      await _pump(tester);
      expect(launched, hasLength(1));
      expect(find.text(itL10n.browserRefused), findsOneWidget);
      expect(container.read(browserProvider).tabs, hasLength(2));

      // Ctrl+W pressed with the keyboard in the page closes the web tab, not the chat's.
      page.emit(const PageKey(KeyCombo('w', ctrl: true)));
      await _pump(tester);
      expect(container.read(browserProvider).tabs.map((t) => t.url), ['https://b.it/']);
      expect(page.disposed, isTrue, reason: "a closed tab's browser process goes");
    });

    testWidgets('Ctrl+T and Ctrl+L pressed in the page leave the keyboard in the address bar', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'a.it');
      final page = engine.pages.single;
      expect(container.read(addressFocusProvider).hasFocus, isFalse);

      // The tab the page was in leaves the screen with it: what it asked still lands.
      page.emit(const PageKey(KeyCombo('t', ctrl: true)));
      await _pump(tester);
      expect(container.read(browserProvider).active?.url, isNull);
      expect(container.read(addressFocusProvider).hasFocus, isTrue);

      // A tab brought forward takes the keyboard into its page, as in a browser, not its address bar.
      final focuses = page.focuses;
      await tester.tap(find.text('Pagina a.it'));
      await _pump(tester);
      expect(container.read(addressFocusProvider).hasFocus, isFalse);
      expect(page.focuses, focuses + 1);
      page.emit(const PageKey(KeyCombo('l', ctrl: true)));
      await _pump(tester);
      expect(container.read(addressFocusProvider).hasFocus, isTrue);

      // Not while the lawyer writes to the chat: the page is read beside it.
      final composer = container.read(composerInputsProvider).focus;
      await _press(tester, LogicalKeyboardKey.keyK, ctrl: true);
      expect(composer.hasFocus, isTrue);
      await tester.tap(find.text(itL10n.browserNewTab));
      await _pump(tester);
      expect(composer.hasFocus, isTrue);
      expect(container.read(addressFocusProvider).hasFocus, isFalse);
    });

    testWidgets('page keys act on the page shown: F5 reloads, Alt+arrows walk it, Ctrl+Shift+T reopens', (
      tester,
    ) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'a.it');
      await _go(tester, 'b.it');
      final page = engine.pages.single;

      await _press(tester, LogicalKeyboardKey.f5);
      expect(page.reloads, 1);
      await _press(tester, LogicalKeyboardKey.arrowLeft, alt: true);
      expect(page.state.value.url, Uri.parse('https://a.it'));
      await _press(tester, LogicalKeyboardKey.equal, ctrl: true);
      expect(page.state.value.zoom, 1.1);
      await _press(tester, LogicalKeyboardKey.digit0, ctrl: true);
      expect(page.state.value.zoom, 1);

      await _press(tester, LogicalKeyboardKey.keyW, ctrl: true);
      expect(container.read(browserProvider).tabs, isEmpty);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true, shift: true);
      expect(container.read(browserProvider).active?.url, 'https://a.it');

      await _press(tester, LogicalKeyboardKey.keyL, ctrl: true);
      expect(container.read(addressFocusProvider).hasFocus, isTrue);
      await _press(tester, LogicalKeyboardKey.escape);
      expect(container.read(addressFocusProvider).hasFocus, isFalse);
    });

    testWidgets('closing the last web tab gives the panel back to the chat', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      expect(find.byType(AddressBar), findsOneWidget);
      await _press(tester, LogicalKeyboardKey.keyW, ctrl: true);
      expect(container.read(browserProvider).tabs, isEmpty);
      expect(find.byType(AddressBar), findsNothing);
      expect(find.text('Gazzetta Ufficiale'), findsNothing);
    });

    testWidgets('a portal of the lawyer is added from the page menu, renamed and removed', (tester) async {
      final engine = FakeEngine();
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      await _go(tester, 'intranet.studio.it');
      await tester.tap(_tip(itL10n.browserMore));
      await _pump(tester);
      await tester.tap(find.text(itL10n.browserAddPortal));
      await _pump(tester);
      // The dialog offers the page's title as the name.
      expect(find.widgetWithText(TextField, 'Pagina intranet.studio.it'), findsOneWidget);
      await tester.tap(find.text(itL10n.browserPortalAdd));
      await _pump(tester);
      final mine = container.read(browserProvider).portals.where((p) => p.group == PortalGroup.mine);
      expect(mine.single.url, 'https://intranet.studio.it');

      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      expect(find.text(itL10n.browserPortalsMineEmpty), findsNothing);
      // The row's menu: there for the keyboard even before the pointer reaches the row.
      Finder rowMenu() => find.descendant(
        of: find.ancestor(of: find.text('intranet.studio.it'), matching: find.byType(InkWell)).first,
        matching: _tip(itL10n.browserMore),
      );
      await tester.tap(rowMenu());
      await _pump(tester);
      await tester.tap(find.text(itL10n.rename));
      await _pump(tester);
      expect(find.text(itL10n.browserPortalRenameTitle), findsOneWidget);
      await tester.enterText(find.widgetWithText(TextField, 'Pagina intranet.studio.it'), 'Intranet dello studio');
      await tester.tap(find.text(itL10n.save));
      await _pump(tester);
      expect(find.text('Intranet dello studio'), findsOneWidget);

      await tester.tap(rowMenu());
      await _pump(tester);
      await tester.tap(find.text(itL10n.browserPortalRemove));
      await _pump(tester);
      expect(find.text('Intranet dello studio'), findsNothing);
      expect(find.text(itL10n.browserPortalsMineEmpty), findsOneWidget);
    });

    testWidgets('where pages cannot be shown, a tab says so and opens its address outside', (tester) async {
      final engine = FakeEngine(BrowserSupport.external);
      final container = await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      expect(find.text(itL10n.browserExternalTitle), findsOneWidget);
      expect(find.text('Gazzetta Ufficiale'), findsOneWidget, reason: 'the portals are still one click away');
      container.read(browserProvider.notifier).go(container.read(browserProvider).active!.id, 'https://a.it/');
      await _pump(tester);
      expect(find.text(itL10n.browserOpenOutside), findsOneWidget);
      expect(engine.pages, isEmpty);
      // No page here ever goes back, reloads or can be attached: the bar keeps only what works.
      for (final dead in [itL10n.browserBack, itL10n.browserForward, itL10n.browserReload, itL10n.browserAttachHelp]) {
        expect(_tip(dead), findsNothing, reason: dead);
      }
      expect(_tip(itL10n.browserOpenOutsideHelp), findsOneWidget);
    });

    testWidgets('without WebView2 the tab says what to install', (tester) async {
      final engine = FakeEngine(BrowserSupport.missingRuntime);
      await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      expect(find.text(itL10n.browserRuntimeTitle), findsOneWidget);
      expect(find.text(itL10n.browserRuntimeDownload), findsOneWidget);
      expect(_tip(itL10n.browserBack), findsOneWidget, reason: 'once WebView2 is installed, the bar works');
    });

    testWidgets('signing out of every portal asks first, then clears the browser', (tester) async {
      final engine = FakeEngine();
      await _pumpApp(tester, engine);
      await tester.tap(_tip(itL10n.settings));
      await _pump(tester);
      final button = find.widgetWithText(OutlinedButton, itL10n.settingsBrowserSignOutButton);
      await tester.ensureVisible(button);
      await _pump(tester);
      await tester.tap(button);
      await _pump(tester);
      expect(find.text(itL10n.settingsBrowserSignOutConfirmTitle), findsOneWidget);
      await tester.tap(find.text(itL10n.cancel));
      await _pump(tester);
      expect(engine.cleared, 0);

      await tester.tap(button);
      await _pump(tester);
      await tester.tap(find.widgetWithText(FilledButton, itL10n.settingsBrowserSignOutButton));
      await _pump(tester);
      expect(engine.cleared, 1);
      expect(find.text(itL10n.settingsBrowserSignedOut), findsOneWidget);
    });

    testWidgets('the full-width panel hides the chat and gives it back', (tester) async {
      final engine = FakeEngine();
      await _pumpApp(tester, engine);
      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      final panelWidth = tester.getSize(find.byType(AddressBar)).width;
      await tester.tap(_tip(itL10n.panelFull));
      await _pump(tester);
      expect(tester.getSize(find.byType(AddressBar)).width, greaterThan(panelWidth + 300));
      await tester.tap(_tip(itL10n.panelSplit));
      await _pump(tester);
      expect(tester.getSize(find.byType(AddressBar)).width, moreOrLessEquals(panelWidth));
    });

    testWidgets('a window with no room beside the chat shows the panel in its place, and gives the chat back', (
      tester,
    ) async {
      final engine = FakeEngine();
      await _pumpApp(tester, engine, size: const Size(900, 640));
      expect(find.text(itL10n.chatWhatToWrite), findsOneWidget);

      await _press(tester, LogicalKeyboardKey.keyT, ctrl: true);
      expect(find.text('Normattiva'), findsOneWidget, reason: 'what Ctrl+T opened is on screen');
      expect(find.text(itL10n.chatWhatToWrite), findsNothing, reason: "in the chat's place");
      expect(_tip(itL10n.panelSplit), findsNothing, reason: 'there is no room to put it beside the chat');

      await tester.tap(_tip(itL10n.panelHide));
      await _pump(tester);
      expect(find.text('Normattiva'), findsNothing);
      expect(find.text(itL10n.chatWhatToWrite), findsOneWidget);
    });

    test('without room beside the chat, the panel asked for is seen: the first press shows it', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      final ui = container.read(uiProvider.notifier);
      ui.setPanelFits(false);
      expect(container.read(uiProvider).panelShown, isFalse, reason: 'open, but the chat comes first');

      ui.togglePanel();
      expect(container.read(uiProvider).panelShown, isTrue);
      ui.togglePanel();
      expect(container.read(uiProvider).panelShown, isFalse);
      ui.showPanel();
      expect(container.read(uiProvider).panelShown, isTrue);

      ui.setPanelFits(true);
      ui.togglePanel();
      expect(container.read(uiProvider).panelShown, isFalse, reason: 'with room, the same press hides it');
    });
  });
}

const _step = Duration(milliseconds: 400);

/// A frame for the change, then time for what it animates (the panel slides in).
Future<void> _pump(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(_step);
}

Future<ProviderContainer> _pumpApp(WidgetTester tester, FakeEngine engine, {Size size = const Size(1480, 900)}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(overrides: [browserEngineProvider.overrideWithValue(engine)], child: const DaylexApp()),
  );
  await tester.pump(const Duration(seconds: 1));
  final container = ProviderScope.containerOf(tester.element(find.byType(DaylexApp)));
  // What the engine supports is asked once, when the first tab shows: answered here already.
  await container.read(browserSupportProvider.future);
  return container;
}

/// A button by its tooltip, which adds the button's shortcut when it has one: «Indietro  ·  Alt ←».
Finder _tip(String label) => find.byWidgetPredicate(
  (w) => w is Tooltip && (w.message == label || (w.message?.startsWith('$label  ·  ') ?? false)),
);

Future<void> _press(
  WidgetTester tester,
  LogicalKeyboardKey key, {
  bool ctrl = false,
  bool shift = false,
  bool alt = false,
}) async {
  final held = [
    if (ctrl) LogicalKeyboardKey.controlLeft,
    if (shift) LogicalKeyboardKey.shiftLeft,
    if (alt) LogicalKeyboardKey.altLeft,
  ];
  for (final k in held) {
    await tester.sendKeyDownEvent(k);
  }
  await tester.sendKeyEvent(key);
  for (final k in held.reversed) {
    await tester.sendKeyUpEvent(k);
  }
  await _pump(tester);
}

/// Types [input] in the address bar and presses Enter.
Future<void> _go(WidgetTester tester, String input) async {
  await tester.tap(find.byType(AddressBar));
  await _pump(tester);
  await tester.enterText(find.descendant(of: find.byType(AddressBar), matching: find.byType(EditableText)), input);
  await tester.testTextInput.receiveAction(TextInputAction.go);
  await _pump(tester);
}

/// Lets the files a page became be written and read: real disk work, which a widget test's clock does not run.
Future<void> _settleFiles(WidgetTester tester) async {
  for (var i = 0; i < 20; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
    await tester.pump(const Duration(milliseconds: 50));
  }
}

/// The package's fake engine, with the titles and the page the app's tests read: «Pagina host», an article.
class FakeEngine extends FakeBrowserEngine {
  FakeEngine([BrowserSupport support = BrowserSupport.embedded])
    : super(supportAs: support, titleOf: (uri) => 'Pagina ${uri.host}', capturedBody: '<p>Art. 2043</p>');
}
