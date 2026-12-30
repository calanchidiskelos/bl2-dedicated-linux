"""Offline evidence checks using synthetic log lines and game observations."""
import unittest

from evidence import assess, content_enumerated, exit_status, lan_ready, menu_observed, campaign_ready, route_ready


class EmptyRouteReadiness(unittest.TestCase):
    def setUp(self):
        maps = ('Interlude_P', 'SanctuaryAir_P', 'Interlude_P')
        self.steps = [dict(route_leg=name.lower(), verified=True, local=0, players=0,
                           missions=287, stations=73) for name in maps] + [dict(route_done=True)]
        self.records = [dict(world=name, event='Engine.GameInfo:Timer', seconds=t,
                             game='WillowCoopGameInfo', level=None, net=1, local=0,
                             players=0, limit=1, identities=0, loading=0, streaming=7)
                        for name in maps for t in (2, 4)]

    def test_requires_steps_and_independent_world_clocks(self):
        self.assertTrue(route_ready(self.steps, self.records))
        for i in range(len(self.steps)):
            self.assertFalse(route_ready(self.steps[:i] + self.steps[i+1:], self.records))
        for i in range(len(self.records)):
            self.assertFalse(route_ready(self.steps, self.records[:i] + self.records[i+1:]))
        for bad in (None, {}, [None], [dict(error='aborted')]):
            self.assertFalse(route_ready(bad, self.records))
            self.assertFalse(route_ready(self.steps, bad))

    def test_transition_worlds_are_not_destinations(self):
        transit = dict(self.records[0], world='Loader', streaming=0)
        start = [dict(event='init'), dict(transit, world='MenuMap', identities=None),
                 dict(event='server_travel_requested'), dict(event='server_travel_returned'), transit]
        rows = start + self.records[:2] + [dict(transit, world='ExampleEntry')] + self.records[2:]
        self.assertTrue(route_ready(self.steps, rows))
        self.assertFalse(route_ready(self.steps, rows + [transit]))
        self.assertFalse(route_ready(self.steps, [dict(transit, players=1)] + rows))
        self.assertFalse(route_ready(self.steps, self.records[:1] + [transit] + self.records[1:]))

    def test_no_incomplete_or_reused_leg_evidence(self):
        bad = dict(route_leg='interlude_p', verified=1, players=1, local=False, missions=286, stations=72)
        for key, value in bad.items():
            steps = self.steps.copy()
            steps[1] = dict(steps[1], **{key: value})
            self.assertFalse(route_ready(steps, self.records))
        for extra in (dict(error='lost_map'), self.steps[0], self.steps[-1]):
            self.assertFalse(route_ready([extra] + self.steps, self.records))
            self.assertFalse(route_ready(self.steps + [extra], self.records))
        self.assertFalse(route_ready(self.steps[:-1] + [dict(route_done=1)], self.records))

    def test_reject_stale_clock_or_guest_in_any_leg(self):
        bad = dict(game='Other', world='MenuMap', net=2, identities=1, local=1, players=True,
                   limit=2, level='Loader', loading=1, streaming=0, event='Engine.GameInfo:Login')
        for i in (1, 3, 5):
            for key, value in list(bad.items()) + [('seconds', s) for s in (2, 1, None, float('nan'), float('inf'))]:
                rows = self.records.copy()
                rows[i] = dict(rows[i], **{key: value})
                self.assertFalse(route_ready(self.steps, rows))


