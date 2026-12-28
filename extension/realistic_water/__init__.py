"""Realistic Water: wind waves, object ripples, pouring and splashing."""
from . import api, panel, ripple_objects, settings, surface  # noqa: F401  (api is the public interface)

_modules = (settings, ripple_objects, surface, panel)


def register():
    for module in _modules:
        module.register()


def unregister():
    for module in reversed(_modules):
        module.unregister()
