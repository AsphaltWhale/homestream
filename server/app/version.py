"""Single source of truth for the Homestream version.

Bump this (and ``VERSION`` in windows/installer.nsi) together when cutting a
release. The FastAPI app, the provider User-Agent strings and the update
check all read it from here.
"""
__version__ = "0.4.0"
