"""OM Power Control monitor, session worker and local UI."""
import argparse,errno,json,socket,threading,time,secrets,tempfile,signal,os
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from decoder import Decoder
from cat_recovery import Recovery, supported as cat_supported
SLOW_FIELDS=('plate_a','plate_v','screen_v','heater_a_v','heater_b_v','mains_v','temperature_c','grid_a_v','grid_b_v')
# Seconds an amplifier alert stays visible after it was last received (None: until reconnect).
# HF/HVF stay latched for this session: silence is not confirmed recovery.
# Recover on the amplifier, then reconnect to establish a new session; never auto-reset.
ALERT_TTL={'warning':30,'limit':30,'hard_fault':None,'hv_fault':None,'soft_start':60}
from decoder import SERIOUS_FAULTS as FAULT_KINDS
FAULT_TITLES={'hv_fault':'High-voltage fault','hard_fault':'Hard fault'}
# Seconds after session setup that operating commands wait for the INFO reply to identify the model,
# so a command cannot reach an amplifier whose reported model turns out to be monitoring only.
IDENTIFY_SECONDS=5
EXTRA_FIELDS=(*SLOW_FIELDS,'screen_ma','frequency_khz')
HELD_FIELDS=(*SLOW_FIELDS,'frequency_khz')
ANTENNA_PAIR_WAIT_SECONDS=3

def off_band_readings(state,field_times,poll,now):
 frequency,antenna,number=(state.get(key) for key in ('frequency_khz','antenna_name','antenna_number'))
 if poll is None:return frequency,antenna,number
 started,previous=poll
 frequency_updated=field_times.get('frequency_khz',-1)>started
 antenna_updated=field_times.get('antenna_name',-1)>started
 if frequency_updated and antenna_updated:return frequency,antenna,number
 if not frequency_updated or now-started<ANTENNA_PAIR_WAIT_SECONDS:return previous
 # Frequency is still useful if the status reply is missing. Don't pair a
 # changed frequency with an antenna from before the poll.
 return (frequency,None,None) if frequency!=previous[0] else previous
from controls import Controls,blocked,BASIC_ACTIONS,MANUAL_ACTIONS,ANTENNA_ACTIONS,antenna_choices
import settings,admin_password
from profiles import profile as model_profile,resolve as resolve_profile
from collections import deque
from session_protocol import amplifier_session

# Opening the TCP connection can fail while macOS is still asking for Local Network access (first launch)
# and succeed once it is approved, so retry those failures, and only those, for a short while.
CONNECT_RETRY_SECONDS=60
CONNECT_RETRY_DELAY=2
TELEMETRY_RECOVERY_SECONDS=180
TELEMETRY_RETRY_DELAY=5
TELEMETRY_RECOVERY_COOLDOWN=60
TELEMETRY_RETRY_NOTE='Amplifier readings stopped. Retrying for up to 3 minutes…'
TELEMETRY_RETRY_EXPIRED='Automatic reconnect timed out after 3 minutes. Exit the amplifier Network screen and click Connect.'
RECOVER_TELEMETRY=object()

class TelemetryTimeout(TimeoutError):
 pass

CONNECT_RETRY_NOTE='Waiting for network access to the amplifier. If macOS asks, choose Allow (System Settings > Privacy & Security > Local Network).'
RETRY_ERRNOS=frozenset((errno.EHOSTUNREACH,errno.ENETUNREACH,errno.ETIMEDOUT,errno.ECONNREFUSED))
def retryable_connect_error(error):
 return isinstance(error,(socket.timeout,TimeoutError)) or (isinstance(error,OSError) and error.errno in RETRY_ERRNOS)

def simulation_model(model,hardware,current):
 """Validated model label for the --model option, which only applies to the offline simulator."""
 if hardware:raise ValueError('--model only applies to --simulate; set the model in Connection & station')
 return settings.validate({**current,'model':model})['model']

def alert_age(state,now):
 """Return the active alert and seconds since it was last received, or (None, None) once expired."""
 alert=state.get('alert')
 if not alert:return None,None
 age=now-state.get('_field_times',{}).get('alert',now)
 ttl=ALERT_TTL.get(alert.get('kind'),30)
 return (None,None) if ttl is not None and age>ttl else (alert,round(age,1))

def active_fault(state,now):
 """Most serious fault still in force and seconds since it was last received, or (None, None).

 Faults are tracked apart from warnings: a later WGx/FAx never clears one."""
 faults=state.get('faults') or {};times=state.get('_field_times',{})
 for kind in FAULT_KINDS:
  fault=faults.get(kind)
  if not fault:continue
  age=now-times.get('fault:'+kind,now);ttl=ALERT_TTL.get(kind)
  if ttl is None or age<=ttl:return {**fault,'title':FAULT_TITLES[kind]},round(age,1)
 return None,None

