import unittest
from universe import plan, roster

class Rotation(unittest.TestCase):
    def test_seed_size(self):self.assertEqual(len(roster()),565)
    def test_all_names_keep_a_turn(self):
        names=[f"{i:04}.IS" for i in range(565)]; scanned=set();cursor=0
        for _ in range(36):
            batch,cursor=plan(names,cursor,{names[-1]:{"median_tl":100_000}},[names[-2]], [names[-3]])
            self.assertEqual(len(batch),24);self.assertEqual(len(set(batch)),24)
            scanned.update(batch)
        self.assertEqual(scanned,set(names))
    def test_priority_and_pending_are_separate_from_sweep(self):
        names=[f"{i:04}.IS" for i in range(30)]
        pick,cursor=plan(names,0,{names[29]:{"median_tl":100_000},"OUT.IS":{"median_tl":90_000}},
                         [names[28]], [names[27]])
        self.assertEqual(pick[:16],names[:16])
        self.assertEqual(pick[16:19],[names[28],names[27],names[29]])
        self.assertNotIn("OUT.IS",pick);self.assertEqual(cursor,16)
