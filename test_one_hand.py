"""A standalone timing example for pcKbBrl #42. Python 3.13, standard library only.

Save next to the addon's readme.md and run python -I -B test_one_hand.py
in a source checkout you trust. This loads the local plugin with stand-ins
for NVDA services. No real keyboard, speech, translation or sleeping.
"""

import runpy
import sys
import unittest
from collections import deque
from pathlib import Path
from types import SimpleNamespace as Stub
from unittest.mock import Mock, patch


class OneHandTest(unittest.TestCase):
	def setUp(self):
		self.clock = Clock()
		self.sent = []
		self.plugin = load_plugin(self.clock, self.record)
		self.addCleanup(self.plugin.terminate)
		self.plugin.enable()

	def record(self, gesture):
		if gesture is None:
			raise AttributeError("No active gesture")
		dots = tuple(i + 1 for i in range(8) if gesture.dots & (1 << i))
		self.sent.append((self.clock.now, dots))

	def tap(self, time_ms, letter):
		self.clock.advance_to(time_ms)
		self.plugin._keyDown(ord(letter), True)
		self.plugin._keyUp(ord(letter), False)

	def test_second_cell_gets_its_own_deadline(self):
		self.tap(0, "F")  # Dot 1 of the first cell.
		self.tap(500, "D")  # Dot 2. This also schedules a callback for 1500.
		self.tap(1200, "F")  # Dot 1 of the next cell.
		self.clock.advance_to(1500)
		self.assertEqual(self.sent, [(1000, (1, 2))], "The old callback sent an unfinished cell")
		self.tap(1700, "S")  # Dot 3 belongs with the second F.
		self.clock.advance_to(3000)
		self.assertEqual(self.sent, [(1000, (1, 2)), (2200, (1, 3))])

	def test_an_extra_dot_does_not_restart_the_clock(self):
		self.tap(0, "F")
		self.tap(900, "D")
		self.clock.advance_to(1000)
		self.assertEqual(self.sent, [(1000, (1, 2))])


class Clock:
	"""All calls here have the same delay, so they stay in time order."""

	def __init__(self):
		self.now = 0
		self.queue = deque()

	def call_later(self, delay, callback, *args):
		self.queue.append((self.now + delay, callback, args))

	def advance_to(self, target):
		while self.queue and self.queue[0][0] <= target:
			self.now, callback, args = self.queue.popleft()
			callback(*args)
		self.now = target


def load_plugin(clock, record):
	"""Use the real plugin's key handlers, dot mapping and timers' callbacks."""

	class Config(dict):
		spec = {}

	settings = dict(oneHandMode=True, timeout=1000, speakDot=False, confirmKeys="", cancelKeys="", nullKeys="")
	settings.update({f"dot{i}": "" for i in range(1, 9)})
	gesture = Stub(BrailleInputGesture=lambda: Stub(dots=0, space=False))
	manager = Stub(userGestureMap={}, executeGesture=record)
	addon = Stub(manifest={"summary": "pcKbBrl"})
	services = {
		"config": Stub(conf=Config(pcKbBrl=settings), post_configProfileSwitch=Mock()),
		"core": Stub(callLater=clock.call_later),
		"inputCore": Stub(manager=manager, decide_handleRawKey=Mock(), NoInputGestureAction=LookupError),
		"braille": Stub(input=Stub(gesture=gesture)),
		"braille.input": Stub(gesture=gesture),
		"globalPluginHandler": Stub(GlobalPlugin=object),
		"addonHandler": Stub(initTranslation=lambda: None, getCodeAddon=lambda: addon),
		"scriptHandler": Stub(script=lambda **kwargs: lambda func: func),
		"gui": Stub(NVDASettingsDialog=Stub(categoryClasses=[]), guiHelper=None, nvdaControls=None),
		"gui.settingsDialogs": Stub(SettingsPanel=object),
		"gui.message": Stub(MessageDialog=None),
		"logHandler": Stub(log=None),
		"globalCommands": Stub(SCRCAT_BRAILLE="Braille", SCRCAT_CONFIG="Config"),
	}
	for name in ("wx", "winUser", "ui", "speech", "keyboardHandler"):
		services[name] = Stub()
	path = Path(__file__).parent / "addon" / "globalPlugins" / "pcKbBrl.py"
	with patch.dict(sys.modules, services):
		plugin = runpy.run_path(str(path), init_globals={"_": str})["GlobalPlugin"]
	plugin.getKeyboardLanguage = staticmethod(lambda: 1033)
	return plugin()


if __name__ == "__main__":
	unittest.main(verbosity=2)