class CampaignReadiness(unittest.TestCase):
    def setUp(self):
        self.world=dict(world='Glacial_P',game='WillowCoopGameInfo',net=1,local=0,limit=1,players=0,
                        identities=0,loading=0,streaming=7)
        self.content=dict(world='glacial_p',local=0,net=1,InstalledContent=36,RejectedContent=0,
                          NamedDLCCompatibilityBundles=21,ContentPackages=21,bDlcEnumOutstanding=False,
                          bDlcOfferEnumInstallPending=False)
        state=dict(world='glacial_p',local=0,players=0,net=1,
                   live=dict(has_compatibility=True,needs_pack=False,playback=2),
                   campaign={'WillowGame.WillowGameReplicationInfo':dict(OverpowerLevelModifier=0)})
        data=dict(journal_matches=True,mode=2,statuses=16,sets=16,progress=16,resolved=16)
        self.rows=[state,dict(data,bootstrap='readback',t=50),dict(data,bootstrap='retained',t=62)]
        for cls in ('WillowGame.WillowPlayerPawn','WillowGame.WillowPlayerController'):
            self.rows.append(dict(objects=cls,bootstrap='retained',count=0))

    def ready(self):
        return campaign_ready([self.world],[self.content],self.rows,16)

    def test_require_complete_evidence(self):
        self.assertTrue(self.ready())
        for i in range(len(self.rows)):
            self.assertFalse(campaign_ready([self.world],[self.content],self.rows[:i]+self.rows[i+1:],16))
        for count in (None,0,15,17,False):
            self.assertFalse(campaign_ready([self.world],[self.content],self.rows,count))

    def test_reject_occupied_or_wrong_map(self):
        for k,v in dict(local=1,net=0,players=1,limit=2,identities=1,world='menumap',loading=1,streaming=0).items():
            self.assertFalse(campaign_ready([self.world,dict(self.world,**{k:v})],[self.content],self.rows,16))
        self.rows[-1]['count']=1
        self.assertFalse(self.ready())

    def test_completed_reference_requires_subsets_and_no_selection(self):
        from unittest.mock import patch
        self.world['world']='Interlude_P'
        self.content['world']=self.rows[0]['world']='interlude_p'
        def verify(complete=True):
            return campaign_ready([self.world],[self.content],self.rows,287,'Interlude_P',complete=complete)
        for r in self.rows[1:3]:
            r.update(complete=True,statuses=287,progress=287,sets=287,resolved=287,subsets=287,
                     mismatches=[],selected=False,selected_field=False,no_active=True)
        self.assertTrue(verify())
        self.assertFalse(verify(False))
        for r in self.rows[1:3]:
            for key,wrong in dict(statuses=286,subsets=286,mismatches=[[3]],complete=False,
                                  selected=True,selected_field=True,no_active=False).items():
                with patch.dict(r,{key:wrong}):self.assertFalse(verify())

    def test_interlude_requires_matching_world_content_and_observer(self):
        def check():
            return campaign_ready([self.world],[self.content],self.rows,16,'Interlude_P')
        self.assertFalse(check())
        self.world['world']='Interlude_P'
        self.assertFalse(check())
        self.content['world']='interlude_p'
        self.assertFalse(check())
        self.rows[0]['world']='interlude_p'
        self.assertTrue(check())
        self.assertFalse(self.ready())
        self.assertFalse(campaign_ready([self.world],[self.content],self.rows,16,'Unknown_P'))
        self.world['local']=1
        self.assertFalse(check())

    def test_reject_partial_or_pending_install(self):
        for k,v in dict(InstalledContent=2,RejectedContent=1,ContentPackages=20,NamedDLCCompatibilityBundles=20,
                        bDlcOfferEnumInstallPending=True,bDlcEnumOutstanding=True).items():
            self.assertFalse(campaign_ready([self.world],[self.content,dict(self.content,**{k:v})],self.rows,16))
        self.rows[0]['live']['needs_pack']=True
        self.assertFalse(self.ready())

    def test_loader_requires_independent_committed_interlude_evidence(self):
        for row in (self.world,self.content,self.rows[0]):
            row.update(world='LoAdEr',level='InTerLude_P')
        def check(target='Interlude_P',enabled=True):
            return campaign_ready([self.world],[self.content],self.rows,16,target,via_loader=enabled)
        self.assertTrue(check())
        self.assertFalse(check(enabled=False))
        self.assertFalse(check(enabled='True'))
        for row in (self.world,self.content,self.rows[0]):
            for key,invalid in [('world','Interlude_P'),('world','other'),('level',None),('level','Glacial_P')]:
                original=row[key]
                row[key]=invalid
                self.assertFalse(check())
                del row[key]
                self.assertFalse(check())
                row[key]=original
        for key,invalid in [('loading',1),('streaming',0),('streaming',True),('local',1),('players',1)]:
            original=self.world[key]
            self.world[key]=invalid
            self.assertFalse(check())
            self.world[key]=original
        for row in (self.world,self.content,self.rows[0]):row['level']='Glacial_P'
        self.assertFalse(check('Glacial_P'))

    def test_reject_partial_or_premature_readback(self):
        for key,value in dict(sets=15,progress=0,mode=1,journal_matches=False,t=53).items():
            rows=self.rows.copy()
            rows[2]=dict(rows[2],**{key:value})
            self.assertFalse(campaign_ready([self.world],[self.content],rows,16))
        self.rows[0]['live']['playback']=0
        self.assertFalse(self.ready())


