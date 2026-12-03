import isolated_settings
import time,unittest
from unittest.mock import patch
from controls import Controls,MANUAL_STEPS
from decoder import Decoder
from live import Monitor
from simulator import SimulatedAmplifier,Simulated4001A,Simulated2501A

class ManualTests(unittest.TestCase):
 def state(self,**more):return dict(connection='Connected',status='Operate',transmitting=False,_received=time.monotonic(),_measurement=time.monotonic(),controls_verified=True,manual_tuning=True,tune_pct=20.1,load_pct=62.5,**more)
 def start(self,c,s):
  c.request('manual-start','manual-start-key',s,password='0000000000');self.assertEqual(c.take(s),b'P');c.observe(['ACK']);self.assertEqual(c.take(s),b'0000000000;');c.observe(['POK']);self.assertEqual(c.take(s),b'M');c.observe(['MAN']);s.update(tune_mode='manual',manual_phase='active');self.assertEqual(c.take(s),b'&');c.observe(['TU603']);self.assertIsNotNone(c.pending);c.observe(['LO1875']);self.assertIsNone(c.pending);c.last_sent=-100
 def test_entry_unlocks_then_reads_without_changing_positions(self):
  c=Controls();s=self.state();self.start(c,s);self.assertIn('ready',c.message)
 def test_all_single_steps_require_own_axis_confirmation(self):
  for action,(wire,prefix) in MANUAL_STEPS.items():
   with self.subTest(action=action):
    c=Controls();s=self.state(tune_mode='manual',manual_phase='active');c.request(action,'single-step-key',s);self.assertEqual(c.take(s),wire);self.assertIsNone(c.take(s));c.observe(['LO1200' if prefix=='TU' else 'TU1200']);self.assertIsNotNone(c.pending);c.observe([prefix+'1200']);self.assertIsNone(c.pending)
 def test_rf_steps_allowed_but_save_exit_and_entry_require_rf_off(self):
  s=self.state(tune_mode='manual');s['transmitting']=True
  for action in ['manual-start','manual-save','manual-exit']:
   with self.subTest(action=action),self.assertRaises(ValueError):Controls().request(action,'rf-off-required',s)
  c=Controls();c.request('manual-tune-up','rf-single-step',s);self.assertEqual(c.take(s),b'>')
  s['_measurement']-=5;c=Controls()
  with self.assertRaisesRegex(ValueError,'Fresh RF'):c.request('manual-tune-up','old-rf-single-step',s)
 def test_model_and_fault_and_stale_rechecked_before_send(self):
  for change in ({'manual_tuning':False},{'fault_active':True},{'_received':0},{'tune_mode':None}):
   c=Controls();s=self.state(tune_mode='manual');c.request('manual-load-up','recheck-before-wire',s);s.update(change);self.assertIsNone(c.take(s))
 def test_auto_and_manual_are_mutually_exclusive(self):
  s=self.state(autotune_phase='waiting')
  with self.assertRaisesRegex(ValueError,'automatic'):Controls().request('manual-start','mutual-exclusion',s,password='0000000000')
  for a in ('autotune','toggle','off','fan-temp'):
   with self.subTest(action=a),self.assertRaisesRegex(ValueError,'manual'):Controls().request(a,'mutual-exclusion',self.state(tune_mode='manual'))
 def test_save_and_exit_have_distinct_confirmations(self):
  for action,wire,token in [('manual-save',b'S','SAVE'),('manual-exit',b'*','ESC')]:
   c=Controls();s=self.state(tune_mode='manual');c.request(action,'save-or-exit',s);self.assertEqual(c.take(s),wire)
   c.observe(['PTTOFF']);self.assertIsNotNone(c.pending);self.assertIsNone(c.view()['manual_exit_confirmed_id'])
   c.observe([token]);self.assertIsNone(c.pending);self.assertEqual(c.view()['manual_exit_confirmed_id'],'save-or-exit')
 def test_timeout_and_disconnect_do_not_retry(self):
  for lost in (False,True):
   c=Controls();s=self.state(tune_mode='manual');c.request('manual-load-down','never-repeat-key',s);c.take(s)
   if lost:c.lost()
   else:c.pending['sent']-=6;c.tick()
   self.assertTrue(c.uncertain);self.assertIsNone(c.take(s))
   with self.assertRaises(ValueError):c.request('manual-load-down','different-request-key',s)
 def test_wrong_password_and_badpsw_never_save_or_adjust(self):
  c=Controls();s=self.state();c.request('manual-start','wrong-password',s,password='wrong');c.take(s);c.observe(['ACK']);c.take(s);c.observe(['PSWFAIL']);self.assertIsNone(c.pending);self.assertIsNone(c.take(s))
  c=Controls();c.request('manual-start','badpsw-test-key',s,password='correct');c.take(s);c.observe(['ACK']);c.take(s);c.observe(['POK']);self.assertEqual(c.take(s),b'M');c.observe(['BADPSW']);self.assertIsNone(c.pending)
 def test_monitor_requires_actual_supported_info_and_firmware(self):
  m=Monitor(simulate=True);m.state=self.state();self.assertFalse(m.control_state()['manual_tuning'])
  for model in ('OM3501A','OM2501A','OM4001A'):
   m.state['info']={'model':model,'firmware':'03.16'};self.assertTrue(m.control_state()['manual_tuning']);m.state['info']['firmware']='03.15';self.assertFalse(m.control_state()['manual_tuning'])
  m.state['info']={'model':'UNKNOWN','firmware':'03.42'};self.assertFalse(m.control_state()['manual_tuning'])
 def test_restricted_sessions_and_dxc_never_allow_manual(self):
  for opts in ({'read_only':True},{'mode_test':True},{'power_test':True},{'readiness_test':True},{'tune_test':True}):
   m=Monitor(simulate=True,**opts);m.state=self.state();m.state['info']={'model':'OM3501A','firmware':'03.21'}
   with self.assertRaises(ValueError):m.command('manual-start','restricted-manual',password='0000000000')
  m=Monitor(simulate=True);m.state=self.state();m.state['info']={'model':'OM3501A','firmware':'03.21'}
  with self.assertRaises(ValueError):m.command('manual-start','no-shared-manual',source='DXC',password='0000000000')
 def test_accepted_manual_password_only_is_remembered(self):
  m=Monitor(simulate=True);m.state=self.state();m.state['info']={'model':'OM3501A','firmware':'03.21'}
  with patch('admin_password.save') as save:
   m.command('manual-start','remember-manual',password='correct',remember=True);m.controls.take(m.control_state());m.observe_controls(['ACK']);m.controls.take(m.control_state());save.assert_not_called();m.observe_controls(['POK']);save.assert_called_once_with('correct')
 def test_all_simulators_manual_save_discard_and_decoder(self):
  for cls in (SimulatedAmplifier,Simulated2501A,Simulated4001A):
   for save in (True,False):
    with self.subTest(model=cls.__name__,save=save):
     a=cls();d=Decoder();a.mode='Operate';a.sendall(b'P');a.sendall(b'0000000000;');a.sendall(b'M');a.sendall(b'&');d.feed(bytes(a.queue));a.queue.clear();self.assertEqual(d.state['manual_phase'],'active');before=d.state['tune_pct'];a.sendall(b'>');d.feed(bytes(a.queue));a.queue.clear();self.assertGreater(d.state['tune_pct'],before);a.sendall(b'S' if save else b'*');d.feed(bytes(a.queue));self.assertEqual(d.state['manual_phase'],'saved' if save else 'exited');self.assertEqual(a.manual_tu,606 if save else 603)
 def test_manual_status_after_reconnect_and_leaving_status(self):
  d=Decoder();d.feed(b'ST11101 ANT;');self.assertEqual(d.state['manual_phase'],'active');self.assertEqual(d.state['status'],'Operate');d.feed(b'ST1110- ANT;');self.assertEqual(d.state['manual_phase'],'exited')