def readiness_requirement(step,state):
 """Require the exact acknowledged state at each authorized no-RF step."""
 sequence=(('toggle',b'O','Standby',None),('autotune',b'L','Operate',None),('autotune',b'&','Operate',('entered','waiting')),('autotune-exit',b'*','Operate',('waiting',)),('toggle',b'O','Operate',('cancelled',)))
 if not 0<=step<len(sequence):raise ValueError('No-RF readiness test is complete; further commands are blocked')
 action,data,mode,phases=sequence[step]
 if state.get('transmitting') is not False:raise ValueError('No-RF readiness test requires an idle radio')
 if state.get('status')!=mode or (phases is not None and state.get('autotune_phase') not in phases):raise ValueError('No-RF readiness test state changed; no command was sent')
 return action,data,mode if action=='toggle' else None

class Monitor:
 def __init__(self,simulate=False,allow_hardware=False,read_only=False,mode_test=False,power_test=False,readiness_test=False,tune_test=False,trace=None):
  if sum(map(bool,(read_only,mode_test,power_test,readiness_test,tune_test)))>1:raise ValueError('Choose one amplifier access policy')
  self.lock=threading.Lock();self.stop=threading.Event();self.thread=None;self.settings=settings.load();self.controls=Controls();self.state={'connection':'Disconnected'};self.connection_history=deque(maxlen=32);self.command_history=deque(maxlen=64)
  self.cat=Recovery()
  self.simulate=simulate;self.allow_hardware=allow_hardware;self.read_only=read_only;self.simulator=None
  self.mode_test=mode_test;self.mode_test_sent=0
  self.power_test=power_test;self.power_test_sent=0
  self.readiness_test=readiness_test;self.readiness_test_sent=0
  self.tune_test=tune_test;self.tune_test_counts={}
  self.trace=trace;self.identify_until=None
  if tune_test:self.settings['share_dxc']=False
  if simulate:
   from simulator import simulator_for
   self.simulator=simulator_for(self.settings.get('model'));self.settings.update(host='simulation',auto_connect=False,share_dxc=False)
 def snapshot(self):
  with self.lock:s={**self.state,'cat_recovery_status':self.cat.message if self.settings.get('auto_cat_recovery') and self.state.get('connection')=='Connected' else '','simulated':self.simulate,'read_only':self.read_only,'mode_test':self.mode_test,'mode_test_sent':self.mode_test_sent,'power_test':self.power_test,'power_test_sent':self.power_test_sent,'readiness_test':self.readiness_test,'readiness_test_sent':self.readiness_test_sent,'control':self.controls.view(),'settings':dict(self.settings),'connection_history':list(self.connection_history),'command_history':list(self.command_history)}
  if not any((self.read_only,self.mode_test,self.power_test,self.readiness_test,self.tune_test)):
   s['antenna_selector']=antenna_choices(s,time.monotonic())
   if s['settings'].get('auto_cat_recovery') and s.get('connection')=='Connected' and s.get('info') and not cat_supported(s['info']):
    s['cat_recovery_status']='CAT recovery is unavailable for this amplifier or firmware version.'
  s.pop('antenna_settings',None);s.pop('antenna_idle_port',None)
  field_times=s.pop('_field_times',{})
  band_poll=s.pop('_band_poll',None)
  now=time.monotonic();age=now-s.pop('_received',now)
  s['age_seconds']=round(age,1)
  s['manual_tuning']=self.control_state()['manual_tuning']
  s['admin_password_saved']=admin_password.exists()
  s['sim_features']=list(self.simulator.FEATURES) if self.simulate and self.simulator else []
  s['tune_test']=self.tune_test;s['tune_test_counts']={k.decode('ascii'):v for k,v in self.tune_test_counts.copy().items()}
  s['autotune_age_seconds']=round(now-field_times.get('autotune',now),1)
  profile,s['model_notice']=resolve_profile(s.get('settings',{}).get('model'),s.get('info'))
  if s['connection']=='Connected':
   # The badge tolerates short gaps independently of RF data and control freshness.
   badge_limit=profile.get('connection_badge_seconds',profile['fresh_seconds'])
   s['badge_connection']='Stale' if age>badge_limit else 'Connected'
   if age>profile['fresh_seconds']:s['connection']='Stale'
  measurement_received=s.pop('_measurement',None)
  measurement_age=now-(measurement_received if measurement_received is not None else 0)
  # Fresh temperatures/status do not refresh an old RF-active indication.
  # Keep the internal RF latch and command guard; expose expired RF as unknown.
  rf_received=field_times.get('rf',measurement_received)
  rf_age=now-rf_received if rf_received is not None else None
  s['rf_age_seconds']=round(rf_age,1) if rf_age is not None else None
  s['rf_state_unknown']=s.get('transmitting') is True and (rf_age is None or rf_age>3)
  if s['rf_state_unknown']:s['transmitting']=None
  if s['connection']!='Connected':
   s.update(forward=None,reflected=None,swr=None,input=None)
  elif s.get('rf_idle_confirmed') is True and not s.get('transmitting'):
   s.update(forward=0,reflected=0,swr=None,input=0)
  elif measurement_age>3:
   s.update(forward=None,reflected=None,swr=None,input=None)
  s['model_profile']=profile
  # Profiles that hold slow readings keep the last value while the link is up or merely delayed.
  # RF-derived values (screen_ma) never hold, so the transmit guard keeps its strict timeout.
  hold=s['model_profile'].get('hold_slow_readings') is True and s['connection'] in ('Connected','Stale')
  slow_reading_seconds=profile.get('slow_reading_seconds')
  slow_link=s['connection'] in ('Connected','Stale')
  for key in EXTRA_FIELDS:
   if hold and key in HELD_FIELDS:continue
   received=field_times.get(key)
   if slow_reading_seconds is not None and (key in SLOW_FIELDS or key=='frequency_khz'):
    limit=12 if key=='frequency_khz' else slow_reading_seconds
    if not slow_link or received is None or now-received>limit:s[key]=None
    continue
   limit=12 if key=='frequency_khz' else 3
   if s['connection']!='Connected' or received is None or now-received>limit:s[key]=None
  off_model=profile.get('name')=='OM-3501A' and s.get('status')=='Off'
  if s.get('status')=='Off' and slow_link and band_poll is not None and s.get('frequency_khz') is not None:
   s['frequency_khz'],s['antenna_name'],s['antenna_number']=off_band_readings(s,field_times,band_poll,now)
  # Keep the last reported name through the same short gap as the link badge.
  off_antenna_hold=off_model and s.get('badge_connection')=='Connected'
  if s['connection']!='Connected' and not off_antenna_hold:
   antenna_received=field_times.get('antenna_name')
   if not slow_link or slow_reading_seconds is None or antenna_received is None or now-antenna_received>slow_reading_seconds:
    s['antenna_name']=None
  for sign_key,key in (('grid_a_sign','grid_a_v'),('grid_b_sign','grid_b_v')):
   if s['model_profile'].get(sign_key)==-1 and s.get(key) is not None:s[key]=0.0-s[key]
  if s['model_profile'].get('screen_v_zero_while_warming') is True and s.get('status')=='Warming up' and s.get('screen_v') is not None:s['screen_v']=0.0
  if profile.get('grid_zero_when_off') is True and s.get('status')=='Off':
   for key in ('grid_a_v','grid_b_v'):
    if s.get(key) is not None:s[key]=0.0
  s['alert'],s['alert_age_seconds']=alert_age({**s,'_field_times':field_times},now)
  s['fault'],s['fault_age_seconds']=active_fault({**s,'_field_times':field_times},now);s.pop('faults',None)
  s['model_pending']=self.identify_until is not None and not s.get('info') and now<self.identify_until and s['connection'] in ('Connected','Waiting for amplifier data')
  s['grid_v']=s['grid_a_v']-s['grid_b_v'] if s.get('grid_a_v') is not None and s.get('grid_b_v') is not None else None
  if s.get('forward') is None or s.get('input') is None:s['gain_db']=None
  return s
 def record_connection(self,event):
  with self.lock:self.connection_history.append({'time':round(time.time(),3),'event':event})
 def trace_decoded(self,decoder,stage='stream'):
  if self.trace is not None:self.trace.record('decoded',stage=stage,tokens=decoder.tokens,buffer_bytes=len(decoder.buffer),measurement_revision=decoder.measurement_revision,transmitting=decoder.state.get('transmitting'),rf_idle_confirmed=decoder.state.get('rf_idle_confirmed'),rf_idle_source=decoder.state.get('rf_idle_source'),autotune_phase=decoder.state.get('autotune_phase'))
 def profile_now(self):
  """Profile in force: the model the amplifier reported, else the model label."""
  return resolve_profile(self.settings.get('model','OM-3501A'),self.state.get('info'))[0]
 def settle(self):
  """Let a session that is closing finish, so settings and a new connection do not race its shutdown."""
  thread=self.thread
  if thread and self.stop.is_set() and thread is not threading.current_thread():thread.join(2)
 def connect(self):
  self.settle()
  with self.lock:
   if not self.simulate and not self.allow_hardware:raise ValueError('Hardware access is disabled. Explicit operator approval is required before launching with --hardware.')
   if self.thread and self.thread.is_alive():return
   if self.mode_test and self.mode_test_sent:raise ValueError('Mode test already sent a command; reconnecting cannot reauthorize the test')
   if self.power_test and self.power_test_sent:raise ValueError('Power-cycle test already sent a command; reconnecting cannot reauthorize the test')
   if self.readiness_test and self.readiness_test_sent:raise ValueError('Readiness test already sent a command; reconnecting cannot reauthorize the test')
   if self.tune_test and self.tune_test_counts:raise ValueError('RF tune test already sent a command; reconnecting cannot reauthorize the test')
   if not self.settings['host']:raise ValueError('Set and save the amplifier address before connecting')
   self.stop.clear();self.controls=Controls();self.state={'connection':'Connecting'}
   if self.simulate:
    from simulator import simulator_for
    self.simulator=simulator_for(self.settings.get('model'))
   self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
 def configure(self,value):
  self.settle()
  with self.lock:
   value=settings.validate({**self.settings,**value})
   active=self.thread and self.thread.is_alive()
   if active and any(value[k]!=self.settings[k] for k in ('host','port','model')):raise ValueError('Disconnect before changing amplifier address, port or model')
   if self.cat.phase and (value['k4_host']!=self.settings['k4_host'] or value['auto_cat_recovery']!=self.settings['auto_cat_recovery']):
    if value['auto_cat_recovery']:raise ValueError('Wait for CAT recovery to finish before changing the radio')
   self.settings=settings.save(value)
 def configure_display(self,value):
  if not isinstance(value,dict) or len(value)!=1 or not set(value)<= {'secondary_measurement','language',*settings.TUNE_NOTICE_KEYS}:raise ValueError('Choose a display preference')
  with self.lock:self.settings=settings.save({**self.settings,**value})
 def trace_command(self,phase,pending,message=''):
  if pending:self.command_history.append({'time':round(time.time(),3),'phase':phase,'source':pending.get('source','standalone'),'action':pending.get('action'),'id':pending.get('id'),'message':message[:300]})
 def command(self,action,key,expected_mode=None,source='standalone',password=None,use_saved=False,remember=False,antenna_context=None):
  with self.lock:
   pending={'action':str(action)[:20],'id':str(key)[:100],'source':'DXC' if source=='DXC' else 'standalone'}
   try:
    if self.cat.phase and self.cat.phase!='verify':raise ValueError('Wait for CAT recovery to finish')
    if self.read_only:raise ValueError('Read-only telemetry: operating and tuning commands are blocked')
    if action in ANTENNA_ACTIONS and any((self.mode_test,self.power_test,self.readiness_test,self.tune_test)):
     raise ValueError('Antenna selection is unavailable in the restricted test session')
    if action in MANUAL_ACTIONS and source!='standalone':raise ValueError('Manual tuning is available only in the standalone app')
    if self.tune_test:
     from session_protocol import TuneTestSocket
     wire={'toggle':b'O','autotune':b'L','autotune-stop':b'8','autotune-exit':b'*'}.get(action)
     if wire is None or source!='standalone':raise ValueError('RF tune test blocks power and shared controls')
     if key not in self.controls.seen:
      if self.tune_test_counts.get(wire,0)>=TuneTestSocket.LIMITS[wire]:raise ValueError('Single RF tune test command allowance exhausted')
      if action=='toggle' and (expected_mode!=('Standby' if self.tune_test_counts.get(b'O',0)==0 else 'Operate') or self.state.get('status')!=expected_mode):raise ValueError('RF tune test requires Standby -> Operate -> Standby')
      if action!='toggle' and self.tune_test_counts.get(b'O',0)!=1:raise ValueError('Select Operate before tuning')
    if self.readiness_test:
     if source!='standalone' or action not in ('toggle','autotune','autotune-exit'):raise ValueError('No-RF readiness test blocks power, Stop and all unrelated commands')
     duplicate=isinstance(key,str) and key in self.controls.seen
     if not duplicate:
      wanted,_,expected=readiness_requirement(self.readiness_test_sent,self.state)
      if self.readiness_test_sent==2 or action!=wanted or expected_mode!=expected:raise ValueError('No-RF readiness test permits only its next authorized step')
    if self.power_test:
     if action not in ('off','on') or source!='standalone':raise ValueError('Power-cycle test permits only shutdown then power-on; Operate and tuning are blocked')
     duplicate=isinstance(key,str) and key in self.controls.seen
     if not duplicate:
      if self.power_test_sent>=2:raise ValueError('Power-cycle test is complete; further commands are blocked')
      wanted,mode=(('off','Standby'),('on','Off'))[self.power_test_sent]
      if action!=wanted or self.state.get('status')!=mode:raise ValueError('Power-cycle test requires Standby before shutdown and confirmed Off after cooling before power-on')
    if self.mode_test:
     if action!='toggle' or source!='standalone':raise ValueError('Mode test permits only the authorized Operate/Standby pair; power and tuning are blocked')
     duplicate=isinstance(key,str) and key in self.controls.seen
     if not duplicate:
      if self.mode_test_sent>=2:raise ValueError('Operate/Standby test is complete; further commands are blocked')
      if expected_mode!=('Standby' if self.mode_test_sent==0 else 'Operate'):raise ValueError('Mode test requires Standby to Operate, then Operate to Standby')
    if blocked(self.control_state(),action):raise ValueError('Monitoring only: controls are unverified for this model' if action in BASIC_ACTIONS else 'Monitoring only: tuning is not verified for this model')
    duplicate=key in self.controls.seen if isinstance(key,str) else False
    needs_password=action=='manual-start' or (action=='autotune' and self.profile_now().get('tune_password') is True)
    if needs_password and (self.readiness_test or self.tune_test):raise ValueError('Restricted tuning test does not permit the admin password handshake; use the standalone test app')
    from_saved=bool(needs_password and use_saved and not password)   # only a password read from the file counts as the saved one
    if from_saved:
     password=admin_password.read()
     if password is None:raise ValueError('No admin password is saved; enter it')
    if needs_password and not password and key not in self.controls.seen:raise ValueError('Enter the admin password to unlock tuning')
    self.controls.request(action,key,self.control_state(),expected_mode,password if needs_password else None,stored=from_saved,antenna_context=antenna_context)
    if needs_password and password and remember and not use_saved and not duplicate:
     self.controls.pending['remember_password']=password
   except ValueError as exc:self.trace_command('rejected',pending,str(exc));raise
   if self.controls.pending and not duplicate:self.controls.pending['source']=pending['source']
   self.trace_command('duplicate ignored' if duplicate else 'queued',pending,self.controls.message)
 def observe_controls(self,tokens):
  pending=self.controls.pending
  candidate=pending.get('remember_password') if pending and pending.get('unlock')==1 and pending.get('sent') is not None else None
  self.controls.observe(tokens)
  if candidate and self.controls.pending is pending and pending.get('unlock')==2:
   pending.pop('remember_password',None)
   try:admin_password.save(candidate)
   except (ValueError,OSError):pass
 def control_state(self):
  """State handed to Controls, rechecked on every request and again immediately before a queued command is sent.

  fault_active: a serious fault (HF/HVF) is in force, whatever warnings arrived after it.
  controls_verified: the profile in force now, so an INFO reply that identifies a monitoring-only
  model cancels a command queued under the label's profile.
  model_pending: the INFO reply has not arrived yet and the identification wait has not passed."""
  now=time.monotonic();fault,_=active_fault(self.state,now)
  pending=self.identify_until is not None and not self.state.get('info') and now<self.identify_until
  info=self.state.get('info') or {};model=''.join(c for c in str(info.get('model','')).upper() if c.isalnum())
  try:fw=tuple(int(v) for v in info.get('firmware','').split('.'))
  except (ValueError,AttributeError):fw=()
  manual=model in ('OM3501A','OM2501A','OM4001A') and fw>=(3,16)
  return {**self.state,'manual_tuning':manual,'fault_active':fault is not None,'controls_verified':self.profile_now()['controls_verified'] is True,'basic_controls':self.profile_now().get('basic_controls') is True,'stop_exits_tuning':self.profile_now().get('stop_exits_tuning') is True,'tune_password':self.profile_now().get('tune_password') is True,'model_pending':pending}
 def disconnect(self):
  with self.lock:
   self.stop.set()
   if self.thread and self.thread.is_alive():self.state={'connection':'Disconnecting'}
 def run(self):
  retry_until=time.monotonic()+CONNECT_RETRY_SECONDS
  recovery_until=None
  while not self.stop.is_set():
   if recovery_until is not None and time.monotonic()>=recovery_until:
    self.record_connection(TELEMETRY_RETRY_EXPIRED)
    with self.lock:self.state={'connection':'Disconnected','error':TELEMETRY_RETRY_EXPIRED}
    return
   outcome=self.run_once(retry_until,recovery_until)
   if not outcome:return
   if outcome is RECOVER_TELEMETRY:
    retry_until=None
    recovery_until=time.monotonic()+TELEMETRY_RECOVERY_SECONDS
   delay=CONNECT_RETRY_DELAY if recovery_until is None else min(TELEMETRY_RETRY_DELAY,max(0,recovery_until-time.monotonic()))
   self.stop.wait(delay)
  with self.lock:self.state={**self.state,'connection':'Disconnected'}
 def run_once(self,retry_until=None,recovery_until=None):
  """Run a session and report whether startup or telemetry recovery should retry."""
  dec=Decoder();received=time.monotonic();measurement=0;field_times={};tcp_connected=[False];first_telemetry=None
  def record(event):
   if event=='TCP connected':tcp_connected[0]=True
   self.record_connection(event)
  try:
   if self.simulate:
    from simulator import simulated_session
    session=simulated_session(self.simulator,self.stop,self.record_connection)
   else:
    if not self.allow_hardware:raise ValueError('Hardware access is disabled')
    session=amplifier_session((self.settings['host'],self.settings['port']),self.stop,record,read_only=self.read_only,mode_test=self.mode_test,power_test=self.power_test,readiness_test=self.readiness_test,trace=self.trace)
   with session as (sock,handshake), self.cat.session(sock):
    if self.tune_test:
     from session_protocol import TuneTestSocket
     sock=TuneTestSocket(sock,self.record_connection,self.tune_test_counts)
    if self.readiness_test:
     from session_protocol import ReadinessTestSocket
     if not isinstance(sock,ReadinessTestSocket):sock=ReadinessTestSocket(sock,self.record_connection)
    if self.power_test:
     from session_protocol import PowerCycleTestSocket
     if not isinstance(sock,PowerCycleTestSocket):sock=PowerCycleTestSocket(sock,self.record_connection)
    if self.mode_test:
     from session_protocol import ModeTestSocket
     if not isinstance(sock,ModeTestSocket):sock=ModeTestSocket(sock,self.record_connection)
    if self.read_only:
     from session_protocol import ReadOnlySocket
     if not isinstance(sock,ReadOnlySocket):sock=ReadOnlySocket(sock,self.record_connection)
    dec.feed(handshake)
    self.trace_decoded(dec,'handshake')
    # The data timeout starts when session setup completes, not before TCP/setup.
    received=time.monotonic()
    sock.sendall(b'?');sock.sendall(b'1')   # 1: one INFO request (model, firmware, hours) per connection
    fan_queried=False;next_antenna_settings=0;next_exit_status=0;next_poll=0;next_frequency=0;next_status=time.monotonic()+2;band_poll=None
    with self.lock:self.state={'connection':'Waiting for amplifier data','_received':received};self.identify_until=received+IDENTIFY_SECONDS
    tokens=[]
    while not self.stop.is_set():
     now=time.monotonic()
     enabled=(self.settings.get('auto_cat_recovery') and not any((self.simulate,self.read_only,self.mode_test,self.power_test,self.readiness_test,self.tune_test))
              and cat_supported(dec.state.get('info')))
     if enabled or self.cat.phase or self.cat.radio.sock or self.cat.candidate:
      self.cat.tick(self,sock,tokens,now)
     tokens=[]
     if now-received>10:raise TelemetryTimeout('No amplifier data for 10 seconds')
     with self.lock:
      previous=self.controls.pending;self.controls.tick()
      if previous and self.controls.pending is None:self.trace_command('uncertain',previous,self.controls.message)
      previous=self.controls.pending;command=None if self.read_only else self.controls.take(self.control_state())
      if previous and self.controls.pending is None:self.trace_command('cancelled',previous,self.controls.message)
     if command:
      if self.readiness_test:
       _,wanted,_=readiness_requirement(self.readiness_test_sent,self.state)
       if command!=wanted:raise ValueError('No-RF readiness socket policy blocked an unauthorized command')
       self.readiness_test_sent+=1
      if self.power_test:
       if self.power_test_sent>=2:raise ValueError('Power-cycle test command budget exhausted')
       wanted,mode=((b'Z','Standby'),(b'Y','Off'))[self.power_test_sent]
       if command!=wanted or self.state.get('status')!=mode:raise ValueError('Power-cycle socket policy blocked an unauthorized or out-of-order command')
       self.power_test_sent+=1
      if self.mode_test:
       if command!=b'O' or self.mode_test_sent>=2 or self.state.get('status')!=('Standby' if self.mode_test_sent==0 else 'Operate'):raise ValueError('Mode-test socket policy blocked an unauthorized command')
       self.mode_test_sent+=1
      if self.trace is not None and self.controls.last_secret:self.trace.redact_next=True   # the password must never reach a trace file
      sock.sendall(command);next_status=now+2
      with self.lock:self.trace_command('sent',self.controls.pending)
     if now>=next_status and self.cat.phase in (None,'verify') and not command and not dec.state.get('transmitting') and dec.state.get('status') not in ('Warming up','Cooling down','Off') and dec.state.get('tune_mode')!='manual' and dec.state.get('autotune_phase') not in ('entered','waiting','tuning','unknown','aborted'):
      with self.lock:waiting=self.controls.pending is not None
      if not waiting:sock.sendall(b'?')
      next_status=now+2
     if now>=next_poll and self.cat.phase in (None,'verify'):
      sock.sendall(b'#');next_poll=now+1
     with self.lock:asking=not command and self.controls.wants_status()
     if asking and now>=next_exit_status and not dec.state.get('transmitting'):
      sock.sendall(b'?');next_exit_status=now+1.5
      with self.lock:self.controls.status_requested()
     if not fan_queried and not command and not (self.read_only or self.mode_test or self.power_test or self.readiness_test or self.tune_test) and dec.state.get('info') and not dec.state.get('transmitting'):
      # 2: one read of the auxiliary fan mode per connection, once INFO shows the model has that command.
      fan_queried=True
      if resolve_profile(self.settings.get('model'),dec.state.get('info'))[0].get('fan_control') is True:sock.sendall(b'2')
     with self.lock:waiting=self.controls.pending is not None
     if now>=next_antenna_settings and not self.cat.phase and not waiting and not command and not any((self.read_only,self.mode_test,self.power_test,self.readiness_test,self.tune_test)):
      info=dec.state.get('info') or {}
      if (info.get('model','').replace('-','').upper()=='OM3501A' and info.get('firmware') in ('03.42','3.42')
          and dec.state.get('transmitting') is False and not dec.state.get('tune_mode')):
       sock.sendall(b'$');next_antenna_settings=now+30
     if now>=next_frequency and self.cat.phase in (None,'verify') and not command and not waiting and dec.state.get('tune_mode')!='manual' and dec.state.get('autotune_phase') not in ('entered','waiting','tuning','unknown','aborted'):
      # The startup status can outlive a band change while high power is off.
      # Refresh the antenna with the existing frequency poll, once it has a reading.
      if (dec.state.get('status')=='Off' and dec.state.get('transmitting') is False
          and dec.state.get('frequency_khz') is not None
          and (enabled or resolve_profile(self.settings.get('model'),dec.state.get('info'))[0].get('name')=='OM-3501A')):
       band_poll=(now,off_band_readings(dec.state,field_times,band_poll,now))
       sock.sendall(b'?')
      sock.sendall(b'F');next_frequency=now+(1 if enabled and dec.state.get('status') in ('Off','Standby') else 5)
     try:data=sock.recv(8192)
     except socket.timeout:
      if time.monotonic()-received>10:raise TelemetryTimeout('No amplifier data for 10 seconds')
      continue
     if not data:raise ConnectionError('Amplifier closed the connection')
     revision=dec.measurement_revision;field_revisions=dict(dec.field_revisions)
     updates=dec.feed(data)
     tokens=dec.tokens
     if dec.state.get('status')!='Off':band_poll=None
     self.trace_decoded(dec)
     session_replies=[token for token in dec.tokens if token in ('CON','COFF')]
     if session_replies:
      self.record_connection('Remote session update: '+' -> '.join(session_replies))
      if session_replies[-1]=='COFF':raise ConnectionError('Amplifier remote session closed (COFF); reconnect to re-establish communication')
     # Session acknowledgments alone do not establish live amplifier telemetry.
     if updates and (dec.measurement_revision!=revision or any(token not in ('CON','COFF') for token in dec.tokens)):
      received=time.monotonic()
      if first_telemetry is None:first_telemetry=received
      # Only a complete binary frame or explicit transmit-stop confirms fresh power.
      if dec.measurement_revision!=revision:measurement=received
      for key,count in dec.field_revisions.items():
       if field_revisions.get(key)!=count:field_times[key]=received
      with self.lock:
       previous=self.controls.pending;self.observe_controls(dec.tokens)
       if self.controls.rejected_stored:self.controls.rejected_stored=False;admin_password.forget()   # a wrong stored password must not be sent again
       if previous and self.controls.pending is None:self.trace_command('uncertain' if self.controls.uncertain else 'confirmed',previous,self.controls.message)
       self.state={**updates[-1],'connection':'Connected','_received':received,'_measurement':measurement,'_field_times':dict(field_times),'_band_poll':band_poll}
  except Exception as e:
   if recovery_until is not None and first_telemetry is None and not self.stop.is_set() and retryable_connect_error(e):
    self.record_connection('Telemetry reconnect attempt failed ('+str(e)+')')
    with self.lock:self.state={'connection':'Connecting','connect_note':TELEMETRY_RETRY_NOTE}
    return True
   if not tcp_connected[0] and retry_until is not None and time.monotonic()<retry_until and not self.stop.is_set() and retryable_connect_error(e):
    self.record_connection('Connection attempt failed ('+str(e)+'); retrying')
    with self.lock:self.state={'connection':'Connecting','connect_note':CONNECT_RETRY_NOTE}
    return True
   self.record_connection('Connection ended: '+str(e))
   with self.lock:
    previous=self.controls.pending;self.controls.lost()
    if previous:self.trace_command('uncertain' if self.controls.uncertain else 'cancelled',previous,self.controls.message)
    if (isinstance(e,TelemetryTimeout) and first_telemetry is not None
        and (recovery_until is None or time.monotonic()-first_telemetry>=TELEMETRY_RECOVERY_COOLDOWN)
        and not (self.simulate or self.read_only or self.mode_test or self.power_test or self.readiness_test or self.tune_test)
        and not self.stop.is_set() and not previous and not self.controls.uncertain
        and self.state.get('connection')=='Connected'
        and (self.state.get('info') or {}).get('model')=='OM3501A'
        and self.state.get('status') in ('Off','Standby','Operate')
        and self.state.get('transmitting') is False
        and self.state.get('tune_mode') is None
        and self.state.get('manual_phase')!='active'
        and self.state.get('autotune_phase') not in ('entered','waiting','tuning','unknown','aborted')
        and not active_fault(self.state,time.monotonic())[0]):
     self.connection_history.append({'time':round(time.time(),3),'event':'Starting bounded idle telemetry reconnect after timeout'})
     self.state={'connection':'Connecting','connect_note':TELEMETRY_RETRY_NOTE}
     return RECOVER_TELEMETRY
    self.state={**self.state,'connection':'Disconnected','error':str(e)}
  finally:
   if self.stop.is_set():
    with self.lock:
     previous=self.controls.pending;self.controls.lost()
     if previous:self.trace_command('uncertain' if self.controls.uncertain else 'cancelled',previous,self.controls.message)
     self.state={**self.state,'connection':'Disconnected'}
  return False

