'use strict';
let panel, area='queue', staged;
const namesAdmin={maintenance:'Texnik rejim',paused:'Savdoni pauza qilish',rich:'Rich messages',rate:'1 TON uchun Stars',uzs_rate:'1 TON uchun so‘m',fee:'Xizmat haqi · Stars',fee_uzs:'Xizmat haqi · so‘m',max_days:'Eng uzoq ijara · kun',welcome:'Bot salomlashuvi',help_text:'Yordam matni',maintenance_text:'Texnik xabar',banner:'Mini App e’loni',emoji_id:'Custom emoji ID'};
function numberBox(k,v,min,max,label=namesAdmin[k]){
 return `<label>${label}<input name="${k}" type="number" inputmode="numeric" ${k.startsWith('daily_')?'placeholder="Umumiy tarif"':'required'} min="${min}" max="${max}" value="${esc(v)}"></label>`
}
function toggle(k,v,description,label=namesAdmin[k]){
 return `<label class="switch"><span>${label}<small>${description}</small></span><input role="switch" name="${k}" type="checkbox" ${v?'checked':''}></label>`
}
function sectionForm(title,body,help){
 return `<form id="settingsForm" class="pane"><h2>${title}</h2><p>${help}</p>${body}<div class="actions">${btn('stage','O‘zgarishlarni ko‘rish')+btn('undo','Bekor qilish','','soft')}</div></form>`
}
function adminView(){
 if(!panel||!cfg.admin)return;
 const s=panel.settings,c=panel.counts,n=k=>c[k]||0;
 const live=panel.deployment_sales&&!s.paused&&!s.maintenance;
 const tabs={queue:'Navbat',price:'Narxlar',listings:'Takliflar',copy:'Matnlar',mode:'Rejim',audit:'Tarix'};
 const stats=[['To‘langan',n('paid')],['Imzo kutilmoqda',n('signing')],['Faol ijara',n('active')+n('shown')],['Tekshiruv',n('review')+n('refunding')+panel.exceptions]];
 const html=`<section class="studio"><div class="console"><div class="row"><b>Gifty Studio</b><span class="badge ${live?'go':''}">${s.maintenance?'Texnik rejim':live?'Savdo ochiq':'Savdo yopiq'}</span></div>
 <div class="counts">${stats.map(([k,v])=>`<div><strong>${v}</strong><small>${k}</small></div>`).join('')}</div>
 <div class="row"><small>Sozlamalar · v${panel.version}　 /　To‘lov istisnolari · ${panel.exceptions}</small>${btn('refresh','Yangilash','','soft')}</div></div>
 <div class="areas">${Object.entries(tabs).map(([k,v])=>btn('area',v,k,k===area?'primary':'soft')).join('')}</div><div id="editor"></div></section>`;
 grid.innerHTML=html;
 const editor=$('#editor');
 if(area==='queue'){
  editor.innerHTML=`<div class="areas">${['all','paid','signing','review','refunding'].map(st=>btn('selection',st==='all'?'Hammasi':states[st],st,'soft')).join('')}</div><section id="work"></section>`;
  if(panel.exceptions)editor.insertAdjacentHTML('afterbegin',btn('exceptions','Ortiqcha kirimlar · '+panel.exceptions,'','soft'));
  workQueue('all');return
 }
 if(area==='price'){
  editor.innerHTML=sectionForm('Tarif va limit',`<div class="cols">${numberBox('uzs_rate',s.uzs_rate,1,1e9)+numberBox('rate',s.rate,1,1e6)+numberBox('fee_uzs',s.fee_uzs,0,1e8)+numberBox('fee',s.fee,0,10000)+numberBox('max_days',s.max_days,1,180)}</div><div class="tip">16 kun · 15%　26 kun · 20%　51 kun · 25%<br>Chegirma xizmat haqiga tatbiq etilmaydi.</div>`,'Yangi narxlar oldingi buyurtmalarga ta’sir qilmaydi.')
 }
 if(area==='copy'){
  editor.innerHTML=sectionForm('Mijozga ko‘rinadigan matnlar',Object.entries({welcome:280,banner:180,help_text:300,maintenance_text:180,emoji_id:20}).map(([k,n])=>`<label>${namesAdmin[k]}<input name="${k}" maxlength="${n}" value="${esc(s[k])}" ${['banner','emoji_id'].includes(k)?'':'required'}></label>`).join('')+'<aside id="bubble"></aside>','Oddiy, bir qatorli matn kiriting. Emoji ID’ni bo‘sh qoldirsangiz oddiy emoji ishlatiladi.');
  const preview=()=>{$('#bubble').textContent='🎁 Gifty  ·  '+$('#settingsForm [name=welcome]').value};
  $('#settingsForm').oninput=preview;preview()
 }
 if(area==='mode'){
  editor.innerHTML=sectionForm('Xizmat rejimi',toggle('maintenance',s.maintenance,'Mijozga texnik xabar chiqadi. Yangi band va to‘lov boshlanmaydi.')+toggle('paused',s.paused,'Yangi xaridlar yopiladi. Faol ijaralar va boshlangan to‘lovlar davom etadi.')+toggle('rich',s.rich,'Telegram boyitilgan xabarni qabul qilmasa, oddiy xabar yuboriladi.'),'Serverdagi savdo va pilot cheklovi ustuvor.')
 }
 if(area==='listings'){
  const offers=new Map(panel.offers.map(o=>[o.id,o.title]));
  for(const x of panel.listing)if(!offers.has(x.item))offers.set(x.item,x.item.slice(0,18)+'…');
  editor.innerHTML=`<div class="pane"><h2>Marketapp takliflari</h2><p>So‘nggi besh daqiqada ko‘rilgan takliflar va avval sozlangan NFT’lar.</p>${btn('fetchListings','Takliflarni yuklash','','soft')}
  ${offers.size?`<label>NFT tanlang<select id="chooseListing">${[...offers].map(([id,title])=>`<option value="${esc(id)}">${esc(title)}</option>`).join('')}</select></label><div id="listingEditor"></div>`:'<p>Hali taklif yuklanmagan.</p>'}</div>`;
  if(offers.size){
    const fill=()=>{
      const id=$('#chooseListing').value,r=panel.listing.find(v=>v.item===id)||{};
      $('#listingEditor').innerHTML=sectionForm('Kunlik narx',`<p class="mono">${esc(id)}</p><div class="cols">${numberBox('daily_uzs',r.daily_uzs,1,1e9,'So‘m / kun')+numberBox('daily_xtr',r.daily_xtr,1,1e5,'Stars / kun')}</div>`+toggle('hidden',r.hidden,'Yangi buyurtmalar uchun taklifni yopadi.','Taklifni yashirish'),'Bo‘sh qiymat umumiy tarifga qaytaradi. Bu sozlama provayder narxini o‘zgartirmaydi.')
    };
    $('#chooseListing').onchange=fill;fill()
  }
 }
 if(area==='audit'){
  editor.innerHTML=`<div class="pane"><h2>O‘zgarishlar tarixi</h2>${panel.history.map(x=>`<details><summary>№${x.rev} · ${x.action==='listing'?'Taklif':'Sozlamalar'} · ${new Date(x.created*1000).toLocaleString('uz-UZ')}</summary><small>Operator · ${x.uid}</small>${diffView(x.changes)}</details>`).join('')||'<p>Hali tahrir yo‘q.</p>'}</div>`
 }
}
function workQueue(k){
 const rows=orders.filter(o=>k==='all'||o.status===k);
 $('#work').innerHTML=rows.map(order).join('')||'<div class="pane"><h2>Navbat bo‘sh</h2><p>Tanlangan holatda buyurtma yo‘q.</p></div>'
}
function diffView(x){
 const text=v=>typeof v==='boolean'?(v?'Yoqilgan':'O‘chiq'):typeof v==='object'?JSON.stringify(v):String(v??'—');
 return Object.entries(x).map(([key,v])=>`<p class="change"><b>${esc(namesAdmin[key]||({daily_uzs:'Kunlik so‘m',daily_xtr:'Kunlik Stars',hidden:'Yashirish',old:'Avval',new:'Yangi'}[key]||key))}</b> ${esc(Array.isArray(v)?v.map(text).join(' → '):text(v))}</p>`).join('')
}
async function adminAction(k,id){
 if(!cfg.admin||tab!=='admin')throw Error('Ruxsat yo‘q.');
 if(k==='area'){area=id;adminView();return}
 if(k==='selection'){workQueue(id);return}
 if(k==='undo'){adminView();return}
 if(k==='fetchListings'){await api('/gifts');await openTab('admin');return}
 if(k==='stage'){
    const f=$('#settingsForm');if(!f.reportValidity())return;
    const edits={};
    for(const el of f.querySelectorAll('input')){
      edits[el.name]=el.type==='checkbox'?el.checked:el.type==='number'?(el.value===''?null:Number(el.value)):el.value.trim()
    }
    const listing=area==='listings',item=listing?$('#chooseListing').value:null;
    const prev=listing?panel.listing.find(x=>x.item===item)||{}:panel.settings;
    const diff={};
    for(const [key,value] of Object.entries(edits)){
       const old=key==='hidden'?!!prev.hidden:prev[key]??null;
       if(old!==value)diff[key]=[old,value]
    }
    if(!Object.keys(diff).length){toast('O‘zgarish yo‘q.');return}
    staged={path:listing?'listing':'settings',data:{version:panel.version,...(listing?{item,...edits}:{settings:{...panel.settings,...edits}})}};
    popup(`<h2>Tahrirni tasdiqlang</h2>${item?`<p class="mono">${esc(item)}</p>`:''}${diffView(diff)}<div class="actions">${btn('close','Ortga','','soft')+btn('commit','Saqlash')}</div>`);return
 }
 if(k==='commit'&&staged){
    const next=staged;
    await api('/operator/'+next.path,next.data);
    staged=null;sheet.close();cfg=await api('/me');await openTab('admin');toast('Saqlandi.')
 }
}
