"""Resolve retired calculation paths only when a caller requests a function."""

from importlib import import_module


def resolve(module: str, name: str):
    """Keep unrelated utilities importable without the downstream engine."""
    try:
        target = import_module(module)
    except ModuleNotFoundError as exc:
        if (
            exc.name == "digitalmodel"
            or module.startswith(f"{exc.name}.")
            or module == exc.name
        ):
            raise ImportError(
                f"{name} moved to {module}. Make digitalmodel with the "
                "assetutilities #347 migration available on the Python path."
            ) from exc
        raise
    return getattr(target, name)
