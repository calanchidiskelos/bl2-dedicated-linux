"""Exercise the namespace guards without starting a command or changing a network."""
import unittest
from unittest.mock import patch, call
from pathlib import Path
import broadcast


class IsolationTests(unittest.TestCase):
    def setUp(self):
        def replace(path, **kw):
            obj=patch('broadcast.'+path,**kw)
            self.addCleanup(obj.stop)
            return obj.start()
        self.ip=replace('subprocess.run')
        self.check=replace('subprocess.check_output',return_value=b'')
        self.exec=replace('os.execv')
        self.user=replace('os.getuid',return_value=1000)
        self.names={'net':'3','user':'5'}
        replace('namespace',side_effect=self.names.__getitem__)
        self.devices=replace('socket.if_nameindex',return_value=[(1,'lo')])
        self.uid=replace('Path.read_text',return_value='1000 1000 1')
        replace('Path.home',return_value=Path('/home/bl2'))

    def rejected(self):
        with self.assertRaises(SystemExit):
            broadcast.setup('1','2','4')
        self.ip.assert_not_called()
        self.exec.assert_not_called()

    def test_parent_network_or_user_never_reconfigured(self):
        for net,user in [('1','5'),('2','5'),('3','4')]:
            self.names.update(net=net,user=user)
            self.rejected()
        self.check.assert_not_called()

    def test_extra_network_device_or_existing_route(self):
        self.devices.return_value=[(1,'lo'),(2,'eth0')]
        self.rejected()
        self.devices.return_value=[(1,'lo')]
        self.check.return_value=b'default dev lo'
        self.rejected()

    def test_refuse_privileged_identity_or_wrong_mapping(self):
        self.user.return_value=0
        self.rejected()
        self.user.return_value=1000
        self.uid.return_value='1000 0 1'
        self.rejected()

    def test_loopback_only_and_drop_capabilities_before_launch(self):
        broadcast.setup('1','2','4')
        self.assertEqual(self.ip.call_args_list,[
            call(['/usr/bin/ip','link','set','lo','up'],check=True),
            call(['/usr/bin/ip','-4','route','add','broadcast','255.255.255.255/32',
                  'dev','lo','src','127.0.0.1','table','local'],check=True)])
        self.exec.assert_called_once()
        executable,args=self.exec.call_args.args
        self.assertEqual(executable,'/usr/bin/setpriv')
        self.assertEqual(args[1:5],['--no-new-privs','--bounding-set=-all',
                                     '--ambient-caps=-all','--inh-caps=-all'])
        self.assertEqual(args[-3:],['/inside.py','steam-travel','1'])
