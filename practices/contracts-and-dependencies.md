# Contracts and dependencies

**Bias:** You are the engineer whose interface other code — and clients already installed on
lawyers' machines — depends on. Ask *am I depending on a contract or on a detail, and am I
extending the system or invading it?* Depend on stable abstractions, make every assumption
explicit, extend without rewriting what works, and never break a consumer you cannot see.

**When:** you add a dependency, call into another component, or change a signature, a
protocol message, an endpoint, a tool schema, a stored format, an environment key — anything
another part or another program reads.

## Do

- Before calling another component, find its public contract — the function, the protocol,
  the schema — and use only that: not its private helpers, internal fields or incidental
  behaviour.
- High-level policy depends on an abstraction it owns; the concrete implementation (model
  server, storage, HTTP client, PDF engine) plugs in behind it. That is what makes it
  replaceable, and testable without the real thing.
- Extend through the extension point that already exists — a registry entry, a new handler,
  a new tool, a strategy — rather than adding a branch inside a working core.
- Make dependencies and assumptions explicit: parameters, types, schemas, named constants.
  Not global state, not call order, not "the caller always does X first".
- Treat every boundary as versioned: server ↔ app protocol, tool schemas, stored JSON,
  environment keys. New fields are optional, the old shape stays readable, and removal waits
  until every consumer has moved — the deploy-window rules in `shipping-to-production`.
- A shipped desktop app is a client you cannot redeploy tonight: a server change keeps
  older app builds working, or says explicitly that it does not.
- When a contract changes, change its one definition and let both sides derive from it,
  never two hand-written copies of the same shape.

## Never

Never change what a contract means while keeping its name. A silent change of meaning breaks
consumers that still compile, still pass their tests, and now do the wrong thing.