class Handler(BaseHTTPRequestHandler):
 def setup(self):
  super().setup();self.connection.settimeout(3)
 def log_message(self,*args):pass
 def send(self,status,data,kind='application/json'):
  self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
 def do_GET(self):
  if self.path=='/':self.send(200,self.server.html.encode(),'text/html; charset=utf-8')
  elif self.path=='/state':self.send(200,json.dumps(self.server.monitor.snapshot()).encode())
  else:self.send(404,b'{}')
 def do_POST(self):
  try:
   size=int(self.headers.get('Content-Length','0'))
   if not 0<=size<=2048:raise ValueError('Invalid request size')
   payload=self.rfile.read(size)
   if len(payload)!=size:raise ValueError('Incomplete request')
  except (ValueError,OSError) as exc:
   self.send(400,json.dumps({'error':str(exc)}).encode());return
  if self.headers.get('X-OM-Token')!=self.server.token:self.send(403,b'{}');return
  if self.path=='/connect':
   try:self.server.monitor.connect()
   except ValueError as e:
    self.send(409,json.dumps({'error':str(e)}).encode());return
  elif self.path=='/disconnect':self.server.monitor.disconnect()
  elif self.path=='/admin-password/forget':admin_password.forget()
  elif self.path=='/simulation':
   try:
    if not self.server.monitor.simulate:raise ValueError('Simulation controls are disabled in hardware mode')
    size=int(self.headers.get('Content-Length','0'))
    if not 0<size<=1024:raise ValueError('Invalid simulation input size')
    value=json.loads(payload)
    simulator=self.server.monitor.simulator
    if 'power' in value:
     if type(value['power']) is not bool:raise ValueError('Invalid simulation input')
     simulator.set_power(value['power'])
    elif 'alert' in value:simulator.inject(value['alert'])
    else:simulator.set_input(value['rf'],value.get('scenario','success'))
   except (ValueError,TypeError,KeyError) as e:
    self.send(409,json.dumps({'error':str(e)}).encode());return
  elif self.path in ('/settings','/display-settings'):
   try:
    size=int(self.headers.get('Content-Length','0'))
    if not 0<size<=2048:raise ValueError('Invalid settings size')
    value=json.loads(payload)
    if self.path=='/display-settings':self.server.monitor.configure_display(value)
    else:self.server.monitor.configure(value)
   except (ValueError,TypeError,OSError) as e:
    self.send(409,json.dumps({'error':str(e)}).encode());return
  elif self.path.startswith('/control/'):
   try:
    size=int(self.headers.get('Content-Length','0'))
    if size>1024:raise ValueError('Request too large')
    value=json.loads(payload)
    requested=self.path.rsplit('/',1)[-1]
    options={'antenna_context':value.get('antenna_context')} if requested in ANTENNA_ACTIONS else {}
    self.server.monitor.command(requested,value.get('id'),value.get('expected_mode'),password=value.get('password'),use_saved=value.get('use_saved') is True,remember=value.get('remember') is True,**options)
   except (ValueError,TypeError,AttributeError) as e:
    self.send(409,json.dumps({'error':str(e)}).encode());return
  else:self.send(404,b'{}');return
  self.send(200,b'{}')

