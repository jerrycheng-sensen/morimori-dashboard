export default function({parentElement,data,setStateValue}) {
  const root=parentElement, q=id=>root.querySelector('#'+id), panel=q('range-panel'), trigger=q('range-trigger');
  const iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
  const parse=s=>new Date(s+'T12:00:00');
  panel.classList.toggle('mori-calendar-reduced',Boolean(data.reduced));
  trigger.style.transition=data.reduced?'none':'';
  const initial=data.initial;
  let chosen={...initial}, draft={...initial}, cursor=parse(initial.start), selectingEnd=false;
  q('range-value').textContent=initial.start.replaceAll('-','/')+' — '+initial.end.replaceAll('-','/');
  for(let m=0;m<12;m++){const o=document.createElement('option');o.value=m;o.textContent=(m+1)+' 月';q('range-month').append(o);}
  for(let y=Math.min(2019,parse(initial.start).getFullYear());y<=parse(data.today).getFullYear();y++){const o=document.createElement('option');o.value=y;o.textContent=y+' 年';q('range-year').append(o);}
  q('range-start').max=data.today;q('range-end').max=data.today;
  function calendar(target,month) {
    target.replaceChildren();const title=document.createElement('div');title.className='month-title';title.textContent=month.getFullYear()+' 年 '+(month.getMonth()+1)+' 月';target.append(title);
    const grid=document.createElement('div');grid.className='days';target.append(grid);
    for(const w of ['一','二','三','四','五','六','日']){const e=document.createElement('span');e.className='weekday';e.textContent=w;grid.append(e);}
    const start=new Date(month.getFullYear(),month.getMonth(),1,12), last=new Date(month.getFullYear(),month.getMonth()+1,0,12).getDate();
    for(let i=0;i<(start.getDay()+6)%7;i++){const e=document.createElement('span');e.className='blank';grid.append(e);}
    for(let day=1;day<=last;day++) {const value=iso(new Date(month.getFullYear(),month.getMonth(),day,12));const b=document.createElement('button');b.type='button';b.textContent=day;b.setAttribute('aria-label',value);b.disabled=value>data.today;
      if(value===draft.start||value===draft.end)b.className='edge';else if(value>draft.start&&value<draft.end)b.className='between';
      b.setAttribute('aria-pressed',value>=draft.start&&value<=draft.end?'true':'false');
      b.onclick=()=>{draft.label='自訂日期';if(!selectingEnd){draft.start=value;draft.end=value;selectingEnd=true;}else{if(value<draft.start){draft.end=draft.start;draft.start=value;}else draft.end=value;selectingEnd=false;}render();};grid.append(b);
    }
  }
  function render(){q('range-start').value=draft.start;q('range-end').value=draft.end;q('range-month').value=cursor.getMonth();q('range-year').value=cursor.getFullYear();q('range-summary').textContent=draft.start+' — '+draft.end;q('range-error').textContent='';
    for(const b of q('range-presets').querySelectorAll('button'))b.setAttribute('aria-pressed',b.textContent===draft.label?'true':'false');
    calendar(q('range-calendar'),cursor);calendar(q('range-calendar-next'),new Date(cursor.getFullYear(),cursor.getMonth()+1,1,12));}
  const title=document.createElement('strong');title.textContent='快捷期間';q('range-presets').append(title);
  for(const item of data.presets){const b=document.createElement('button');b.type='button';b.textContent=item.label;b.onclick=()=>{draft={...item};cursor=parse(draft.start);selectingEnd=false;render();};q('range-presets').append(b);}
  trigger.onclick=()=>{if(panel.matches(':popover-open')){panel.hidePopover();return;}draft={...chosen};cursor=parse(draft.start);selectingEnd=false;render();panel.showPopover();const r=trigger.getBoundingClientRect(), width=panel.getBoundingClientRect().width;panel.style.left=Math.max(12,Math.min(r.left,innerWidth-width-12))+'px';panel.style.top=Math.max(12,Math.min(r.bottom+8,innerHeight-panel.getBoundingClientRect().height-12))+'px';};
  panel.addEventListener('toggle',()=>trigger.setAttribute('aria-expanded',panel.matches(':popover-open')?'true':'false'));
  q('range-prev').onclick=()=>{cursor=new Date(cursor.getFullYear(),cursor.getMonth()-1,1,12);render();};q('range-next').onclick=()=>{cursor=new Date(cursor.getFullYear(),cursor.getMonth()+1,1,12);render();};
  q('range-month').onchange=()=>{cursor=new Date(cursor.getFullYear(),Number(q('range-month').value),1,12);render();};q('range-year').onchange=()=>{cursor=new Date(Number(q('range-year').value),cursor.getMonth(),1,12);render();};
  q('range-start').onchange=()=>{draft.start=q('range-start').value;draft.label='自訂日期';if(draft.start)cursor=parse(draft.start);render();};q('range-end').onchange=()=>{draft.end=q('range-end').value;draft.label='自訂日期';render();};
  q('range-cancel').onclick=()=>panel.hidePopover();
  q('range-apply').onclick=()=>{if(!draft.start||!draft.end||draft.start>draft.end||draft.end>data.today||(parse(draft.end)-parse(draft.start))/86400000>1095){q('range-error').textContent='請選擇正確的日期範圍，最多三年且不超過今天。';return;}chosen={...draft};q('range-value').textContent=draft.start.replaceAll('-','/')+' — '+draft.end.replaceAll('-','/');panel.hidePopover();setStateValue('selection',chosen);};
  return ()=>{if(panel.matches(':popover-open'))panel.hidePopover();};
}
