const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const root=__dirname+'/';
const html=fs.readFileSync(root+'live.html','utf8'),script=html.split('<script>')[1].split('</script>')[0].replace('__PRESENTATION__',fs.readFileSync(root+'presentation.js','utf8'));
const nodes={},node=id=>nodes[id]??={options:[{value:'OM-3501A'}],textContent:'',value:'',checked:false,disabled:false,hidden:false,dataset:{},style:{},classList:{toggle(){},remove(){}},setAttribute(){},removeAttribute(){},toggleAttribute(){},focus(){},showModal(){this.open=true},close(){this.open=false}};
let beeps=0,intervals=0,clears=0;class AudioContext{constructor(){this.state='running';this.currentTime=0}createOscillator(){return {frequency:{},connect(){},start(){beeps++},stop(){}}}createGain(){return {gain:{},connect(){}}}}
let state={connection:'Connected',status:'Operate',age_seconds:0,transmitting:false,autotune_phase:'idle',control:{},settings:{model:'OM-3501A',host:'simulation',port:10001},model_profile:{name:'OM-3501A',controls_verified:true}};
const ctx=vm.createContext({document:{getElementById:node,body:{classList:{toggle(){}}}},window:{AudioContext},localStorage:{getItem(){return null},setItem(){}},crypto:{randomUUID(){return 'alarm-check'}},setTimeout(){},setInterval(){intervals++;return intervals},clearInterval(){clears++},confirm(){return false},fetch:async()=>({ok:true,json:async()=>state})});
vm.runInContext(script,ctx);
(async()=>{
 await new Promise(r=>setImmediate(r));let posts=[];ctx.confirm=()=>true;
 state={...state,manual_tuning:true,admin_password_saved:false,model_profile:{name:'OM-3501A',controls_verified:true,tune_password:true}};
 ctx.fetch=async(url,args)=>{if(args)posts.push({url,body:JSON.parse(args.body)});return {ok:true,json:async()=>state}};
 await vm.runInContext('refresh()',ctx);
 const click=node('autotuneStart').onclick();
 node('tuneNoticeSkip').checked=true;
 await node('tuneNoticeContinue').onclick();
 assert.deepEqual(posts.shift(),{url:'/display-settings',body:{skip_auto_tune_notice:true}});
 await new Promise(r=>setImmediate(r));assert.equal(node('pwDialog').open,true);assert.equal(posts.length,0,'no tune before password confirmation');node('pwInput').value='0000000000';node('pwRemember').checked=true;node('pwOk').onclick();await click;
 assert.equal(posts[0].url,'/control/autotune');assert.equal(posts[0].body.password,'0000000000');assert.equal(posts[0].body.remember,true);
 state={...state,admin_password_saved:true};await vm.runInContext('refresh()',ctx);await node('autotuneStart').onclick();assert.equal(posts[1].body.use_saved,true);assert.equal(posts[1].body.password,undefined,'saved password never returned to UI');
 console.log('OM3501A auto-tune uses password dialog with Remember, or saved-password request without exposing the saved secret.');
})().catch(e=>{console.error(e);process.exitCode=1});
