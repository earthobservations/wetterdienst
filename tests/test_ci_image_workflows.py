# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the release path of the two image workflows (GH-4950, GH-4951, GH-4952).

A release has to move its tags after the image has been started and signed, and the jobs that build, sign, tag and
deploy hold different tokens. Nothing runs these workflows before a release, so the order, the permissions and the
digest that is signed and tagged are read from the files here, and the BuildKit pin that two files carry is held to
one value.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOWS = Path(__file__).parent.parent / ".github" / "workflows"

# the jobs of each workflow in the order a release runs them: build, merge, check, attest, tag, deploy
CHAINS = {
    "docker-publish.yml": ["build", "merge", "check", "attest", "tag", "deploy"],
    "docker-publish-app.yml": [
        "docker_app_build",
        "docker_app_merge",
        "docker_app_check",
        "docker_app_attest",
        "docker_app_tag",
        "docker_app_deploy",
    ],
}
BUILDKIT_PIN = re.compile(r'^  BUILDKIT_IMAGE: "(moby/buildkit:v\d+\.\d+\.\d+@sha256:[0-9a-f]{64})"$', re.MULTILINE)


def _jobs(name: str) -> dict[str, Any]:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf8"))["jobs"]


def _needs(job: dict[str, Any]) -> set[str]:
    needs = job.get("needs", [])
    return {needs} if isinstance(needs, str) else set(needs)


#: the jobs whose success a job of the app's chain asks for
_ASKED = {"docker_meta", *CHAINS["docker-publish-app.yml"]}


def _ordered_needs(job: dict[str, Any]) -> list[str]:
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else list(needs)


def _ancestors(jobs: dict[str, Any], name: str) -> set[str]:
    found: set[str] = set()
    todo = [name]
    while todo:
        for need in _needs(jobs[todo.pop()]):
            if need not in found:
                found.add(need)
                todo.append(need)
    return found


def _text(job: dict[str, Any]) -> str:
    return "\n".join(str(step) for step in job["steps"])


@pytest.mark.parametrize("workflow", CHAINS)
def test_a_tag_moves_after_the_image_is_started_and_signed(workflow: str) -> None:
    """The version tags and `latest` are moved by the one job that follows the attestation, which follows the check."""
    jobs = _jobs(workflow)
    build, merge, check, attest, tag, deploy = CHAINS[workflow]
    assert _needs(jobs[tag]) >= {merge, attest}
    assert {build, merge, check, attest} <= _ancestors(jobs, tag)
    assert {merge, check} <= _needs(jobs[attest])
    # Coolify pulls the new version: the hook comes after the tags
    assert {tag, attest, merge, check} <= _ancestors(jobs, deploy)


@pytest.mark.parametrize("workflow", CHAINS)
def test_no_tag_moves_before_the_tag_job(workflow: str) -> None:
    """`merge` pushes by `<image>@<digest>` alone, and no job before `tag` takes the tags of the release."""
    jobs = _jobs(workflow)
    build, merge, check, attest, _tag, _deploy = CHAINS[workflow]
    destinations = [d.strip("\"'") for d in re.findall(r"(?:-t|--tag)[ =]+(\S+)", _text(jobs[merge]))]
    assert destinations
    for destination in destinations:
        assert re.fullmatch(r"\$\{\w+\}@\$\{expected\}", destination), destination
    # the build job pushes by digest too: its `outputs` name no tag and the action is given none
    build_push = next(s for s in jobs[build]["steps"] if "build-push-action@" in s.get("uses", ""))
    assert "tags" not in build_push["with"]
    for name in (build, merge, check, attest):
        assert "outputs.tags" not in _text(jobs[name]), name
        assert ":latest" not in _text(jobs[name]), name
    # the tags are computed where they are moved (the `build` job only takes labels from the metadata action)
    for name in (merge, check, attest):
        assert "metadata-action" not in _text(jobs[name]), name


@pytest.mark.parametrize("workflow", CHAINS)
def test_the_digest_that_is_started_is_the_digest_that_is_signed_and_tagged(workflow: str) -> None:
    """One job output, the digest `merge` read back from the registry, is what `check`, `attest` and `tag` take."""
    jobs = _jobs(workflow)
    _build, merge, check, attest, tag, _deploy = CHAINS[workflow]
    digest = f"needs.{merge}.outputs.digest"
    assert jobs[merge]["outputs"]["digest"] == "${{ steps.manifest.outputs.digest }}"
    check_env = next(step["env"] for step in jobs[check]["steps"] if step.get("name") == "Start the image and check it")
    assert digest in check_env["IMAGE"]
    check_run = next(step["run"] for step in jobs[check]["steps"] if step.get("name") == "Start the image and check it")
    assert '"$IMAGE" "$ARCH"' in check_run
    sign = next(step["with"] for step in jobs[attest]["steps"] if "actions/attest@" in step.get("uses", ""))
    assert digest in sign["subject-digest"]
    tag_env = next(step["env"] for step in jobs[tag]["steps"] if step.get("name") == "Tag the signed manifest list")
    assert digest in tag_env["DIGEST"]


