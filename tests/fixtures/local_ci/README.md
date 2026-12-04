# Local CI observation fixtures

Synthetic documents only; no real project, receipt, log or machine data.

- `dxk-v1.18.0-example.v2.json`: DevXKit v1.18.0 `docs/examples/local-ci-observation.v2.json`
  (Apache-2.0), copied verbatim. Two concurrently running rows and one row waiting on a resource.
- `v1-pass.json`: observation schema v1 (DevXKit 1.17 shape), one finished full pass.
- `jec-acceptance.v2.json`: anonymized acceptance shape from the Captain brief: 15 gates,
  14 PASS, one active PostgreSQL canonical gate, 17m27s wall, 8m32s on the active gate,
  branch carrying issue number 490, no agent. The names follow DevXKit's public JEC handoff
  table; the project is `example-site`.
- `capacity-before-local-ci.json`: the approved Capacity layout at base `7f85436` (before the Local CI
  block). Tests prove the shipped layout differs from it only by that block, so the 50/50 centre and
  every other widget stay as approved.
