from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.errors import WorkflowError, WorkflowNotFound


@dataclass
class WorkflowInfo:
    name: str
    template: dict[str, Any]
    param_map: dict[str, dict[str, str]]
    save_image_node: str | None
    defaults: dict[str, Any] = field(default_factory=dict)

    def declared_params(self) -> list[str]:
        return list(self.param_map.keys())


def _load_pair(template_path: Path) -> WorkflowInfo:
    name = template_path.stem
    meta_path = template_path.with_suffix(".meta.json")
    if not meta_path.exists():
        raise WorkflowError(f"workflow {name} missing companion meta file: {meta_path.name}")

    try:
        template = json.loads(template_path.read_text())
        meta = json.loads(meta_path.read_text())
    except json.JSONDecodeError as exc:
        raise WorkflowError(f"workflow {name} JSON parse error: {exc}") from exc

    if not isinstance(template, dict):
        raise WorkflowError(f"workflow {name}: template must be a JSON object")

    param_map = meta.get("param_map") or {}
    if not isinstance(param_map, dict):
        raise WorkflowError(f"workflow {name}: param_map must be an object")

    for param, spec in param_map.items():
        if not isinstance(spec, dict) or "node" not in spec or "field" not in spec:
            raise WorkflowError(
                f"workflow {name}: param_map[{param!r}] must have 'node' and 'field'"
            )
        node_id = spec["node"]
        node = template.get(node_id)
        if not isinstance(node, dict) or "inputs" not in node:
            raise WorkflowError(
                f"workflow {name}: param_map[{param!r}] references missing node {node_id!r}"
            )

    return WorkflowInfo(
        name=name,
        template=template,
        param_map=param_map,
        save_image_node=meta.get("save_image_node"),
        defaults=meta.get("defaults") or {},
    )


class WorkflowRegistry:
    def __init__(self, dir_path: Path):
        self._dir = dir_path
        self._workflows: dict[str, WorkflowInfo] = self._load_all(dir_path)

    @staticmethod
    def _load_all(dir_path: Path) -> dict[str, WorkflowInfo]:
        if not dir_path.exists():
            return {}
        out: dict[str, WorkflowInfo] = {}
        for tpl in sorted(dir_path.glob("*.json")):
            if tpl.name.endswith(".meta.json"):
                continue
            wf = _load_pair(tpl)
            out[wf.name] = wf
        return out

    def list(self) -> list[WorkflowInfo]:
        return list(self._workflows.values())

    def get(self, name: str) -> WorkflowInfo:
        wf = self._workflows.get(name)
        if wf is None:
            raise WorkflowNotFound(f"unknown workflow: {name!r}")
        return wf

    def render(self, name: str, params: dict[str, Any]) -> dict[str, Any]:
        wf = self.get(name)
        rendered = copy.deepcopy(wf.template)

        merged: dict[str, Any] = dict(wf.defaults)
        merged.update({k: v for k, v in params.items() if v is not None})

        for param, value in merged.items():
            spec = wf.param_map.get(param)
            if spec is None:
                continue
            node = rendered[spec["node"]]
            node["inputs"][spec["field"]] = value

        return rendered
