# Project Instructions

This is a single-maintainer, pre-production project. Prefer simplifying the current pipeline over preserving old behavior.

## Backward Compatibility

Do not implement backward-compatibility paths by default.

Before adding legacy support, migration shims, old field-name fallbacks, compatibility aliases, or transitional behavior, ask first and explain the simpler no-compatibility alternative.

Generated data and old pipeline outputs can usually be regenerated.

## Command Execution

For long-running, token-noisy, or high-volume collection/enrichment commands,
prefer showing a paste-ready command for the maintainer to run manually instead
of running and monitoring it automatically.

It is fine to run quick local checks, focused tests, and short smoke commands
when they materially verify a change. For longer jobs, provide the command plus
the expected output path and any validation command to run afterward.

## Browser Automation

When using Playwright, Selenium, or any other browser automation, prefer direct
DOM selectors before visual or coordinate-based approaches. Inspect page
elements early and use stable selectors such as `data-testid`, semantic roles
scoped to known containers, IDs/classes with clear meaning, labels, or element
attributes. Use coordinate clicks, visual approximation, timing guesses, and
screen-position heuristics only as fallback methods after selector-based
approaches are unavailable or unreliable.
