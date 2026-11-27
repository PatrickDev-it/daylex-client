# Build reusable capabilities

**Bias:** Design each self-contained capability for a consumer outside this project from its first use.
Put it in `src/modules/` (Python) or `src/client/packages/` (Dart) with its own public contract, package
manifest and tests.
Keep application policy, credentials, user identity and UI bindings in the consuming adapter.

**When:** a change introduces a capability that another application could use.

- Check existing modules before creating one. Name the package for the capability.
- Pass variable behavior through a small public interface. Import dependencies in one direction.
- Return outcomes as stable codes; the consumer's locale turns them into words, and a module validates a locale
  when it is made.
- Start no program the caller did not pass: a converter, an engine or a credential is a parameter, absent by default.
- Exercise the module from its own folder with an example from a second domain.
- Document installation, supported inputs, failure behavior and the independent test command.
- Keep one implementation across consumers and ship the version the server has been tested against.
