import 'package:flutter/material.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../../../core/theme/app_theme.dart';
import '../../../features/agent/domain/agent_protocol.dart';
import '../../../features/agent/presentation/ui_components.dart';
import '../../../l10n/l10n.dart';
import '../../common/elapsed_time.dart';
import 'card_props.dart';
import 'chat_values.dart';

/// The work of a turn as one line above the assistant's words. While it runs: what is being done now, how long
/// it has taken, and the assistant's plan ticked off as it goes. Once over: a single line ("Fatto in 1 min 26 s ·
/// 3 di 3 passi") that opens onto the plan and the steps behind it. Old steps are not legal approvals.
class ProgressCard extends StatefulWidget {
  const ProgressCard({super.key, required this.props});
  final Map<String, dynamic> props;
  @override
  State<ProgressCard> createState() => _ProgressCardState();
}

class _ProgressCardState extends State<ProgressCard> {
  var _open = false;

  @override
  Widget build(BuildContext context) {
    final props = widget.props;
    final steps = propMaps(props['steps']);
    final plan = propMaps(props['plan']);
    if (steps.isEmpty && plan.isEmpty) return const SizedBox.shrink();
    final running = propBool(props['running']);
    final status = propStr(
      props['status'],
      running ? CardStatus.running : CardStatus.done,
    );
    final tokens = AppTokens.of(context);
    final text = Theme.of(context).textTheme;
    final l = context.l10n;
    final values = ChatValues.of(context);
    final seconds = propInt(props['seconds']);
    final step = plan.where((i) => i['state'] == PlanStates.running).firstOrNull;
    final latest = steps.isEmpty ? '' : propStr(steps.last['label']);
    // What is being done this moment, else the last step seen.
    final now = propStr(props['now'], latest);
    final title = switch (status) {
      CardStatus.running => step != null
          ? withValues(propStr(step['text']), values)
          : now.isEmpty
          ? l.agentThinking
          : now,
      CardStatus.error => l.progressFailed,
      CardStatus.rejected => l.progressStopped,
      _ => l.activityDoneIn(elapsedLabel(seconds)),
    };
    final done = plan.where((i) => i['state'] == PlanStates.done).length;
    final detail = running && step != null ? now : '';
    final openable = plan.isNotEmpty || steps.length > 1;

    return Padding(
      padding: const EdgeInsets.fromLTRB(8, 4, 8, 6),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Semantics(
            button: openable,
            expanded: openable ? _open : null,
            liveRegion: running,
            child: InkWell(
              borderRadius: BorderRadius.circular(AppTheme.radiusSm),
              onTap: openable ? () => setState(() => _open = !_open) : null,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    SizedBox.square(
                      dimension: 16,
                      child: Center(child: _StatusMark(status: status)),
                    ),
                    const SizedBox(width: 10),
                    Flexible(
                      child: Text(
                        title,
                        style: text.labelLarge?.copyWith(
                          fontWeight: FontWeight.w600,
                          color: running ? null : tokens.textMuted,
                        ),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    const SizedBox(width: 8),
                    if (running)
                      ElapsedTime(
                        startedAt: DateTime.tryParse(propStr(props['startedAt'])),
                        running: true,
                        seconds: seconds,
                        style: text.labelMedium?.copyWith(color: tokens.textFaint),
                      )
                    else if (plan.isNotEmpty)
                      Text(
                        l.activitySteps(done, plan.length),
                        style: text.labelMedium?.copyWith(color: tokens.textFaint),
                      ),
                    if (openable) ...[
                      const SizedBox(width: 4),
                      Icon(
                        _open ? LucideIcons.chevronUp : LucideIcons.chevronDown,
                        size: 14,
                        color: tokens.textFaint,
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
          if (detail.isNotEmpty && detail != title)
            Padding(
              padding: const EdgeInsets.only(left: 26, bottom: 4),
              child: Text(
                detail,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: text.bodySmall?.copyWith(color: tokens.textMuted),
              ),
            ),
          if (plan.isNotEmpty && (running || _open))
            Padding(
              padding: const EdgeInsets.only(left: 2, top: 2, bottom: 2),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final item in plan)
                    _PlanStep(
                      text: withValues(propStr(item['text']), values),
                      state: propStr(item['state'], PlanStates.pending),
                    ),
                ],
              ),
            ),
          if (_open && steps.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(left: 26, top: 6),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    l.activityLog,
                    style: text.labelSmall?.copyWith(color: tokens.textFaint),
                  ),
                  for (final step in steps) _ProgressStep(step: step),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

/// How the turn stands, drawn in the place of the line's icon.
class _StatusMark extends StatelessWidget {
  const _StatusMark({required this.status});
  final String status;

  @override
  Widget build(BuildContext context) {
    final tokens = AppTokens.of(context);
    return switch (status) {
      CardStatus.running => SizedBox.square(
        dimension: 12,
        child: CircularProgressIndicator(
          strokeWidth: 1.6,
          color: Theme.of(context).colorScheme.primary,
        ),
      ),
      CardStatus.error => Icon(LucideIcons.circleAlert, size: 15, color: tokens.danger),
      CardStatus.rejected => Icon(LucideIcons.circleStop, size: 15, color: tokens.textMuted),
      _ => Icon(LucideIcons.check, size: 15, color: tokens.textMuted),
    };
  }
}

/// One step of the assistant's plan: done, being done, not done, or to do.
class _PlanStep extends StatelessWidget {
  const _PlanStep({required this.text, required this.state});
  final String text;
  final String state;

  @override
  Widget build(BuildContext context) {
    final tokens = AppTokens.of(context);
    final primary = Theme.of(context).colorScheme.primary;
    final (icon, color) = switch (state) {
      PlanStates.done => (LucideIcons.circleCheck, primary),
      PlanStates.running => (LucideIcons.circleDot, primary),
      PlanStates.failed => (LucideIcons.circleX, tokens.danger),
      _ => (LucideIcons.circle, tokens.textFaint),
    };
    final style = Theme.of(context).textTheme.bodyMedium?.copyWith(height: 1.4);
    return Semantics(
      checked: state == PlanStates.done,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.only(top: 2),
              child: Icon(icon, size: 14, color: color),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                text,
                style: switch (state) {
                  PlanStates.running => style?.copyWith(fontWeight: FontWeight.w600),
                  PlanStates.done => style?.copyWith(color: tokens.textMuted),
                  PlanStates.failed => style?.copyWith(color: tokens.danger),
                  _ => style?.copyWith(color: tokens.textFaint),
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// One observed step: what it was, its detail, when in the turn.
class _ProgressStep extends StatelessWidget {
  const _ProgressStep({required this.step});
  final Map<String, dynamic> step;
  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final tokens = AppTokens.of(context);
    final detail = propStr(step['detail']);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(propStr(step['label']), style: text.bodySmall),
                if (detail.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Text(
                      detail,
                      style: text.bodySmall?.copyWith(
                        color: tokens.textMuted,
                        height: 1.45,
                      ),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          Text(
            elapsedLabel(propInt(step['at'])),
            style: text.labelSmall?.copyWith(color: tokens.textFaint),
          ),
        ],
      ),
    );
  }
}
