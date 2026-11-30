"""Observed atm-bd profile contract needed by Hexide's small cron and close hook."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sys
import tomllib

import pytest

from atm_bd_core.profile import LoadedProfile, load_cron, load_profile
from atm_bd_core.store.phase import PhaseFilesCli
from atm_bd_core.tick import tick
from atm_bd_types import (
    Assign,
    AssignVars,
    ErrorId,
    Hook,
    Notify,
    Params,
    Refusal,
    Report,
    Stage,
    Template,
)
from atm_bd_types._native import _bead


FRAMEWORK_ROOT = Path(os.environ["ATM_BD_ORCHESTRATION_ROOT"])
CORE_ROOT = FRAMEWORK_ROOT / "plugins/atm-bd-orchestration/core"
HELPERS_FILE = CORE_ROOT / "tests/tick/helpers.py"
spec = importlib.util.spec_from_file_location("atm_bd_tick_test_helpers", HELPERS_FILE)
assert spec is not None and spec.loader is not None, HELPERS_FILE
helpers = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = helpers
spec.loader.exec_module(helpers)

TEMPLATE_PATHS = {
    "refuse": "templates/refuse.md.j2",
    "dev-close": "templates/dev-close.md.j2",
    "qa-pass": "templates/qa-pass.md.j2",
    "qa-findings": "templates/qa-findings.md.j2",
    "land-close": "templates/land-close.md.j2",
}


def make_profile(root: Path, *, templates: dict[str, str] | None = None,
                 hooks: dict[str, str] | None = None, cron: str | None = None) -> Path:
    profile_dir = root / ".claude/skills/hexide-swarm"
    (profile_dir / "templates").mkdir(parents=True)
    (profile_dir / "hooks").mkdir()
    for name, relative in (templates or TEMPLATE_PATHS).items():
        target = profile_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("template\n", encoding="utf-8")
    hook_paths = hooks or {"task.close": "hooks/close.py"}
    for relative in hook_paths.values():
        target = profile_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("def run(*args):\n    return []\n", encoding="utf-8")
    (profile_dir / "policy.toml").write_text("[params]\n", encoding="utf-8")
    cron_part = f'cron = "{cron}"\n' if cron else ""
    (profile_dir / "profile.toml").write_text(
        'name = "hexide"\n'
        'stages = ["dev", "fix", "qa", "land", "stack"]\n'
        'policy = "policy.toml"\n'
        f'{cron_part}'
        "[hooks]\n"
        + "".join(f'"{key}" = "{value}"\n' for key, value in hook_paths.items())
        + "[templates]\n"
        + "".join(f'"{key}" = "{value}"\n' for key, value in (templates or TEMPLATE_PATHS).items()),
        encoding="utf-8",
    )
    return profile_dir / "profile.toml"


def make_phase(root: Path, profile_path: Path, *, profile: str = "hexide") -> Path:
    phase_dir = root / ".atm-bd"
    phase_dir.mkdir(parents=True, exist_ok=True)
    phase_path = phase_dir / "phase-m.toml"
    # This is Hexide's complete phase-file shape; no orchestration templates or plan key.
    phase_path.write_text(
        f'profile = "{profile}"\n'
        f'profile_path = "{profile_path.relative_to(root)}"\n'
        'lead = "hex-lead"\n'
        'root = "agt-phase-m"\n'
        'integration_branch = "integrate/phase-m"\n'
        'repo = "randlee/hexide"\n',
        encoding="utf-8",
    )
    return phase_path


def make_primary_and_profile(root: Path, cron_source: str | None = None) -> tuple[Path, Path]:
    primary = root / "primary"
    profile_path = make_profile(primary, cron="cron.py" if cron_source else None)
    if cron_source:
        (profile_path.parent / "cron.py").write_text(cron_source, encoding="utf-8")
    make_phase(primary, profile_path)
    return primary, profile_path


def test_hexide_phase_with_exact_six_fields_loads(tmp_path):
    # Hexide needs its compact six-field phase file to route through the existing loader.
    profile_path = make_profile(tmp_path)
    phase_path = make_phase(tmp_path, profile_path)
    assert set(tomllib.loads(phase_path.read_text(encoding="utf-8"))) == {
        "profile", "profile_path", "lead", "root", "integration_branch", "repo",
    }
    phase = PhaseFilesCli().load(str(phase_path), "hexide")
    assert not isinstance(phase, Refusal), repr(phase)
    assert phase.profile == "hexide" and phase.lead == "hex-lead"
    assert {key: phase.key(key) for key in ("root", "integration_branch", "repo")} == {
        "root": "agt-phase-m",
        "integration_branch": "integrate/phase-m",
        "repo": "randlee/hexide",
    }


def test_close_only_hook_is_accepted(tmp_path):
    # Hexide needs to register its close hook without placeholder assign or start hooks.
    path = make_profile(tmp_path, hooks={"task.close": "hooks/close.py"})
    loaded = load_profile(path)
    assert isinstance(loaded, LoadedProfile)
    assert set(loaded.profile.hooks) == {Hook.TASK_CLOSE}


def test_template_set_and_phase_template_loading_contract(tmp_path):
    # Hexide needs the profile loader and phase loader to agree about its five fixed templates.
    fewer = dict(list(TEMPLATE_PATHS.items())[:-1])
    fewer_profile = make_profile(tmp_path / "fewer", templates=fewer)
    fewer_loaded = load_profile(fewer_profile)
    assert isinstance(fewer_loaded, LoadedProfile), repr(fewer_loaded)
    fewer_phase = make_phase(tmp_path / "fewer", fewer_profile)
    phase_refusal = PhaseFilesCli().load(str(fewer_phase), "hexide")
    assert isinstance(phase_refusal, Refusal) and phase_refusal.id == ErrorId.PHASE_UNREADABLE
    assert "Template.LAND_CLOSE" in repr(phase_refusal)

    outside = {**TEMPLATE_PATHS, "outside": "templates/outside.j2"}
    outside_profile = make_profile(tmp_path / "outside", templates=outside)
    profile_refusal = load_profile(outside_profile)
    assert isinstance(profile_refusal, Refusal) and profile_refusal.id == ErrorId.PROFILE_MISMATCH
    assert "unknown templates ['outside']" in repr(profile_refusal)
    outside_phase = make_phase(tmp_path / "outside", outside_profile)
    phase_refusal = PhaseFilesCli().load(str(outside_phase), "hexide")
    assert isinstance(phase_refusal, Refusal) and phase_refusal.id == ErrorId.PROFILE_MISMATCH
    assert "unknown templates ['outside']" in repr(phase_refusal)


def test_cron_sees_an_unlisted_stage_as_other(tmp_path):
    # Hexide needs an explicit observation for beads whose stage is review or another custom label.
    primary, profile_path = make_primary_and_profile(
        tmp_path,
        'from atm_bd_types import Report\n'
        'def decide(facts, params):\n'
        '    bead = facts.ready[0]\n'
        '    return [Report("stage", "cron", bead.id, bead.stage.as_str())]\n',
    )
    loaded = load_profile(profile_path)
    assert isinstance(loaded, LoadedProfile)
    cron = load_cron(loaded)
    assert cron is not None and not isinstance(cron, Refusal)
    phase = PhaseFilesCli().load(str(primary / ".atm-bd/phase-m.toml"), "hexide")
    assert not isinstance(phase, Refusal), repr(phase)
    bead = _bead("agt-m-review", helpers.Status.OPEN, Stage.parse("review"))
    facts = helpers.Collector([bead])("m", phase, helpers.ports(helpers.Runner()), 1, tmp_path / "state")
    [action] = cron.decide(facts, Params([]))
    assert isinstance(action, Report) and action.text == "other"


def test_cron_accepts_only_assign_report_notify_and_tick_refuses_other_values(tmp_path):
    # Hexide needs to know the exact action surface and refusal before implementing its cron.
    accepted_source = (
        "from atm_bd_types import Assign, AssignVars, Notify, Report\n"
        "def decide(facts, params):\n"
        "    return [Assign('assign:agt-x.dev', 'fast-x-agt', 'agt-x.dev', 'assign.xml', "
        "AssignVars('agt-x.dev', 'm', 'hexide')), Report('r', 'q', None, 'text'), Notify('hex-lead', ['r'])]\n"
    )
    root = tmp_path / "accepted"
    profile_path = make_profile(root, cron="cron.py")
    (profile_path.parent / "cron.py").write_text(accepted_source, encoding="utf-8")
    loaded = load_profile(profile_path)
    assert isinstance(loaded, LoadedProfile)
    cron = load_cron(loaded)
    assert cron is not None and not isinstance(cron, Refusal)
    actions = cron.decide(None, Params([]))
    assert [type(action) for action in actions] == [Assign, Report, Notify]

    primary, bad_profile = make_primary_and_profile(
        tmp_path / "rejected",
        'def decide(facts, params):\n    return ["not-an-action"]\n',
    )
    runner, collector = helpers.Runner(), helpers.Collector()
    result = tick(bad_profile, "m", primary, ports=helpers.ports(runner), now=1, collector=collector)
    assert isinstance(result, Refusal) and result.id == ErrorId.PROFILE_MISMATCH
    assert "not an Assign, Report or Notify" in repr(result)
    assert runner.calls == []


def test_tick_records_the_exact_command_for_one_ready_bead(tmp_path):
    # Hexide needs a deterministic command assertion before writing its cron assign action.
    cron_source = (
        "from atm_bd_types import Assign, AssignVars\n"
        "def decide(facts, params):\n"
        "    bead = facts.ready[0]\n"
        "    return [Assign('assign:' + bead.id, 'fast-types-agt', bead.id, 'templates/refuse.md.j2', "
        "AssignVars(bead.id, facts.phase, 'hexide'))]\n"
    )
    primary, profile_path = make_primary_and_profile(tmp_path, cron_source)
    runner = helpers.Runner()
    bead = helpers.dev_bead("agt-types-dev")
    collector = helpers.Collector([bead])
    result = tick(profile_path, "m", primary, ports=helpers.ports(runner), now=1, collector=collector)
    assert not isinstance(result, Refusal), repr(result)
    assert collector.calls == 1 and len(runner.calls) == 1
    argv, stdin = runner.calls[0]
    assert argv == [
        "env", "ATM_IDENTITY=hex-lead", "atm", "task", "assign", "fast-types-agt", "--as", "hex-lead",
        "--task-id", "agt-types-dev", "--template",
        str((primary / ".claude/skills/hexide-swarm/templates/refuse.md.j2").resolve()), "--vars", "-",
    ]
    assert stdin == '{"task_id": "agt-types-dev", "phase": "m", "profile": "hexide"}'
