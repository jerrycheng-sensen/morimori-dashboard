export default function({parentElement,data}) {
  const doc=parentElement.ownerDocument || document;
  const root=doc.documentElement;
  const KEY=Symbol.for('mori.interface.motion.v1');
  const state=doc[KEY] || (doc[KEY]={seen:new WeakSet(),page:null,replay:0,introActive:false});
  if(state.dispose)state.dispose();
  const timers=new Set(),animations=new Set(),pending=new Map();let stopped=false,observer,intersection;
  const later=(fn,ms)=>{const id=setTimeout(()=>{timers.delete(id);if(!stopped)fn();},ms);timers.add(id);return id;};
  const animate=(node,frames,options)=>{
    if(!node || reduced || !node.animate)return null;
    const effect=node.animate(frames,{easing:'cubic-bezier(.22,1,.36,1)',fill:'none',...options});
    animations.add(effect);effect.finished.catch(()=>{}).finally(()=>{if(options?.fill!=='forwards')animations.delete(effect);});return effect;
  };
  const media=matchMedia('(prefers-reduced-motion: reduce)');
  let reduced=Boolean(data.reduced || media.matches);
  root.classList.toggle('mori-reduced-motion',reduced);
  const dialog=parentElement.querySelector('#mori-intro');
  const target=()=>doc.querySelector('#mori-brand-target');
  const main=()=>doc.querySelector('[data-testid="stMain"]');
  const glyph=parentElement.querySelector('#intro-glyph');
  const wordmark=parentElement.querySelector('#intro-wordmark');
  wordmark.src=data.logo;glyph.src=data.glyph;
  let previousFocus=null,introFinished=true;
  function finishIntro() {
    if(introFinished && !dialog.open)return;
    introFinished=true;timers.forEach(clearTimeout);timers.clear();
    if(dialog.open)dialog.close();
    root.classList.remove('mori-intro-active');state.introActive=false;
    glyph.style.opacity='0';
    const mark=target();if(mark)mark.classList.remove('mori-mark-in-flight');
    const waiting=[...pending];pending.clear();
    waiting.forEach(([node,opacity])=>{node.style.opacity=opacity;});
    if(!stopped && !reduced)waiting.forEach(([node],index)=>{
      if(!node.isConnected)return;
      const bounds=node.getBoundingClientRect();
      if(bounds.top<innerHeight && bounds.bottom>0)reveal(node,index);else intersection?.observe(node);
    });
    if(previousFocus?.isConnected && typeof previousFocus.focus==='function')previousFocus.focus({preventScroll:true});
  }
  const onCancel=event=>{event.preventDefault();finishIntro();};
  dialog.addEventListener('cancel',onCancel);
  const skip=parentElement.querySelector('#intro-skip');skip.onclick=finishIntro;
  let seen=false;try{seen=sessionStorage.getItem('mori.brand-intro.v1')==='seen';}catch{seen=Boolean(state.introSeen);}
  const replay=Number(data.replay)>Number(state.replay);state.replay=Number(data.replay);
  const startIntro=()=>{
    if(stopped || reduced || !data.enabled || (!replay && seen))return;
    state.introSeen=true;try{sessionStorage.setItem('mori.brand-intro.v1','seen');}catch{}
    previousFocus=doc.activeElement;introFinished=false;
    try{
      // This timeout is armed before animations so a failure cannot trap the UI.
      later(finishIntro,6500);
      if(typeof dialog.showModal!=='function'){finishIntro();return;}
      dialog.showModal();state.introActive=true;root.classList.add('mori-intro-active');
      const current=doc.querySelector('[data-testid="stAppViewContainer"]');
      current?.querySelectorAll(CARD).forEach(node=>{state.seen.delete(node);reveal(node);});
      const back=parentElement.querySelector('.intro-backdrop');
      const stage=parentElement.querySelector('.intro-stage');
      const meta=[...parentElement.querySelectorAll('.intro-overline,#intro-title,#intro-description,.intro-progress,.intro-edition')];
      animate(wordmark,[{opacity:0,transform:'translateY(12px) scale(.98)'},{opacity:1,transform:'translateY(0) scale(1)'}],{duration:850,fill:'forwards'});
      animate(parentElement.querySelector('.intro-progress i'),[{transform:'scaleX(0)'},{transform:'scaleX(1)'}],{duration:3300,fill:'forwards'});
      later(()=>{
        const logo=wordmark.getBoundingClientRect(), scale=logo.width/160.57592;
        const from={left:logo.left+114*scale,top:logo.top,width:46.57592*scale,height:33.5*scale};
        Object.assign(glyph.style,{left:from.left+'px',top:from.top+'px',width:from.width+'px',height:from.height+'px',opacity:'1'});
        animate(wordmark,[{opacity:1},{opacity:0}],{duration:500,fill:'forwards'});
        meta.forEach(node=>animate(node,[{opacity:1},{opacity:0}],{duration:500,fill:'forwards'}));
        const cx=innerWidth/2-from.width/2,cy=innerHeight*.45-from.height/2;
        animate(glyph,[{transform:'translate(0,0)'},{transform:`translate(${cx-from.left}px,${cy-from.top}px)`}],{duration:600,fill:'forwards'});
        later(()=>{
          const mark=target(), rect=mark?.getBoundingClientRect();
          // Land inside the final, complete original wordmark, never beside typed text.
          const visible=rect && rect.width>0 && rect.left>=0 && rect.right<=innerWidth;
          const scale=visible ? rect.width/160.57592 : 1;
          const destination=visible ? {left:rect.left+114*scale,top:rect.top,width:46.57592*scale,height:33.5*scale} : {left:cx,top:cy,width:from.width,height:from.height};
          if(mark && rect?.left>=0)mark.classList.add('mori-mark-in-flight');
          const startTransform=`translate(${cx-from.left}px,${cy-from.top}px) scale(1)`;
          const endTransform=`translate(${destination.left-from.left}px,${destination.top-from.top}px) scale(${destination.width/from.width},${destination.height/from.height})`;
          animate(glyph,[{transform:startTransform},{transform:endTransform}],{duration:1600,fill:'forwards'});
          animate(back,[{opacity:1},{opacity:0}],{duration:1400,delay:250,fill:'forwards'});
          animate(parentElement.querySelector('.intro-atmosphere'),[{opacity:1},{opacity:0}],{duration:1200,fill:'forwards'});
          later(()=>{
            const content=main();animate(content,[{opacity:.35,transform:'translateY(8px)'},{opacity:1,transform:'translateY(0)'}],{duration:1000});
            // Reveal content while the backdrop recedes, rather than after a blank pause.
            const waiting=[...pending];pending.clear();
            waiting.forEach(([node,opacity],index)=>{
              node.style.opacity=opacity;state.seen.add(node);
              animate(node,[{opacity:.15,transform:'translateY(6px)'},{opacity:1,transform:'translateY(0)'}],{duration:900,delay:Math.min(index,3)*45});
            });
          },650);
          later(()=>{
            if(mark)mark.classList.remove('mori-mark-in-flight');
            animate(glyph,[{opacity:1},{opacity:0}],{duration:350,fill:'forwards'});
          },1600);
          later(finishIntro,2000);
        },700);
      },1500);
    }catch{finishIntro();}
  };
  const CARD='.mori-stat,.mori-platform-card,.mori-outcome-card,.mori-insight,.mori-history-card,.mori-basic-card,.mori-money-metric,[data-testid="stMetric"],[data-testid="stForm"],[data-testid="stDataFrame"],[data-testid="stVegaLiteChart"]';
  function reveal(node,index=0){
    if(state.introActive){if(!pending.has(node))pending.set(node,node.style.opacity || '');node.style.opacity='0';return;}
    if(state.seen.has(node))return;state.seen.add(node);
    const chart=node.matches('[data-testid="stVegaLiteChart"]');
    animate(node,chart?[{opacity:.4},{opacity:1}]:[{opacity:.15,transform:'translateY(12px)'},{opacity:1,transform:'translateY(0)'}],{duration:chart?640:440,delay:Math.min(index,4)*55});
  }
  function scan(scope){
    if(reduced)return;
    const nodes=[];if(scope.matches?.(CARD))nodes.push(scope);if(scope.querySelectorAll)nodes.push(...scope.querySelectorAll(CARD));
    nodes.forEach((node,i)=>{
      if(state.seen.has(node))return;
      const bounds=node.getBoundingClientRect();
      if(bounds.top<innerHeight && bounds.bottom>0)reveal(node,i);else intersection?.observe(node);
    });
  }
  if(!reduced && typeof IntersectionObserver==='function')intersection=new IntersectionObserver(entries=>entries.forEach(item=>{
    if(item.isIntersecting){intersection.unobserve(item.target);reveal(item.target);}
  }),{threshold:.05});
  const pageChanged=state.page!==null && state.page!==data.page;state.page=data.page;
  if(pageChanged){
    const heading=doc.querySelector('.mori-page-header');animate(heading,[{opacity:.2,transform:'translateY(8px)'},{opacity:1,transform:'translateY(0)'}],{duration:360});
  }
  const app=doc.querySelector('[data-testid="stAppViewContainer"]');
  if(app && typeof MutationObserver==='function'){
    observer=new MutationObserver(records=>{
      const added=records.flatMap(record=>[...record.addedNodes]).filter(node=>node.nodeType===1);
      added.forEach(scan);
    });observer.observe(app,{childList:true,subtree:true});scan(app);
  }
  const onMediaChange=()=>{reduced=Boolean(data.reduced || media.matches);root.classList.toggle('mori-reduced-motion',reduced);if(reduced){finishIntro();animations.forEach(a=>a.cancel());}};
  media.addEventListener?.('change',onMediaChange);
  const onResize=()=>{if(state.introActive)finishIntro();};
  const onVisibility=()=>{if(doc.hidden && state.introActive)finishIntro();};
  addEventListener('resize',onResize);doc.addEventListener('visibilitychange',onVisibility);
  // Layout is measured from the actual sidebar, including the collapsed/mobile case.
  if(data.enabled && !reduced && (!seen || replay))later(startIntro,100);
  const dispose=()=>{
    if(stopped)return;stopped=true;observer?.disconnect();intersection?.disconnect();
    timers.forEach(clearTimeout);timers.clear();animations.forEach(a=>a.cancel());animations.clear();
    finishIntro();dialog.removeEventListener('cancel',onCancel);media.removeEventListener?.('change',onMediaChange);skip.onclick=null;removeEventListener('resize',onResize);doc.removeEventListener('visibilitychange',onVisibility);
  };
  state.dispose=dispose;return dispose;
}
