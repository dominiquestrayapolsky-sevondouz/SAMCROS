"""SAMCROS host-side multi-agent development system.

This package is an external Linux build tool. It never runs inside the SAMCROS
kernel, never grants the kernel privileges, and never treats monC validation as
authorization. Hermes, when used, remains external to the operating system.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]