import ipaddress,json,os,re,tempfile,sys
from pathlib import Path
TUNE_NOTICE_KEYS=('skip_auto_tune_notice','skip_manual_tune_notice')
UI_LANGUAGES=('system','en','de','fr','sk')
DEFAULTS={'language':'system',**dict.fromkeys(TUNE_NOTICE_KEYS,False),'host':'','port':10001,'auto_connect':False,'callsign':'','model':'OM-3501A','secondary_measurement':'reflected','share_dxc':False,'auto_cat_recovery':False,'k4_host':''}
def data_directory():
 if sys.platform=='win32':return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData/Local')))/'OM Power Control'
 return Path.home()/'Library/Application Support/OM3501A Control'

def location():return Path(os.environ.get('OM_SETTINGS_PATH',str(data_directory()/'settings.json')))
def validate(value):
 if not isinstance(value,dict):raise ValueError('Invalid connection settings')
 host=str(value.get('host','')).strip();callsign=str(value.get('callsign','')).strip().upper()
 if host and not re.fullmatch(r'[a-zA-Z0-9.\-]{1,253}',host):raise ValueError('Enter a valid host address')
 port=value.get('port')
 if isinstance(port,bool) or not isinstance(port,int) or not 1<=port<=65535:raise ValueError('Port must be between 1 and 65535')
 if not host and value.get('auto_connect') is True:raise ValueError('Set the amplifier address before enabling auto-connect')
 model=str(value.get('model','OM-3501A')).strip().upper()
 if not model or len(model)>40 or any(ord(c)<32 for c in model):raise ValueError('Enter an amplifier model (up to 40 characters)')
 if len(callsign)>24:raise ValueError('Callsign is too long')
 measurement=value.get('secondary_measurement','reflected')
 if measurement not in ('reflected','input','plate_a','gain_db'):raise ValueError('Choose a supported display measurement')
 if 'share_dxc' in value and type(value['share_dxc']) is not bool:raise ValueError('Choose whether to share with DX Caliber')
 recovery=value.get('auto_cat_recovery',False)
 if type(recovery) is not bool:raise ValueError('Choose whether to recover CAT automatically')
 radio=value.get('k4_host','')
 if not isinstance(radio,str):raise ValueError('Enter the radio’s local IPv4 address')
 radio=radio.strip()
 if recovery or radio:
  try:address=ipaddress.IPv4Address(radio)
  except ValueError:raise ValueError('Enter the radio’s local IPv4 address') from None
  if not any(address in ipaddress.ip_network(block) for block in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')) or radio==host:
   raise ValueError('Enter a different local IPv4 address for the radio and amplifier')
 notices={key:value.get(key,False) for key in TUNE_NOTICE_KEYS}
 if any(type(choice) is not bool for choice in notices.values()):raise ValueError('Invalid tuning notice preference')
 language=value.get('language','system')
 if language not in UI_LANGUAGES:raise ValueError('Choose a supported interface language')
 return {'auto_cat_recovery':recovery,'k4_host':radio,'language':language,**notices,'share_dxc':value.get('share_dxc') is True,'secondary_measurement':measurement,'host':host,'port':port,'auto_connect':value.get('auto_connect') is True,'callsign':callsign,'model':model}
def load():
 try:return validate(json.loads(location().read_text()))
 except (OSError,ValueError,TypeError):return dict(DEFAULTS)
def save(value):
 value=validate(value);p=location();p.parent.mkdir(parents=True,exist_ok=True)
 fd,name=tempfile.mkstemp(dir=p.parent,prefix='.settings-')
 try:
  with os.fdopen(fd,'w') as f:json.dump(value,f)
  os.replace(name,p)
 finally:
  if os.path.exists(name):os.unlink(name)
 return value
