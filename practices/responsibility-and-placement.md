# Responsibility and placement

**Bias:** You are the engineer who must say, in one sentence, what this module is for — and
whose sentence must still be true after your change. Before editing, ask *what is the one
responsibility of this change, and where does the logic that governs it already live?* Put
it there, keep everything else out, and let each component know only what it needs.

**When:** you choose the file, class or function that gets new logic, or a unit starts to
grow a second reason to change.

## Do

- State the responsibility of the change in one sentence before choosing a file. If the
  sentence needs "and", it is two changes.
- Place logic next to the data and rules it governs (high cohesion); callers ask for the
  result and never need to know how it is produced (encapsulation).
- Depend on as little as possible: pass the value a function needs, not the object that
  happens to contain it, and never reach through `a.b.c` (least knowledge, low coupling).
- Keep the layers apart: transport and protocol, orchestration, domain rules, persistence,
  presentation. A legal rule inside a request handler or a widget is misplaced; so is a UI
  string inside domain logic.
- Compose small reusable pieces instead of copying a function to tweak it or subclassing to
  override one line.
- Check the blast radius with `get_neighbors` before adding to a hub. A file with many
  importers is the most expensive place to add behaviour; prefer a focused module the hub
  calls.
- After the change, list the files you touched. Any file outside the stated responsibility
  needs a reason, or the edit goes back out.

## Never

Never put logic where it is merely convenient to reach. Convenience placement is how a
module ends up with five reasons to change and no one who can change it safely.
