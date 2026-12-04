import isolated_settings  # noqa: F401  (keep tests off the real settings file)
import unittest,socket,time
from unittest.mock import patch
from live import Monitor,off_band_readings
class FakeSocket:
 def __init__(self,monitor):self.monitor=monitor;self.sent=[];self.reads=0
 def __enter__(self):return self
 def __exit__(self,*args):pass
 def settimeout(self,n):pass
 def sendall(self,data):self.sent.append(data)
 def recv(self,n):
  if self.sent.count(b'C')>=2:return b'COFF;'
  self.reads+=1
  if self.reads==1:return b'CON;'
  if self.reads==2:return b'STBY;PTTOFF;'
  self.monitor.stop.set();return b'TE63;'
class Tests(unittest.TestCase):
 def test_only_poll_and_clean_disconnect(self):
  m=Monitor(allow_hardware=True);s=FakeSocket(m)
  with patch('live.socket.create_connection',return_value=s):m.run()
  self.assertEqual(s.sent,[b'C',b'?',b'1',b'#',b'F',b'C']);self.assertEqual(m.snapshot()['connection'],'Disconnected');self.assertIsNone(m.snapshot()['forward'])
 def test_worker_sends_toggle_once_and_confirms(self):
  m=Monitor(allow_hardware=True)
  class ControlSocket(FakeSocket):
   def recv(self,n):
    if self.sent.count(b'C')>=2:return b'COFF;'
    self.reads+=1
    if self.reads==1:return b'CON;'
    if self.reads==2:return b'STBY;PTTOFF;INFO:2401,224 66,0,03.25,355,OM3501A;'
    if self.reads==3:
     m.command('toggle','test-command-1')
     return b'TE63;'
    if self.reads==4:return b'OPERATE;'
    m.stop.set();return b'TE63;'
  s=ControlSocket(m)
  with patch('live.socket.create_connection',return_value=s):m.run()
  self.assertEqual(s.sent.count(b'O'),1)
  self.assertEqual(m.controls.message,'Operating mode confirmed by amplifier')
 def test_om3501a_badge_has_its_own_timeout(self):
  m=Monitor(allow_hardware=True);m.settings['model']='OM-3501A'
  m.state={'connection':'Connected','status':'Standby','_received':100,'_measurement':100,'forward':250,'swr':1.2}
  for elapsed,connection,badge in ((3,'Connected','Connected'),(3.01,'Stale','Connected'),(5,'Stale','Connected'),(5.01,'Stale','Stale')):
   with self.subTest(elapsed=elapsed),patch('live.time.monotonic',return_value=100+elapsed):
    s=m.snapshot();self.assertEqual((s['connection'],s['badge_connection']),(connection,badge))
    self.assertEqual((s['forward'],s['swr']),(250,1.2) if elapsed<=3 else (None,None))
    if elapsed>3:
     with self.assertRaisesRegex(ValueError,'Fresh amplifier communication'):
      m.command('toggle','badge-stale-guard',expected_mode='Standby')
  m.state.update(connection='Disconnected')
  self.assertNotIn('badge_connection',m.snapshot())
 def test_stale_clears_readings(self):
  m=Monitor(allow_hardware=True);m.state={'connection':'Connected','_received':time.monotonic()-4,'_measurement':time.monotonic()-4,'forward':1433,'reflected':12,'swr':1.2}
  s=m.snapshot();self.assertEqual(s['connection'],'Stale');self.assertIsNone(s['forward'])
 def test_off_antenna_name_holds_through_short_gap(self):
  m=Monitor(allow_hardware=True);m.settings['model']='OM-3501A'
  m.state={'connection':'Connected','status':'Off','_received':100,'antenna_name':'DOUBLET','_field_times':{'antenna_name':80}}
  with patch('live.time.monotonic',return_value=104):
   s=m.snapshot();self.assertEqual((s['connection'],s['badge_connection'],s['antenna_name']),('Stale','Connected','DOUBLET'))
   m.state['status']='Operate'
   self.assertIsNone(m.snapshot()['antenna_name'])
  m.state['status']='Off'
  with patch('live.time.monotonic',return_value=105.1):
   self.assertIsNone(m.snapshot()['antenna_name'])
 def test_extra_telemetry_has_independent_freshness(self):
  m=Monitor(allow_hardware=True);m.state={'connection':'Connected','_received':99,'_field_times':{'plate_a':99,'grid_a_v':99,'grid_b_v':99,'frequency_khz':91},'plate_a':.86,'grid_a_v':75,'grid_b_v':150,'frequency_khz':14078,'screen_ma':-2}
  with patch('live.time.monotonic',return_value=100):
   v=m.snapshot();self.assertEqual(v['plate_a'],.86);self.assertEqual(v['grid_v'],-75);self.assertEqual(v['frequency_khz'],14078);self.assertIsNone(v['screen_ma'])
  m.state.update(temperature_c=30,_measurement=99,forward=200,swr=1.2)
  m.state.update(antenna_name='HEXBEAM',frequency_khz=14078)
  m.state['_field_times'].update(temperature_c=99,screen_ma=99,antenna_name=99,frequency_khz=99)
  with patch('live.time.monotonic',return_value=104):
   v=m.snapshot();self.assertEqual(v['connection'],'Stale')
   self.assertEqual((v['plate_a'],v['grid_v'],v['temperature_c']),(.86,-75,30))
   self.assertIsNone(v['screen_ma']);self.assertIsNone(v['forward']);self.assertIsNone(v['swr'])
   self.assertEqual((v['antenna_name'],v['frequency_khz']),('HEXBEAM',14078))
   with self.assertRaisesRegex(ValueError,'Fresh amplifier communication'):
    m.command('toggle','stale-display-guard',expected_mode='Operate')
   m.state['_received']=104
   v=m.snapshot();self.assertEqual(v['connection'],'Connected')
   self.assertEqual(v['plate_a'],.86);self.assertIsNone(v['screen_ma']);self.assertIsNone(v['forward'])
  with patch('live.time.monotonic',return_value=108):
   v=m.snapshot();self.assertIsNone(v['temperature_c']);self.assertIsNone(v['antenna_name'])
   self.assertEqual(v['frequency_khz'],14078)
  with patch('live.time.monotonic',return_value=112):
   self.assertIsNone(m.snapshot()['frequency_khz'])
  m.state.update(connection='Disconnected')
  with patch('live.time.monotonic',return_value=105):
   v=m.snapshot();self.assertIsNone(v['plate_a']);self.assertIsNone(v['temperature_c'])
   self.assertIsNone(v['antenna_name']);self.assertIsNone(v['frequency_khz'])
  m.state.update(connection='Connected',_received=108,plate_a=.92)
  m.state['_field_times']['plate_a']=108
  with patch('live.time.monotonic',return_value=108):
   v=m.snapshot();self.assertEqual(v['plate_a'],.92);self.assertIsNone(v['temperature_c']);self.assertIsNone(v['grid_v']);self.assertEqual(v['frequency_khz'],14078)
 def test_connection_failure(self):
  m=Monitor(allow_hardware=True)
  with patch('live.socket.create_connection',side_effect=OSError('Test unavailable')):m.run()
  self.assertEqual(m.snapshot()['connection'],'Disconnected');self.assertIn('Test unavailable',m.snapshot()['error'])
 def test_unchanged_binary_refreshes_revision(self):
  from decoder import Decoder
  d=Decoder();frame=b'='+bytes.fromhex('99050615fefe362b')+b';';d.feed(frame);d.feed(frame);self.assertEqual(d.measurement_revision,2)
 def test_confirmed_idle_survives_measurement_expiry_only_while_connected(self):
  from decoder import Decoder
  d=Decoder();d.feed(b'PTTON;='+bytes.fromhex('99050615fefe362b')+b';PTTOFF;')
  m=Monitor(allow_hardware=True);m.state={**d.state,'connection':'Connected','_received':99,'_measurement':10}
  with patch('live.time.monotonic',return_value=100):
   s=m.snapshot();self.assertEqual(s['forward'],0);self.assertEqual(s['reflected'],0);self.assertEqual(s['input'],0);self.assertIsNone(s['swr'])
  with patch('live.time.monotonic',return_value=104):
   s=m.snapshot();self.assertEqual(s['connection'],'Stale');self.assertIsNone(s['forward'])
  d.feed(b'PTTON;');m.state={**d.state,'connection':'Connected','_received':99,'_measurement':10}
  with patch('live.time.monotonic',return_value=100):self.assertIsNone(m.snapshot()['forward'])
 def test_startup_does_not_invent_idle_zero(self):
  from decoder import Decoder
  d=Decoder();d.feed(b'CON;TE63;');m=Monitor(allow_hardware=True);m.state={**d.state,'connection':'Connected','_received':99}
  with patch('live.time.monotonic',return_value=100):self.assertIsNone(m.snapshot()['forward'])
 def test_binary_measurement_clears_idle_latch(self):
  from decoder import Decoder
  d=Decoder();d.feed(b'PTTOFF;');self.assertTrue(d.state['rf_idle_confirmed'])
  d.feed(b'='+bytes.fromhex('99050615fefe362b')+b';');self.assertFalse(d.state['rf_idle_confirmed']);self.assertEqual(d.state['forward'],1433)
 def test_rf_without_transmit_start_message(self):
  from decoder import Decoder
  d=Decoder();d.feed(b'CON;='+bytes.fromhex('99050615fefe362b')+b';')
  self.assertTrue(d.state['transmitting']);self.assertEqual(d.state['status'],'Unknown')
  m=Monitor(allow_hardware=True);m.state={**d.state,'connection':'Connected','_received':time.monotonic(),'_measurement':time.monotonic()}
  with self.assertRaises(ValueError):m.command('toggle','request-123')
  d.feed(b'PTTOFF;');self.assertFalse(d.state['transmitting']);self.assertTrue(d.state['rf_idle_confirmed'])
 def test_zero_measurement_does_not_clear_transmit_start(self):
  from decoder import Decoder
  d=Decoder();d.feed(b'PTTON;='+bytes.fromhex('00000000fefe362b')+b';');self.assertTrue(d.state['transmitting'])
  d.feed(b'PTTOFF;');self.assertFalse(d.state['transmitting'])
 def test_input_rf_without_forward_power(self):
  from decoder import Decoder
  d=Decoder();d.feed(b'='+bytes.fromhex('00000001fefe362b')+b';');self.assertTrue(d.state['transmitting'])
 def test_idle_status_query_refreshes_mode_without_operating_commands(self):
  clock=[100.0];m=Monitor(allow_hardware=True)
  class PollSocket(FakeSocket):
   def recv(self,n):
    if self.sent.count(b'C')>=2:return b'COFF;'
    self.reads+=1
    if self.reads==1:return b'CON;'
    clock[0]+=2.1
    if self.reads==2:return b'ST1110- HEXBEAM;'
    if self.reads==3:return b'ST1100- HEXBEAM;'
    m.stop.set();return b'TE63;'
  sock=PollSocket(m)
  with patch('live.socket.create_connection',return_value=sock),patch('live.time.monotonic',side_effect=lambda:clock[0]):m.run()
  self.assertGreaterEqual(sock.sent.count(b'?'),2);self.assertTrue(set(sock.sent)<={b'C',b'?',b'#',b'F',b'1'})
 def test_high_power_off_refreshes_antenna_with_band(self):
  clock=[100.0];m=Monitor(allow_hardware=True);m.settings['model']='OM-3501A'
  class BandSocket(FakeSocket):
   def recv(self,n):
    if self.sent.count(b'C')>=2:return b'COFF;'
    self.reads+=1
    if self.reads==1:return b'CON;'
    if self.reads==2:return b'ST2000- DOUBLET;PTTOFF;'
    if self.reads==3:
     clock[0]+=5.1
     return b'FR07074;'
    if self.reads==4:
     self.assert_status_query()
     clock[0]+=.2
     return b'FR21074;'
    if self.reads==5:
     state=m.snapshot()
     self.interim=(state['antenna_name'],state['frequency_khz'])
     clock[0]+=.2
     return b'ST1000- HEXBEAM;'
    state=m.snapshot()
    self.monitor.stop.set()
    self.final=(state['status'],state['antenna_name'],state['frequency_khz'])
    return b'TE26;'
   def assert_status_query(self):
    if self.sent[-2:] != [b'?',b'F']:raise AssertionError(self.sent)
  sock=BandSocket(m)
  with patch('live.socket.create_connection',return_value=sock),patch('live.time.monotonic',side_effect=lambda:clock[0]):m.run()
  self.assertEqual(sock.interim,('DOUBLET',7074))
  self.assertEqual(sock.final,('Off','HEXBEAM',21074))
  self.assertEqual(sock.sent.count(b'?'),2)
  self.assertTrue(set(sock.sent)<={b'C',b'?',b'#',b'F',b'1'})
 def test_off_band_pair_handles_antenna_first_or_missing(self):
  previous=(7074,'DOUBLET',None)
  poll=(100,previous)
  self.assertEqual(off_band_readings({'frequency_khz':7074,'antenna_name':'HEXBEAM'},{'antenna_name':101},poll,102),previous)
  data={'frequency_khz':21074,'antenna_name':'DOUBLET'}
  self.assertEqual(off_band_readings(data,{'frequency_khz':101},poll,102),previous)
  self.assertEqual(off_band_readings(data,{'frequency_khz':101},poll,103),(21074,None,None))
  data['antenna_name']=''
  self.assertEqual(off_band_readings(data,{'frequency_khz':102,'antenna_name':101},poll,102),(21074,'',None))
 def test_fresh_general_telemetry_cannot_refresh_expired_rf_state(self):
  m=Monitor(allow_hardware=True)
  m.state={'connection':'Connected','status':'Operate','transmitting':True,'_received':99,'_measurement':90,'_field_times':{'rf':90,'temperature_c':99},'temperature_c':32,'forward':2474,'input':21,'autotune_phase':'succeeded','autotune_saved':True}
  with patch('live.time.monotonic',return_value=100):
   s=m.snapshot();self.assertEqual(s['connection'],'Connected');self.assertIsNone(s['transmitting']);self.assertTrue(s['rf_state_unknown']);self.assertEqual(s['rf_age_seconds'],10);self.assertIsNone(s['forward']);self.assertEqual(s['temperature_c'],32)
   self.assertTrue(m.state['transmitting'],'Snapshot must not clear the internal RF guard')
   with self.assertRaisesRegex(ValueError,'Stop transmission'):m.command('toggle','stale-rf-123',expected_mode='Operate')
 def test_fresh_explicit_ptt_state_has_its_own_freshness(self):
  from decoder import Decoder
  d=Decoder();d.feed(b'PTTON;');self.assertEqual(d.field_revisions['rf'],1)
  m=Monitor(allow_hardware=True);m.state={**d.state,'connection':'Connected','_received':99,'_measurement':80,'_field_times':{'rf':99}}
  with patch('live.time.monotonic',return_value=100):
   s=m.snapshot();self.assertTrue(s['transmitting']);self.assertFalse(s['rf_state_unknown']);self.assertIsNone(s['forward'])
  d.feed(b'PTTOFF;');m.state={**d.state,'connection':'Connected','_received':99,'_measurement':80,'_field_times':{'rf':99}}
  with patch('live.time.monotonic',return_value=100):
   s=m.snapshot();self.assertFalse(s['transmitting']);self.assertFalse(s['rf_state_unknown']);self.assertEqual(s['forward'],0)
if __name__=='__main__':unittest.main()
