'use strict';
const $=s=>document.querySelector(s);
const tg=window.Telegram?.WebApp;
if(tg?.initData){tg.ready?.();tg.expand?.()}
const paths={
 chev:'M6 9l6 6 6-6',bars:'M3 6h18M3 12h13M3 18h8',sale:'M19 5 5 19 M9 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M21 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0',

 box:'M4 12h16v9H4z M3 7h18v5H3z M12 7v14 M12 7C11-1 3 2 6 6c1 1 4 1 6 1C13-1 21 2 18 6c-1 1-4 1-6 1',
 heart:'M20.7 4.9a5.5 5.5 0 0 0-7.8 0l-.9.9-.9-.9a5.5 5.5 0 1 0-7.8 7.8l8.7 8.5 8.7-8.5a5.5 5.5 0 0 0 0-7.8Z',
 time:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2',
 plane:'M2 10l20-8-6 20-5-7-4 3v-5z M7 13l10-7-6 9',
 star:'M12 2l3.1 6.3 7 1-5.1 4.9 1.2 7-6.2-3.4-6.2 3.4 1.2-7-5.1-4.9 7-1Z',
 x:'M6 6l12 12M6 18L18 6',
 grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 sort:'M3 7h5m4 0h9M3 17h9m4 0h5M12 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0m4 10a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
 search:'M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 1 1 15 0M16 16l5 5',
 lab:'M9 3h6M10 3v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8',
};
const icon=k=>`<svg aria-hidden="true" viewBox="0 0 24 24" class="ico-${k}" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[k]}"/></svg>`;
document.querySelectorAll('[data-icon]').forEach(n=>n.innerHTML=icon(n.dataset.icon));
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function read(k,d){try{return JSON.parse(localStorage.getItem(k))??d}catch{return d}}
function save(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch{}}
function localDemoID(){
 const uid=read('gifty.uid',0)||Math.floor(Math.random()*1e12)+1;
 save('gifty.uid',uid);return String(uid)
}
let fav=new Set(read('gifty.fav',[])),tab='all',items=[],orders=[],cfg={},cursor=null,current,days,key,waitTimer,toastTimer,locked=false,tc;
const demo=()=>cfg.mode==='demo';
const now=()=>Math.floor(Date.now()/1000);
const fresh=()=>crypto.randomUUID?.()||Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
const sheet=$('#sheet'),body=$('#body'),grid=$('#grid');
// Seasonal assets are optional: a partial static-asset failure must not break rental.
const experience=window.GiftyExperience||{
 VERSION:'5.3.0',motionAllowed:()=>false,
 PublicCache:class{clear(){}get(_path,load){return load()}},
 createLoader:()=>{let seq=0;return{
   begin(message){$('#loadingLabel').textContent=message;$('#loading').hidden=false;grid.setAttribute('aria-busy','true');return ++seq},
   end(id){if(id===seq){$('#loading').hidden=true;grid.setAttribute('aria-busy','false')}}
 }}
};
const loader=experience.createLoader(document,window),catalogCache=new experience.PublicCache();
let entranceTimer;

