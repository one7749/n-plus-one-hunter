# Security Policy

`n-plus-one-hunter` is a set of Markdown instructions and reference material for a
Claude Agent Skill. It ships **no executable code** (the files under `examples/`
are illustrative snippets, not a runnable program), has no dependencies, and does
not connect to your database or network. The realistic risk surface is therefore
small — but two things are worth reporting.

## Reporting incorrect advice

The most important issue for this project is **advice that is wrong** — a
"fix" that doesn't actually reduce the query count, an eager-load that introduces
a cartesian blowup, or an ORM API used incorrectly. If the skill recommends
something wrong, please report it:

- Open a [bug report](.github/ISSUE_TEMPLATE/bug_report.yml) (preferred — it
  helps everyone), or
- If you'd rather report privately, use GitHub's **Report a vulnerability**
  button under this repository's **Security** tab.

Please include the code being reviewed, the ORM/framework and version, what the
skill said, and the correct behavior with a source. We treat incorrect query
advice as a high-priority fix.

## Reporting a genuine vulnerability

If you find an actual security issue (for example, content crafted to trigger
unintended tool use in a host application), please report it privately via the
**Security → Report a vulnerability** flow rather than a public issue. We'll
acknowledge within a reasonable time and coordinate a fix and disclosure.

## Supported versions

This project is pre-1.0; fixes land on the `main` branch and the latest release.
Please verify against the newest version before reporting.
