# RFC 053 — The app trusts the roots of its own server on every computer

> Status: **RELEASED** in app v0.1.0-b3201 (daylex-client main cf25b47, 21-11 22:45 UTC) · ACCEPTED (user, 21-11:
> "nothing for the lawyers to do; the most secure option, on every device") · Classification: **LTS CRITICAL**

## Release criterion
Observable behaviour: on a computer whose system store has neither ISRG Root X1 nor X2, the app reaches
api.daylex.it (agent, status, updates) at its first start, with nothing done by the lawyer.

## Context
- The app speaks to one host, api.daylex.it, for runs, status and updates (`publicServerUrl`, `updateChannelUrl`).
- Its chain, measured 21-11 with `openssl s_client -showcerts`: leaf P-256 ← YE1 ← Root YE (cross-signed by
  X2) ← ISRG Root X2 (cross-signed by X1). This is Let's Encrypt's default chain, the most compatible: it validates on a
  client with X1 or X2.
- Dart on Windows builds its trust store by enumerating the system stores ROOT/CA/TRUST/MY
  (`security_context_win.cc`). It never calls `CertGetCertificateChain`, so it never triggers Windows' lazy root download
  (dart-lang/sdk#52266, open since 2023).
- A fresh Windows 11 (the test VM, installed 21-11 from the Enterprise ISO, registry key times read 21-11) holds only
  Microsoft and timestamping roots. Every TLS root it has, ISRG Root X1 included, arrived lazily after setup.
- Other systems:
  - macOS 12 has X1 but not X2.
  - A Linux with an old ca-certificates package lacks X2.
  - Dart uses SecTrust on macOS and the distribution bundle on Linux.

## Proposal
1. The app carries ISRG Root X1 and X2 (PEM, in code: no asset to load), as published by letsencrypt.org/certs:
   - X1: SHA-256 96BC…08C6, valid until 2035-06-04.
   - X2: SHA-256 6972…1470, valid until 2040-09-17.
2. One factory, `serverHttpClient()`, builds every `HttpClient` that talks to the server. It uses one
   `SecurityContext(withTrustedRoots: true)` with both roots added: the system's roots stay, and ours are added to them.
   The web build keeps the browser's own trust.
3. A test pins both fingerprints. A test on a local HTTPS server shows a default client refusing a test CA that the
   factory's mechanism accepts, on each CI OS. A test forbids any other `HttpClient(` construction in `lib/`.
4. Server: no change. The default chain is already the widest. An RSA key would only lengthen the path (YR1 is
   RSA-2048, below the P-384 of YE1) and helps no Windows: X1 is lazy too.

## Alternatives
- Pinning only our roots (`withTrustedRoots: false`). Rejected: it breaks on every PC whose antivirus or company proxy
  inspects TLS (Kaspersky, ESET, Avast and the like install their own root). Those lawyers would have to act.
- RSA certificate / X1-only chain. Rejected: measured to give nothing on a fresh Windows, and no 3-certificate X1 chain
  is offered any more.
- Another CA (GTS, ZeroSSL). Rejected: no third-party TLS root is preloaded on a fresh Windows, so it is the same lazy
  load.
- Pre-warming Windows with a native HTTPS call. Rejected as the fix: it depends on ctldl.windowsupdate.com on port 80,
  which Group Policy can disable.
- A native HTTP stack (rhttp). Rejected: a new Rust dependency for one root.

## Decision
Proposal 1-4.

## Consequences
- Apps from this release on: zero action on any Windows, macOS 12+ and any Linux.
- Apps already installed (b2901 and earlier): they work where the PC already has X1 or X2, as today. A PC that has
  neither cannot reach the server, so it cannot self-update. No server-side choice changes that: they need the new
  installer once.
- Root YE and YR are not yet in the Microsoft, Apple or Mozilla programs (Mozilla's case is open). Add them to the bundle
  only once they are included. The X1/X2 cross-signs keep today's chains valid until about 2032.
- A root rotation by Let's Encrypt is slow (ZE/ZR in 2030). The release that adds a root ships years ahead of the need.

## As released (21-11)
- `http_transport.dart` exports the factory, from dart:io natively and from the Fetch adapter in a browser. The
  updater moved onto it, and the web CI failed to compile: the adapter's `HttpHeaders` named only Authorization.
  Fixed in 3f4cd15 (`cacheControlHeader`). Analyze and `flutter test` see only the dart:io branch, so run
  `flutter build web` locally after touching a file behind the conditional export.
