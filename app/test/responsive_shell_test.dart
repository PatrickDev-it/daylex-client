import 'package:daylex/features/workspace/ui_state.dart';
import 'package:daylex/features/workspace/workspace_state.dart';
import 'package:daylex/ui/chat/chat_view.dart';
import 'package:daylex/ui/common/widgets.dart';
import 'package:daylex/ui/settings/settings_view.dart';
import 'package:daylex/ui/shell/app_shell.dart';
import 'package:daylex/ui/sidebar/app_sidebar.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'test_app.dart';

Finder _button(String label) =>
    find.byWidgetPredicate((w) => w is ToolbarButton && w.tooltip == label);

Future<ProviderContainer> _open(
  WidgetTester tester,
  Size size,
  AppSection section, {
  bool thread = false,
}) async {
  await tester.binding.setSurfaceSize(size);
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await loadAppFonts();
  final container = ProviderContainer();
  addTearDown(container.dispose);
  if (thread) {
    final workspace = container.read(workspaceProvider.notifier);
    workspace.createThread(
      projectId: workspace.createProject('Demo').id,
      title: 'Titolo molto lungo ' * 10,
    );
  }
  container.read(uiProvider.notifier).show(section);
  await tester.pumpWidget(
    UncontrolledProviderScope(
      container: container,
      child: testApp(
        Builder(
          builder: (context) => MediaQuery(
            data: MediaQuery.of(context)
                .copyWith(textScaler: const TextScaler.linear(2)),
            child: const AppShell(),
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return container;
}

void main() {
  for (final size in const [
    Size(360, 640),
    Size(440, 780),
    Size(760, 560),
    Size(800, 700),
    Size(1040, 480),
  ]) {
    for (final section in AppSection.values) {
      testWidgets(
        '$section at $size with double text keeps navigation reachable',
        (tester) async {
          await _open(tester, size, section);
          expect(tester.takeException(), isNull);
          if (size.width < AppShell.sidebarBreakpoint) {
            await tester.tap(_button(itL10n.chatShowSidebar));
            await tester.pumpAndSettle();
          }
          expect(_button(itL10n.settings).hitTestable(), findsOneWidget);
          await tester.tap(_button(itL10n.settings));
          await tester.pumpAndSettle();
          expect(find.byType(SettingsView), findsOneWidget);
          expect(
            find.descendant(
              of: find.byType(AppShell),
              matching: find.byType(ModalBarrier),
            ),
            findsNothing,
          );
          await tester.scrollUntilVisible(
            find.text(itL10n.settingsShortcuts),
            300,
            scrollable: find
                .descendant(
                  of: find.byType(SettingsView),
                  matching: find.byType(Scrollable),
                )
                .first,
          );
          expect(tester.takeException(), isNull);
        },
      );
    }
  }

  testWidgets('dragging a constrained panel starts at its displayed width', (
    tester,
  ) async {
    await _open(tester, const Size(1180, 800), AppSection.chat, thread: true);
    final handle = find.byTooltip(itL10n.panelResize);
    final before = tester.getCenter(handle).dx;
    await tester.drag(handle, const Offset(80, 0));
    await tester.pumpAndSettle();
    expect(tester.getCenter(handle).dx, greaterThan(before));
  });

  testWidgets('resizing keeps the chat and restores the docked sidebar', (
    tester,
  ) async {
    final c = await _open(
      tester,
      const Size(1440, 900),
      AppSection.chat,
      thread: true,
    );
    final chat = tester.element(find.byType(ChatView));
    for (final width in [1046.0, 1045.0, 440.0]) {
      await tester.binding.setSurfaceSize(Size(width, 700));
      await tester.pumpAndSettle();
      expect(
        tester.getSize(find.byType(ChatView)).width,
        greaterThanOrEqualTo(AppShell.minCenterWidth),
      );
      expect(c.read(uiProvider).panelFits, width >= 1046);
      expect(tester.takeException(), isNull);
    }
    await tester.tap(_button(itL10n.chatShowSidebar));
    await tester.pumpAndSettle();
    expect(find.byType(AppSidebar), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.byType(AppSidebar), findsNothing);
    await tester.binding.setSurfaceSize(const Size(1440, 900));
    await tester.pumpAndSettle();
    expect(find.byType(AppSidebar), findsOneWidget);
    expect(tester.element(find.byType(ChatView)), same(chat));
  });
}
