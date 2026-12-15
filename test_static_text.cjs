const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const root=__dirname+'/';
const html=fs.readFileSync(root+'live.html','utf8'),script=html.split('<script>')[1].split('</script>')[0].replace('__PRESENTATION__',fs.readFileSync(root+'presentation.js','utf8'));
const nodes={},node=id=>nodes[id]??={options:[{value:'OM-3501A'}],textContent:'',value:'',checked:false,disabled:false,hidden:false,dataset:{},style:{},classList:{toggle(){},remove(){}},setAttribute(){},removeAttribute(){},toggleAttribute(){},showModal(){this.open=true},close(){this.open=false}};
let beeps=0,intervals=0,clears=0;class AudioContext{constructor(){this.state='running';this.currentTime=0}createOscillator(){return {frequency:{},connect(){},start(){beeps++},stop(){}}}createGain(){return {gain:{},connect(){}}}}
let state={connection:'Connected',status:'Operate',age_seconds:0,transmitting:false,autotune_phase:'idle',control:{},settings:{model:'OM-3501A',host:'simulation',port:10001},model_profile:{name:'OM-3501A',controls_verified:true}};
const ctx=vm.createContext({document:{getElementById:node,body:{classList:{toggle(){}}}},window:{AudioContext},localStorage:{getItem(){return null},setItem(){}},crypto:{randomUUID(){return 'alarm-check'}},setTimeout(){},setInterval(){intervals++;return intervals},clearInterval(){clears++},confirm(){return false},fetch:async()=>({ok:true,json:async()=>state})});
vm.runInContext(script,ctx);
(async()=>{
 const refresh=async change=>{state={...state,...change};await vm.runInContext('refresh()',ctx)};
 await new Promise(r=>setImmediate(r));
 await refresh({manual_tuning:true,info:{model:'OM3501A'},autotune_phase:'waiting',frequency_khz:3573,screen_ma:12});
 const watched=['modelName','manualDetail','manualTitle','manualMessage','atTitle','atDetail','atInput','commandMessage','swr','forward','frequency','raw'];
 const writes={};for(const id of watched){const el=node(id);let value=el.textContent;writes[id]=0;Object.defineProperty(el,'textContent',{get(){return value},set(next){writes[id]++;value=next},configurable:true})}
 for(let i=0;i<20;i++)await refresh({});
 for(const id of watched)assert.equal(writes[id],0,id+' must retain its text nodes on an unchanged refresh');
 for(const phase of ['unknown','succeeded']){
  await refresh({autotune_phase:phase,autotune_message:'Unexpected simulated reply',autotune_saved:phase==='succeeded'});const before=writes.atDetail;for(let i=0;i<5;i++)await refresh({});assert.equal(writes.atDetail,before,'composed dialog detail is written once, without a reset/append pulse');
 }
 await refresh({autotune_phase:'idle',transmitting:true,forward:100,reflected:4,swr:1.5,frequency_khz:7100,screen_ma:20});
 assert.equal(node('forward').textContent,'100');assert.equal(node('frequency').textContent,'7.100 MHz');assert.equal(node('swr').textContent,'1.5:1');assert.equal(node('manualScreenValue').textContent,'20 mA');assert.equal(node('manualScreenNeedle').style.left,(100*80/120)+'%');
 assert(writes.forward>0);assert(writes.frequency>0);assert(writes.swr>0);
 assert.equal(node('commandMessage').textContent,'','Normal transmit does not need a footer warning');
 assert.equal(node('status').textContent,'Transmitting');
 for(const id of ['toggle','off']){assert.equal(node(id).disabled,true);assert.match(node(id).title,/stop transmitting/)}
 await refresh({transmitting:false});
 assert.equal(node('off').disabled,false,'Power control is available again after transmit');
 await refresh({fault:{kind:'hard_fault',title:'Hard fault',text:'Stop RF'}});assert.match(node('commandMessage').textContent,/fault/i,'warnings still update immediately');
 console.log('Unchanged refreshes retain text nodes; composed static detail stays stable while telemetry, meters and fault feedback keep updating.');
})().catch(e=>{console.error(e);process.exitCode=1});
