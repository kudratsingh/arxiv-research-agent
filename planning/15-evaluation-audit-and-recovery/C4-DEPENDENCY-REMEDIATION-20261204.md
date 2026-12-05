# December 4 C4 dependency remediation

This follows the November v20 review on `e906153b`. The original hosted result was eight passing jobs out of nine. GitHub withdrew [GHSA-fc5q-39xc-vjpf](https://github.com/advisories/GHSA-fc5q-39xc-vjpf) on November 18, 2026 at 15:38:56 UTC. The December baseline audit no longer reports that Picomatch advisory. It reports two high or critical development package entries.

| Locked path and parent | Baseline | Remediation |
| --- | --- | --- |
| `web/node_modules/cross-spawn` via `eslint@9.39.5` (`^7.0.6`) | 7.0.6, npm 1250823, 1251546, 1251581 | 7.1.1, the first compatible release clearing all three findings |
| `web/node_modules/ws` via `storybook@10.6.5` (`^8.21.1`) and `@lhci/cli → lighthouse → puppeteer-core@25.16.0` (`^8.22.0`) | 8.22.1, npm 1251030 | 8.23.0, the first fixed release in both ranges |

Only these two lockfile entries change. Published tarballs matched their registry SHA-512 integrities and declared metadata. The clean install passed without forced peer resolution. The existing C4 script reported zero high or critical entries in both dependency graphs and zero exceptions. The full npm report still contains 12 moderate entries. The 53 targeted audit and CI tests passed. Advisory references: [cross-spawn batch invocation](https://github.com/advisories/GHSA-ghv9-86vm-4v8m), [cross-spawn argument handling](https://github.com/advisories/GHSA-m6qr-m48x-3xhh), [cross-spawn command handling](https://github.com/advisories/GHSA-w3gc-668g-rf8f), and [ws memory exhaustion](https://github.com/advisories/GHSA-37g9-w4hg-h9qr).

## Next's bundled matcher

The npm graph contains Picomatch 2.3.2, 4.0.5 and 4.0.7, all outside the affected ranges of [GHSA-c2c7-rcm5-vvqj](https://github.com/advisories/GHSA-c2c7-rcm5-vvqj) and [GHSA-3v7f-55p6-f55p](https://github.com/advisories/GHSA-3v7f-55p6-f55p). Next ships a separate file at `web/node_modules/next/dist/compiled/picomatch/index.js`. The release-tagged Next 16.4.5, 16.4.6 and 16.5.0 manifests all declare 4.0.1. Their published tarballs carry identical matcher bytes, SHA-256 `607dc79784c1161c33076903769dba23e63d9d9ccfe3c4695a32ebe3a5ab892d`. The internal package metadata omits a version. These checks leave two active advisories applicable to the declared bundled version: CVE-2026-33671 (high) and CVE-2026-33672 (moderate).

Next's image optimizer calls `dist/shared/lib/match-local-pattern.js` and `dist/shared/lib/match-remote-pattern.js`. Their glob inputs come from configuration. This application's Next config sets neither `images.localPatterns` nor `images.remotePatterns`; Next defaults to undefined and an empty list, respectively. This describes the configured call path. C4 scans the npm dependency graph and does not cover these embedded bytes.

Through stable Next 16.5.0, an upgrade still ships the same matcher. The first viable upstream upgrade is a stable Next release whose artifact re-vendors Picomatch 4.0.4 or later and incorporates the two active fixes. Verify the release tag and shipped file, then rerun the image/configuration, production-build, route-budget and browser checks. The npm lockfile fixes require no Next version change or security exception.

## D5 packet custody

The dependency change is confined to web development dependencies. The Python producer, adapter, model routes, prompts, sources, scoring and all ten compiled v20 inputs verified against their November bindings. The original expiry is enforced in the frozen continuation operator. A proposed new window requires a fresh append-only authority and successor approval packet. The November packet and authority record remain historical. The original v19 FAIL and simulated v20 FAIL/HOLD are retained.

## December test clock correction

The [first December hosted run](https://github.com/kudratsingh/arxiv-research-agent/actions/runs/47493587516) passed the unchanged C4 audit and all frontend and browser checks. Its Python coverage job exposed 111 failures after December 1–2, when fixed dates in synthetic approvals had elapsed. Separate v19 binding controls compared current time with the historical November programme cutoff. The audit remediation did not touch those dates.

The test fixtures for real-clock workflows now create short synthetic windows around the clock used by their callers. Explicit historical budget tests retain their recorded time, and the v19 binding tests use a module-local clock inside the historical window. The production clock, historical deadlines, time-sensitive assertions, coverage floors, gate definitions and archived evidence remain intact. All 111 failed test IDs passed on a fresh disposable Postgres cluster with Postgres 16.16. A separate run of 103 admission, expiry, packet and harness checks also passed. The full hosted verification for the successor commit is separate.
