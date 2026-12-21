# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the two image workflows (GH-4952).

Nothing runs these workflows before a release, so what a release depends on is read from the files here.
"""

import re
from pathlib import Path

WORKFLOWS = Path(__file__).parent.parent / ".github" / "workflows"
WORKFLOW_FILES = ("docker-publish.yml", "docker-publish-app.yml")
BUILDKIT_PIN = re.compile(r'^  BUILDKIT_IMAGE: "(moby/buildkit:v\d+\.\d+\.\d+@sha256:[0-9a-f]{64})"$', re.MULTILINE)


def test_both_workflows_pin_the_same_buildkit_image_and_every_builder_takes_it() -> None:
    """The two copies of the BuildKit pin agree, because nothing updates them but a hand."""
    pins = set()
    for workflow in WORKFLOW_FILES:
        text = (WORKFLOWS / workflow).read_text(encoding="utf8")
        found = BUILDKIT_PIN.findall(text)
        assert len(found) == 1, workflow
        pins.add(found[0])
        # every `setup-buildx-action` step of the file starts its builder from the pin
        assert text.count("docker/setup-buildx-action@") == text.count("driver-opts: image=${{ env.BUILDKIT_IMAGE }}")
    assert len(pins) == 1, pins
