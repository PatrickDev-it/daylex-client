import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:daylex/core/theme/app_theme.dart';
import 'package:daylex/features/access/service_status.dart';
import 'package:daylex/l10n/l10n.dart';
import 'package:daylex/ui/access/access_gate.dart';
import 'package:daylex/ui/settings/settings_view.dart';
import 'package:daylex/ui/shell/app_shell.dart';

import 'test_app.dart';

// The pinned Flutter engine rasterizes glyph edges differently on Linux and Windows.
// Keep pixel-exact comparisons on both platforms. macOS runs the layout and interaction checks.
Future<void> _comparePixels(String name) async {
  if (Platform.isMacOS) return;
  final folder = Platform.isLinux
      ? 'goldens/readiness/linux'
      : 'goldens/readiness';
  await expectLater(
    find.byType(MaterialApp),
    matchesGoldenFile('$folder/$name.png'),
  );
}

void main() {
  for (final size in [
    const Size(1440, 900),
    const Size(800, 700),
    const Size(440, 780),
  ]) {
    for (final dark in [false, true]) {
      testWidgets('access layout ${size.width} dark=$dark', (tester) async {
        await tester.binding.setSurfaceSize(size);
        addTearDown(() => tester.binding.setSurfaceSize(null));
        await loadAppFonts();
        final status = ServiceStatus(itL10n);
        addTearDown(status.dispose);
        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              desktopAccessEnabledProvider.overrideWithValue(true),
              serviceStatusProvider.overrideWithValue(status),
            ],
            child: MaterialApp(
              theme: dark ? AppTheme.dark() : AppTheme.light(),
              locale: const Locale('it'),
              localizationsDelegates: AppLocalizations.localizationsDelegates,
              supportedLocales: AppLocalizations.supportedLocales,
              home: const AccessGate(child: SizedBox.shrink()),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        expect(
          tester.widget<TextField>(find.byType(TextField)).obscureText,
          isTrue,
        );
        expect(
          tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
          isNull,
        );
        expect(find.byType(TextField).hitTestable(), findsOneWidget);
        expect(
          tester.getRect(find.byType(AccessForm)).center.dx,
          size.width / 2,
        );
        await _comparePixels(
          'access-${size.width.toInt()}-${dark ? 'dark' : 'light'}',
        );
      });
    }
  }
  for (final screen in [
    ('settings', const SettingsView()),
    ('workspace', const AppShell()),
  ]) {
    for (final scale in [1.0, 2.0]) {
      for (final dark in [false, true]) {
        testWidgets('${screen.$1} at 800px with text scale $scale dark=$dark', (
          tester,
        ) async {
          await tester.binding.setSurfaceSize(const Size(800, 700));
          addTearDown(() => tester.binding.setSurfaceSize(null));
          await loadAppFonts();
          await tester.pumpWidget(
            ProviderScope(
              child: testApp(
                MediaQuery(
                  data: MediaQueryData(
                    size: const Size(800, 700),
                    textScaler: TextScaler.linear(scale),
                    disableAnimations: true,
                  ),
                  child: Scaffold(body: screen.$2),
                ),
                dark: dark,
              ),
            ),
          );
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
          if (screen.$2 is SettingsView) {
            expect(find.text(itL10n.settings).hitTestable(), findsOneWidget);
          } else {
            expect(
              find.text(itL10n.chatWhatToWrite).hitTestable(),
              findsOneWidget,
            );
          }
          await _comparePixels(
            '${screen.$1}-${scale.toInt()}${dark ? '-dark' : ''}',
          );
        });
      }
    }
  }
}
