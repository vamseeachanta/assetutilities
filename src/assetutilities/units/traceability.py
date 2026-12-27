# ABOUTME: CalculationAuditLog aggregates provenance across a full calculation.
# ABOUTME: Records inputs, outputs, and intermediate steps for engineering audits.

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from assetutilities.units.quantity import TrackedQuantity


@dataclass
class _Step:
    timestamp: str
    description: str


class CalculationAuditLog:
    """Collects inputs, outputs, and computation steps for auditability."""

    def __init__(self) -> None:
        self._inputs: dict[str, TrackedQuantity] = {}
        self._outputs: dict[str, TrackedQuantity] = {}
        self._steps: list[_Step] = []

    def add_input(self, name: str, tracked_quantity: TrackedQuantity) -> None:
        """Record a named input quantity."""
        self._inputs[name] = tracked_quantity

    def add_output(self, name: str, tracked_quantity: TrackedQuantity) -> None:
        """Record a named output quantity."""
        self._outputs[name] = tracked_quantity

    def add_step(self, description: str) -> None:
        """Record a computation step description."""
        self._steps.append(
            _Step(
                timestamp=datetime.now(timezone.utc).isoformat(),
                description=description,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full audit log to a dictionary."""
        return {
            "inputs": {
                name: tq.to_dict() for name, tq in self._inputs.items()
            },
            "outputs": {
                name: tq.to_dict() for name, tq in self._outputs.items()
            },
            "steps": [
                {"timestamp": s.timestamp, "description": s.description}
                for s in self._steps
            ],
        }

    def to_json(self) -> str:
        """Serialize the full audit log to a JSON string."""
        return json.dumps(self.to_dict(), indent=2, allow_nan=False)

    @property
    def input_names(self) -> list[str]:
        """List of recorded input names."""
        return list(self._inputs.keys())

    @property
    def output_names(self) -> list[str]:
        """List of recorded output names."""
        return list(self._outputs.keys())

    def filter_inputs(self, unit: str) -> dict[str, TrackedQuantity]:
        """Return inputs whose unit string matches *unit*."""
        return {
            name: tq
            for name, tq in self._inputs.items()
            if str(tq.units) == str(tq._quantity.units.__class__(unit))
        }

    def filter_outputs(self, unit: str) -> dict[str, TrackedQuantity]:
        """Return outputs whose unit string matches *unit*."""
        return {
            name: tq
            for name, tq in self._outputs.items()
            if str(tq.units) == str(tq._quantity.units.__class__(unit))
        }

    def to_csv(self) -> str:
        """Export inputs and outputs as a CSV string."""
        stream = io.StringIO(newline="")
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["role", "name", "magnitude", "unit"])
        for role, entries in (("input", self._inputs), ("output", self._outputs)):
            for name, tq in entries.items():
                magnitude = tq.to_dict()["magnitude"]
                if isinstance(magnitude, list):
                    magnitude = json.dumps(magnitude, allow_nan=False)
                writer.writerow([role, name, magnitude, tq.units])
        return stream.getvalue().removesuffix("\n")

    def summary(self) -> str:
        """Return a human-readable summary of the audit log."""
        lines = ["Calculation Audit Log"]
        lines.append(f"  Inputs ({len(self._inputs)}):")
        for name, tq in self._inputs.items():
            tq.validate()
            lines.append(f"    {name}: {tq.magnitude} {tq.units}")
        lines.append(f"  Outputs ({len(self._outputs)}):")
        for name, tq in self._outputs.items():
            tq.validate()
            lines.append(f"    {name}: {tq.magnitude} {tq.units}")
        lines.append(f"  Steps ({len(self._steps)}):")
        for step in self._steps:
            lines.append(f"    - {step.description}")
        return "\n".join(lines)
