"""Explicit workflow registration, following common.reportgen.writers.

Registration is performed by trusted Python code, never by importing a class
path supplied in YAML. Register extensions at application startup.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from inspect import isabstract


class EngineRunner(ABC):
    """A no-argument runner constructed for each engine dispatch."""

    @abstractmethod
    def run(self, cfg: dict) -> dict:
        """Process the prepared configuration and return it (or a replacement)."""


class RunnerRegistry:
    """Map exact basenames to concrete runners without silent replacement.

    A name registered twice is rejected. The built-in workflows are registered
    below; pass ``replace=True`` to override one of them (for example
    ``file_management``) on purpose.
    """

    def __init__(self) -> None:
        self._runners: dict[str, type[EngineRunner]] = {}

    def register(
        self, *names: str, replace: bool = False
    ) -> Callable[[type[EngineRunner]], type[EngineRunner]]:
        """Decorate a runner with one or more names; reject conflicts atomically.

        ``replace=True`` allows names that are already registered.
        """
        if not names or any(
            not isinstance(name, str) or not name.strip() for name in names
        ):
            raise ValueError("Runner names must be non-empty strings")
        if len(set(names)) != len(names):
            raise ValueError("Runner aliases must be distinct")

        def register_class(runner: type[EngineRunner]) -> type[EngineRunner]:
            if (
                not isinstance(runner, type)
                or not issubclass(runner, EngineRunner)
                or isabstract(runner)
                or not callable(runner.run)
            ):
                raise TypeError("Runner must be a concrete EngineRunner subclass")
            for name in names:
                if name in self._runners and not replace:
                    raise ValueError(f"Runner {name!r} is already registered")
            self._runners.update(dict.fromkeys(names, runner))
            return runner

        return register_class

    def get(self, name: str) -> type[EngineRunner] | None:
        """Return the runner class, or None for an unknown name."""
        return self._runners.get(name)

    def names(self) -> list[str]:
        """Return every registered basename in alphabetical order."""
        return sorted(self._runners)


runner_registry = RunnerRegistry()
register_runner = runner_registry.register


# The built-in workflows. Handlers are imported on first use, so a workflow only
# needs its own dependencies. A runner returns ``cfg`` itself where its handler
# works in place or returns nothing.


@register_runner("read_pdf")
class ReadPDFRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        # Preserve the engine's lazy optional dependency and result placement.
        from assetutilities.modules.pdf_utilities.read_pdf import ReadPDF

        cfg["result"] = ReadPDF().read_pdf(cfg)
        return cfg


@register_runner("edit_pdf")
class EditPDFRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.modules.pdf_utilities.edit_pdf import EditPDF

        EditPDF().edit_pdf(cfg)
        return cfg


@register_runner("zip_utilities")
class ZipUtilitiesRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.modules.zip_utilities.zip_utilities import ZipUtilities

        return ZipUtilities().router(cfg)


@register_runner("excel_utilities")
class ExcelUtilitiesRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.modules.excel_utilities.excel_utilities import (
            ExcelUtilities,
        )

        return ExcelUtilities().excel_utility_router(cfg)


@register_runner("visualization")
class VisualizationRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.common.visualization_components import (
            VisualizationComponents,
        )

        VisualizationComponents().visualization_router(cfg)
        return cfg


@register_runner("file_management")
class FileManagementRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.common.file_management import FileManagement

        FileManagement().router(cfg)
        return cfg


@register_runner("file_edit")
class FileEditRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.common.file_edit import FileEdit

        FileEdit().router(cfg)
        return cfg


@register_runner("gitpython")
class GitRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.modules.git_utilities.git_utilities import GitUtilities

        return GitUtilities().router(cfg)


@register_runner("text_analytics")
class TextAnalyticsRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.common.text_analytics import TextAnalytics

        return TextAnalytics().router(cfg)


@register_runner("word_utilities")
class WordUtilitiesRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.common.word_utilities import WordUtilities

        WordUtilities().router(cfg)
        return cfg


@register_runner("data_exploration")
class DataExplorationRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.modules.data_exploration.data_exploration import (
            DataExploration,
        )

        return DataExploration().router(cfg)


@register_runner("web_scraping")
class WebScrapingRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.common.webscraping.web_scraping import WebScraping

        return WebScraping().router(cfg)


@register_runner("download_data")
class DownloadDataRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.common.download_data.dwnld_from_zipurl import (
            DownloadDataFromURL,
        )

        return DownloadDataFromURL().router(cfg)


@register_runner("yaml_utilities", "yml_utilities")
class YamlUtilitiesRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.common.yml_utilities import WorkingWithYAML

        return WorkingWithYAML().router(cfg)


@register_runner("csv_utilities")
class CSVUtilitiesRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.modules.csv_utilities.csv_utilities_router import (
            CSVUtilitiesRouter,
        )

        return CSVUtilitiesRouter().router(cfg)


@register_runner("reportgen")
class ReportgenRunner(EngineRunner):
    def run(self, cfg: dict) -> dict:
        from assetutilities.common.reportgen import reportgen

        reportgen.run(cfg)
        return cfg