const filters=['gift_type','model','backdrop','pattern'];
const labels={gift_type:'Turi',model:'Model',backdrop:'Fon',pattern:'Naqsh',days:'Muddat',min_uzs:'Kamida',max_uzs:'Ko‘pi bilan'};
const names={click:'Click',payme:'Payme',stars:'Stars'};
let choices={},options={},method='click',refreshId=0;
let rentKind='gifts';
const viewOnly=()=>!chain&&tab==='all'&&rentKind!=='gifts';
const typeLabels={gifts:'Sovg‘alar',usernames:'Username',numbers:'Raqamlar'};
let chain=true,offset=0,total=0,collectionCount=0,catalogSize=0,searchDelay,sortMode='',rentalOptions={},chainOptions={};
const pageSize=24;
const savedTon=read('gifty.savedTon',{}),rentSort=$('#sort').innerHTML;
const tonSort='<option value="default">Saralash</option><option value="number_asc">Raqam ↑</option><option value="number_desc">Raqam ↓</option><option value="name">Nom A–Z</option>';
const web=document.documentElement.dataset.web==='1';
const format=n=>new Intl.NumberFormat('ru-RU').format(n);
const money=(n,cur='UZS')=>cur==='XTR'?format(n)+' Stars':format(n)+' so‘m';
const currency=()=>method==='stars'?'XTR':'UZS';
const priceUnit=()=>cfg.channel==='telegram'?'Stars':'so‘m';
const priceDay=g=>cfg.channel==='telegram'?g.daily_xtr:g.daily_uzs;
const calc=(g,d,m)=>{
 const cur=m==='stars'?'XTR':'UZS';
 const fee=cur==='XTR'?cfg.fee:cfg.fee_uzs;
 const pct=cfg.discounts.reduce((p,x)=>d>=x.from_days?x.percent:p,0);
 const base=(cur==='XTR'?g.daily_xtr:g.daily_uzs)*d;
 const net=Math.floor((base*(100-pct)+50)/100);
 return {total:net+fee,fee,cur,pct,base,discount:base-net};
};
function art(g){
 const c=g.colors,mask=g.pattern_image;
 if(g.source==='tonapi'){
   const local=g.local||'';
   return `<span class="art tonArt" role="img" aria-label="${esc(g.name)}"><img loading="lazy" decoding="async" src="${esc(local||g.image)}" data-fallback="${esc(local?g.image:g.fallback||'')}" alt="" referrerpolicy="no-referrer"></span>`
 }
 const pat=c?Array.from({length:14},(_,i)=>`<i style="--p:${i}"></i>`).join(''):'';
 return `<span class="art ${c?'sample':''}" ${c?`style="--a:${c.centerColor};--b:${c.edgeColor};--shade:${c.patternColor};--mask:url('${esc(mask)}')"`:''} role="img" aria-label="${esc(g.name)}">${pat}${g.image?`<img loading="lazy" decoding="async" src="${esc(g.image)}" alt="" referrerpolicy="no-referrer">`:icon('box')}</span>`
}
document.addEventListener('error',e=>{if(e.target.matches?.('.art img')){const target=e.target;if(target.dataset.fallback){target.src=target.dataset.fallback;delete target.dataset.fallback}else target.outerHTML=icon('box')}},true)
function dropdown(k,value){
 return `<label class="facet ${value?'chosen':''}"><span>${esc(value||labels[k])}</span>${icon('chev')}<select data-filter="${k}" aria-label="${labels[k]}"><option value="">Barchasi · ${labels[k]}</option>${[...new Set([...(options[k]||[]),value].filter(Boolean))].sort().map(o=>`<option value="${esc(o)}" ${o===value?'selected':''}>${esc(o)}</option>`).join('')}</select></label>`
}
function showFilters(){
 const active=Object.entries(choices).filter(([,v])=>v);
 $('#filters').innerHTML=filters.map(k=>dropdown(k,choices[k])).join('');
 $('#filterCount').textContent=active.length?'Filtrlar · '+active.length:'Filtrlar';
 $('#moreFilters').classList.toggle('chosen',!!active.length);
 $('#activeFilters').hidden=!active.length||$('#tools').hidden;
 $('#activeFilters').innerHTML=active.map(([k,v])=>btn('remove',esc(labels[k])+' · '+esc(v)+(k==='days'?' kun':k.endsWith('uzs')?' '+priceUnit():'')+icon('x'),k,'chip')).join('')+btn('clear','Tozalash','','clear')
}
function filterSheet(){
 popup(`<h2>Filtrlar</h2><div class="filterFields">${filters.map(k=>`<div><b>${labels[k]}</b>${dropdown(k,choices[k])}</div>`).join('')}</div>
 ${chain?'':`<p>Kunlik narx · ${priceUnit()}</p><div class="row">${['min_uzs','max_uzs'].map(k=>`<input type="number" inputmode="numeric" min="0" max="1000000000" aria-label="${labels[k]}" placeholder="${labels[k]}" value="${esc(choices[k])}" data-filter="${k}">`).join('')}</div>
 <p>Ijara muddati</p><input type="number" inputmode="numeric" placeholder="Kunlar soni" aria-label="Kunlar soni" min="1" max="180" value="${esc(choices.days)}" data-filter="days">`}
 <div class="actions">${btn('clear','Tozalash','','outline')}${btn('apply','Qo‘llash')}</div>`)
}
function matches(g){
 if(filters.some(k=>choices[k]&&choices[k]!==g[k]))return false;
 if(choices.days&&(+choices.days<g.min||+choices.days>g.max))return false;
 return (!choices.min_uzs||priceDay(g)>=+choices.min_uzs)&&(!choices.max_uzs||priceDay(g)<=+choices.max_uzs)
}
function traits(g){
 return `<dl class="traits">${filters.slice(1).map(k=>`<div><dt>${labels[k]}</dt><dd>${esc(g[k]||'—')}</dd></div>`).join('')}</dl>`
}
function card(g){
 const liked=fav.has(g.id);
 if(g.source==='tonapi')return `<article class="card">
 <button class="heart ${liked?'love':''}" aria-pressed="${liked}" aria-label="${esc(g.name)} #${esc(g.serial)} · Sevimlilar" data-action="like" data-id="${esc(g.id)}">${icon('heart')}</button>
 <button class="cover" data-action="inspect" data-id="${esc(g.id)}">${art(g)}<span class="serial">#${esc(g.serial)}</span></button>
 <div class="details"><div class="row"><h3>${esc(g.gift_type)}</h3><span class="chainTag">TON</span></div>${traits(g)}
 <div class="row buy">${btn('inspect','Batafsil',g.id,'primary full')}</div></div></article>`;
 return `<article class="card">
 <button class="heart ${liked?'love':''}" aria-pressed="${liked}" aria-label="${esc(g.name)} #${esc(g.serial)} · Sevimlilar" data-action="like" data-id="${esc(g.id)}">${icon('heart')}</button>
 <button class="cover" data-action="select" data-id="${esc(g.id)}">${art(g)}<span class="serial">#${esc(g.serial)}</span></button>
 <div class="details"><div class="row"><h3>${esc(g.gift_type||g.name)}</h3><span class="duration">${g.min}–${g.max} kun</span></div>
 ${traits(g)}<div class="row buy"><span class="cost">${cfg.channel==='telegram'?icon('star')+format(g.daily_xtr):money(g.daily_uzs)}<small>/ kun</small></span>
 ${btn('select',g.busy?'Band':'Tanlash',g.id,g.busy?'soft':'primary')}</div></div></article>`
}


