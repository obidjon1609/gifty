// Executes the actual Mini App JS in a mock DOM against the isolated ASGI sandbox.
// Tests actions, request bodies, templates and state. Does not measure browser layout.
'use strict';
const assert=require('node:assert/strict'),vm=require('node:vm'),{spawn}=require('node:child_process'),{webcrypto}=require('node:crypto');
const port=8792,base='http://127.0.0.1:'+port;
const server=spawn('python',['tests/studio.py',String(port)],{stdio:['ignore','inherit','pipe']});
const ready=new Promise((resolve,reject)=>{
 server.stderr.on('data',buf=>{const t=String(buf);if(t.includes('Uvicorn running on'))resolve();else if(!t.includes('INFO:'))console.error(t.slice(-650))});
 server.on('exit',()=>reject(Error('Test server stopped')));
});
let count=0;
const pass=message=>console.log('PASS',++count,message);
async function local(path,options={}){
 const uri=new URL(path,base);
 assert.equal(uri.origin,base);
 return fetch(uri,{...options,redirect:'error',signal:AbortSignal.timeout(8000)})
}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(test){for(let i=0;i<150;i++){if(test())return;await sleep(25)}throw Error('Expected state was not reached: '+test)}
async function open(search=''){
 const html=await (await local('/'+search)).text();
 const nodes={},inputs=[],calls=[],storage=new Map(),requestIds=new Set();
 let invoiceCount=0,offline=false,gate=null;
 function element(selector){
  if(!nodes[selector])nodes[selector]={
   value:'',innerHTML:'',textContent:'',dataset:{},hidden:false,open:false,disabled:false,
   setAttribute(k,v){this[k]=v},classList:{toggle(){},add(){},remove(){}},reportValidity(){return true},
   showModal(){this.open=true},close(){this.open=false},addEventListener(){},querySelector:element,
   querySelectorAll(s){return s==='input'?inputs:[]},insertAdjacentHTML(_,t){this.innerHTML+=t}
  };
  return nodes[selector]
 }
 element('#sort').value='default';
 const context=vm.createContext({
  document:{documentElement:{dataset:{}},querySelector:element,querySelectorAll:()=>[],addEventListener(){},hidden:false},
  localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},location:new URL(base+'/'+search),
  URL,URLSearchParams,crypto:webcrypto,clearTimeout,setTimeout:(fn,ms)=>setTimeout(fn,ms).unref(),
  fetch:async(path,opts)=>{
    const h=opts.headers;
    assert.equal(h['X-Demo-ID'],undefined);
    if(path==='/v1/auth/telegram'){
      assert.ok(h['X-Telegram-Init-Data']);assert.ok(!h.Authorization);
    }else{
      assert.ok(/^Bearer [A-Za-z0-9_-]{43}$/.test(h.Authorization));assert.ok(!h['X-Telegram-Init-Data']);
    }
    if(opts.method==='POST'){
      const nonce=h['X-Request-ID'];assert.ok(nonce&&!requestIds.has(nonce));requestIds.add(nonce);
    }
    calls.push(path);if(gate&&path.startsWith('/v1/ton/nfts?')){const wait=gate;gate=null;await wait}if(offline&&path.startsWith('/v1/gifts'))throw Error('Mock offline');return local(path,opts)},
  window:{scrollTo(){},clearTimeout,setTimeout:(fn,ms)=>setTimeout(fn,ms).unref(),Telegram:{WebApp:{initData:html.match(/initData:"([^"]+)"/)[1],ready(){},expand(){},
      isVersionAtLeast:()=>!search.includes('legacy'),openInvoice(link,cb){assert.match(link,/^https:\/\/t\.me\/\$sandbox$/);invoiceCount++;cb('cancelled')}}}}
 });
 context.window.document=context.document;
 const run=s=>vm.runInContext(s,context);
 const scripts=[...html.matchAll(/<script defer src="(\/assets\/[^"]+)"/g)].map(x=>x[1]);
 assert.deepEqual(scripts,['/assets/experience.js?v=5.3.0','/assets/admin.js?v=5.3.0','/assets/app.js?v=5.3.0']);
 for(const path of scripts)await run(await (await local(path)).text());
 assert.ok(run('cfg.mode'),element('#grid').innerHTML);
 return {run,el:element,inputs,calls,storage,invoiceCount:()=>invoiceCount,offline:v=>{offline=v},holdNextCatalogue:()=>{let release;gate=new Promise(r=>release=r);return release}}
}
const action=(p,k,id='')=>p.run('action('+JSON.stringify(k)+','+JSON.stringify(id)+')');
async function main(){
 await ready;
 const bot=async action=>(await local('/sandbox/bot',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action})})).json();
 assert.equal((await bot('/start')).method,'sendRichMessage');
 assert.match((await bot('/rent')).message.rich_message.html,/Marketapp/);
 const admin=await open('?admin=1&panel=1'),user=await open('?panel=1&legacy=1');
 for(const page of [admin,user]){
   assert.equal(page.calls[0],'/v1/auth/telegram');
   assert.equal(page.calls.filter(path=>path==='/v1/auth/telegram').length,1);
   const saved=JSON.stringify([...page.storage]);
   assert.ok(!saved.includes(page.run('miniSession'))&&!saved.includes('auth_date='));
 }
 assert.ok(user.run('miniSession')!==admin.run('miniSession'));
 pass('One initData exchange per launch, separate memory-only sessions and unique write IDs');
 assert.equal(user.run('tab'),'all');assert.doesNotMatch(user.el('#nav').innerHTML,/data-tab="admin"/);
 await assert.rejects(action(user,'stage'),/Ruxsat/);
 assert.equal(user.run('items.length'),24,user.el("#grid").innerHTML.slice(0,300));assert.equal(user.run('total'),33024);
 assert.doesNotMatch(user.el('#grid').innerHTML,/data-action="select"|Stars/);
 const chainId=user.run('items[0].id');
 await action(user,'inspect',chainId);await action(user,'checkOffer',chainId);
 assert.match(user.el('#offerText').textContent,/topilmadi/);
 assert.doesNotMatch(user.el('#body').innerHTML,/data-action="reserve"/);
 assert.throws(()=>user.run('detail()'),/tasdiqlanmadi/);
 pass('TON detail and offer check, customer denied admin mode');
 const listCalls=()=>user.calls.filter(p=>p.startsWith('/v1/ton/nfts?')).length;
 const prior=listCalls();await user.run("openTab('fav')");await user.run("openTab('all')");
 assert.equal(listCalls(),prior);
 await action(user,'refresh');assert.equal(listCalls(),prior+1);
 const release=user.holdNextCatalogue();user.el('#search').value='nonexistent';
 const stale=user.run("openTab('all')");await until(()=>listCalls()===prior+2);
 user.el('#search').value='';await user.run("openTab('all')");release();await stale;
 assert.equal(user.run('items.length'),24);assert.equal(user.el('#loading').hidden,true);
 pass('Real Mini App public catalogue cache hit, manual refresh bypass and stale response ignored');

 user.offline(true);
 await assert.rejects(action(user,'scope','rent'),/offline/);
 assert.match(user.el('#grid').innerHTML,/yuklanmadi/);
 assert.equal(user.run('items.length'),0);
 user.offline(false);await action(user,'scope','rent');
 assert.match(user.el('#grid').innerHTML,/Ice/);
 const id=user.run('items[0].id');
 await action(user,'select',id);
 for(const [d,total] of [[15,152],[16,138],[25,215],[26,210],[50,402],[51,385]]){
  await action(user,'day',String(d));assert.ok(user.el('#bill').innerHTML.includes(total+' Stars'))
 }
 await action(user,'day','91');assert.equal(user.el('[data-action=reserve]').disabled,true);
 await action(user,'day','2');assert.equal(user.el('[data-action=reserve]').disabled,false);
 assert.doesNotMatch(user.el('#body').innerHTML,/Payme|Click/);
 pass('Offer load failure, retry, six discount boundaries and invalid days');
 const offers=()=>user.calls.filter(p=>p.startsWith('/v1/gifts')).length;
 const oldOffers=offers();await user.run("openTab('all')");await user.run("openTab('all')");
 assert.equal(offers(),oldOffers+2);assert.equal(user.el('#loading').hidden,true);
 pass('Rental listings fetched fresh on each navigation, never cached');

 await action(user,'reserve');
 assert.equal(user.invoiceCount(),0);assert.match(user.el('#toast').textContent,/\/orders/);
 assert.equal(user.run('orders[0].status'),'reserved');
 await action(user,'cancel',user.run('orders[0].id'));
 assert.equal(user.run('orders[0].status'),'cancelled');
 pass('Legacy Telegram invoice fallback and cancel');
 const current=await open('?rent=1');
 await assert.rejects(current.run("pay({currency:'UZS',method:'click',invoice:'https://my.click.uz/'})"),/Stars/);
 await assert.rejects(current.run("pay({currency:'XTR',method:'stars',invoice:'https://checkout.paycom.uz/'})"),/Stars/);
 assert.equal(current.invoiceCount(),0);
 assert.deepEqual(Array.from(current.run('cfg.methods')),['stars']);
 pass('Telegram rejects merchant redirects and non-Telegram invoice URLs');
 await action(current,'select',id);await action(current,'day','2');await action(current,'reserve');
 await until(()=>current.run('orders[0]?.status==="reserved"'));
 assert.equal(current.invoiceCount(),1);
 const result=await local('/sandbox/settle?pause=true',{method:'POST'});
 assert.ok(result.ok,await result.text());
 await action(admin,'refresh');await action(admin,'selection','paid');
 assert.match(admin.el('#work').innerHTML,/data-action="prepare"/);
 assert.match(admin.el('#work').innerHTML,/data-action="refund"/);
 const paid=admin.run('orders[0].id');
 assert.equal(admin.run('orders[0].status'),'paid');
 admin.run("tc={connected:true,account:{chain:'-3',address:cfg.operator_wallet},disconnect:async()=>{},submitted:[],sendTransaction:async tx=>tc.submitted.push(tx)}");
 await assert.rejects(action(admin,'prepare',paid),/hamyonni ulang/);
 admin.run("tc.account={chain:'-239',address:'0:'+('5'.repeat(64))}");
 await assert.rejects(action(admin,'prepare',paid),/hamyonni ulang/);
 assert.equal(admin.calls.filter(x=>x.endsWith('/prepare')).length,0);
 admin.run('tc.account.address=cfg.operator_wallet');
 await action(admin,'prepare',paid);
 await admin.el('#signTx').onclick();
 await admin.el('#signTx').onclick();
 assert.equal(admin.run('tc.submitted.length'),1);
 assert.equal(admin.run('tc.submitted[0].from===cfg.operator_wallet'),true);
 assert.equal(admin.run('orders[0].status'),'signing');
 await action(admin,'check',paid);
 assert.equal(admin.run('orders[0].status'),'signing');
 pass('Wrong network and wallet blocked, one mock signature, no activation on wallet callback');
 assert.ok((await local('/sandbox/activate',{method:'POST'})).ok);
 await action(current,'refresh');
 const oid=current.run('orders[0].id');
 assert.equal(current.run('orders[0].status'),'active');
 await action(current,'connect',oid);await current.run('profile(orders[0].id,false)');
 assert.match(current.el('#body').innerHTML,/data-action="display"/);
 await action(current,'display',oid);
 assert.equal(current.run('orders[0].status'),'shown');
 await action(current,'disconnect',oid);assert.match(current.el('#body').innerHTML,/unlinkConfirm/);
 await action(current,'unlinkConfirm');assert.equal(current.el('#toast').textContent,'Ulanish uzildi');
 pass('Mock invoice, pre-checkout, operator, active rental, account check and explicit consent');
 await action(admin,'refresh');
 assert.match(admin.el('#grid').innerHTML,/Gifty Studio/);
 await action(admin,'selection','paid');assert.match(admin.el('#work').innerHTML,/Navbat bo‘sh/);
 await action(admin,'selection','all');assert.equal(admin.run('panel.counts.shown'),1);
 const stage=async(p,section,values)=>{
  if(section==='listings')p.el('#chooseListing').value=id;
  await action(p,'area',section);
  const form=p.el(section==='listings'?'#listingEditor':'#editor').innerHTML;
  p.inputs.length=0;
  for(const [name,value] of Object.entries(values)){
   assert.ok(form.includes('name="'+name+'"'),name);
   p.inputs.push({name,value:String(value),checked:value===true,type:typeof value==='boolean'?'checkbox':typeof value==='number'?'number':'text'})
  }
  await action(p,'stage');
  assert.match(p.el('#body').innerHTML,/Tahrirni tasdiqlang/)
 };
 const save=async(section,values)=>{
  const rev=admin.run('panel.version');
  await stage(admin,section,values);assert.equal(admin.run('panel.version'),rev);
  await action(admin,'commit');assert.equal(admin.run('panel.version'),rev+1)
 };
 await save('price',{rate:120,fee:0,uzs_rate:22000,fee_uzs:500,max_days:60});
 assert.equal(admin.run('panel.settings.fee'),0);
 assert.equal(current.run('orders[0].total'),22);
 pass('Admin queue filters, rates, fees, day cap and unchanged old bill');
 await save('copy',{banner:'<b>Test</b>',help_text:'Yordam testi',welcome:'Xush kelibsiz!',maintenance_text:'Texnik tanaffus',emoji_id:''});
 assert.equal((await open('?rent=1')).el('#notice').textContent,'<b>Test</b>');
 assert.match(admin.el('#editor').innerHTML,/&lt;b&gt;Test&lt;\/b&gt;/);
 pass('Admin text editor, user banner and escaping');
 await save('listings',{daily_xtr:31,daily_uzs:1234,hidden:true});
 assert.equal((await open('?rent=1')).run('items.length'),0);
 await save('listings',{daily_xtr:31,daily_uzs:1234,hidden:false});
 assert.equal((await open('?rent=1')).run('items[0].daily_xtr'),31);
 pass('Offer override and visibility in customer view');
 await save('mode',{maintenance:true,paused:true,rich:false});
 const maintenance=await open('?rent=1');
 assert.equal(maintenance.el('#notice').textContent,'Texnik tanaffus');
 assert.equal(maintenance.run('cfg.sales'),false);
 await action(admin,'area','audit');
 assert.equal((admin.el('#editor').innerHTML.match(/<details>/g)||[]).length,5);
 pass('Maintenance, pause, rich toggle and audit log');
 const older=await open('?admin=1&panel=1');
 await stage(older,'price',{rate:121});await save('mode',{paused:false});
 await assert.rejects(action(older,'commit'),/Yangilang/);
 pass('Concurrent admins receive a revision conflict');
 const browser=await open('?rent=1');
 for(const category of ['numbers','usernames']){
   await action(browser,'rentType',category);
   const screen=browser.el('#grid').innerHTML;
   assert.match(screen,/data-action="previewCheck"/);
   assert.doesNotMatch(screen,/data-action="(select|reserve|pay|connect|display)"|888 0000/);
   assert.equal(browser.run('items[0].activation'),false);
   assert.match(screen,category==='numbers'?/••• ••• 135/:/@test_sample/);
   assert.match(browser.el('#rentHint').innerHTML,/to‘lov yopiq/);
   await action(browser,'previewCheck',browser.run('items[0].id'));
   assert.match(browser.el('#body').innerHTML,/Fa[qQ]at ko‘rish/);
   await assert.rejects(action(browser,'reserve'),/yopiq/);
 }
 assert.ok(!browser.calls.some(url=>url.startsWith('/v1/orders')||url.startsWith('/v1/quote')));
 await action(browser,'rentType','gifts');
 assert.match(browser.el('#grid').innerHTML,/data-action="select"/);
 pass('Masked number and username read-only listings, live-offer mock recheck, no purchase');
 console.log('Mock DOM checks:',count,'passed');
}
main().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>server.kill('SIGINT'));
