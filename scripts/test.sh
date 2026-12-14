#!/usr/bin/env bash
set -euo pipefail
cd app
tests=()
# Every test in every folder under test/, as a local `flutter test` runs them.
while IFS= read -r test; do
  [[ "$test" == test/live_agent_test.dart ]] && continue
  [[ "$test" == test/web_compatibility_test.dart ]] && continue
  [[ "${RUNNER_OS:-}" != Windows && "$test" == test/desktop_readiness_test.dart ]] && continue
  tests+=("$test")
done < <(find test -name '*_test.dart' | sort)
flutter test --no-pub --reporter expanded "${tests[@]}"
# Each package the app depends on by path is tested from its own folder.
for package in ../packages/*/; do
  (cd "$package" && flutter test --no-pub --reporter expanded)
done
