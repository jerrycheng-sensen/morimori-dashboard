import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('../assets/interface-motion.js',import.meta.url),'utf8');
const render=(await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'))).default;

function fixture({seen=false,reduced=false,enabled=true}={}) {
  let now=0,next=1;const tasks=new Map(),effects=[],events=new Map(),storage=new Map();
  if(seen)storage.set('mori.brand-intro.v1','seen');
  globalThis.setTimeout=(cb,ms)=>{const id=next++;tasks.set(id,{cb,at:now+ms});return id;};
  globalThis.clearTimeout=id=>tasks.delete(id);
  globalThis.innerWidth=1440;globalThis.innerHeight=1000;
  globalThis.addEventListener=(key,cb)=>events.set(key,cb);globalThis.removeEventListener=key=>events.delete(key);
  const media={matches:reduced,addEventListener:(key,cb)=>{media.changed=cb;},removeEventListener:()=>{media.changed=null;}};
  globalThis.matchMedia=()=>media;
  globalThis.sessionStorage={getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)};
  function element(rect={left:20,top:30,width:180,height:51.44,bottom:81.44,right:200}) {
    const classes=new Set(),listeners=new Map();
    return {style:{},rect,isConnected:true,open:false,focusCount:0,
      classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c),toggle:(c,on)=>on?classes.add(c):classes.delete(c)},
      getBoundingClientRect(){return this.rect;},showModal(){this.open=true;},close(){this.open=false;},
      focus(){this.focusCount++;},addEventListener:(event,cb)=>listeners.set(event,cb),removeEventListener:event=>listeners.delete(event),
      fire(event,obj={}){listeners.get(event)?.(obj);},querySelectorAll:()=>[],matches:()=>false,
      animate(frames,options){const effect={frames,options,cancelled:false,finished:Promise.resolve(),cancel(){this.cancelled=true;}};effects.push(effect);return effect;}};
  }
  const dialog=element(),target=element(),focus=element(),main=element(),root=element();
  const wordmark=element({left:400,top:300,width:430,height:123,bottom:423,right:830});
  const nodes={'#mori-intro':dialog,'#intro-glyph':element(),'#intro-wordmark':wordmark,'#intro-skip':element(),'.intro-backdrop':element(),'.intro-stage':element(),'.intro-atmosphere':element(),'.intro-progress i':element()};
  const meta=[element(),element(),element()];
  const app=element(),card=element();app.querySelectorAll=()=>[card];
  const doc={documentElement:root,activeElement:focus,hidden:false,
    querySelector:selector=>({'#mori-brand-target':target,'[data-testid="stMain"]':main,'[data-testid="stAppViewContainer"]':app,'.mori-page-header':element()})[selector],
    addEventListener:(event,cb)=>events.set(event,cb),removeEventListener:event=>events.delete(event)};
  const parent={ownerDocument:doc,querySelector:key=>nodes[key],querySelectorAll:()=>meta};
  globalThis.MutationObserver=class{observe(){}disconnect(){}};
  globalThis.IntersectionObserver=class{observe(){}unobserve(){}disconnect(){}};
  const data={page:'數據總覽|廣告成效',enabled,reduced:false,replay:0,logo:'data:logo',glyph:'data:glyph'};
  async function advance(ms){const end=now+ms;while(true){const due=[...tasks].filter(([,v])=>v.at<=end).sort((a,b)=>a[1].at-b[1].at)[0];if(!due)break;now=due[1].at;tasks.delete(due[0]);due[1].cb();await Promise.resolve();}now=end;await Promise.resolve();}
  return {card,render:()=>render({parentElement:parent,data}),advance,data,dialog,nodes,doc,target,focus,root,media,effects,tasks,events,storage};
}

test('intro isolates original glyph, lands once, and restores UI without later focus stealing',async()=>{
  const f=fixture();f.render();await f.advance(100);assert.equal(f.dialog.open,true);
  await f.advance(2300);assert.equal(f.target.classList.contains('mori-mark-in-flight'),true);
  await f.advance(2200);assert.equal(f.dialog.open,false);assert.equal(f.target.classList.contains('mori-mark-in-flight'),false);
  assert.equal(f.focus.focusCount,1);await f.advance(3000);assert.equal(f.focus.focusCount,1);
  assert.equal(f.storage.get('mori.brand-intro.v1'),'seen');
});

test('skip clears remaining phases and failsafe rather than hiding the brand after dismissal',async()=>{
  const f=fixture();f.render();await f.advance(150);f.nodes['#intro-skip'].onclick();
  assert.equal(f.dialog.open,false);await f.advance(6000);
  assert.equal(f.target.classList.contains('mori-mark-in-flight'),false);assert.equal(f.focus.focusCount,1);assert.equal(f.tasks.size,0);
});

test('rerun and navigation do not replay; explicit replay works and old disposal cannot stop it',async()=>{
  const f=fixture({seen:true});const old=f.render();await f.advance(500);assert.equal(f.dialog.open,false);
  f.data.page='專案預算|overview';f.render();await f.advance(500);assert.equal(f.dialog.open,false);
  f.data.replay=1;f.render();old();await f.advance(150);assert.equal(f.dialog.open,true);await f.advance(5000);assert.equal(f.dialog.open,false);
});

test('Escape cancels intro and viewport changes safely dismiss an in-flight glyph',async()=>{
  const f=fixture();f.render();await f.advance(110);let prevented=false;
  f.dialog.fire('cancel',{preventDefault(){prevented=true;}});assert.ok(prevented);assert.equal(f.dialog.open,false);
  f.data.replay=1;f.render();await f.advance(1600);f.events.get('resize')();assert.equal(f.dialog.open,false);assert.equal(f.target.classList.contains('mori-mark-in-flight'),false);
});

test('OS reduced motion and disabled intro remain usable, including live preference changes',async()=>{
  const f=fixture({reduced:true});f.render();await f.advance(4000);assert.equal(f.dialog.open,false);assert.equal(f.effects.length,0);
  assert.equal(f.root.classList.contains('mori-reduced-motion'),true);
  const noIntro=fixture({enabled:false});noIntro.render();await noIntro.advance(4000);assert.equal(noIntro.dialog.open,false);
  const live=fixture();live.render();await live.advance(110);live.media.matches=true;live.media.changed();assert.equal(live.dialog.open,false);
});

test('cleanup closes the modal and disconnects every scheduled phase',async()=>{
  const f=fixture();const dispose=f.render();await f.advance(120);dispose();await f.advance(6000);
  assert.equal(f.dialog.open,false);assert.equal(f.tasks.size,0);assert.equal(f.root.classList.contains('mori-intro-active'),false);
});


test('cards are revealed after logo completion and restored when skipped or disposed',async()=>{
  const f=fixture();const dispose=f.render();await f.advance(110);assert.equal(f.card.style.opacity,'0');
  f.nodes['#intro-skip'].onclick();assert.equal(f.card.style.opacity,'');
  f.data.replay=1;const next=f.render();await f.advance(110);assert.equal(f.card.style.opacity,'0');
  next();assert.equal(f.card.style.opacity,'');assert.equal(f.dialog.open,false);dispose();
});
