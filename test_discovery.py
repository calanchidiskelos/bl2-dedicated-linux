"""Offline tests of the single-session LAN probe. No game or network needed."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, call, patch

from discovery import LanSession, describe_content, lan_schema


EXPECTED = dict(bIsLanMatch=True, bIsDedicated=True, bShouldAdvertise=True,
                bAllowJoinInProgress=True, NumPublicConnections=1, NumPrivateConnections=0)


def settings(**overrides):
    fields = dict(Name="Match_1", Class=Obj(Name="WillowOnlineGameSettings"))
    fields.update(overrides)
    return Obj(**fields)


class SchemaTests(unittest.TestCase):
    def test_only_cdo_campaign_names_ids_and_signatures(self):
        class Method:
            def __init__(self):
                self._func = Obj(_properties=lambda:[
                    Obj(Name='PropertyId',PropertyFlags=128),Obj(Name='SessionToken',PropertyFlags=128),
                    Obj(Name='Value',PropertyFlags=128),Obj(Name='Local',PropertyFlags=0)])
                self.called = False

            def __call__(self,*args):
                self.called = True

        method = Method()
        obj = settings(SetIntProperty=method,SetUserLevel=method,CurrentLevel=72,
            PROPERTY_EXP_LEVEL=268435457,WPS_PLAYTHROUGH=268435465,PROPERTY_ACCOUNT_LEVEL=20,
            PROPERTY_LEVEL_LABEL='private',WPS_NAME=2,PropertyMappings=[
                Obj(Name='ExpLevel',Id=268435457,MappingType=1,Value='private'),
                Obj(Name='UserLevel',Id=2),Obj(Name='private',Id=3)],
            LocalizedSettingsMappings=[Obj(Name='PlayThrough',Id=268435465)])
        sdk = Obj(find_class=Mock(return_value=Obj(ClassDefaultObject=obj)),construct_object=Mock())
        schema = lan_schema(sdk)
        sdk.find_class.assert_called_once_with('WillowGame.WillowOnlineGameSettings')
        sdk.construct_object.assert_not_called()
        self.assertFalse(method.called)
        self.assertEqual(schema['api'],{'SetIntProperty':['PropertyId','Value']})
        self.assertEqual(schema['ids'],{'PROPERTY_EXP_LEVEL':268435457,
            'WPS_PLAYTHROUGH':268435465,'PROPERTY_LEVEL_LABEL':None})
        self.assertEqual(schema['PropertyMappings'],dict(count=3,entries=[
            dict(name='ExpLevel',id=268435457,kind=1)]))
        self.assertEqual(schema['LocalizedSettingsMappings'],dict(count=1,entries=[
            dict(name='PlayThrough',id=268435465,kind=None)]))
        self.assertNotIn('private',json.dumps(schema))

    def test_missing_metadata_is_optional(self):
        self.assertEqual(lan_schema(None),{'unavailable':True})
        sdk = Obj(find_class=lambda cls:Obj(ClassDefaultObject=settings()))
        schema = lan_schema(sdk)
        self.assertEqual(schema['PropertyMappings'],dict(count=None,entries=[]))
        self.assertEqual(schema['LocalizedSettingsMappings'],dict(count=None,entries=[]))


class LanSessionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "probe.jsonl"
        self.interface = Obj(Class=Obj(Name="TestInterface"), LanAnnouncePort=14001,
                             LanBeaconState=0, GetGameState=Mock(return_value=0),
                             GetGameSettings=Mock(return_value=None),
                             CreateOnlineGame=Mock(return_value=True))
        self.default = Obj(SessionName="Game")
        self.game = Obj(NumPlayers=0, MaxPlayers=1, GameInterface=self.interface,
                        OnlineSub=Obj(Class=Obj(Name="TestSubsystem"), GameInterface=self.interface),
                        PlayerReplicationInfoClass=Obj(ClassDefaultObject=self.default))
        self.world = Obj(_path_name=lambda: "Interlude_P.TheWorld", TimeSeconds=12.,
                         NetMode=1, Game=self.game, PreparingLevelNames=[], StreamingLevels=[object()])
        self.engine = Obj(GamePlayers=[])
        self.fresh = settings()
        self.sdk = Obj(find_class=Mock(return_value=object()),
                       construct_object=Mock(return_value=self.fresh))
        self.probe = LanSession(self.sdk, "interlude_p", self.log)

    def observe(self, at):
        self.world.TimeSeconds = at
        self.probe.observe(self.world, self.engine)

    def test_retention_uses_consecutive_confirmations_across_distinct_samples(self):
        self.probe.campaign_level=50
        self.probe.requested=self.fresh
        self.probe.attempted=True
        self.interface.GetGameSettings.return_value=self.fresh
        with patch('discovery.lan_campaign_readback',return_value={'verified':True}) as check:
            self.observe(51.5)
            self.observe(54.4)
            self.assertEqual(self.probe.campaign_readbacks,1)
            self.observe(54.5)
            self.assertEqual(self.probe.campaign_readbacks,2)
            check.return_value={'verified':False}
            self.observe(58)
            self.assertEqual(self.probe.campaign_readbacks,0)
            check.return_value={'verified':True}
            self.observe(62)
            self.interface.GetGameSettings.return_value=None
            self.observe(66)
            self.assertEqual(self.probe.campaign_readbacks,0)
        self.interface.CreateOnlineGame.assert_not_called()

    def records(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def assert_idle(self):
        self.sdk.find_class.assert_not_called()
        self.sdk.construct_object.assert_not_called()
        self.interface.CreateOnlineGame.assert_not_called()
        self.assertFalse(self.probe.attempted)
        self.assertIsNone(self.probe.requested)

    def set_campaign(self,level=50):
        self.probe=LanSession(self.sdk,'interlude_p',self.log,campaign_level=level)
        tracker=Obj(bDataValidated=True,MissionList=[1]*287,GetActiveMission=lambda:None)
        self.world.GRI=Obj(MissionTracker=tracker,GetCurrPlaythrough=lambda:2,PRIArray=[])
        ids={'PlayThrough':268435465, 'HostExpLevel':268435495,'Other':268435457}
        self.fresh.PropertyMappings=[Obj(Id=pid,Name=name,MappingType=0) for name,pid in ids.items()]
        self.fresh.Properties=[Obj(PropertyId=pid,AdvertisementType=2,Data=Obj(Type=1)) for pid in ids.values()]
        values={pid:0 for pid in ids.values()}
        self.fresh.GetExpLevel=lambda obj:values[ids['HostExpLevel']]
        self.fresh.GetPlaythrough=lambda obj:values[ids['PlayThrough']]
        self.fresh.SetIntProperty=Mock(side_effect=values.__setitem__)
        self.fresh.HasProperty=lambda pid:pid in values
        return values

    def test_completed_campaign_uses_only_validated_settings_and_tracks_live_readback(self):
        values=self.set_campaign(54)
        self.observe(12)
        self.interface.CreateOnlineGame.assert_called_once_with(0,'Game',self.fresh)
        self.assertEqual(self.fresh.SetIntProperty.call_args_list,[call(268435465,2),call(268435495,54)])
        self.assertEqual(values[268435457],0)
        records=self.records()
        self.assertEqual([r.get('action') for r in records[1:]],['campaign_before','campaign_after','request','returned'])
        self.assertFalse(records[1]['campaign']['verified'])
        after=records[2]['campaign']
        self.assertEqual((after['mode'],after['level'],after['verified']),(2,54,True))
        self.assertEqual(set(after['properties']),{'PlayThrough','HostExpLevel'})
        self.assertEqual(after['properties']['HostExpLevel'],
            dict(advertisement=2,data_type=1,count=1,present=True,id=268435495))
        self.interface.GetGameSettings.return_value=self.fresh
        self.observe(15)
        self.observe(18)
        self.assertEqual([r.get('campaign') for r in self.records()[-2:]],[after,after])
        values[268435465]=0
        self.observe(21)
        self.assertFalse(self.records()[-1]['campaign']['verified'])
        self.assertEqual(self.fresh.SetIntProperty.call_count,2)
        self.interface.CreateOnlineGame.assert_called_once()

    def test_disallow_campaign_without_a_validated_empty_world(self):
        for attr,value in [('bDataValidated',False),('MissionList',[1]*286),('GetActiveMission',lambda:1),
                           ('GetCurrPlaythrough',lambda:0),('PRIArray',[object()])]:
            with self.subTest(attr=attr):
                self.set_campaign()
                gri=self.world.GRI
                setattr(gri if hasattr(gri,attr) else gri.MissionTracker,attr,value)
                self.observe(12)
                self.fresh.SetIntProperty.assert_not_called()
                self.interface.CreateOnlineGame.assert_not_called()
                self.assertEqual(self.records()[-1]['stage'],'campaign')

    def test_disallow_mismatched_mappings_without_writes(self):
        for attr,value in [('MappingType',1),('Id',268435457),('Name','Level')]:
            with self.subTest(attr=attr):
                self.set_campaign()
                setattr(self.fresh.PropertyMappings[1],attr,value)
                self.observe(12)
                self.fresh.SetIntProperty.assert_not_called()
                self.interface.CreateOnlineGame.assert_not_called()
        self.set_campaign()
        self.fresh.PropertyMappings.append(Obj(Name='Other',Id=268435465,MappingType=0))
        self.observe(12)
        self.fresh.SetIntProperty.assert_not_called()
        self.interface.CreateOnlineGame.assert_not_called()

    def test_bad_getter_never_creates_or_retries_campaign(self):
        self.set_campaign()
        self.fresh.GetExpLevel=lambda obj:0
        self.assert_failure('campaign','ValueError')
        self.assertFalse(self.records()[2]['campaign']['verified'])
        self.assertEqual(self.fresh.SetIntProperty.call_count,2)

    def test_missing_getter_prevents_writes(self):
        self.set_campaign()
        self.fresh.GetPlaythrough=Mock(side_effect=ValueError('PRIVATE'))
        self.assert_failure('campaign','ValueError')
        self.fresh.SetIntProperty.assert_not_called()

    def test_duplicate_catalog_entry_blocks_announcement(self):
        self.set_campaign()
        self.fresh.Properties.append(self.fresh.Properties[0])
        self.assert_failure('campaign','ValueError')

    def test_no_modification_on_preexisting_match(self):
        self.set_campaign()
        self.interface.GetGameSettings.return_value=self.fresh
        self.observe(12)
        self.fresh.SetIntProperty.assert_not_called()
        self.assert_idle()
        self.assertNotIn('campaign',self.records()[0])

    def test_invalid_campaign_level(self):
        for invalid in [True,0,81,1.5,'51']:
            with self.assertRaises(ValueError):
                self.set_campaign(invalid)

    def test_dedicated_loader_excludes_direct_transitional_and_wrong_levels(self):
        self.probe.via_loader=True
        self.observe(12)
        self.world._path_name=lambda:'Loader.TheWorld'
        self.observe(15)
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Glacial_P.TheWorld')
        self.observe(18)
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld')
        self.world.PreparingLevelNames=['Interlude_P']
        self.observe(21)
        self.assert_idle()
        self.world.PreparingLevelNames=[]
        self.observe(24)
        self.interface.CreateOnlineGame.assert_called_once()

    def test_only_empty_dedicated_target_world_after_loading(self):
        for owner, attr, value in (
                (self.world, "_path_name", lambda: "Interlude_P_Other.TheWorld"),
                (self.world, "_path_name", lambda: "MenuMap.TheWorld"),
                (self.world, "NetMode", 0), (self.world, "NetMode", 2),
                (self.world, "NetMode", 3), (self.engine, "GamePlayers", [object()]),
                (self.game, "NumPlayers", 1), (self.game, "MaxPlayers", 0),
                (self.game, "MaxPlayers", 2), (self.world, "PreparingLevelNames", ["Next"]),
                (self.world, "StreamingLevels", [])):
            with self.subTest(field=attr, value=value):
                old = getattr(owner, attr)
                try:
                    setattr(owner, attr, value)
                    self.observe(30.)
                    self.assert_idle()
                    self.interface.GetGameSettings.assert_not_called()
                    self.assertFalse(self.log.exists())
                finally:
                    setattr(owner, attr, old)

    def test_no_interface_is_not_proof_of_no_session(self):
        self.game.GameInterface = self.game.OnlineSub = None
        self.observe(30)
        self.assert_idle()
        self.assertEqual(self.records()[0]["status"], "unavailable")

    def test_lookup_exception_does_not_authorise_creation(self):
        self.interface.GetGameSettings.side_effect = RuntimeError("PRIVATE")
        self.observe(12)
        self.assert_idle()
        self.assertEqual(self.records()[0]["status"], "RuntimeError")
        self.assertNotIn("PRIVATE", self.log.read_text())
        self.interface.GetGameSettings.side_effect = None
        self.observe(15)
        self.interface.CreateOnlineGame.assert_called_once()

    def test_existing_session_is_only_observed_even_if_not_lan(self):
        active = settings(bIsLanMatch=False, NumPublicConnections=4)
        before = vars(active).copy()
        self.interface.GetGameSettings.return_value = active
        self.interface.GetGameState.side_effect = LookupError("PRIVATE")
        self.observe(12)
        self.observe(35)
        self.assert_idle()
        self.assertEqual(vars(active), before)
        for row in self.records():
            self.assertEqual(row["status"], "active")
            self.assertEqual(row["flags"]["bIsLanMatch"], 0)
            self.assertEqual(row["flags"]["NumPublicConnections"], 4)
            self.assertIsNone(row["state"])

    def test_warmup_and_poll_spacing_before_creation(self):
        for t in (0, 1.99, 2, 4.99, 5, 11.99, 12, 14.98):
            self.observe(t)
        self.assert_idle()
        self.assertEqual(len(self.records()), 3)
        self.observe(15)
        self.interface.CreateOnlineGame.assert_called_once()

    def test_single_verified_settings_request_then_observe_real_result(self):
        self.game.GameInterface = None  # fall back to the subsystem
        self.default.SessionName = "GameSession"

        def verify(player, session, obj):
            self.assertEqual((player, session), (0, "GameSession"))
            self.assertIs(obj, self.fresh)
            self.assertIs(self.probe.requested, obj)
            self.assertTrue(self.probe.attempted)
            for key, value in EXPECTED.items():
                self.assertEqual(getattr(obj, key), value)
                self.assertIs(type(getattr(obj, key)), type(value))
            self.observe(15)  # a reentrant notification must not issue another request
            return True

        self.interface.CreateOnlineGame.side_effect = verify
        self.observe(12)
        self.observe(18)
        self.interface.GetGameSettings.return_value = self.fresh
        self.observe(21)
        self.sdk.find_class.assert_called_once_with("WillowGame.WillowOnlineGameSettings")
        self.sdk.construct_object.assert_called_once_with(self.sdk.find_class.return_value,
                                                          self.interface)
        self.interface.CreateOnlineGame.assert_called_once()
        self.assertEqual(self.interface.GetGameSettings.call_args_list, [call("GameSession")] * 4)
        rows = self.records()
        self.assertEqual([r["status"] for r in rows if "status" in r],
                         ["absent", "absent", "absent", "active"])
        self.assertEqual([r["action"] for r in rows if "action" in r], ["request", "returned"])

    def test_unknown_session_key_falls_back_to_game_and_false_is_not_retried(self):
        self.default.SessionName = "PRIVATE"
        self.interface.CreateOnlineGame.return_value = False
        self.observe(12)
        self.observe(40)
        self.interface.GetGameSettings.assert_called_with("Game")
        self.interface.CreateOnlineGame.assert_called_once_with(0, "Game", self.fresh)
        self.assertIn({"action": "returned", "accepted": False}, self.records())
        self.assertNotIn("PRIVATE", self.log.read_text())

    def assert_failure(self, stage, kind):
        self.observe(12)
        self.observe(40)
        self.assertTrue(self.probe.attempted)
        failures = [r for r in self.records() if r.get("action") == "failed"]
        self.assertEqual(failures, [dict(action="failed", stage=stage, kind=kind)])
        self.assertNotIn("PRIVATE", self.log.read_text())
        if stage != "create":
            self.interface.CreateOnlineGame.assert_not_called()
            self.assertIsNone(self.probe.requested)

    def test_default_object_is_never_modified(self):
        self.fresh.Name = "Default__WillowOnlineGameSettings"
        self.assert_failure("construct", "ValueError")
        self.assertFalse(set(EXPECTED).intersection(vars(self.fresh)))

    def test_wrong_class_is_never_modified(self):
        self.fresh.Class.Name = "Other"
        self.assert_failure("construct", "ValueError")
        self.assertFalse(set(EXPECTED).intersection(vars(self.fresh)))

    def test_constructor_exception(self):
        self.sdk.construct_object.side_effect = RuntimeError("PRIVATE")
        self.assert_failure("construct", "RuntimeError")
        self.sdk.construct_object.assert_called_once()

    def test_lan_flag_fails_readback(self):
        class BadReadback(Obj):
            def __setattr__(self, name, value):
                super().__setattr__(name, False if name == "bIsLanMatch" else value)
        self.sdk.construct_object.return_value = BadReadback(**vars(self.fresh))
        self.assert_failure("settings", "ValueError")

    def test_read_only_settings(self):
        class ReadOnly(Obj):
            def __setattr__(self, name, value):
                raise AttributeError("PRIVATE")
        self.sdk.construct_object.return_value = ReadOnly(**vars(self.fresh))
        self.assert_failure("settings", "AttributeError")

    def test_create_exception_is_not_retried(self):
        self.interface.CreateOnlineGame.side_effect = RuntimeError("PRIVATE")
        self.assert_failure("create", "RuntimeError")
        self.interface.CreateOnlineGame.assert_called_once()

    def test_content_counts_only_and_no_function_calls(self):
        forbidden=Mock()
        obj=Obj(InstalledDlc=['PRIVATE'], DlcVersion='PRIVATE', bDlcReady=True,
                DlcUser='PRIVATE', LicenseDlc='PRIVATE', EnumerateContent=forbidden)
        self.assertEqual(describe_content(obj),dict(InstalledDlc={'count':1},EnumerateContent={'method':True},
                         DlcVersion={'present':True}, bDlcReady=True))
        forbidden.assert_not_called()

    def test_observe_only_live_content_objects_twice(self):
        self.sdk.find_all=Mock(return_value=[Obj(Name='Default__Manager'),
                                  Obj(Name='Manager_0',DlcPackages=['PRIVATE'])])
        for t in (3,7,13,28,33):
            self.observe(t)
        samples=[row['content'] for row in self.records() if 'content' in row]
        self.assertEqual(len(samples),2)
        self.assertEqual(samples[0]['WillowDownloadableContentManager'],
                         dict(count=1,fields=dict(DlcPackages={'count':1})))
        self.assertNotIn('PRIVATE',self.log.read_text())
        self.assertEqual(self.sdk.find_all.call_count,4)

    def manager(self):
        manager=Obj(Class=Obj(Name='WillowDownloadableContentManager'),Name='Manager_0',
                    bDlcEnumOutstanding=False,bDlcOfferEnumOutstanding=False,
                    InstalledContent=[],RejectedContent=[],AllContent=[],RefreshDLC=Mock())
        self.engine.DLCManager=manager
        return manager

    def test_refresh_is_opt_in_once_before_session(self):
        manager=self.manager()
        self.observe(2)
        manager.RefreshDLC.assert_not_called()
        self.probe.refresh=True
        self.observe(5)
        self.observe(8)
        manager.RefreshDLC.assert_called_once_with()
        manager.bDlcEnumOutstanding=True
        self.observe(12)
        self.assert_idle()
        manager.bDlcEnumOutstanding=False
        self.observe(15)
        self.interface.CreateOnlineGame.assert_called_once()

    def test_skip_refresh_if_busy_or_content_present(self):
        for field in ('bDlcEnumOutstanding','bDlcOfferEnumOutstanding','AllContent',
                      'InstalledContent','RejectedContent'):
            manager=self.manager()
            setattr(manager,field,True if field.startswith('b') else [1])
            self.probe=LanSession(self.sdk,'interlude_p',self.log,refresh=True)
            self.observe(2)
            manager.RefreshDLC.assert_not_called()

    def test_refresh_does_not_log_error_text_or_retry(self):
        manager=self.manager()
        manager.RefreshDLC.side_effect=TypeError('PRIVATE')
        self.probe.refresh=True
        self.observe(2)
        self.observe(6)
        manager.RefreshDLC.assert_called_once()
        self.assertNotIn('PRIVATE',self.log.read_text())
        self.assertIn('refresh_failed',self.log.read_text())


if __name__ == "__main__":
    unittest.main()
