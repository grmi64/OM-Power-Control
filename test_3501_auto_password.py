import isolated_settings
import time,unittest
from unittest.mock import patch
import profiles,admin_password,simulator
from live import Monitor
import test_admin_password as password_tests

class OM3501APasswordEngineTests(password_tests.EngineTests):
 def setUp(self):
  admin_password.forget()
  def make(model):
   amp=simulator.SimulatedAmplifier();amp.mode='Operate';return amp
  self.patches=[patch.object(simulator,'simulator_for',make)]
  for p in self.patches:p.start()
  self.m=Monitor(simulate=True);self.m.settings['model']='OM-3501A';self.m.connect()
  until=time.monotonic()+4
  while not (self.m.snapshot().get('info') and self.m.snapshot().get('status')=='Operate'):
   if time.monotonic()>until:self.fail('Simulator did not connect')
   time.sleep(.02)
 def test_missing_password_never_sends_L(self):
  with self.assertRaisesRegex(ValueError,'admin password'):self.m.command('autotune','no-3501-password')
  self.assertNotIn(b'L',self.m.simulator.sent)
 def test_missing_password_never_sends_M(self):
  with self.assertRaisesRegex(ValueError,'admin password'):self.m.command('manual-start','no-3501-manual-password')
  self.assertNotIn(b'M',self.m.simulator.sent)
 def test_real_3501_profile_requires_unlock(self):
  self.assertTrue(profiles.profile('OM-3501A')['tune_password'])
  self.tune(password='0000000000',remember=True)
  wire=self.m.simulator.sent;self.assertLess(wire.index(b'P'),wire.index(b'0000000000;'));self.assertLess(wire.index(b'0000000000;'),wire.index(b'L'))
 def test_manual_and_auto_share_accepted_saved_password(self):
  m=Monitor(simulate=True);m.state={'connection':'Connected','status':'Operate','transmitting':False,'_received':time.monotonic(),'info':{'model':'OM3501A','firmware':'03.21'}}
  admin_password.save('0000000000');m.command('manual-start','manual-shared-saved',use_saved=True);self.assertTrue(m.controls.pending['stored']);self.assertEqual(m.controls.take(m.control_state()),b'P')
 def test_restricted_test_profiles_do_not_expand_auth_wire_scope(self):
  for opts in ({'readiness_test':True},{'tune_test':True}):
   m=Monitor(simulate=True,**opts);m.state={'connection':'Connected','status':'Operate','transmitting':False,'_received':time.monotonic()};m.readiness_test_sent=1;m.tune_test_counts[b'O']=1
   with self.assertRaisesRegex(ValueError,'does not permit'):m.command('autotune','restricted-password',password='0000000000')
   self.assertIsNone(m.controls.pending)