class DiscoveryEvidence(unittest.TestCase):
    def setUp(self):
        self.row=dict(status='active',lan_state=1,lan_port=14001,settings_type='WillowOnlineGameSettings',
                      flags=dict(bIsLanMatch=1,bIsDedicated=1,bShouldAdvertise=1,bAllowJoinInProgress=1,
                      NumPublicConnections=1, NumPrivateConnections=0, NumOpenPublicConnections=1))

    def test_live_session(self):
        self.assertTrue(lan_ready([self.row],3.1))
        for seconds in (0,2.9,float('nan')):
            self.assertFalse(lan_ready([self.row],seconds))
        for invalid in (None,{},dict(action='returned',accepted=True),dict(self.row,lan_state=0),
                        dict(self.row,lan_port=7777),dict(self.row,settings_type=None)):
            self.assertFalse(lan_ready([self.row,invalid],4))
        for k in self.row['flags']:
            self.assertFalse(lan_ready([dict(self.row,flags=dict(self.row['flags'],**{k:2}))],4))

    def test_missing_beacon_never_counts_as_success(self):
        self.assertEqual(exit_status(dict(dedicated=True,lan_ready=False,one_peer=False),True),6)
        self.assertEqual(exit_status(dict(dedicated=True,lan_ready=True,one_peer=False),True),5)

    def test_require_complete_enumeration_with_active_session(self):
        manager={'bDlcEnumOutstanding':False}
        bundles={'count':21}
        row=dict(status='active',content=dict(
            WillowDownloadableContentManager=dict(fields=manager),
            DownloadableContentEnumerator=dict(fields=dict(NamedDLCCompatibilityBundles=bundles))))
        self.assertTrue(content_enumerated([row, self.row]))
        for invalid in [[],[None],[dict(content=None)],[self.row],
                        [row,dict(row,status='absent')],[row,dict(content={})]]:
            self.assertFalse(content_enumerated(invalid))
        for count in (0,20,22):
            bundles['count']=count
            self.assertFalse(content_enumerated([row]))
        bundles['count']=21
        manager['bDlcEnumOutstanding']=True
        self.assertFalse(content_enumerated([row]))


MENU = "[0008.31] Log: Bringing World menumap.TheWorld up for play (30)\n"
MAP = "[0020.02] Log: Bringing World Interlude_P.TheWorld up for play (30)\n"
LOGIN = "WillowGame.WillowCoopGameInfo:PostLogin"


class MenuEvidence(unittest.TestCase):
    def setUp(self):
        self.first = dict(event='Engine.PlayerController:PlayerTick', world='MenuMap',
                          level=None, wall=12.0, seconds=0, net=0, local=1, loading=0)
        self.last = dict(self.first, wall=13.0, level='menumap', event='Engine.GameInfo:Timer')
        self.rows = [self.first, self.last]

    def test_title_can_pause_game_clock(self):
        prelude = [dict(event='init'), dict(event='registration_error'), dict(event='ready'),
                   dict(self.first, wall=11.0, local=0)]
        self.assertTrue(menu_observed(MENU, prelude + self.rows))

    def test_no_server_or_transition(self):
        for log in ('', MAP, MAP + MENU, MENU + MAP, MENU + MENU,
                    'Log: Command line: server Interlude_P\n' + MENU,
                    'Log: Command line: -NoLauncher -server\n' + MENU,
                    MENU + 'Log: ServerTravel\n'):
            self.assertFalse(menu_observed(log, self.rows))
        for row in (dict(event='server_travel_requested'), dict(self.first, net=1),
                    dict(self.first, net=2), dict(self.first, net=3)):
            self.assertFalse(menu_observed(MENU, [row] + self.rows))

    def test_crash_overrides_menu(self):
        for error in ('appShutdownAfterError', 'Fatal error!', 'Critical: failure',
                      'Assertion failed', 'Unhandled exception'):
            self.assertFalse(menu_observed(MENU + error, self.rows))

    def test_invalid_or_short_clock(self):
        for wall in (None, False, '15', float('nan'), float('inf'), -1, 11, 12, 12.99):
            self.assertFalse(menu_observed(MENU, [self.first, dict(self.last, wall=wall)]))

    def test_only_final_continuous_segment_counts(self):
        for change in (dict(local=0), dict(local=2), dict(local=True), dict(net=False),
                       dict(loading=1), dict(world='Loader'), dict(level='Interlude_P')):
            interrupted = dict(self.first, wall=12.5, **change)
            self.assertFalse(menu_observed(MENU, [self.first, interrupted, self.last]))
            self.assertFalse(menu_observed(MENU, self.rows + [dict(interrupted, wall=14)]))

    def test_no_spurious_observations(self):
        for rows in ([], [self.first], [None], [self.first, dict(event='ready')],
                     [dict(r, event='Engine.GameInfo:InitGame') for r in self.rows]):
            self.assertFalse(menu_observed(MENU, rows))


