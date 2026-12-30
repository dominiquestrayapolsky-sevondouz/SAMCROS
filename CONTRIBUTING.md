# Contributing to SAMCROS

Thanks for your interest in SAMCROS.

## Before opening a change
- Keep changes focused and explain the architectural reason.
- Do not add credentials, personal data, device identifiers, generated caches, or local build outputs.
- Preserve explicit permission boundaries: parsing or validation must never silently authorize privileged actions.
- Update documentation and tests when behavior changes.

## Development checks

Run the host-side regression suite:

```bash
python3 -m unittest discover -s tests -v
```

For kernel changes, build and run the repository validation target using the documented i686 cross-toolchain.

## Pull requests

Include a concise summary, motivation, affected components, reproduction or validation steps, test output, and known limitations. Do not claim hardware support unless it has been tested on the named hardware.
