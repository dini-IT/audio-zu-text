#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
# Scan saved Trivy CycloneDX inventories with today's database, also for releases.
set -eu
evidence=${1:?directory containing web, mcp and worker OS inventories}
trivy image --download-db-only --no-progress
status=0
for target in web mcp worker; do
  report="$evidence/$target.os.trivy.json"
  trivy sbom --skip-db-update --no-progress --scanners vuln --pkg-types os \
    --format json --list-all-pkgs --output "$report" "$evidence/$target.os.cdx.json"
  # A readable but empty or unrecognized inventory must not turn the check green.
  jq -e 'any(.Results[]?; .Class == "os-pkgs" and .Type == "debian" and (.Packages | length) > 0)' \
    "$report" > /dev/null
  echo "$target: critical or fixable high findings (package, version, advisory, fix)"
  jq -r '.Results[].Vulnerabilities[]? |
    select(.Severity == "CRITICAL" or (.Severity == "HIGH" and (.FixedVersion // "") != "")) |
    [.PkgName, .InstalledVersion, .VulnerabilityID, (.FixedVersion // "unfixed")] | @tsv' \
    "$report" > "$evidence/$target.blockers.tsv"
  cat "$evidence/$target.blockers.tsv"
  if [ -s "$evidence/$target.blockers.tsv" ]; then status=1; fi
done
exit "$status"