def sample(seconds, **updates):
    row = dict(net=1, local=0, players=0, level="Interlude_P", world="Interlude_P",
               game="WillowCoopGameInfo", seconds=seconds, limit=1,
               event="Engine.GameInfo:Timer")
    row.update(updates)
    return row


def idle():
    return [sample(1.5), sample(13.5)]


def connected():
    return idle() + [sample(15.0, players=1, event=LOGIN), sample(16.0, players=1)]


class EvidenceTests(unittest.TestCase):
    def check_result(self, log, rows, udp_seconds, world, dedicated, one_peer):
        result = assess(log, rows, udp_seconds)
        self.assertEqual(result["world"], world)
        self.assertIs(result["dedicated"], dedicated)
        self.assertIs(result["one_peer"], one_peer)

    def test_idle_dedicated_at_udp_threshold(self):
        self.check_result(MENU + MAP, idle(), 10.0, "interlude_p", True, False)

    def test_guest_required_prelogin_without_error_is_not_an_entry(self):
        rows = idle() + [sample(16.0, event='Engine.GameInfo:PreLogin', prelogin_error=False)]
        result = assess(MAP, rows, 130)
        self.assertEqual(exit_status(result, True), 5)
        self.assertEqual(exit_status(result, False), 0)
        self.assertEqual(exit_status(assess(MENU, rows, 130), True), 3)
        self.assertEqual(exit_status(assess(MAP, connected(), 130), True), 0)

    def test_one_peer_after_empty_server_and_postlogin(self):
        self.check_result(MAP, connected(), 20.0, "interlude_p", True, True)

    def test_menu_is_last_playable_world(self):
        self.check_result(MAP + MENU, connected(), 20.0, "menumap", False, False)

    def test_launch_arguments_and_load_request_are_not_world_start(self):
        request = ("[0000.05] Log: Command line: server Interlude_P?dedicated=true\n"
                   "[0000.10] Log: LoadMap: Interlude_P\n")
        for log in ("", request):
            with self.subTest(log=log):
                self.check_result(log, connected(), 20.0, None, False, False)

    def test_short_lived_socket_cannot_confirm_either_claim(self):
        for duration in (0, 9.99):
            with self.subTest(duration=duration):
                self.check_result(MAP, connected(), duration, "interlude_p", False, False)

    def test_no_live_progress(self):
        for times in ((), (3.0,), (3.0, 3.0), (3.0, 1.0)):
            with self.subTest(times=times):
                self.check_result(MAP, [sample(t) for t in times], 20.0,
                                  "interlude_p", False, False)

    def test_incompatible_game_observations(self):
        for changes in ({"net": 0}, {"net": 2}, {"net": 3}, {"local": 1},
                        {"limit": 4}, {"level": "MenuMap"}, {"world": "MenuMap"}):
            with self.subTest(changes=changes):
                rows = [dict(row, **changes) for row in connected()]
                self.check_result(MAP, rows, 20.0, "interlude_p", False, False)

    def test_only_one_matching_observation(self):
        rows = [sample(1.5, net=2), sample(13.5)]
        self.check_result(MAP, rows, 20.0, "interlude_p", False, False)

    def test_never_observed_empty(self):
        rows = [sample(1.5, players=1, event=LOGIN), sample(13.5, players=1)]
        self.check_result(MAP, rows, 20.0, "interlude_p", False, False)

    def test_player_count_alone_does_not_confirm_peer(self):
        rows = idle() + [sample(15.0, players=1), sample(16.0, players=1)]
        self.check_result(MAP, rows, 20.0, "interlude_p", True, False)

    def test_postlogin_without_player_is_not_a_peer(self):
        rows = idle() + [sample(15.0, event=LOGIN)]
        self.check_result(MAP, rows, 20.0, "interlude_p", True, False)

    def test_postlogin_before_empty_state_is_not_a_join(self):
        rows = [sample(0.5, players=1, event=LOGIN)] + idle()
        self.check_result(MAP, rows, 20.0, "interlude_p", True, False)