@pytest.mark.parametrize("workflow", CHAINS)
def test_the_jobs_of_a_release_hold_only_the_tokens_they_need(workflow: str) -> None:
    """Only `attest` signs, `build`, `merge` and `tag` push, and `deploy` holds the secrets and no token."""
    jobs = _jobs(workflow)
    build, merge, check, attest, tag, deploy = CHAINS[workflow]
    assert jobs[merge]["permissions"] == {"packages": "write"}
    assert jobs[check]["permissions"] == {"contents": "read", "packages": "read"}
    assert jobs[attest]["permissions"] == {"attestations": "write", "id-token": "write", "packages": "write"}
    assert jobs[tag]["permissions"] == {"packages": "write"}
    # the job that runs the project's Dockerfile pushes its digest and signs nothing
    assert set(jobs[build]["permissions"].items()) <= {("contents", "read"), ("packages", "write")}
    assert jobs[build]["permissions"].get("packages") == "write"
    # the workflow's `permissions: {}` gives the deploy job no token at all, and it holds the secrets
    assert "permissions" not in jobs[deploy]
    assert jobs[deploy]["environment"] == "production"
    # nothing but the attestation job can sign
    for name, job in jobs.items():
        if name != attest:
            assert not {"id-token", "attestations"} & set(job.get("permissions", {})), name


@pytest.mark.parametrize("workflow", CHAINS)
def test_every_job_of_a_release_runs_on_a_tag_push_only(workflow: str) -> None:
    """A manual run never publishes: the condition is on every job of the chain, not only on the first."""
    jobs = _jobs(workflow)
    for name in CHAINS[workflow]:
        # exactly this condition: an `|| dispatch` or an `always()` would let a manual run or a failed check through
        if workflow == "docker-publish-app.yml":
            # `docs_outputs` is before the chain and may fail, which `success()` would pass on down to every job
            # (GH-5178): each job asks for the success of every job it takes from
            results = [f"needs.{need}.result == 'success'" for need in _ordered_needs(jobs[name]) if need in _ASKED]
            expected = " && ".join(["!cancelled()", "github.event_name == 'push'", *results])
        else:
            expected = "github.event_name == 'push'"
        assert jobs[name]["if"] == f"${{{{ {expected} }}}}", name
        assert "continue-on-error" not in jobs[name], name


def test_the_recording_of_the_outputs_holds_nothing_a_release_needs_and_cannot_stop_it() -> None:
    """The job that runs the documentation's code reads and no more, and no job asks how it went (GH-5178)."""
    jobs = _jobs("docker-publish-app.yml")
    record = jobs["docs_outputs"]
    assert record["permissions"] == {"contents": "read"}
    assert "environment" not in record
    assert "secrets." not in str(record)
    assert all(step.get("continue-on-error") is True and step["timeout-minutes"] for step in record["steps"])
    assert sum(step["timeout-minutes"] for step in record["steps"]) < record["timeout-minutes"]
    uv = next(step["with"] for step in record["steps"] if "setup-uv@" in step.get("uses", ""))
    assert uv["enable-cache"] is False
    assert [name for name, job in jobs.items() if "docs_outputs" in _needs(job)] == ["docker_app_build"]
    assert not [name for name, job in jobs.items() if "needs.docs_outputs" in str(job)]
    download = next(step for step in jobs["docker_app_build"]["steps"] if "download-artifact@" in step.get("uses", ""))
    assert download["continue-on-error"] is True
    assert download["timeout-minutes"]


@pytest.mark.parametrize("workflow", CHAINS)
def test_the_check_job_starts_the_image_of_each_platform_on_its_own_runner(workflow: str) -> None:
    """The arm64 image, the one production runs, is started on an arm64 runner, not under emulation."""
    check = _jobs(workflow)[CHAINS[workflow][2]]
    legs = check["strategy"]["matrix"]["include"]
    runners = {leg["arch"]: leg.get("runner", leg.get("runs-on")) for leg in legs}
    assert runners == {"amd64": "ubuntu-latest", "arm64": "ubuntu-24.04-arm"}


def test_both_workflows_pin_the_same_buildkit_image_and_every_builder_takes_it() -> None:
    """The two copies of the BuildKit pin agree, because nothing updates them but a hand."""
    pins = set()
    for workflow in CHAINS:
        text = (WORKFLOWS / workflow).read_text(encoding="utf8")
        found = BUILDKIT_PIN.findall(text)
        assert len(found) == 1, workflow
        pins.add(found[0])
        # every `setup-buildx-action` step of the file starts its builder from the pin
        assert text.count("docker/setup-buildx-action@") == text.count("driver-opts: image=${{ env.BUILDKIT_IMAGE }}")
    assert len(pins) == 1, pins
