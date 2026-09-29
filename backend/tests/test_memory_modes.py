"""Same W4 barriers, now through the installed Memory capability and owner."""
from unittest.mock import patch

from app.whole_mind.memory_runtime import ControlledMemoryAdapter, MemoryComposition
from app.whole_mind.scene_runtime import SceneComposition
from tests import test_composition_modes as modes
from tests import test_scene_dispatch as scene_fixture
from tests.test_memory_core import output


class MemoryModeTests(modes.CompositionModeTests):
    def app(self, **kwargs):
        kwargs['scene'] = SceneComposition(enabled=True,
            memory=MemoryComposition(lambda c,s,o,t:True,enabled=True))
        return scene_fixture.SceneDispatchTests.app(self,**kwargs)

    async def stopped_return(self, *args, **kwargs):
        class MemoryAdapter(ControlledMemoryAdapter):
            def __init__(self):
                super().__init__(output())
        with patch.object(modes,'ControlledFixedAdapter',MemoryAdapter):
            await super().stopped_return(*args,**kwargs)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_memory_versions').fetchone()[0],0)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM mind_subjective_commits').fetchone()[0],0)