const btn=(action,text,id='',cls='primary')=>`<button type="button" class="${cls}" data-action="${action}" data-id="${esc(id)}">${text}</button>`;
function toast(t){const el=$('#toast');el.textContent=t;el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,3800)}
function fail(e){
 const msg=e.message||'Xatolik yuz berdi.';
 if(sheet.open){body.querySelector('.fail')?.remove();body.insertAdjacentHTML('beforeend',`<div class="fail" role="alert">${esc(msg)}</div>`)}
 else toast(msg)
}
function popup(html){clearTimeout(waitTimer);body.innerHTML=html;if(!sheet.open)sheet.showModal();sheet.scrollTop=0}
sheet.addEventListener('close',()=>clearTimeout(waitTimer));
sheet.addEventListener('click',e=>{if(e.target===sheet){let r=sheet.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)sheet.close()}});
let miniSession='';
async function api(path,data,idem){
 const headers={};
 if(path==='/auth/telegram')headers['X-Telegram-Init-Data']=tg.initData;
 else if(miniSession)headers.Authorization='Bearer '+miniSession;
 else if(!web&&!tg?.initData&&['127.0.0.1','localhost','[::1]'].includes(location.hostname))headers['X-Demo-ID']=localDemoID();
 if(data)headers['X-Request-ID']=fresh();
 if(idem)headers['Idempotency-Key']=idem;
 const options={method:data?'POST':'GET',headers,redirect:'error',cache:'no-store'};
 if(data){headers['Content-Type']='application/json';options.body=JSON.stringify(data)}
 const r=await fetch('/v1'+path,options);
 const x=await r.json().catch(()=>({}));
 if(!r.ok){if(r.status===401||r.status===403)catalogCache.clear();const error=Error((typeof x.detail==='string'?x.detail:'So‘rov bajarilmadi.')+(x.retry_after?' '+x.retry_after+' soniya kuting.':''));error.status=r.status;error.retryAfter=x.retry_after;throw error}
 return x
}
function nav(){
 const links=[['all','grid','Katalog'],['fav','heart','Sevimlilar'],['orders','time','Ijaralar']];
 if(cfg.admin)links.push(['admin','sort','Admin']);
 $('#nav').innerHTML=links.map(([id,k,t])=>`<button class="${tab===id?'selected':''}" aria-pressed="${tab===id}" data-tab="${id}">${icon(k)}${t}</button>`).join('');
 $('#mode').innerHTML=demo()?icon('lab')+' Sinov rejimi':icon('plane')+' Telegram';
 $('#promo').hidden=tab!=='all';$('#credit').textContent=demo()?'Rasm va naqshlar uchun @GiftChanges’ga rahmat':'Telegram Gifts · TON';
 $('#title').textContent=({all:'Sovg‘alar ijarasi',fav:'Sevimlilar',orders:'Ijaralarim',admin:'Boshqaruv'})[tab];
 $('#sub').textContent=({all:'TON’dagi sovg‘alarni Telegram profilingizda ko‘rsating.',fav:'Saqlangan sovg‘alaringiz.',orders:'Buyurtma holati va profilga ulash.',admin:'Ijara navbati, tariflar va mijozlar uchun xabarlar.'})[tab];
 const list=['all','fav'].includes(tab);
 $('#scope').hidden=!list;
 $('#tools').hidden=!list;showFilters();$('#guide').hidden=tab!=='all'||chain;$('#more').hidden=!list||chain||!cursor;
 $('#promo').hidden=tab!=='all'||chain;
 $('#chainMode').setAttribute('aria-pressed',chain);
 $('#rentMode').setAttribute('aria-pressed',!chain);
 $('#rentMode').textContent=demo()?'Sinov ijarasi':'Marketapp ijarasi';
 $('#totals').textContent=chain?format(total)+' NFT'+(tab==='all'?' · '+collectionCount+' kolleksiya':''):(demo()?'Sinov narxlari':'Marketapp');
 $('#rentTypes').hidden=demo()||tab!=='all'||chain;
 $('#rentTypes').innerHTML=Object.entries(typeLabels).map(([k,title])=>btn('rentType',title,k,k===rentKind?'primary':'soft')).join('');
 $('#rentHint').hidden=!viewOnly();
 if(viewOnly()){
   $('#title').textContent=typeLabels[rentKind];
   $('#sub').textContent='Marketapp · Faollashtirish yopiq';
   $('#tools').hidden=$('#activeFilters').hidden=$('#guide').hidden=$('#promo').hidden=true;
   $('#totals').textContent='Faqat ko‘rish';
   $('#rentHint').innerHTML='<b>Buyurtma va to‘lov yopiq</b>'+(rentKind==='numbers'?
    '34–180 kun. Muddat tugagach foydalanish huquqi tugaydi. Akkauntga kirish yo‘qolishi mumkin. Kod so‘ramaymiz.':
    'Fragment orqali ulash hozir yopiq. Sotilishi mumkin bo‘lgan username ijarasi sotilsa erta tugaydi. Ijarachiga GRAM to‘liq qaytishi kerak. Mijoz to‘lovi alohida tekshiriladi.');
 }
 if(chain&&tab==='all'){
    $('#title').textContent='Telegram sovg‘alari';
    $('#sub').textContent='TonAPI katalogi · Ijara mavjudligi alohida tekshiriladi.';
 }
 if(sortMode!==(chain?'chain':'rent')){
   sortMode=chain?'chain':'rent';
   $('#sort').innerHTML=chain?tonSort:rentSort;$('#sortName').textContent='Saralash'
 }
 $('#pages').hidden=!list||!chain||total<=pageSize;
 const page=Math.floor(offset/pageSize)+1;
 $('#pageNumber').value=page;$('#pageNumber').max=Math.ceil(total/pageSize);
 $('#pageMax').textContent='/ '+format(Math.ceil(total/pageSize));
 $('[data-action=prev]').disabled=offset===0;
 $('[data-action=next]').disabled=offset+pageSize>=total;
 const notice=[cfg.banner,!cfg.sales&&!cfg.maintenance&&tab!=='admin'?'Siz uchun yangi buyurtmalar hozir yopiq.':''].filter(Boolean).join(' · ');
 $('#notice').textContent=notice;$('#notice').hidden=!notice;
}