def create_server(monitor,port=0,preferences=None):
 server=ThreadingHTTPServer(('127.0.0.1',port),Handler);server.daemon_threads=True;server.monitor=monitor;server.token=secrets.token_urlsafe(32)
 server.html=Path(__file__).with_name('live.html').read_text(encoding='utf-8').replace('__TOKEN__',server.token).replace('__PRESENTATION__',Path(__file__).with_name('presentation.js').read_text(encoding='utf-8'))
 catalog=json.loads(Path(__file__).with_name('translations.json').read_text(encoding='utf-8'))
 server.html=server.html.replace('/*__TRANSLATIONS__*/','omCatalog = '+json.dumps(catalog).replace('<',r'\u003c')+';')
 server.html=server.html.replace('/*__NATIVE_PREFERENCES__*/','window.omPreferences ??= '+json.dumps(preferences or {})+';')
 return server

def main():
 p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=51851)
 mode=p.add_mutually_exclusive_group();mode.add_argument('--simulate',action='store_true');mode.add_argument('--hardware',action='store_true',help='Enable real amplifier access only after explicit operator approval');mode.add_argument('--read-only',action='store_true',help='Real telemetry only; operating and tuning commands blocked')
 p.add_argument('--model',metavar='MODEL',help='Amplifier model label for --simulate, e.g. OM-4001A')
 p.add_argument('--trace',metavar='FILE',help='Save private raw amplifier replies and decoder events to a new JSONL file (hardware modes only)')
 a=p.parse_args()
 hardware=a.hardware or a.read_only
 from instance_lock import InstanceLock,READER_MUTEX
 if not hardware:os.environ.setdefault('OM_SETTINGS_PATH',str(settings.data_directory()/'simulation-settings.json'))
 lock=InstanceLock(settings.location().parent/'instance.lock',name=READER_MUTEX)
 trace=None
 if a.trace:
  if not hardware:p.error('--trace needs --read-only or --hardware')
  from wire_trace import WireTrace
  trace=WireTrace(a.trace)
 server=create_server(Monitor(simulate=not hardware,allow_hardware=hardware,read_only=a.read_only,trace=trace),a.port)
 if a.model:
  try:server.monitor.settings['model']=simulation_model(a.model,hardware,server.monitor.settings)
  except ValueError as exc:p.error(str(exc))
 from dxc_feed import start as start_dxc_feed
 try:feed=start_dxc_feed(server.monitor) if a.hardware and not a.read_only else None
 except OSError:feed=None
 print(f'OM monitor: http://127.0.0.1:{server.server_port}',flush=True)
 def terminate(signum,frame):raise KeyboardInterrupt
 signal.signal(signal.SIGTERM,terminate)
 if not hardware or server.monitor.settings['auto_connect'] or (a.read_only and server.monitor.settings['host']):server.monitor.connect()
 try:server.serve_forever()
 except KeyboardInterrupt:pass
 finally:
  server.monitor.disconnect()
  if server.monitor.thread:server.monitor.thread.join(4)
  if feed:feed.shutdown();feed.server_close()
  server.server_close();lock.close()
  if trace:trace.close()
if __name__=='__main__':main()
