from pathlib import Path

import pytest

from app.core.errors import WorkflowError, WorkflowNotFound
from app.services.workflows import WorkflowRegistry


WORKFLOWS_DIR = Path(__file__).resolve().parents[1] / "workflows"


def test_loads_flux_dev() -> None:
    reg = WorkflowRegistry(WORKFLOWS_DIR)
    wf = reg.get("flux_dev")
    assert wf.name == "flux_dev"
    assert "prompt" in wf.declared_params()
    assert wf.save_image_node is not None


def test_render_injects_params_by_node_id() -> None:
    reg = WorkflowRegistry(WORKFLOWS_DIR)
    rendered = reg.render(
        "flux_dev", {"prompt": "hello world", "seed": 12345, "width": 512, "height": 512, "steps": 4}
    )
    assert rendered["6"]["inputs"]["text"] == "hello world"
    assert rendered["25"]["inputs"]["noise_seed"] == 12345
    assert rendered["27"]["inputs"]["width"] == 512
    assert rendered["27"]["inputs"]["height"] == 512
    assert rendered["17"]["inputs"]["steps"] == 4


def test_render_falls_back_to_defaults_for_omitted() -> None:
    reg = WorkflowRegistry(WORKFLOWS_DIR)
    rendered = reg.render("flux_dev", {"prompt": "x"})
    assert rendered["27"]["inputs"]["width"] == 1024
    assert rendered["17"]["inputs"]["steps"] == 20


def test_unknown_workflow_raises() -> None:
    reg = WorkflowRegistry(WORKFLOWS_DIR)
    with pytest.raises(WorkflowNotFound):
        reg.get("does_not_exist")


def test_validates_node_ids_at_load(tmp_path: Path) -> None:
    (tmp_path / "broken.json").write_text('{"6":{"class_type":"X","inputs":{}}}')
    (tmp_path / "broken.meta.json").write_text(
        '{"param_map": {"prompt": {"node": "999", "field": "text"}}}'
    )
    with pytest.raises(WorkflowError):
        WorkflowRegistry(tmp_path)


def test_render_does_not_mutate_template() -> None:
    reg = WorkflowRegistry(WORKFLOWS_DIR)
    wf = reg.get("flux_dev")
    original = wf.template["6"]["inputs"]["text"]
    reg.render("flux_dev", {"prompt": "mutation check"})
    assert wf.template["6"]["inputs"]["text"] == original
