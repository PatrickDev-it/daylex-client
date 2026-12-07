# ADR 022 — Personal cloud planning over a closed public vocabulary

## Status
Accepted for the single-owner experiment in RFC 056.

## Context
Private source material and its free-text summaries may identify a client. Daylex needs a stronger planner
while reading and executing the request locally.

## Decision
The private agent maps goals to reviewed enum members. A second process receives and validates codes over
a local socket and rebuilds a tool-free planning request. The cloud orders the permitted actions and
provides display text. The private agent validates the schedule, performs its steps and retains all
private notes and tool results on the host. The standalone planning package has no Daylex dependencies.

The owner signs in directly to the official Claude Code binary under a dedicated Unix identity. The Agent
SDK reuses that identity's native credential store. The app never handles provider session tokens.
Additional SDK transports use explicitly configured owner API keys.

## Consequences
Changes to the public vocabulary require review. The provider learns abstract operations as well as
account and connection metadata. Privacy limits the detail available for planning. The local classifier
must still resolve private references accurately. The PC login was exercised twice. Operation on the
dedicated host and local-model accuracy require verification there.
