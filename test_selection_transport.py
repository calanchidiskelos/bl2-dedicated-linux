"""Synthetic, in-memory tests. No running game, network or save files."""
import unittest
import steam_session as session
import test_reconnect_evidence as fixtures
from reconnect_evidence import _SAVE_EVENTS,roundtrip_timeline
from test_guest_travel_evidence import tick,step,AIR,DUST


def build(legs):
    base=fixtures.ReconnectEvidence()
    base.setUp()
    travel,worlds=base.roundtrip()
    travel.insert(0,dict(event='registered',leg=1,lab_resume=True,selection_recovery=True))
    worlds.insert(len(base.start),tick(3,DUST,40,players=0,identities=0,event='begin/Engine.GameInfo:PreLogin'))
    for leg,target,at in [(1,AIR,16),(2,DUST,116)]:
        i=next(i for i,row in enumerate(travel) if row['event']=='reopen' and row['leg']==leg)
        travel[i-1]['destination']=session.TRIP_MAPS[leg]
        travel.insert(i,dict(step('cleanup_requested',leg,target,at-.1),local=0,players=0))
        if leg not in legs:continue
        travel[i+2:i+2]=[
            dict(step('leaving',leg,target,at+.31),method='Logout'),
            dict(step('selection_reload',leg,target,at+.4),local=0,players=0),
            dict(step('selection_fresh',leg,target,at+.5),game_state=0,gri_state=0),
            dict(step('selection_restored',leg,target,at+.6),game_state=2,gri_state=2,verified=True),
            dict(step('manual_ready',leg,target,at+.7),local=0,players=0,game_state=2,gri_state=2,
                 verified=True,lan=True,selection_verified=True,missions=287,stations=73,
                 admission=leg+2+int(leg==2 and 1 in legs),level=50,open_slots=1)]
        i=next(i for i,row in enumerate(worlds) if row.get('wall',0)>at)
        worlds[i:i]=[
            tick(at+.1,target,5,event='begin/Engine.GameInfo:PreLogin',players=0),
            *fixtures.login(at+.2,target,6),
            tick(at+.32,target,8,event='WillowGame.WillowCoopGameInfo:Logout',players=0),
            tick(at+.55,target,1,players=0,identities=0)]
    startup=[]
    for i in range(1,4+len(legs)):
        startup.append(dict(guest_boundary='prelogin',t=i*100))
        startup.extend(dict(save_first=k,admission=i,t=i*100+j,since_prelogin=j)
                       for j,k in enumerate(_SAVE_EVENTS,1))
    traffic=dict(reopens=[(4,4),(40,40)],to_game=80,from_game=80,
                 manual=[('manual_'+evt,n) for n in legs for evt in ('search','answer')],
                 answered={n:(n*25,n*25) for n in legs})
    return travel,worlds,startup,traffic


class SelectionTransport(unittest.TestCase):
    def test_isolated_reset_each_way_or_both(self):
        for legs in ([1],[2],[1,2]):
            rows,ws,st,traffic=build(legs)
            self.assertTrue(session.selection_recovered(rows,ws,st,traffic))
            self.assertFalse(roundtrip_timeline(rows,ws)['sustained'])
            path=[DUST]+[world for n,world in [(1,AIR),(2,DUST)] for _ in range(1+(n in legs))]
            self.assertTrue(session.selection_path(['loader']+path,rows))
            for bad in ([DUST,AIR,DUST],path+[DUST],path[:-1],path[:2]+['loader']+path[2:]):
                self.assertFalse(session.selection_path(bad,rows))
        self.assertFalse(session.selection_recovered(*build([])))

    def test_marker_authorization_once_in_order(self):
        rows,*_=build([1,2])
        for leg,state in [(1,'reopen'),(2,'reopen2')]:
            i=next(i for i,r in enumerate(rows) if r['event']=='manual_ready' and r['leg']==leg)
            saved=rows[:i+1]
            def permit(history):return session.permit_search(history,state,selection=True)
            self.assertEqual(permit(saved),leg)
            self.assertFalse(session.permit_search(saved,state))
            self.assertFalse(permit(rows))
            for j in range(i-4,i+1):
                self.assertFalse(permit(saved[:j]+saved[j+1:]))
                self.assertFalse(permit(saved[:j]+[saved[j]]+saved[j:]))
            for changes in (dict(game_state=4),dict(gri_state=4),dict(selection_verified=False),
                            dict(local=1),dict(players=1),dict(open_slots=True),dict(verified=False),
                            dict(admission=2),dict(level=1),dict(world='unexpected')):
                self.assertFalse(permit(saved[:-1]+[dict(saved[-1],**changes)]))

    def test_incomplete_or_stale_evidence_rejected(self):
        rows,ws,st,traffic=build([2])
        verify=session.selection_recovered
        for partial in (rows[:-1],rows+[rows[-1]],rows+[dict(event='failed',leg=2)]):
            self.assertFalse(verify(partial,ws,st,traffic))
        self.assertFalse(verify(rows,ws[:-5],st,traffic))
        self.assertFalse(verify(rows,ws,st[:-1],traffic))
        self.assertFalse(verify(rows,ws,st,dict(traffic,manual=[])))
        self.assertFalse(verify(rows,ws,st,dict(traffic,answered={2:(40,40)})))
