# Changelog

All notable changes to strictdoc-integration-extension are recorded
here. Versions before 0.3.5 were developed privately; this file
summarises that history at release granularity. The first public
release is 0.3.5.

## [0.3.5] - 2026-11-28

- Re-pinned StrictDoc from 0.31.0 to **0.32.2** after measuring all
  used surfaces (parse, validation, HTML/ReqIF export, MID
  handling) identical; doctor, tools, sensors and tests updated to
  the new pin.
- Adopted a monthly StrictDoc version-follow policy: re-evaluate
  the pin against upstream releases each month (0.32.3 was
  evaluated on 2026-12-01 and skipped — HTML-export speedups only).

## [0.3.4] - 2026-11-28

- Registered the full relation-role matrix in the shipped grammar,
  with a grammar registration matrix test, full-matrix export smoke
  test and established-state stability tests.

## [0.3.3] - 2026-11-23

- Stated the single precise ReqIF identifier-stability boundary and
  corrected the post-processor text to state the true
  `--stabilise-ids` scope.

## [0.3.2] - 2026-11-23

- Byte-exact file I/O in the ReqIF post-processor: no newline
  translation on read/write, CRLF preservation tests.

## [0.3.1] - 2026-11-23

- Reworked the `--unescape-values` pass (left-to-right escape scan,
  tree-located value spans) with Japanese ReqIF round-trip tests.

## [0.3.0] - 2026-11-23

- Opt-in `--unescape-values` in the ReqIF post-processor, decoding
  stock StrictDoc unicode escapes in string values.
- Measured the escaping surface and DOORS-export UTF-8 behaviour.

## [0.2.4] - 2026-11-23

- Doctor: the reported version is the first word fully matching
  the SemVer 2.0.0 grammar (combined prerelease+build matrix
  tests).

## [0.2.3] - 2026-11-23

- Doctor: probe identifies the reported version; relative PATH
  entries resolve against the working directory.

## [0.2.2] - 2026-11-23

- Doctor: exact pinned-version match and full PATH enumeration.

## [0.2.1] - 2026-11-23

- Doctor: probe every StrictDoc binary candidate for
  executability and the pinned version; a failed probe continues
  the search.

## [0.2.0] - 2026-11-23

- Added the `strictdoc-expectation` derivation tool and command:
  the verification baseline is derived deterministically from the
  run's inputs only, never from generated output.

## [0.1.1] - 2026-11-22

- Renamed the plugin from `strictdoc` to
  `strictdoc-integration-extension`; stage slugs and the doctor
  script now carry the full plugin-name prefix (the compose hook
  silently drops pre-rename short slugs). In-package tests pin the
  naming rules.

## [0.1.0] - 2026-11-21

- Initial private release: two Inception stages (approval-gated
  refinement, deterministic SDoc generation), a Construction
  generation stage with per-Unit inventories, three advisory
  sensors, deterministic generation/verification tools, ReqIF
  return import and post-processing, and the DOORS 9 outbound
  exchange (SDoc → JSON → CSV). ALM/DOORS behaviour verified
  against synthetic fixtures and vendor documentation only — no
  live ALM system exercised.