LOADER = "[0025.12] Log: Bringing World Loader.TheWorld up for play (30)\n"
SHUTDOWN = "[0045.12] Log: appShutdownAfterError\n"


def loader_rows(rows, level="Glacial_P"):
    return [dict(row, world="Loader", level=level) for row in rows]


class LoaderEvidenceTests(unittest.TestCase):
    def check_flags(self, rows, dedicated, one_peer, *, log=LOADER, target="Glacial_P"):
        result = assess(log, rows, 20.0, target=target)
        self.assertIs(result["dedicated"], dedicated)
        self.assertIs(result["one_peer"], one_peer)

    def test_committed_target_after_loader_initialization(self):
        start = sample(0.5, world="Loader", level=None)
        self.check_flags([start] + loader_rows(connected()), True, True, log=MENU + LOADER)

    def test_default_target_can_load_under_loader(self):
        result = assess(LOADER, loader_rows(idle(), "Interlude_P"), 20.0)
        self.assertIs(result["dedicated"], True)
        self.assertIs(result["one_peer"], False)

    def test_loader_without_a_committed_map(self):
        for rows in ([], loader_rows(connected(), None), loader_rows(connected(), "Loader")):
            with self.subTest(rows=rows):
                self.check_flags(rows, False, False)

    def test_placeholders_cannot_be_targets(self):
        for target in ("Loader", "MenuMap"):
            with self.subTest(target=target):
                self.check_flags(loader_rows(connected(), target), False, False, target=target)

    def test_loader_requires_matching_world_level_and_netmode(self):
        for changes in ({"world": "MenuMap"}, {"level": "Interlude_P"}, {"net": 2}):
            with self.subTest(changes=changes):
                rows = [dict(row, **changes) for row in loader_rows(connected())]
                self.check_flags(rows, False, False)

    def test_pending_level_at_end_invalidates_earlier_play(self):
        final = sample(17.0, world="Loader", level=None)
        self.check_flags(loader_rows(connected()) + [final], False, False)

    def test_map_change_in_progress_cannot_confirm_play(self):
        rows = loader_rows(connected())
        rows[-1]["loading"] = 1
        self.check_flags(rows, False, False)

    def test_shutdown_invalidates_play_and_login(self):
        self.check_flags(loader_rows(connected()), False, False, log=LOADER + SHUTDOWN)
        self.check_flags(connected(), False, False, log=MAP + SHUTDOWN, target="Interlude_P")

    def test_previous_level_cannot_supply_second_sample(self):
        rows = loader_rows(connected()) + loader_rows([sample(17.0)], "Interlude_P")
        self.check_flags(rows + loader_rows([sample(18.0)]), False, False)

    def test_previous_level_cannot_supply_login(self):
        rows = loader_rows(connected(), "Interlude_P")
        rows += loader_rows([sample(17.0), sample(18.0, players=1)])
        self.check_flags(rows, True, False)

    def test_direct_server_travel_reaches_the_world_without_loader(self):
        log = MENU + "[0009.49] Log: Bringing World Glacial_P.TheWorld up for play (30)\n"
        rows = [sample(s, world="Glacial_P", level=None, streaming=7, loading=0)
                for s in (1.163, 15.142)]
        self.check_flags(rows, True, False, log=log)
        for change in (dict(level="MenuMap"), dict(world="Loader"), dict(loading=1),
                       dict(streaming=0), dict(streaming=None), dict(local=1)):
            self.check_flags([dict(row, **change) for row in rows], False, False, log=log)
        self.check_flags(rows, False, False, log=MENU)
        self.check_flags(rows, False, False, log=LOADER)


if __name__ == "__main__":
    unittest.main()
