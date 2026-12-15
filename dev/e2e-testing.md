# E2E / Integration Tests — Detail

No flow touched → omit `E2E Tests` from the checklist.

Prove affected flows work end to end on the candidate through the real UI or public interface, with assertions that matter to users.

**Step 1: Name the flows and assertions.** From the spec or phase file's acceptance criteria, list every
added or changed user flow and the assertions that prove it works.

**Step 2: Pick the level that can exercise them.**

| Technology | Proves UI flows | Does **not** prove UI flows on its own |
|---|---|---|
| Web app (Next.js, React, Vue, Svelte, …) | Playwright (preferred), Cypress, Vitest Browser Mode | unit tests, component tests without a browser |
| REST/GraphQL API (no UI) | integration tests against a running server (`supertest`, HTTP calls) | unit tests of handlers |
| CLI tool | tests that run the built binary with real arguments | unit tests of internal functions |
| Native app (iOS/macOS) | XCUITest (UI tests in `xcodebuild test`) | XCTest/Swift Testing unit tests |
| Native app (Windows/WinUI) | UI automation (WinAppDriver, FlaUI, Appium) | xUnit unit tests |
| Library/package | the public API tested as a consumer would call it | — |

A **substitute** counts only with identical flows, assertions and candidate. Record the tool and coverage.
A unit suite, build or screenshot cannot substitute for a UI flow.

**Step 3: Find the project's infrastructure.**
- `playwright.config.*` → Playwright; `cypress.config.*` → Cypress; `vitest.config.*` with browser
  mode → Vitest Browser
- `package.json` scripts `test:e2e`, `test:integration`, `e2e` → use those
- `.xcodeproj` with a UI test target → XCUITest; `*.csproj` with a UI automation project → that

**Step 4: Run.** Changed-area specs and the full suite per `gate.md`, "Local or CI". Record each flow's test and result, and stop its server and database at the run's end (`runtime.md`).

**Step 5: Missing coverage.** Test each uncovered changed flow from its requirement. Verify it fails
once against a deliberately broken implementation, then passes.

**Locators** (the deploy E2E is the last gate): role and accessible name first; `getByText` only with `exact: true` inside a narrowed region (a landmark, dialog or
test id).
**Red only under load** (CI, parallel workers): reproduce with CI's worker count and `--repeat-each`; wait on
what the user sees (web-first `expect`), never a fixed timeout.

**No infrastructure for the needed level** (no browser runner, no UI test target): neither pass nor
skip. Set up the smallest runner that covers the flows (get user agreement for added dependencies),
or leave E2E unchecked and the phase `[!]`. Record unverified flows and reasons in the phase file.

**Failures:**
- Caused by the phase → fix, rerun.
- Believed to be pre-existing → only with the proof from `gate.md` ("Pre-existing failure").
- Failed Playwright run with a trace `.zip` (local or CI artifact) → `stack/INDEX.md`, row
  `playwright`, before inferring from error text. Missing skill → say so and read the report.
