"""python3 tools/sim/test_wake_replay.py (ROS·서버 불필요)"""
import json
import unittest
from pathlib import Path

from wake_replay import replay


class WakeReplayTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((Path(__file__).parent / 'wake_demo.json').read_text())

    def run_with(self, **kw):
        return replay(dict(self.data, **kw))

    def test_delay(self):
        r = self.run_with()
        self.assertEqual((r['mean'], r['std_min']), ('06:32', 9.58))
        self.assertEqual([f['state'] for f in r['frames']], ['waiting'] * 4 + ['delayed'])
        self.assertTrue(r['dispatch'])

    def test_normal(self):
        r = self.run_with(today_first_activity='06:35')
        self.assertEqual(r['frames'][-1]['state'], 'awake')
        self.assertFalse(r['dispatch'])

    def test_personalized(self):
        self.assertFalse(self.run_with(first_activity=['08:30'] * 14)['dispatch'])
        self.assertFalse(self.run_with(first_activity=['06:30'] * 14, timeline=['07:30'])['dispatch'])
        self.assertFalse(self.run_with(first_activity=['05:30', '07:30'] * 7)['dispatch'])

    def test_invalid(self):
        for bad in [dict(first_activity=[]), dict(timeline=['08:00', '07:00']), dict(today_first_activity='25:10')]:
            with self.assertRaises(ValueError):
                self.run_with(**bad)


if __name__ == '__main__':
    unittest.main()
