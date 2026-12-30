"""Manual, one-action-at-a-time control of the foreground BL2 menu on Xvfb only."""
import os
from pathlib import Path
import re
import struct
import subprocess as sp
from PIL import Image

class MenuView:
    def __init__(self):
        self.listen=os.environ.get('BL2_LISTEN_GUEST')=='1'
        if (os.environ.get('BL2_LAB_MENU')!='1' or os.environ.get('DISPLAY')!=':71'
                or Path('/run/bl2-peer').exists()!=self.listen
                or self.listen and (os.environ.get('BL2_PRIVATE_BROADCAST')!='1'
                    or not Path('/run/bl2-seed').is_dir())):
            raise RuntimeError('menu display is not private')
        self.root=Path('/run/bl2-view')
        self.last=None
        self.actions=0

    @staticmethod
    def xdo(*args):
        env={**os.environ,'LD_LIBRARY_PATH':'/opt/menu/lib'}
        return sp.check_output(['/opt/menu/xdotool',*args],stderr=sp.DEVNULL,
                               env=env,timeout=2).decode('utf8','replace').strip()

    def game(self):
        win=self.xdo('getactivewindow')
        if not win.isdigit() or int(win)<=0:
            return None
        name=self.xdo('getwindowname',win)
        if not re.fullmatch(r'Borderlands\s*2(?:\s*\([^)]{1,32}\))?',name,re.I):
            return None
        ident=sp.check_output(['/usr/bin/xprop','-id',win,'WM_CLASS'],
                              timeout=2,stderr=sp.DEVNULL).lower()
        if b'borderlands2' not in ident and b'steam_app_49520' not in ident and b'borderlands 2' not in ident:
            return None
        return win

    def snapshot(self,win,seq):
        data=sp.check_output(['/usr/bin/xwd','-silent','-id',win],timeout=3,stderr=sp.DEVNULL)
        h=struct.unpack('>25I',data[:100])
        width,height=h[4:6]
        if (h[1:3]!=(7,2) or h[7]!=0 or h[11]!=32 or h[14:17]!=(0xff0000,0xff00,0xff)
                or not (160<=width<=1100 and 100<=height<=750)):
            raise ValueError('Unexpected X11 window format')
        pixels=data[h[0]+12*h[19]:]
        picture=Image.frombytes('RGB',(width,height),pixels,'raw','BGRX',h[12],1)
        dst=self.root/f'{seq}.png'
        if dst.exists() or dst.is_symlink():
            raise ValueError('Already captured')
        with dst.open('xb') as f:
            picture.save(f,format='PNG')
        self.last=win

    def check(self,emit):
        pending=self.root/'next'
        if not pending.is_file() or pending.is_symlink() or pending.stat().st_size>48:
            return
        try:
            cmd=pending.read_text().strip()
            pending.unlink()
            keys={'enter':'Return','escape':'Escape'}
            normal=getattr(self,'listen',False)
            if normal:
                keys.update(up='Up',down='Down',left='Left',right='Right')
            if self.actions>=(100 if normal else 30) or (cmd!='snap' and cmd not in keys):
                return
            self.actions+=1
            win=self.game()
            if win is None:
                emit(view='not_game')
                return
            if cmd=='snap':
                self.snapshot(win,self.actions)
            elif self.last==win and self.game()==win:
                self.last=None
                self.xdo('key','--delay','150',keys[cmd])
            else:
                emit(view='inspect_first')
                return
            emit(view=cmd,seq=self.actions)
        except Exception as exc:
            emit(view='failed',kind=type(exc).__name__)
