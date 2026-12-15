"""Per-model display and control profiles. The model name selects limits; it never selects a protocol."""
import copy,re

# controls_verified: Operate/Standby, power and auto-tune were validated on hardware for this model.
# basic_controls: Operate/Standby and power on/off only (no tuning); set where those were validated or are
# documented by the manufacturer for the model. Tuning needs controls_verified.
# OM Power protocol rev. 4, firmware history. Temporary NO-CAT and restore
# (K/J) are independent of power, tuning, fan and antenna switching controls.
CAT_RECOVERY_MINIMUM = (2, 25)

PROFILES={
 # Slow telemetry can arrive after the three-second RF freshness window. Retain it briefly for display.
 'OM3501A':{'cat_recovery_min':CAT_RECOVERY_MINIMUM,'connection_badge_seconds':5,'slow_reading_seconds':8,'tube_labels':['A','B'],'grid_separate':False,'grid_a_sign':1,'grid_b_sign':1,'hold_slow_readings':False,'screen_v_zero_while_warming':False,'fresh_seconds':3,'grid_zero_when_off':False,'name':'OM-3501A','tune_password':True,'basic_controls':True,'fan_control':True,'min_firmware':[3,16],'full_scale_w':3500,'reflected_max_w':500,'input_max_w':100,'screen_ma_range':[-60,60],'controls_verified':True},
 # Protocol per the manufacturer's rev.4 document (OM4001A matches OM3501A apart from two-tube values).
 # Meter ranges match the vendor's own client; controls stay locked until validated on hardware.
 # OM-2501A: 2,500 W class, same protocol family. Power, fan and auto-tune controls remain disabled.
 'OM2501A':{'cat_recovery_min':CAT_RECOVERY_MINIMUM,'tube_labels':['A','B'],'grid_separate':False,'grid_a_sign':1,'grid_b_sign':1,'hold_slow_readings':False,'screen_v_zero_while_warming':False,'fresh_seconds':3,'grid_zero_when_off':False,'name':'OM-2501A','basic_controls':False,'fan_control':False,'min_firmware':[3,16],'full_scale_w':2500,'reflected_max_w':500,'input_max_w':100,'screen_ma_range':[-60,60],'controls_verified':False},
 # tune_min_input_w: input power at which auto-tune started, per band, measured on one OM-4001A (fw 3.42, 2026-11-16; see
 # AUTOTUNE-INPUT-POWER.md). Single readings, shown as advice only; bands not listed were not measured.
 # stop_exits_tuning (off): after STOP the OM-4001A re-arms on the operator's RF and cycles its PTT relays (2026-11-16 trace).
 # Sending * straight after STOP stopped that, but while PTT was on (against the vendor's advice) the amplifier then kept
 # reporting PTT with frozen readings and never sent PTTOFF, locking the controls (14:11 trace). Off until the vendor
 # client's own Stop sequence is known.
 'OM4001A':{'cat_recovery_min':CAT_RECOVERY_MINIMUM,'name':'OM-4001A','basic_controls':True,'tune_password':True,'stop_exits_tuning':False,'tune_min_input_w':{'15 m':4,'17 m':6,'10 m':7,'20 m':8,'40 m':8,'12 m':11},'fan_control':True,'min_firmware':[3,16],'full_scale_w':5000,'reflected_max_w':250,'input_max_w':100,'screen_ma_range':[-80,80],'controls_verified':True,
  # Tick labels and tube naming follow the vendor client (Ugrid f / Ugrid b, Uheat f / Uheat b).
  'forward_ticks_w':list(range(0,5000,400)),'reflected_ticks_w':list(range(0,251,50)),'input_ticks_w':list(range(0,91,10)),
  'screen_ma_tick_step':20,'tube_labels':['f','b'],'grid_separate':True,
  # The vendor client (v3.41) shows both grids with the opposite sign to the received UGA/UGB values (+136 received, -136 shown;
  # confirmed against a real amp at idle and under drive).
  'grid_a_sign':-1,'grid_b_sign':-1,
  # Keep the last slow reading on screen until the next one arrives (the vendor client does not blank it).
  'hold_slow_readings':True,
  # The amp reports a constant US19 through warm-up (and in Standby); the vendor client shows 0 V while warming.
  'screen_v_zero_while_warming':True,
  # The amp answers the once-a-second # poll only every ~3.2 s (up to ~4.4 s); with the PA off nothing else is sent,
  # so the 3 s default marked the link stale every few seconds. Wait longer before calling the link delayed.
  'fresh_seconds':8,
  # The grid bias supply reads ~140 V with the PA off (raw UGA/UGB); the vendor client shows grid voltages as 0 then.
  'grid_zero_when_off':True},
}
DEFAULT={'basic_controls':False,'tune_password':False,'stop_exits_tuning':False,'fan_control':False,'tube_labels':['A','B'],'grid_separate':False,'grid_a_sign':1,'grid_b_sign':1,'hold_slow_readings':False,'screen_v_zero_while_warming':False,'fresh_seconds':3,'grid_zero_when_off':False,'name':None,'full_scale_w':3500,'reflected_max_w':500,'input_max_w':100,'screen_ma_range':[-60,60],'controls_verified':False,'known':False}

def _lookup(model):
 return PROFILES.get(re.sub(r'[^A-Z0-9]','',str(model or '').upper()))

def profile(model):
 """Profile for a model label; unknown models get the 3500 W scale and monitoring only (no basic controls, no tuning)."""
 p=_lookup(model)
 return {**copy.deepcopy(p),'known':True} if p else copy.deepcopy(DEFAULT)

def supports_cat_recovery(info):
 # Require a hardware INFO reply. Never infer permission from the settings label.
 if not isinstance(info,dict):return False
 model=info.get('model')
 version=info.get('firmware')
 if not isinstance(model,str) or not isinstance(version,str):return False
 if not re.fullmatch(r'OM[- ]?[0-9]{4}[A-Z]',model,re.I|re.ASCII):return False
 minimum=(_lookup(model) or {}).get('cat_recovery_min')
 if not minimum or not re.fullmatch(r'[0-9]{1,3}\.[0-9]{2}',version):return False
 return tuple(map(int,version.split('.'))) >= minimum

def _older(version,minimum):
 try:return tuple(int(x) for x in str(version).split('.'))<tuple(minimum)
 except ValueError:return False

def resolve(label,info):
 """Profile and notice once the amplifier has identified itself (INFO reply).

 A known model reported by the amplifier overrides the label, so a wrong label cannot unlock controls
 that were validated for a different model. An unrecognised reply may keep the display profile, but never operating permission."""
 chosen=profile(label);notes=[]
 if not info:return chosen,''
 reported=info.get('model');detected=_lookup(reported)
 if detected is not None:
  if detected['name']!=chosen.get('name'):
   notes.append('Amplifier reports %s but the model label is %s; using the amplifier\'s profile.'%(reported,label or 'empty'))
   chosen={**copy.deepcopy(detected),'known':True}
 else:
  chosen.pop('cat_recovery_min',None)
  chosen['controls_verified']=False;chosen['basic_controls']=False;chosen['fan_control']=False   # an unrecognised amplifier gets no operating permission at all
  notes.append('Amplifier reports %s, which this app does not recognise; monitoring only, using the display profile for %s.'%(reported,label or 'an unlabelled model'))
 floor=chosen.get('min_firmware')
 if floor and _older(info.get('firmware'),floor):notes.append('Firmware %s is older than %s, the minimum in the protocol document; readings may differ.'%(info.get('firmware'),'.'.join(str(x) for x in floor)))
 return chosen,' '.join(notes)
