# Security Policy

SAMCROS Genesis is experimental systems software and is not suitable for
production or safety-critical use.

## Reporting a vulnerability

Please do not publish exploit details or sensitive information in a public
issue. Contact the repository maintainer privately through the contact method
listed on the GitHub profile, and include:
- affected version and component;
- steps to reproduce;
- expected and observed behavior;
- any suggested mitigation.

Do not include real credentials, personal device identifiers, or private logs
unless strictly necessary; redact them before sharing.

## Current security limitations

The v0.5.0 release is an early OS foundation. It does not claim to provide
production-grade isolation, secure boot, privilege separation, memory safety
across all components, a complete driver model, or a hardened network stack.
The monC structural checker does not authorize privileged actions.
