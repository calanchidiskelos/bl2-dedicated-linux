import unittest
from compare_summary import summarize,between,simulation_clock


def row(seq,stage,count,**kw):
    return dict(seq=seq,t=seq,phase=stage,state={},dialog=dict(counts={'talk':count}),
                ai=dict(incomplete=False,deathtrap=kw))


class CompareSummaryTests(unittest.TestCase):
    def test_intervals_and_unknowns(self):
        r=summarize([dict(seq=0,dialog_hooks=['talk']),row(1,'baseline',12),
            row(2,'joining',14),row(3,'guest',14,pawns=1,controlled=1,known={'controlled':1}),
            row(4,'guest',17,pawns=1),row(5,'baseline',18)])['stages']
        self.assertEqual(r['baseline']['samples'],1)
        self.assertEqual(r['joining']['dialog']['increments'],{'talk':2})
        self.assertEqual(r['guest']['dialog']['increments'],{'talk':3})
        self.assertIsNone(r['guest']['dialog']['speech'])
        self.assertEqual(r['guest']['ai']['deathtrap']['measurements'],
                         {'controlled':{'known':1,'positive':1}})

    def test_ignore_teardown_and_later_session(self):
        r=summarize([dict(seq=0,dialog_hooks=['talk']),row(1,'baseline',1),
            row(2,'joining',3),row(3,'guest',8),row(4,'joining',9),
            row(5,'baseline',10),row(6,'guest',11)])['stages']
        self.assertEqual(r['joining']['dialog']['increments'],{'talk':2})
        self.assertEqual(r['guest']['dialog']['increments'],{'talk':5})
        self.assertEqual(r['guest']['samples'],1)

    def test_fail_closed_on_gap(self):
        with self.assertRaises(ValueError):summarize([dict(seq=0,dialog_hooks=[]),row(2,'guest',1)])
        self.assertIsNone(between(row(1,'baseline',12),row(2,'guest',2)))

    def test_world_clock_rejects_restarts_travel_and_missing_boundaries(self):
        for net in (1,2):
            def sample(wall,seconds,event='Tick'):
                return dict(net=net,local=net-1,world='Loader' if net==2 else 'Interlude_P',
                            level='Interlude_P' if net==2 else None,loading=0,
                            wall=wall,seconds=seconds,event=event)
            rows=[sample(100,50,'WillowGame.WillowCoopGameInfo:PostLogin'),
                  sample(141,80),sample(160,99,'begin/WillowGame.WillowCoopGameInfo:Logout')]
            result=simulation_clock(rows,net)
            self.assertEqual(result['session']['real_s'],60)
            self.assertEqual(result['session']['game_s'],49)
            self.assertEqual(result['after_40s']['ratio'],1)
            for other in (rows[:-1],rows*2,[rows[0],dict(rows[1],loading=1),rows[2]],
                          [rows[0],dict(rows[1],seconds=0),rows[2]]):
                self.assertIsNone(simulation_clock(other,net))
