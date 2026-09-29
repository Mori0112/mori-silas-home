"""Reuse the existing real-process failure harness with the Memory owners."""
import asyncio
import json
from pathlib import Path
import sys

from app.whole_mind.memory_runtime import ControlledMemoryAdapter, MemoryCoordinator, MemoryComposition
from app.whole_mind.scene_runtime import SceneComposition
from tests.test_memory_core import output
from tests import subjective_process_support as harness


def composition(**kwargs):
    return SceneComposition(memory=MemoryComposition(lambda c,s,o,t:True,enabled=True),**kwargs)


if __name__=='__main__':
    harness.ControlledSubjectiveAdapter = ControlledMemoryAdapter
    harness.SubjectiveCoordinator = MemoryCoordinator
    harness.SceneComposition = composition
    harness.output = output
    asyncio.run(harness.run(Path(sys.argv[1]),sys.argv[2],json.loads(sys.argv[3])))
