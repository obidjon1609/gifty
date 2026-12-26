/* Local-only experience helpers: no location, storage, or network credentials. */
'use strict';
(function(root){
 const VERSION='5.3.0';
 const labels={winter:'Qish',spring:'Bahor',summer:'Yoz',autumn:'Kuz'};
 const months=['yanvar','fevral','mart','aprel','may','iyun','iyul','avgust','sentabr','oktabr','noyabr','dekabr'];
 function seasonFor(date){
   const month=date.getMonth(),hour=date.getHours();
   const season=month<2||month===11?'winter':month<5?'spring':month<8?'summer':'autumn';
   return {season,period:hour<6||hour>=19?'night':hour<10?'morning':hour<17?'day':'evening',
     label:labels[season]+' · '+date.getDate()+'-'+months[month]};
 }
 function applyTheme(date=new Date(),doc=root.document){
   if(!doc)return;
   const value=seasonFor(date),el=doc.documentElement;
   el.dataset.season=value.season;el.dataset.period=value.period;
   const label=doc.querySelector('#seasonLabel');if(label)label.textContent=value.label;
   return value;
 }
 // Only callers able to prove an endpoint contains public catalogue metadata use this.
 // No browser storage or SW; LRU eviction, absolute TTL, and pending request coalescing.
 class PublicCache{
   constructor({ttl=45000,max=12,clock=Date.now}={}){
     this.ttl=ttl;this.max=max;this.clock=clock;this.entries=new Map();this.pending=new Map();this.epoch=0;
   }
   clear(){this.entries.clear();this.pending.clear();this.epoch++}
   async get(path,load){
     if(typeof path!=='string'||!path.startsWith('/ton/nfts?'))return load();
     const params=new URLSearchParams(path.slice('/ton/nfts?'.length));params.sort();
     const key=params.toString(),old=this.entries.get(key);
     if(old&&old.expires>this.clock()){
       this.entries.delete(key);this.entries.set(key,old);return old.value;
     }
     this.entries.delete(key);
     if(this.pending.has(key))return this.pending.get(key);
     const epoch=this.epoch;
     const promise=Promise.resolve().then(load).then(value=>{
       if(epoch===this.epoch&&value&&Array.isArray(value.items)){
         this.entries.set(key,{value,expires:this.clock()+this.ttl});
         while(this.entries.size>this.max)this.entries.delete(this.entries.keys().next().value);
       }
       return value;
     }).finally(()=>{if(this.pending.get(key)===promise)this.pending.delete(key)});
     this.pending.set(key,promise);return promise;
   }
 }
 function motionAllowed(win=root){
   return !win.matchMedia?.('(prefers-reduced-motion: reduce)').matches&&!win.navigator?.connection?.saveData;
 }
 function createLoader(doc=root.document,win=root){
   const panel=doc.querySelector('#loading'),video=doc.querySelector('#loadingVideo'),grid=doc.querySelector('#grid'),label=doc.querySelector('#loadingLabel');
   let timer,serial=0,active=false;
   const stopVideo=()=>{
     video?.pause?.();
     // Unload bytes/decoder on exit; HTTP cache retains the public clip.
     if(video?.getAttribute?.('src')){video.removeAttribute('src');video.load?.()}
   };
   const end=id=>{
     if(id!==serial)return;
     active=false;win.clearTimeout(timer);stopVideo();
     panel.hidden=true;grid.setAttribute('aria-busy','false');
   };
   const begin=(message='NFT’lar yuklanmoqda…',{immediate=false}={})=>{
     const wasVisible=active&&!panel.hidden;
     const id=++serial;active=true;win.clearTimeout(timer);stopVideo();
     label.textContent=message;grid.setAttribute('aria-busy','true');
     panel.hidden=!(immediate||wasVisible);
     timer=win.setTimeout(()=>{
       if(!active||id!==serial)return;
       panel.hidden=false;
       if(!motionAllowed(win)||doc.hidden||!video?.play)return;
       video.src='/assets/loading.mp4?v='+VERSION;
       try{Promise.resolve(video.play()).catch(()=>{if(id===serial)stopVideo()})}catch{stopVideo()}
     },180);
     return id;
   };
   doc.addEventListener('visibilitychange',()=>{if(doc.hidden)video?.pause?.();else if(active&&!panel.hidden&&motionAllowed(win)&&video?.getAttribute?.('src'))Promise.resolve(video.play()).catch(()=>stopVideo())});
   win.matchMedia?.('(prefers-reduced-motion: reduce)').addEventListener?.('change',()=>{if(!motionAllowed(win))stopVideo()});
   return {begin,end};
 }
 const api={VERSION,seasonFor,applyTheme,PublicCache,motionAllowed,createLoader};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 root.GiftyExperience=api;
 if(root.document){
   const update=()=>applyTheme();
   update();
   root.addEventListener?.('focus',update);
   root.document.addEventListener('visibilitychange',()=>{if(!root.document.hidden)update()});
   root.setInterval?.(()=>{if(!root.document.hidden)update()},60000);
 }
})(typeof window!=='undefined'?window:globalThis);
