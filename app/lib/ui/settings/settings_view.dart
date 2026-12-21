import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../../core/theme/app_theme.dart';
import '../../features/agent/agent_controller.dart';
import '../../features/agent/data/http_agent_client.dart';
import '../../features/agent/domain/document_tools.dart';
import '../../features/agent/presentation/ui_components.dart';
import '../../features/update/update_controller.dart';
import '../../features/workspace/ui_state.dart';
import '../../l10n/labels.dart';
import '../../l10n/l10n.dart';
import '../app_actions.dart';
import '../access/access_gate.dart';
import '../common/widgets.dart';
import '../shortcuts.dart';
import '../sidebar/update_button.dart';

class SettingsView extends ConsumerWidget {
  const SettingsView({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final text = Theme.of(context).textTheme;
    final tokens = AppTokens.of(context);
    final l = context.l10n;
    final ui = ref.watch(uiProvider);
    final client = ref.watch(agentClientProvider);
    final update = ref.watch(updateProvider);
    final approval = [
      for (final t in agentToolSpecs)
        if (t.requiresApproval) describeToolCall(l, t.name, const {}),
    ];

    Widget section(String title, List<Widget> children) => Padding(
      padding: const EdgeInsets.only(bottom: 28),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(title, style: text.titleSmall),
          const SizedBox(height: 10),
          OutlinedBox(
            radius: AppTheme.radiusLg,
            child: Column(children: children),
          ),
        ],
      ),
    );

