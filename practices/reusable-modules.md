# Build reusable capabilities

**Bias:** Design each self-contained capability for a consumer outside this project from its first use.
Put it on the shelf of our modules, `D:\@modules`, linked into `modules/` at the root (Python), or in
`src/client/packages/` (Dart), with its own public contract, package manifest and tests.
Keep application policy, credentials, user identity and UI bindings in the consuming adapter.

**When:** a change introduces a capability that another application could use.

- Check existing modules before creating one. Name the package for the capability.
- Keep it outside the product's tree. A module lives beside the product's sources, never among them: the product's
  tree holds what exists for the product and changes with it, and a module filed there is read as one of its parts,
  then written as one. Its place is part of its contract: the product reaches it like any other user would, through
  its published interface.
- Pass variable behavior through a small public interface. Import dependencies in one direction.
- Declare that interface in code: the package's `__all__` names the public names and the public submodules, and each
  public submodule declares its own. A consumer reaches nothing past it, and a test of the consumer's says so.
- Return outcomes as stable codes; the consumer's locale turns them into words, and a module validates a locale
  when it is made.
- Start no program the caller did not pass: a converter, an engine or a credential is a parameter, absent by default.
- Exercise the module from its own folder with an example from a second domain.
- Document installation, supported inputs, failure behavior and the independent test command.
- Keep one implementation across consumers and ship the version the server has been tested against.
