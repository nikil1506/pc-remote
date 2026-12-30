"""Plainly worded commands must work without the language model. Run: python -m unittest -v"""
import unittest

import voice

COMMANDS = {
    "lock": ["Lock the PC.", "Lock my computer", "Lock it", "Lock up the PC", "Can you lock my PC?"],
    "shutdown": ["Turn off the PC.", "Turn the PC off", "Turn the computer off.", "Shut down the PC",
                 "Shut the computer down", "Power off", "Please switch off my computer now"],
    "restart": ["Restart the PC", "Reboot my computer", "Could you restart the computer please"],
    "monitors": ["Monitor mode", "Turn off the TV", "Turn the TV off"],
    "tv": ["TV mode", "Switch to TV"],
    "cancel": ["Cancel."],
}


class Keywords(unittest.TestCase):
    def test_plain_commands(self):
        for action, phrases in COMMANDS.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertEqual(voice.by_keywords(phrase), action)

    def test_other_sentences_are_not_commands(self):
        for phrase in ["Turn off the lights", "Do not shut down the PC", "Don't lock it",
                       "Turn the computer down", "What time is it", "Look at the PC"]:
            with self.subTest(phrase=phrase):
                self.assertIsNone(voice.by_keywords(phrase))


if __name__ == "__main__":
    unittest.main()
