import isolated_settings
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import settings
from cat_recovery import Radio, supported
from live import Monitor
from test_info import Amplifier, INFO_3501


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.m = Monitor(allow_hardware=True)
        self.m.settings.update(host='192.168.1.2', auto_cat_recovery=True, k4_host='192.168.1.3')
        self.m.state = dict(info=dict(model='OM3501A', firmware='03.42'), status='Off',
                            connection='Connected', transmitting=False, frequency_khz=1840)
        self.r = self.m.cat
        self.r.radio = Mock()
        self.r.radio.read.return_value = 14084000
        self.sock = Mock()

    def tick(self, now, token='FR1840', age=0):
        self.m.state['_field_times'] = dict(frequency_khz=now-age, antenna_status=now-age)
        with patch('cat_recovery.time.monotonic', return_value=now):
            self.r.tick(self.m, self.sock, [token], now)

    def start(self):
        for i in range(6):
            self.tick(i)
        self.tick(5.1, 'TCVR:K3')
        self.tick(5.2, 'ST2000- DOUBLET')
        self.tick(5.3)

    def sent(self):
        return [c.args[0] for c in self.sock.sendall.call_args_list]

    def test_setting_migration_save_reload_disable(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, OM_SETTINGS_PATH=str(Path(tmp)/'prefs.json')):
            self.assertFalse(Monitor().settings['auto_cat_recovery'])
            self.assertFalse(settings.validate({'port':10001})['auto_cat_recovery'])
            for host in ('', '127.0.0.1','8.8.8.8',self.m.settings['host']):
                with self.assertRaises(ValueError):
                    self.m.configure(dict(k4_host=host))
            with self.assertRaises(ValueError):
                self.m.configure(dict(auto_cat_recovery='false'))
            self.m.configure({})
            self.assertTrue(Monitor().settings['auto_cat_recovery'])
            self.m.configure(dict(auto_cat_recovery=False))
            self.assertFalse(Monitor().settings['auto_cat_recovery'])
            self.assertEqual(Monitor().settings['k4_host'],'192.168.1.3')

    def test_capability_uses_reported_model_and_firmware(self):
        for model in ('OM2501A','OM-3501A','OM4001A'):
            for version in ('02.25','2.77','03.16','03.21','3.42','4.00'):
                self.assertTrue(supported(dict(model=model, firmware=version)))
            for version in ('02.24','1.99','',None,3.42,'3.4','3.42beta'):
                self.assertFalse(supported(dict(model=model, firmware=version)))
        for info in (None, {}, dict(model='OM4001C', firmware='03.42'), dict(model='OM3501A+', firmware='03.42')):
            self.assertFalse(supported(info))

    def test_worker_reset_and_readback(self):
        for model, version, profile in [(b'OM2501A',b'02.25',b'TCVR1;'),(b'OM3501A',b'03.42',b'TCVR:K3;'),(b'OM4001A',b'03.16',b'TCVR:ICOM;')]:
            with self.subTest(model=model):
                self.check_worker(model,version,profile)

    def check_worker(self,model,version,profile):
        self.m.connection_history.clear()
        self.m.cat.cooldown=0
        self.m.stop.clear()
        clock = [100]
        def frame(data):
            def read():
                clock[0] += 1
                return data
            return read
        replies = [frame(INFO_3501.replace(b'03.25',version).replace(b'OM3501A',model))]
        replies += [frame(b'ST2000- DOUBLET;FR1840;') for _ in range(6)]
        replies += [frame(x) for x in (profile,b'ST2000- DOUBLET;',b'FR1840;',b'NOCAT;',profile,b'FR14084;ST1000- HEXBEAM;')]
        amp = Amplifier(self.m,replies)
        with patch('live.socket.create_connection',return_value=amp), patch('live.time.monotonic',side_effect=lambda:clock[0]):
            self.m.run_once()
        self.assertEqual([b for b in amp.sent if b in (b'K',b'J')],[b'J',b'K',b'J'])
        self.assertGreaterEqual(amp.sent.count(b'?'), 6)
        self.assertEqual(self.m.state['frequency_khz'],14084)
        if model!=b'OM3501A':
            self.assertNotIn(b'$',amp.sent)
        if model==b'OM2501A':
            self.assertFalse(self.m.profile_now()['basic_controls'])
            self.assertFalse(self.m.profile_now()['controls_verified'])
        self.assertTrue(any('match again' in entry['event'] for entry in self.m.connection_history))

    def test_unsupported_equipment_has_generic_explanation(self):
        for model, version in [('OM2501A','02.24'), ('OM4001C','03.42'), ('OM3501A','unknown')]:
            self.m.state['info'] = dict(model=model, firmware=version)
            self.assertIn('unavailable for this amplifier or firmware', self.m.snapshot()['cat_recovery_status'])
        self.m.settings['auto_cat_recovery'] = False
        self.assertEqual(self.m.snapshot()['cat_recovery_status'], '')

    def test_ineligible(self):
        for change in [dict(status='Operate'),dict(transmitting=True),dict(input=1),dict(forward=1),
                       dict(tune_mode='manual'),dict(autotune_phase='waiting'),dict(connection='Stale'),
                       dict(faults={'hv_fault':True}),dict(info=dict(model='OM4001C',firmware='03.42')),
                       dict(info=dict(model='OM3501A',firmware='02.24'))]:
            with patch.dict(self.m.state,change):
                self.start()
        for flag in ('simulate','read_only','power_test','mode_test','tune_test','readiness_test'):
            with patch.object(self.m, flag, True):
                self.start()
        with patch.dict(self.m.settings,auto_cat_recovery=False):
            self.start()
        for i in range(8):
            self.tick(i,age=5)
        self.r.radio.read.assert_not_called()
        self.assertFalse(self.sent())

    def test_model_change_and_unconfirmed_profiles_prevent_reset(self):
        for model in ('OM2501A','OM3501A','OM4001A'):
            for token in ('TCVR11','TCVR011','TCVR:NO-CAT','TCVR:NOCAT','TCVR:','TCVR:K3'):
                with self.subTest(model=model, token=token):
                    self.r.clear()
                    self.r.cooldown=0
                    self.m.state['info']['model']=model
                    for i in range(6):
                        self.tick(i)
                    self.tick(5.1,token)
                    self.tick(5.2,'ST2000- DOUBLET')
                    if token=='TCVR:K3':
                        self.m.state['info']['model']='OM2501A' if model!='OM2501A' else 'OM4001A'
                    self.tick(5.3)
                    self.assertNotIn(b'K',self.sent())

    def test_changed_profile_does_not_confirm_restoration(self):
        self.start()
        self.tick(5.4,'NOCAT')
        self.tick(5.5,'TCVR:YAESU')
        self.m.state['frequency_khz']=14084
        self.tick(6,'FR14084')
        self.assertIn('unconfirmed',self.r.message)
        self.assertEqual(self.sent()[-2:],[b'K',b'J'])

    def test_conflicting_replies_cannot_authorize_reset(self):
        for i in range(6):
            self.tick(i)
        self.r.tick(self.m,self.sock,['TCVR:ICOM','TCVR11'],5.1)
        self.assertIsNone(self.r.phase)
        self.assertEqual(self.sent(),[b'J'])

    def test_stable_mismatch_and_active_cat_required(self):
        for i in range(10):
            self.r.radio.read.return_value = 14084000 + i
            self.tick(i)
        self.assertFalse(self.sent())
        self.tick(10)
        self.tick(11)
        self.tick(12)
        self.tick(13)
        self.tick(14)
        self.tick(14.1,'TCVR:NOCAT')
        self.assertEqual(self.sent(),[b'J'])

    def test_disabled_mid_reset_or_missing_ack_still_restores(self):
        self.start()
        self.assertEqual(self.sent(),[b'J',b'?',b'F',b'K'])
        self.m.settings['auto_cat_recovery']=False
        self.tick(5.4,'')
        self.assertEqual(self.sent()[-1],b'J')
        self.tick(8,'')
        self.assertIn('unconfirmed',self.r.message)

    def test_disconnect_in_temporary_mode(self):
        with self.r.session(self.sock):
            self.start()
        self.assertEqual(self.sent()[-2:],[b'K',b'J'])

    def test_standby_no_repeat_and_cooldown(self):
        self.m.state['status']='Standby'
        self.start()
        self.tick(5.5,'NOCAT')
        self.tick(5.6,'TCVR:K3')
        for i in range(6,75):
            self.tick(i)
        self.assertEqual(self.sent().count(b'K'),1)
        self.assertTrue(self.r.attempted)
        self.m.state['frequency_khz']=14084
        self.tick(75,'FR14084')
        self.assertFalse(self.r.attempted)

    def test_matching_or_no_receive_no_reset(self):
        for hz in (1840999, None, 0):
            self.r.radio.read.return_value=hz
            self.start()
        self.assertFalse(self.sent())

    def test_split_and_tx_guard(self):
        for split,tx,want in [(0,0,14084000),(1,0,7020000),(1,1,None)]:
            with patch('cat_recovery.socket.create_connection') as connect:
                sock=connect.return_value
                sock.recv.side_effect=[b'FA00014084000;FB00007020000;',f'FT{split};TQ{tx};'.encode()]
                self.assertEqual(Radio().read('192.168.1.3'),want)
                sock.sendall.assert_called_once_with(b'FA;FB;FT;TQ;')
