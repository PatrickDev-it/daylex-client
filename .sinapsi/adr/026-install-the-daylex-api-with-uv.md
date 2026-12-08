# Install the Daylex API with uv

## Decision

- Use uv for the Windows development environment and the Linux installer.
- The Linux dependency pins and hashes are preserved.
- The Windows suite passed 1757 tests and skipped 40. The installer passed Bash syntax checking.
- The Linux pinned requirements resolved with hash checking in a uv dry run.
- The dev lock covers the document readers and Windows timezone data. Evaluation snapshots use LF on both systems.
