"""Passive Interlude AI counts for both world types. No actor state is retained."""
import math

if 'iw_start_pair' not in globals():
    from init_watch import iw_get, iw_present
if 'ai_robot' not in globals():
    from ai_watch import ai_robot, ai_vector


class CompareAI:
    def __init__(self,sdk,emit):
        # The comparison orchestrator owns sampling and emission.
        pass

    @staticmethod
    def count(row,key,value):
        # Missing fields are omitted. False is observed and contributes to known.
        if type(value) is not bool:return
        row[key]=row.get(key,0)+int(value)
        known=row.setdefault('known',{})
        known[key]=known.get(key,0)+1

    def record(self,row,pawn,pc,player,now):
        row['pawns']+=1
        count=self.count
        count(row,'controlled',iw_present(pawn,'Controller'))
        count(row,'hidden',iw_get(pawn,'bHidden'))
        count(row,'tick_disabled',iw_get(pawn,'bTickIsDisabled'))
        count(row,'stasis',iw_get(pawn,'bStasis'))
        count(row,'has_ai_def',iw_present(pawn,'AIDefinition'))
        count(row,'has_dialog',iw_present(pawn,'DialogComponent'))
        mesh=iw_get(pawn,'Mesh')
        count(row,'update_offscreen',iw_get(mesh,'bUpdateSkelWhenNotRendered'))
        count(row,'mesh_hidden',iw_get(mesh,'HiddenGame'))
        stamp=iw_get(mesh,'LastRenderTime')
        if type(now) in (float,int) and type(stamp) in (float,int) and math.isfinite(stamp):
            count(row,'rendered_1s',stamp>0 and 0<=now-stamp<=1)
        velocity=ai_vector(iw_get(pawn,'Velocity'))
        if velocity is not None:count(row,'moving',math.hypot(*velocity)>1)
        if player is not None:
            for name in ('Owner','Instigator'):
                target=iw_get(pawn,name)
                if target is not None:count(row,name.lower()+'_player',target==player or target==pc)
        ctrl=iw_get(pawn,'Controller')
        if ctrl is None:return
        count(row,'possessing',iw_get(ctrl,'Pawn')==pawn if iw_present(ctrl,'Pawn') is not None else None)
        for attr,key in (('bTickIsDisabled','ctrl_tick_disabled'),('bDeleteMe','ctrl_deleted'),
                         ('bIsActive','ctrl_active'),('bIsDisabled','ctrl_disabled'),
                         ('bAIEnabled','ai_enabled'),('bIgnorePlayers','ignore_players')):
            count(row,key,iw_get(ctrl,attr))
        for attr,key in (('Enemy','enemy'),('Focus','focused'),('MoveTarget','move_target'),
                         ('ActiveCommand','command'),('Mind','mind'),('AIMind','ai_mind'),
                         ('AIDefinition','controller_def')):
            count(row,key,iw_present(ctrl,attr))

    def sample(self,world,engine,pc):
        rows=dict(other_ai={'pawns':0},hostile={'pawns':0},deathtrap={'pawns':0},
                  scanned=0,incomplete=False,player=False)
        try:
            player=iw_get(pc,'Pawn')
            if player is not None and (player.WorldInfo!=world or player.bDeleteMe):player=None
            rows['player']=player is not None
            now=iw_get(world,'TimeSeconds')
            for label,obj in (('world',world),('game',iw_get(world,'Game'))):
                flags={}
                for key in ('bBegunPlay','bWorldIsBeingBuilt','bStartup','bPlayersOnly',
                            'bAllowAI','bDisableAI','bAIEnabled','bNoAI','bWaitingToStartMatch',
                            'bMatchHasBegun','bGameEnded','bGamePaused'):
                    value=iw_get(obj,key)
                    if type(value) is bool:flags[key]=value
                rows[label]=flags
            seen=set()
            pawn=world.PawnList
            while pawn is not None and len(seen)<128:
                token=pawn._get_address()
                if not token or token in seen:break
                seen.add(token)
                rows['scanned']+=1
                actor,pawn=pawn,pawn.NextPawn
                if (actor.WorldInfo!=world or actor.bDeleteMe or
                        str(actor.Class.Name)!='WillowAIPawn'):continue
                kind='other_ai'
                if ai_robot(actor):kind='deathtrap'
                elif player is not None:
                    try:
                        if actor.IsEnemy(player) is True:kind='hostile'
                    except Exception:pass
                self.record(rows[kind],actor,pc,player,now)
            rows['incomplete']=pawn is not None
        except Exception:
            rows['incomplete']=True
        return rows
