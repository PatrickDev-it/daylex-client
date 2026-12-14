import 'package:flutter/material.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../../../core/theme/app_theme.dart';
import '../../../features/agent/domain/agent_protocol.dart';
import '../../../features/agent/presentation/ui_components.dart';
import '../../../l10n/l10n.dart';
import '../../common/elapsed_time.dart';
import 'card_props.dart';
import 'chat_values.dart';

/// The work of a turn as one line. While it runs: what is being done now, how long it has taken, and the
/// assistant's plan. Once over: a single line ("Fatto in 1 min 26 s · 3 di 3 passi") that opens onto the steps
/// behind it. With `rows` (rfc/114) it is the turn's last line: the plan's steps have rows of their own in the turn
/// ([PlanStepCard]), so it lists only those not started yet. Without it (a chat saved before) it carries the whole
/// plan. Old steps are not legal approvals.
class ProgressCard extends StatefulWidget {
  const ProgressCard({super.key, required this.props});
  final Map<String, dynamic> props;
  @override
  State<ProgressCard> createState() => _ProgressCardState();
}

class _ProgressCardState extends State<ProgressCard> with AutomaticKeepAliveClientMixin {
  var _open = false;

  /// Opened by the user: still open when the chat scrolls it away and back.
  @override
  bool get wantKeepAlive => _open;

  @override
  Widget build(BuildContext context) {
    super.build(context);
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
    final rows = propBool(props['rows']);
    // With rows, the step being done is on its own row above: this line says what is being done now.
    final step = rows ? null : plan.where((i) => i['state'] == PlanStates.running).firstOrNull;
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
    final next = rows && running ? plan.where((i) => i['state'] == PlanStates.pending).toList() : const <Map>[];
    final openable = rows ? steps.length > 1 : plan.isNotEmpty || steps.length > 1;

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
              onTap: openable
                  ? () {
                      setState(() => _open = !_open);
                      updateKeepAlive();
                    }
                  : null,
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
          if (!rows && plan.isNotEmpty && (running || _open))
            Padding(
              padding: const EdgeInsets.only(left: 2, top: 2, bottom: 2),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final item in plan)
                    PlanStepRow(
                      text: withValues(propStr(item['text']), values),
                      state: propStr(item['state'], PlanStates.pending),
                    ),
                ],
              ),
            ),
          if (next.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(left: 2, top: 4, bottom: 2),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Padding(
                    padding: const EdgeInsets.only(left: 24, bottom: 2),
                    child: Text(
                      l.activityNext,
                      style: text.labelSmall?.copyWith(color: tokens.textFaint),
                    ),
                  ),
                  for (final item in next)
                    PlanStepRow(
                      text: withValues(propStr(item['text']), values),
                      state: PlanStates.pending,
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

/// A step of the assistant's plan in the turn's flow (rfc/114), where it started: being done, then done with its
/// time, failed, or not done when the turn ended first.
class PlanStepCard extends StatelessWidget {
  const PlanStepCard({super.key, required this.props});
  final Map<String, dynamic> props;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(10, 2, 8, 2),
    child: PlanStepRow(
      text: withValues(propStr(props['text']), ChatValues.of(context)),
      state: propStr(props['state'], PlanStates.pending),
      seconds: props['seconds'] is num ? propInt(props['seconds']) : null,
    ),
  );
}

/// One step of the assistant's plan: done, being done, not done, or to do; [seconds] it took, once over.
class PlanStepRow extends StatelessWidget {
  const PlanStepRow({super.key, required this.text, required this.state, this.seconds});
  final String text;
  final String state;
  final int? seconds;

  @override
  Widget build(BuildContext context) {
    final tokens = AppTokens.of(context);
    final primary = Theme.of(context).colorScheme.primary;
    final mark = switch (state) {
      PlanStates.done => Icon(LucideIcons.circleCheck, size: 14, color: primary),
      PlanStates.running => SizedBox.square(
        dimension: 12,
        child: CircularProgressIndicator(strokeWidth: 1.6, color: primary),
      ),
      PlanStates.failed => Icon(LucideIcons.circleX, size: 14, color: tokens.danger),
      _ => Icon(LucideIcons.circle, size: 14, color: tokens.textFaint),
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
              padding: const EdgeInsets.only(top: 3),
              child: SizedBox.square(dimension: 14, child: Center(child: mark)),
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
            if (seconds case final s?) ...[
              const SizedBox(width: 8),
              Padding(
                padding: const EdgeInsets.only(top: 2),
                child: Text(
                  elapsedLabel(s),
                  style: Theme.of(context).textTheme.labelSmall?.copyWith(color: tokens.textFaint),
                ),
              ),
            ],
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