const states={reserved:'Band qilindi',checkout:'To‘lov kutilmoqda',paid:'To‘landi · operator tasdig‘i kutilmoqda',signing:'Provayder tasdig‘i kutilmoqda',active:'Ijara faol',displaying:'Ulanmoqda',shown:'Profilga ulandi',expired:'Band muddati tugadi',finished:'Ijara tugadi',cancelled:'Bekor qilindi',refunded:'To‘lov qaytarildi',review:'Operator tekshirmoqda',refunding:'To‘lov qaytarilmoqda'};
function order(r){
 const a=(k,t,c='primary')=>btn(k,t,r.id,c),g=r.gift;
 let buttons='';
 const stars=r.method==='stars';
 if(tab==='admin'){
   if(r.status==='paid')buttons=a('prepare','Hamyon orqali tasdiqlash')+(stars?a('refund','Stars qaytarish','outline'):'');
   if(r.status==='signing')buttons=a('check','Provayderda tekshirish')+(stars?a('refund','Qaytarishni ko‘rish','outline'):'');
   if(['review','signing','refunding','paid'].includes(r.status))buttons+=a('evidence','Hisob va zanjir dalili','soft');
 }else if(r.status==='reserved'){
   buttons=(cfg.sales&&(demo()||r.invoice)&&cfg.methods.includes(r.method)?a('pay',demo()?'Sinov ijarasini boshlash':names[r.method]+' bilan to‘lash'):'')+a('cancel','Bekor qilish','outline')
 }else if(r.status==='active')buttons=a('connect',demo()?'Ulashni sinash':'Profilga ulash');
 else if(r.status==='shown'&&!demo())buttons=a('disconnect','Provayderdan uzish','outline');
 const status=demo()&&r.status==='shown'?'Ulash sinovi yakunlandi':states[r.status];
 return `<article class="order"><div class="inline">${art(g)}<div><h3>${esc(g.name)} #${esc(g.serial)}</h3><p class="small">${r.days} kun · ${money(r.total,r.currency)} · ${tab!=='admin'&&cfg.channel==='telegram'&&r.method!=='stars'?'':names[r.method]||''}${r.breakdown?.discount_percent?' · −'+r.breakdown.discount_percent+'%':''}</p></div></div>
 <div class="tag">${esc(status)}</div>
 ${r.end?`<p class="small">Tugash vaqti · ${new Date(r.end*1000).toLocaleString('uz-UZ')}</p>`:''}
 ${demo()?'<p class="small">Sinov · Telegram profilingiz o‘zgarmaydi.</p>':`<p class="mono">ID ${esc(r.id.slice(0,12))}</p>`}
 ${buttons?`<div class="actions">${buttons}</div>`:''}</article>`
}
function readOnlyCard(g){
 if(!g||g.category!==rentKind||g.activation!==false)return '';
 const number=rentKind==='numbers';
 return `<article class="readOnlyNFT ${number?'number':''}"><span class="monogram">${number?'№':'@'}</span>
 <strong>${esc(g.name)}</strong><small>${g.min}–${g.max} kun<br>${format(priceDay(g))} ${priceUnit()} / kun</small>
 <small>${g.sellable?'Erta tugashi mumkin':'Faqat ko‘rish'}</small>
 ${btn('previewCheck','Mavjudlikni tekshirish',g.id,'soft')}</article>`
}
function render(){
 nav();
 if(tab==='admin'){adminView();return}
 if(tab==='orders'){
   grid.innerHTML=orders.map(order).join('')||empty('Hozircha buyurtma yo‘q','Katalogda sovg‘ani tanlashingiz mumkin.','time');
   grid.insertAdjacentHTML('beforeend',`<div class="actions">${btn('refresh','Yangilash','','soft')}</div>`);
   return
 }
 if(viewOnly()){
   grid.innerHTML=items.map(readOnlyCard).join('')||empty('Taklif topilmadi','Ro‘yxatni yangilang.','time');
   return
 }
 if(chain){
    grid.innerHTML=items.map(card).join('')||empty(tab==='fav'?'Saqlangan NFT topilmadi':'NFT topilmadi','Qidiruvni yoki filtrlarni o‘zgartiring.','search');
    return
 }
 const q=$('#search').value.trim().toLowerCase().replace(/^#/,'');
 const list=items.filter(g=>matches(g)&&(tab==='all'||fav.has(g.id))&&[g.name,g.model,g.serial,g.backdrop,g.pattern,g.id].some(v=>String(v).toLowerCase().includes(q)));
 const cmp={asc:(a,b)=>priceDay(a)-priceDay(b),desc:(a,b)=>priceDay(b)-priceDay(a),min:(a,b)=>a.min-b.min}[$('#sort').value];
 if(cmp)list.sort(cmp);
 grid.innerHTML=list.map(card).join('')||empty(q?'Sovg‘a topilmadi':tab==='fav'?'Sevimlilar bo‘sh':'Hozircha sovg‘a yo‘q',q?'Boshqa nom yoki raqam bilan qidiring.':tab==='fav'?'Saqlash uchun yurakchani bosing.':'Katalogni birozdan so‘ng yangilang.',q?'search':'heart')
}
function empty(t,p,k){return `<div class="empty">${icon(k)}<h3>${t}</h3><p>${p}</p>${btn('home','Katalogga qaytish','','soft')}</div>`}
async function openTab(t,more=false){
 const requestId=++refreshId;tab=t;
 const append=more&&!chain&&['all','fav'].includes(t);
 const loadingId=loader.begin(t==='orders'?'Ijaralar yuklanmoqda…':t==='admin'?'Boshqaruv yuklanmoqda…':'NFT’lar yuklanmoqda…');
 if(!append){clearTimeout(entranceTimer);grid.classList.remove('entering');grid.innerHTML='';}
 $('#more').disabled=true;
 try{
 if(!more){if(!chain)$('#search').value='';offset=0;window.scrollTo(0,0)}
 nav();
 if(t==='admin'){
   if(!cfg.admin)throw Error('Ruxsat yo‘q.');
   const [data,currentPanel]=await Promise.all([api('/operator/orders'),api('/operator/panel')]);
   if(requestId!==refreshId)return;
   orders=data;panel=currentPanel
 }else if(t==='orders'){
   const data=await api('/orders');
   if(requestId!==refreshId)return;
   orders=data;
 }else if(viewOnly()){
   const params=new URLSearchParams({limit:'24'});
   if(more&&cursor)params.set('cursor',cursor);
   if(rentKind==='usernames'&&cfg.allow_sellable)params.set('include_sellable','true');
   if(!more){items=[];cursor=null;nav()}
   let page;
   try{page=await api('/rent/'+rentKind+'?'+params)}
   catch(e){if(requestId===refreshId){cursor=null;nav();grid.innerHTML=empty('Yuklanmadi',esc(e.message),'lab')}throw e}
   if(requestId!==refreshId)return;
   if(page.category!==rentKind||page.policy?.activation!==false)throw Error('Ijara turi mos emas.');
   items=Array.from(new Map([...(more?items:[]),...page.items].map(g=>[g.id,g])).values());
   cursor=page.cursor
 }else if(chain){
   const params=new URLSearchParams(Object.entries(choices).filter(([,v])=>v));
   const q=$('#search').value.trim();
   params.set('limit',pageSize);params.set('offset',offset);params.set('q',q);
   const order=sortMode==='chain'?$('#sort').value:'default';params.set('sort',order);
   if(tab==='fav'){
     const all=Object.values(savedTon).filter(g=>fav.has(g.id)&&matches(g)&&[g.name+' '+g.serial,g.model,g.id,g.backdrop,g.pattern].some(x=>x.toLowerCase().includes(q.toLowerCase().replace('#',''))));
     if(order==='name')all.sort((a,b)=>a.name.localeCompare(b.name));
     if(order.startsWith('number_'))all.sort((a,b)=>(a.serial-b.serial)*(order.endsWith('asc')?1:-1));
     total=all.length;if(offset>=total)offset=0;items=all.slice(offset,offset+pageSize);options=chainOptions
   }else{
     const path='/ton/nfts?'+params;
     const page=await catalogCache.get(path,()=>api(path));
     if(requestId!==refreshId)return;
     total=page.total;catalogSize=page.indexed;collectionCount=page.collections;
     items=page.items;options=chainOptions=page.facets;cursor=null;
   }
 }else{
   options=rentalOptions;
   const params=new URLSearchParams(Object.entries(choices).filter(([,v])=>v));
   if(cfg.channel==='telegram')for(const k of ['min_uzs','max_uzs']){
      if(params.has(k)){params.set(k.replace('uzs','xtr'),params.get(k));params.delete(k)}
   }
   if(cfg.allow_sellable)params.set('include_sellable','true');
   if(more)params.set('cursor',cursor);
   let page;
   try{page=await api('/gifts'+(params.size?'?'+params.toString():''))}
   catch(e){
    if(requestId!==refreshId)return;
    if(!more){items=[];cursor=null;nav();grid.innerHTML=empty('Takliflar yuklanmadi',esc(e.message),'lab')}
    throw e
   }
   if(requestId!==refreshId)return;
   for(const k of filters)options[k]=[...new Set([...(options[k]||[]),...page.items.map(g=>g[k]).filter(Boolean)])];
   items=Array.from(new Map([...(more?items:[]),...page.items].map(g=>[g.id,g])).values());
   cursor=page.cursor
 }
 render();
 if(!append&&experience.motionAllowed(window)){
   clearTimeout(entranceTimer);grid.classList.add('entering');
   entranceTimer=setTimeout(()=>grid.classList.remove('entering'),520);
 }
 }catch(e){
   if(requestId!==refreshId)return;
   if(!append){items=[];cursor=null;nav();grid.innerHTML=empty('Ma’lumot yuklanmadi',esc(e.message),'lab')+btn('refresh','Qayta urinish','','soft')}
   throw e;
 }finally{
   loader.end(loadingId);
   if(requestId===refreshId)$('#more').disabled=false;
 }
}

function detail(){
 const g=current;
 if(viewOnly()||g?.activation===false||g?.source!==(demo()?'sample':'marketapp'))throw Error('Ijara manbasi tasdiqlanmadi.');
 const range=[...new Set([g.min,...cfg.discounts.map(t=>t.from_days),g.max].filter(d=>d>=g.min&&d<=g.max))].sort((a,b)=>a-b);
 popup(`<div class="hero">${art(g)}<div><h2>${esc(g.name)} #${esc(g.serial)}</h2><p>${g.min}–${g.max} kun</p><b>${cfg.channel==='telegram'?money(g.daily_xtr,'XTR'):money(g.daily_uzs)} / kun</b></div></div>
 ${traits(g)}
 <div class="row"><b>Ijara muddati</b><div class="stepper">${btn('step','−',-1,'')}<label><input id="days" aria-label="Kunlar soni" type="number" min="${g.min}" max="${g.max}" inputmode="numeric" value="${days}"> kun</label>${btn('step','+',1,'')}</div></div>
 <div class="selectors">${range.map(d=>btn('day',d+' kun',d,'')).join('')}</div>
 ${cfg.methods.length>1?`<div class="payments">${cfg.methods.map(m=>btn('method',(m==='stars'?icon('star'):'')+names[m],m,'')).join('')}</div>`:''}
 <div id="bill" aria-live="polite"></div>
 <div class="tip">${demo()?'Sinov rejimi. Namuna narxlari, haqiqiy to‘lov olinmaydi.':cfg.channel==='telegram'?'To‘lov Stars orqali. Ijara operator tasdig‘idan so‘ng boshlanadi.':'Sovg‘ani profilga ulash uchun operator tasdig‘ini kuting.'}</div>
 ${g.sellable?'<label class="tip"><input type="checkbox" id="consentSale"> Sotilsa ijara erta tugashi mumkin. Provayder qaytimi operatorga tushadi. Mening to‘lovim alohida tekshiriladi va o‘z to‘lov usulimda qaytariladi. Roziman.</label>':''}
 ${g.busy?btn('orders','Ijaralarni ko‘rish','','soft full'):cfg.sales?btn('reserve',demo()?'Ijarani sinash':'Band qilish va to‘lash','','primary full'):'<p>Savdo hozircha yopiq.</p>'}
 ${g.telegram_url?`<a href="${esc(g.telegram_url)}" target="_blank" rel="noreferrer" class="origin">Telegram’da sovg‘ani ko‘rish</a>`:''}`);
 $('#days').oninput=e=>{days=Number(e.target.value);updateBill()};
 updateBill()
}
function updateBill(){
 const g=current,b=$('#bill'),ok=Number.isInteger(days)&&days>=g.min&&days<=g.max;
 key=fresh();
 if($('#days').value!==String(days))$('#days').value=days||'';
 body.querySelectorAll('[data-action=day],[data-action=method]').forEach(el=>{
   const pressed=el.dataset.action==='day'?+el.dataset.id===days:el.dataset.id===method;
   el.classList.toggle('selected',pressed);el.setAttribute('aria-pressed',pressed)
 });
 body.querySelectorAll('[data-action=step]').forEach(el=>el.disabled=+el.dataset.id<0?days<=g.min:days>=g.max);
 if(body.querySelector('[data-action=reserve]'))body.querySelector('[data-action=reserve]').disabled=!ok;
 if(!ok){b.textContent=`${g.min}–${g.max} oralig‘ida butun kun kiriting.`;return}
 const x=calc(g,days,method);
 const next=cfg.discounts.find(t=>t.from_days>days&&t.from_days<=g.max);
 b.innerHTML=`<div class="row"><span>${days} kun uchun</span><span>${money(x.base,x.cur)}</span></div>
 ${x.pct?`<div class="row discount"><b>Chegirma · ${x.pct}%</b><b>−${money(x.discount,x.cur)}</b></div>`:next?`<p>${next.from_days} kundan boshlab ${next.percent}% chegirma</p>`:''}
 ${x.fee?`<div class="row"><span>Xizmat haqi</span><span>${money(x.fee,x.cur)}</span></div>`:''}
 <div class="total"><b>Jami</b><b>${money(x.total,x.cur)}</b></div>`;
}
async function webLogin(){
 const data=await api('/web/login');
 if(data.ready)return true;
 $('#tools').hidden=$('#guide').hidden=$('#promo').hidden=true;
 grid.innerHTML=`<div class="empty"><h3>Telegram orqali kirish</h3><p>Ijara huquqi tasdiqlangan Telegram profilingizga biriktiriladi.</p><button class="primary" id="login">Telegram bilan kirish</button></div>`;
 if(typeof window.Telegram?.Login?.auth!=='function'){
   $('#login').textContent='Telegram Login yuklanmadi · Yangilash';
   $('#login').onclick=()=>location.reload();return false
 }
 $('#login').onclick=()=>window.Telegram.Login.auth({client_id:Number(data.client_id),scope:['profile'],nonce:data.nonce},async r=>{
    try{if(!r?.id_token)throw Error('Kirish tasdiqlanmadi.');await api('/web/login',{id_token:r.id_token});location.reload()}catch(e){fail(e)}
 });
 return false
}


async function pay(r){
 sheet.close();
 if(demo()){
   await api('/orders/'+r.id+'/demo',{});
   await openTab('orders');toast('Sinov ijarasi boshlandi');return
 }
 if(web&&!tg?.initData&&r.currency==='UZS'&&r.invoice){
   const link=new URL(r.invoice);
   if(!['https://my.click.uz','https://checkout.paycom.uz'].includes(link.origin))throw Error('Noto‘g‘ri to‘lov havolasi.');
   location.assign(link.href);return
 }
 if(!r.invoice||!tg?.initData||r.method!=='stars'||r.currency!=='XTR'||new URL(r.invoice).origin!=='https://t.me')throw Error('Telegram’da faqat Stars hisobini oching.');
 if(typeof tg.openInvoice!=='function'||(tg.isVersionAtLeast&&!tg.isVersionAtLeast('6.1'))){
    await openTab('orders');toast('To‘lov uchun botdagi /orders bo‘limidan foydalaning.');return
 }
 try{tg.openInvoice(r.invoice,()=>openTab('orders').catch(fail))}
 catch{await openTab('orders');toast('To‘lov holatini botdagi /orders orqali tekshiring.')}
}
let profileUntil,profileRetry=0,consumedAt=0;
async function profile(id,start=true){
 if(start){profileUntil=Date.now()+120000;profileRetry=0;consumedAt=0}
 if(Date.now()>profileUntil){popup('<h2>Tasdiq kutilmoqda</h2>'+btn('connect','Qayta tekshirish',id));return}
 if(!start&&document.hidden){waitTimer=setTimeout(()=>profile(id,false).catch(fail),2500);return}
 let result;
 try{result=start?await api('/profile/connect',{consent:true}):await api('/profile/status')}
 catch(e){
   if(!sheet.open||body.dataset.order!==id)return;
   if(!start&&(e.status===429||e.status>=500)&&profileRetry++<3){
     waitTimer=setTimeout(()=>profile(id,false).catch(fail),Math.max(2300,(e.retryAfter||0)*1000));return
   }
   popup('<h2>Ulanish to‘xtadi</h2><p>'+esc(e.message)+'</p>'+btn('connect','Qayta ulash',id));
   return
 }
 profileRetry=0;
 if(result.status==='refresh'&&consumedAt){profileUntil=Date.now()+120000;consumedAt=0}
 if(result.status==='consumed'&&!consumedAt){consumedAt=Date.now();profileUntil=consumedAt+93000}
 if(!sheet.open||body.dataset.order!==id)return;
 if(['confirmed','ready'].includes(result.status)){
   popup(`<h2>Profil tasdiqlandi</h2><p>Tanlangan sovg‘ani Telegram profilingizga joylaysizmi?</p>${btn('display','Profilga joylash',id,'primary full')}`);
   return
 }
 if(result.link){
   popup(`<h2>Telegram’ni ulang</h2><p>Havolani ochib, Marketapp bilan ulanishni Telegram’da tasdiqlang. Keyin shu yerga qayting.</p>
   <a class="primary full" href="${esc(result.link)}" target="_blank" rel="noopener noreferrer">Telegram’da tasdiqlash</a>
   ${btn('copy','Havolani nusxalash','','soft full')}<p>Tasdiq kutilmoqda…</p>${btn('disconnect','Ulanishni uzish','','outline full')}`)
 }
 waitTimer=setTimeout(()=>profile(id,false).catch(fail),2300)
}
async function prepare(id){
 if(!tc){
   await new Promise((ok,no)=>{let s=document.createElement('script');s.src='/assets/tonconnect-ui.min.js?v='+experience.VERSION;s.onload=ok;s.onerror=no;document.head.append(s)});
   tc=new TON_CONNECT_UI.TonConnectUI({manifestUrl:location.origin+'/tonconnect-manifest.json'});
   await tc.connectionRestored
 }
 if(!tc.connected){await tc.openModal();toast('Hamyon ulangach tasdiqlashni qayta bosing.');return}
 if(tc.account.chain!=='-239'||tc.account.address.toLowerCase()!==cfg.operator_wallet.toLowerCase()){await tc.disconnect();throw Error('Marketapp kalitiga bog‘langan asosiy hamyonni ulang.')}
 const tx=await api('/operator/'+id+'/prepare',{});
 if(tc.account.chain!=='-239'||tc.account.address.toLowerCase()!==tx.from.toLowerCase()){
    throw Error('API kalitiga tegishli asosiy hamyonni ulang. So‘rov tekshiruvda.')
 }
 const total=tx.messages.reduce((s,m)=>s+BigInt(m.amount),0n);
 popup(`<h2>Operator tasdig‘i</h2><p>Jami ${total.toString()} nanoTON. Manzil, qiymat va amallarni hamyonda tekshiring.</p>${tx.messages.map(m=>`<p class="mono">${esc(m.address)} · ${esc(m.amount)}</p>`).join('')}<button id="signTx" class="primary full">Hamyonda ko‘rish</button>`);
 let submitted=false;
 $('#signTx').onclick=async()=>{
    if(submitted)return;
    submitted=true;
    sheet.close();
    if(tc.account?.chain!=='-239'||tc.account?.address?.toLowerCase()!==tx.from.toLowerCase()||tx.validUntil<=now()+5){
     toast('Imzo vaqti yoki hamyon o‘zgardi. Qayta imzolamang.');await openTab('admin');return
   }
    try{await tc.sendTransaction(tx);toast('Natija provayder orqali tekshiriladi.')}
    catch{toast('Natija noma’lum. Qayta imzolamang.')}
    await openTab('admin').catch(fail)
 }
}
function inspect(g){
 current=g;
 popup(`<div class="hero">${art(g)}<div><h2>${esc(g.name)} #${esc(g.serial)}</h2><p>TON · Telegram Gift</p></div></div>${traits(g)}
 <h3>NFT manzili</h3><p class="mono">${esc(g.id)}</p>
 <div class="actions"><a class="soft" target="_blank" rel="noreferrer" href="${esc(g.explorer)}">Tonviewer</a><a class="soft" target="_blank" rel="noreferrer" href="${esc(g.telegram_url)}">Telegram</a></div>
 <div class="tip" id="offerText">${demo()?'Haqiqiy TonAPI yozuvi. Sinov rejimida ijara mavjudligi tekshirilmaydi.':'Ijaraga olish uchun Marketapp’da aynan shu NFT taklifi bo‘lishi kerak.'}</div>
 ${demo()?btn('scope','Sinov ijarasini ochish','rent','primary full'):btn('checkOffer','Ijarani tekshirish',g.id,'primary full')}`)
}
async function action(k,id){
 if(['area','selection','undo','stage','commit','fetchListings'].includes(k))return adminAction(k,id);
 const r=orders.find(o=>o.id===id);
 switch(k){
 case 'rentType':{
    if(!Object.hasOwn(typeLabels,id)||demo())throw Error('Tur yopiq.');
    sheet.close();current=null;key=null;chain=false;rentKind=id;choices={};await openTab('all');break
 }
 case 'previewCheck':{
    const g=items.find(x=>x.id===id&&x.category===rentKind&&x.activation===false);
    if(!viewOnly()||!g)throw Error('Taklifni yangilang.');
    const checked=await api('/rent/'+rentKind+'/check',{item:id,days:g.min,revision:g.revision});
    if(checked.current!==true||checked.activation!==false)throw Error('Taklif tasdiqlanmadi.');
    popup(`<h2>${esc(g.name)}</h2><p>Taklif tekshirildi · ${g.min}–${g.max} kun</p><div class="tip">${esc(checked.notice)}</div>${btn('close','Yopish','','soft full')}`);break
 }
 case 'scope':{
  rentKind='gifts';
  sheet.close();chain=id==='chain';choices={};$('#search').value='';await openTab(tab);break
 }
 case 'prev':case 'next':{
   const dest=offset+(k==='next'?pageSize:-pageSize);
   if(dest>=0&&dest<total){offset=dest;await openTab(tab,true);window.scrollTo(0,0)}break
 }
 case 'inspect':inspect(items.find(x=>x.id===id));break;
 case 'checkOffer':{
   const check=await api('/ton/nfts/'+encodeURIComponent(id)+'/offer');
   if(!sheet.open||!$('#offerText'))break;
   if(check.state==='listed'&&check.offer?.source==='marketapp'&&check.offer.id===id&&!check.offer.busy&&current?.id===id){
     key=fresh();current=check.offer;days=current.min;method=cfg.methods[0];detail()
   }else $('#offerText').textContent=check.state==='busy'?'Bu NFT hozir band.':check.state==='not_listed'?'Bu NFT uchun ijara taklifi topilmadi.':'Taklifni to‘liq tekshirib bo‘lmadi.';
   break
 }
 case 'logout':catalogCache.clear();await api('/web/logout',{});location.reload();break;
 case 'discount':popup('<h2>Muddat uchun chegirma</h2><p>Eng yuqori mos chegirma butun ijara narxiga bir marta qo‘llanadi.</p><div class="bands"><b>1–15 kun</b><span>0%</span><b>16–25 kun</b><span>15%</span><b>26–50 kun</b><span>20%</span><b>51 kundan</b><span>25%</span></div><p>Chegirma alohida xizmat haqiga tatbiq etilmaydi.</p>'+btn('close','Tushunarli','','primary full'));break;
 case 'filters':filterSheet();break;
 case 'apply':{
   const f=Object.fromEntries([...body.querySelectorAll('[data-filter]')].map(n=>[n.dataset.filter,n.value]));
   if([...body.querySelectorAll('input')].some(n=>!n.checkValidity())||f.max_uzs&&+f.min_uzs>+f.max_uzs)throw Error('Narx va muddatni tekshiring.');
   choices=f;sheet.close();await openTab(tab);break
 }
 case 'clear':choices={};sheet.close();await openTab(tab);break;
 case 'remove':delete choices[id];await openTab(tab);break;
 case 'info':
  popup(`<h2>Gifty haqida</h2><p>Sovg‘ani ijaraga olganda uni profilingizda vaqtincha ko‘rsatishingiz mumkin. Sotish va boshqa hamyonga o‘tkazish huquqi berilmaydi.</p>
  ${demo()?'<div class="tip">TON katalogi TonAPI’dan olingan. Sinov ijarasidagi narxlar, mavjudlik va buyurtmalar namuna. Haqiqiy NFT va to‘lov ishlatilmaydi.</div><button class="outline full" data-action="reset">Sinov buyurtmalarini tozalash</button>':`<p>To‘lov ${web?'Click yoki Payme':'Telegram Stars'} orqali. Operator Marketapp’da ijarani tasdiqlagach, o‘z Telegram profilingizni ulaysiz. Muammo bo‘lsa, buyurtma raqami bilan yordamga murojaat qiling.</p><p>${esc(cfg.help_text)}</p><p>Marketapp ulanishni saqlaydi. Uzish mavjud ko‘rsatishni bekor qilmaydi.</p><p>Yordam · @${esc(cfg.support)}</p>${btn('disconnect','Marketapp ulanishini uzish','','outline full')}`}
  ${web?btn('logout','Hisobdan chiqish','','outline full'):''}${btn('close','Tushunarli','','primary full')}`);break;
 case 'close':sheet.close();break;
 case 'reset':if(demo()){await api('/demo/reset',{});sheet.close();await openTab('all')}break;
 case 'like':fav.has(id)?fav.delete(id):fav.add(id);save('gifty.fav',[...fav]);
 if(chain){if(fav.has(id))savedTon[id]=items.find(x=>x.id===id);else delete savedTon[id];save('gifty.savedTon',savedTon)}
 if(tab==='fav'&&chain)await openTab(tab,true);else render();break;
 case 'home':choices={};$('#search').value='';await openTab('all');break;
 case 'refresh':catalogCache.clear();await openTab(tab);break;
 case 'orders':sheet.close();await openTab('orders');break;
 case 'select':current=items.find(g=>g.id===id);days=+choices.days||current.min;method=cfg.methods[0]||'stars';key=fresh();detail();break;
 case 'step':days=Math.max(current.min,Math.min(current.max,Math.floor(days)+Number(id)));updateBill();break;
 case 'day':days=+id;updateBill();break;
 case 'method':method=id;updateBill();break;
 case 'reserve':{
   if(viewOnly()||!current||current.activation===false)throw Error('Faollashtirish yopiq.');
   const early=!!current.sellable&&document.querySelector('#consentSale')?.checked===true;
   if(current.sellable&&!early)throw Error('Erta tugash shartini tasdiqlang.');
   const input={item:current.id,days},total=calc(current,days,method).total,cur=currency(),selected=method,idem=key;
   const check=await api('/quote?currency='+cur,input);
   if(!sheet.open||key!==idem)return;
   if(check.prices[cur].total!==total||!check.methods.includes(selected))throw Error('Narx yoki usul o‘zgardi. Katalogni yangilang.');
   const rec=await api('/orders',{...input,total,method:selected,accept_early_end:early},idem);
   if(!sheet.open||key!==idem){toast('Buyurtmani Ijaralar bo‘limidan tekshiring.');break}
   if(rec.status==='reserved')await pay(rec);else{sheet.close();await openTab('orders')}
   break
 }
 case 'pay':await pay(r);break;
 case 'cancel':await api('/orders/'+id+'/cancel',{});await openTab('orders');break;
 case 'connect':
   body.dataset.order=id;
   if(demo()){popup(`<h2>Ulash sinovi</h2><p>Haqiqiy ijarada Marketapp orqali Telegram profilingizni tasdiqlaysiz. Bu sinov profilingizni o‘zgartirmaydi.</p>${btn('display','Sinovni yakunlash',id,'primary full')}`)}
   else{popup('<h2>Profilni ulash</h2><p>Marketapp javobi kutilmoqda…</p>');await profile(id)}
   break;
 case 'copy':await navigator.clipboard.writeText(body.querySelector('a').href);body.querySelector('[data-action=copy]').textContent='Nusxalandi';break;
 case 'disconnect':popup('<h2>Bog‘lanishni uzasizmi?</h2><p>Bu amal faol ijarani bekor qilmaydi.</p>'+btn('unlinkConfirm','Bog‘lanishni uzish','','primary full')+btn('close','Ortga','','soft full'));break;
 case 'unlinkConfirm':{
   const result=await api('/profile/disconnect',{consent:true});
   if(result.status!=='disconnected')throw Error('Bog‘lanishni uzish tasdiqlanmadi.');
   sheet.close();toast('Ulanish uzildi');break
 }
 case 'display':await api('/orders/'+id+'/display',{consent:true});sheet.close();await openTab('orders');break;
 case 'exceptions':{
   const rows=await api('/operator/exceptions');
   popup('<h2>Tekshiriladigan to‘lovlar</h2>'+ (rows.map(x=>`<p class="mono">${esc(x.oid)} · ID ${esc(x.uid)}</p><p>${x.amount} ${esc(x.currency)} · ${esc(x.status)}</p>${x.currency==='XTR'&&x.status==='review'?btn('askExtra','Ushbu kirimni qaytarish',x.ref,'outline full'):''}`).join('')||'<p>Tekshiruv navbati bo‘sh.</p>'));break
 }
 case 'askExtra':popup('<h2>Ortiqcha kirim qaytarilsinmi?</h2><p>Faqat tanlangan Stars kirimi qaytariladi.</p>'+btn('refundExtra','Qaytarishni tasdiqlash',id,'primary full'));break;
 case 'refundExtra':await api('/operator/exceptions/'+encodeURIComponent(id)+'/refund',{});sheet.close();await openTab('admin');break;
 case 'evidence':{
    const st=await api('/operator/'+id+'/statement'),w=st.operator,c=st.customer;
    const proofType=w.tx?'return':'payment';
    const label=w.tx?'Qaytgan mablag‘ tranzaksiyasi':'Operator chiqim tranzaksiyasi';
    popup(`<h2>Hisobni tekshirish</h2><p>Mijoz · ${c.received} ${esc(c.currency)} · qaytgan ${c.refunded}</p><p>Operator · ${w.sent??'—'} nanogram · qaytgan ${w.returned??'—'} · komissiya ${w.wallet_fees??'—'}</p>
    <p>${w.early_cancel_at?'Ijara erta to‘xtadi. Bekor bo‘lish qaytim dalili emas.':''}</p>
    ${(!w.tx&&['signing','review'].includes(r.status)||w.tx&&w.early_cancel_at&&!w.return_tx)?'<label>'+label+'<input id="publicHash" class="mono" placeholder="Ochiq tx hash · 64 hex" maxlength="64"></label>'+btn('prove',label+'ni tekshirish',id,'primary full'):''}
    ${w.return_tx&&r.status==='review'&&r.method==='stars'?btn('refund','Stars qaytarish',id,'outline full'):''}`);
    body.dataset.proof=proofType;break
 }
 case 'prove':{
    const tx_hash=$('#publicHash').value.trim();
    if(!/^[0-9a-f]{64}$/i.test(tx_hash))throw Error('Ochiq tranzaksiya hashini kiriting.');
    await api('/operator/'+id+'/proof',{tx_hash,kind:body.dataset.proof});
    sheet.close();await openTab('admin');toast('Zanjir dalili qayd etildi. Provayderni ham tekshiring.');break
 }
 case 'prepare':await prepare(id);break;
 case 'check':await api('/operator/'+id+'/reconcile',{});await openTab('admin');break;
 case 'refund':popup(`<h2>To‘lov qaytarilsinmi?</h2><p>${r.total} Stars. Avval provayderda va blokcheynda ijara bajarilmaganini tekshiring. Natija noaniq bo‘lsa, qaytarmang.</p>${btn('confirmedRefund','Tekshirdim, qaytarish',id,'primary full')}`);break;
 case 'confirmedRefund':await api('/operator/'+id+'/refund',{});sheet.close();await openTab('admin');break
 }
}
function kSafe(b){return b.dataset.action!=='step'||(+b.dataset.id<0?days>current.min:days<current.max)}
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-action],[data-tab]');
 if(!b||locked||!cfg.mode)return;
 locked=true;b.disabled=true;
 try{if(b.dataset.tab){clearTimeout(searchDelay);$('#search').value='';await openTab(b.dataset.tab)}else await action(b.dataset.action,b.dataset.id)}
 catch(err){fail(err)}finally{if(kSafe(b)&&!['prev','next'].includes(b.dataset.action))b.disabled=false;locked=false}
});
$('#filters').onchange=e=>{choices[e.target.dataset.filter]=e.target.value;openTab(tab).catch(fail)};
$('#search').maxLength=140;
$('#search').oninput=()=>{clearTimeout(searchDelay);if(!chain){render();return}
  ++refreshId;searchDelay=setTimeout(()=>{if(chain&&['all','fav'].includes(tab))openTab(tab).catch(fail)},220)
};
$('#pageNumber').onchange=async e=>{
 if(!e.target.value||!e.target.checkValidity()){nav();return}
 offset=(Number(e.target.value)-1)*pageSize;try{await openTab(tab,true);window.scrollTo(0,0)}catch(err){fail(err)}
};
$('#pageNumber').onkeydown=e=>{if(e.key==='Enter')e.target.blur()};
$('#sort').onchange=e=>{$('#sortName').textContent=e.target.selectedOptions[0].text;if(chain)openTab(tab).catch(fail);else render()};
$('#more').onclick=()=>openTab(tab,true).catch(fail);
document.addEventListener('submit',e=>e.preventDefault());
async function start(){
 const loadingId=loader.begin('Katalog tayyorlanmoqda…',{immediate:true});
 try{if(web&&(tg?.initData||location.hash.includes('tgWebAppData=')))throw Error('Telegram ichida faqat botdan Stars orqali davom eting.');
 if(web&&!(await webLogin()))return;
 if(tg?.initData&&!web&&!miniSession){
    const session=await api('/auth/telegram',{});
    if(!session.access_token)throw Error('Botdan qayta oching.');
    catalogCache.clear();miniSession=session.access_token;
 }
 cfg=await api('/me');
 if(tg?.initData&&(cfg.channel!=='telegram'||cfg.methods.length!==1||cfg.methods[0]!=='stars'))throw Error('Telegram to‘lov kanali mos emas.');const params=new URLSearchParams(location.search);chain=!params.has('rent');nav();await openTab(params.has('panel')&&cfg.admin?'admin':params.has('orders')?'orders':'all')}
 catch(e){grid.innerHTML=`<div class="empty">${esc(e.message)}<br><button class="soft" id="retry">Qayta urinish</button></div>`;$('#retry').onclick=start}
 finally{loader.end(loadingId)}
}
start();