    Widget row(
      String label,
      Widget trailing, {
      String? help,
      bool last = false,
    }) => Container(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      decoration: BoxDecoration(
        border: last ? null : Border(bottom: BorderSide(color: tokens.border)),
      ),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final description = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(label, style: text.bodyMedium),
              if (help != null) Text(help, style: text.bodySmall),
            ],
          );
          if (constraints.maxWidth <
              MediaQuery.textScalerOf(context).scale(300)) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [description, const SizedBox(height: 8), trailing],
            );
          }
          return Row(
            children: [
              Expanded(child: description),
              const SizedBox(width: 12),
              trailing,
            ],
          );
        },
      ),
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SizedBox(
          height: AppTheme.headerHeight,
          child: Row(
            children: [
              const SizedBox(width: 10),
              if (!ui.sidebarOpen)
                ToolbarButton(
                  icon: LucideIcons.panelLeftOpen,
                  tooltip: l.chatShowSidebar,
                  shortcut: AppShortcut.toggleSidebar,
                  onPressed: ref.read(uiProvider.notifier).toggleSidebar,
                ),
            ],
          ),
        ),
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(32, 8, 32, 32),
            children: [
              Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 680),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(l.settings, style: text.headlineSmall),
                      const SizedBox(height: 24),
                      section(l.settingsAppearance, [
                        row(
                          l.settingsTheme,
                          LayoutBuilder(
                            builder: (context, bounds) {
                              final iconsOnly =
                                  bounds.maxWidth <
                                  MediaQuery.textScalerOf(context).scale(220);
                              return SegmentedButton<ThemeMode>(
                                showSelectedIcon: false,
                                segments: [
                                  ButtonSegment(
                                    value: ThemeMode.system,
                                    icon: const Icon(
                                      LucideIcons.monitor,
                                      size: 14,
                                    ),
                                    label: iconsOnly
                                        ? null
                                        : Text(l.settingsThemeSystem),
                                    tooltip: iconsOnly
                                        ? l.settingsThemeSystem
                                        : null,
                                  ),
                                  ButtonSegment(
                                    value: ThemeMode.light,
                                    icon: const Icon(LucideIcons.sun, size: 14),
                                    label: iconsOnly
                                        ? null
                                        : Text(l.settingsThemeLight),
                                    tooltip: iconsOnly
                                        ? l.settingsThemeLight
                                        : null,
                                  ),
                                  ButtonSegment(
                                    value: ThemeMode.dark,
                                    icon: const Icon(
                                      LucideIcons.moon,
                                      size: 14,
                                    ),
                                    label: iconsOnly
                                        ? null
                                        : Text(l.settingsThemeDark),
                                    tooltip: iconsOnly
                                        ? l.settingsThemeDark
                                        : null,
                                  ),
                                ],
                                selected: {ui.themeMode},
                                onSelectionChanged: (s) => ref
                                    .read(uiProvider.notifier)
                                    .setThemeMode(s.first),
                              );
                            },
                          ),
                        ),
                        row(
                          l.settingsLanguage,
                          Text(l.languageItalian),
                          last: true,
                        ),
                      ]),
                      section(l.settingsAgent, [
                        row(
                          l.settingsBackend,
                          Pill(
                            l.agentBackend(client),
                            icon: LucideIcons.circleDot,
                          ),
                          help:
                              client.problem ??
                              (client.isMock
                                  ? l.settingsBackendMockHelp
                                  : l.settingsBackendServerHelp),
                        ),
                        if (!client.isMock)
                          row(
                            l.settingsAccessKey,
                            OutlinedButton(
                              onPressed: () => _enterAccessKey(context, ref),
                              child: Text(
                                client.problem == null
                                    ? l.settingsAccessKeyReplace
                                    : l.settingsAccessKeyEnter,
                              ),
                            ),
                            help: client.problem == null
                                ? l.settingsAccessKeySet
                                : l.settingsAccessKeyMissing,
                          ),
                        if (!client.isMock)
                          row(
                            l.settingsResetConnection,
                            OutlinedButton(
                              onPressed: () {
                                try {
                                  AgentServerConfig.resetAddress(l);
                                  ref.invalidate(agentClientProvider);
                                  toast(l.settingsResetConnectionDone);
                                } on AgentConfigException catch (e) {
                                  toast(e.message);
                                }
                              },
                              child: Text(l.settingsResetConnectionAction),
                            ),
                            help: l.settingsResetConnectionHelp,
                          ),
                        row(
                          l.settingsTools,
                          Pill(l.settingsToolCount(agentToolSpecs.length)),
                          help: l.settingsToolsHelp(
                            approval.length,
                            approval.join(', '),
                          ),
                        ),
                        row(
                          l.settingsUiComponents,
                          Pill(
                            l.settingsUiComponentCount(UiComponents.all.length),
                          ),
                          help: l.settingsUiComponentsHelp(
                            UiComponents.all.map(l.componentLabel).join(', '),
                          ),
                          last: true,
                        ),
                      ]),
                      if (!kIsWeb)
                        section(l.settingsUpdates, [
                          row(
                            l.settingsVersion,
                            _UpdateAction(update),
                            help: switch (update) {
                              UpdateState(phase: UpdatePhase.off) =>
                                l.updateStatusOff,
                              UpdateState(checking: true) =>
                                l.updateStatusChecking,
                              UpdateState(:final release?)
                                  when update.offered =>
                                l.updateStatusReady(release.version),
                              UpdateState(checkFailed: true) =>
                                l.updateStatusCheckFailed,
                              _ => l.updateStatusUpToDate,
                            },
                            last: true,
                          ),
                        ]),
                      if (!kIsWeb)
                        section(l.settingsBrowser, [
                          row(
                            l.settingsBrowserSignOut,
                            OutlinedButton(
                              onPressed: AppActions(ref).signOutOfPortals,
                              child: Text(l.settingsBrowserSignOutButton),
                            ),
                            help: l.settingsBrowserSignOutHelp,
                            last: true,
                          ),
                        ]),
                      section(l.settingsShortcuts, [
                        for (final (i, s) in AppShortcut.values.indexed)
                          row(
                            s.label(l),
                            KeyHint(s.allKeys),
                            last: i == AppShortcut.values.length - 1,
                          ),
                      ]),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  /// The key the lawyer received: checked with the server, kept unless the
  /// server refuses it, and the agent reconnects with it.
  Future<void> _enterAccessKey(BuildContext context, WidgetRef ref) async {
    await showAccessDialog(context);
  }
}

/// The installed version, and what the lawyer can do about updates from here: open the waiting one, or check now.
class _UpdateAction extends ConsumerWidget {
  const _UpdateAction(this.update);

  final UpdateState update;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l = context.l10n;
    final version = update.version;
    final build = update.build;
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        if (version != null && build != null)
          Pill(l.settingsVersionValue(version, build)),
        if (update.phase != UpdatePhase.off) ...[
          if (update.phase == UpdatePhase.ready ||
              update.phase == UpdatePhase.blocked)
            FilledButton(
              onPressed: () => showUpdateDialog(ref),
              child: Text(l.updateReady),
            )
          else
            OutlinedButton(
              onPressed: update.checking || update.phase != UpdatePhase.idle
                  ? null
                  : () => ref.read(updateProvider.notifier).check(),
              child: Text(l.updateCheckNow),
            ),
        ],
      ],
    );
  }
}
