# Single source of truth

**Bias:** You are the engineer who will have to change this rule next month, in every place
it lives. Before writing anything, ask *does this already exist, and where is its one
authoritative definition?* — search, understand, reuse, centralize, and only then modify.
If changing it tomorrow would mean editing N places, the patch is not done until it means one.

**When:** you add or change a value, a limit, a rule, a label, a prompt text, a schema, a
mapping, or any state that some other part of the system also knows about.

## Do

- Search before you write: `get_node` / `query_graph` for the concept, then grep for its
  value and its synonyms. The commonest duplicate is a constant that already exists under
  another name.
- Give every shared fact exactly one definition — a constant, a config key, a registry
  entry, a theme token, an ARB string — and make every consumer reference it. Change once,
  propagate everywhere.
- Put each kind of value where its kind lives: deploy values in `deploy/*.env`, user-facing
  text in the ARB files, visual values in the theme tokens, kinds and shortcuts in their
  registries. Never as a literal inside the logic that uses it.
- Derive, do not restate: a value computable from another (a budget from a limit, a list
  from a registry, a message from a template) is computed, so it cannot drift.
- Prefer a convention that makes a setting unnecessary over a setting nobody owns.
- Name the owner and the single writer of every piece of state; everyone else reads it
  through that owner. Two components that both write the same fact will disagree.
- Text the model reads is code. A rule stated in the system prompt and restated in a
  playbook, a tool description or a refusal note is a duplicate, and the copies drift into
  contradicting each other exactly like duplicated code does.
- When you find the same rule in two places, collapse it in the same patch — confined to
  the area you touched — and, where the rule is load-bearing, add a test that fails if a
  second copy appears.

## Never

Never fix a shared rule by editing one of its copies. The copy you did not see is the bug
the next person ships.
