'use strict';
/* Saved evidence controls the edges. Layout never invents subject-to-lead links. */
const TenantGraph=(()=>{
 function model(run,query='',showExcluded=false){
  const graph=run?.graph||{},all=graph.nodes||[],edges=graph.edges||[];
  const root=all.find(n=>n.kind==='email_seed')||all.find(n=>n.url===graph.seed_url)||
   all.find(n=>n.provided_seed&&Number(n.hop||0)===0)||{url:'subject:'+run?.subject_id,kind:'subject',name:run?.subject_name||'Subject'};
  const text=query.trim().toLocaleLowerCase();
  const nodes=all.filter(n=>n.url!==root.url&&(showExcluded||(n.namesake_status!=='excluded'&&n.state!=='absent'))&&
   (!text||[n.handle,n.name,n.platform,n.url].join(' ').toLocaleLowerCase().includes(text)));
  const positions=new Map([[root.url,{x:0,y:0}],['subject:'+run?.subject_id,{x:0,y:0}]]);
  if(graph.seed_url)positions.set(graph.seed_url,{x:0,y:0});
  const groups=new Map();
  for(const node of nodes){const hop=Math.max(1,Math.min(3,Number(node.hop)||1));if(!groups.has(hop))groups.set(hop,[]);groups.get(hop).push(node);}
  let ring=0;
  for(const [,group] of [...groups].sort((a,b)=>a[0]-b[0])){
   group.sort((a,b)=>String(a.platform||'').localeCompare(String(b.platform||''))||a.url.localeCompare(b.url));
   for(let offset=0;offset<group.length;){const radius=nodes.length<=10?145+ring*45:210+ring*175,capacity=Math.max(6,Math.floor(2*Math.PI*radius/165));
    const chunk=group.slice(offset,offset+capacity);chunk.forEach((node,i)=>{
     const angle=2*Math.PI*i/chunk.length-Math.PI/2+ring*(nodes.length<=10?2.4:.2);positions.set(node.url,{x:radius*Math.cos(angle),y:radius*Math.sin(angle)});
    });offset+=chunk.length;ring++;
   }
  }
  const visible=new Set([root.url,'subject:'+run?.subject_id,graph.seed_url,...nodes.map(n=>n.url)]);
  const links=edges.filter(e=>visible.has(e.parent||e.source)&&visible.has(e.target)&&(e.parent||e.source)!==e.target&&positions.has(e.parent||e.source)&&positions.has(e.target));
  const points=[...positions.values()],x=Math.max(210,...points.map(p=>Math.abs(p.x)+110)),y=Math.max(210,...points.map(p=>Math.abs(p.y)+95));
  return {root,nodes,links,positions,bounds:[-x,-y,x*2,y*2],total:all.length};
 }
 function svg(tag,attrs={},text){const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,value] of Object.entries(attrs))node.setAttribute(key,String(value));if(text!==undefined)node.textContent=text;return node;}
 function short(value,size=24){value=String(value||'');return value.length>size?value.slice(0,size-1)+'…':value;}
 class View{
  constructor(element,onSelect){
   this.element=element;this.onSelect=onSelect;this.bounds=[-380,-250,760,500];this.view=[...this.bounds];this.drag=null;
   element.addEventListener('wheel',event=>{event.preventDefault();this.zoom(event.deltaY<0?1.15:1/1.15);},{passive:false});
   element.addEventListener('keydown',event=>{
    if(event.target!==element)return;
    if(event.key==='+'||event.key==='=')this.zoom(1.2);else if(event.key==='-')this.zoom(1/1.2);else if(event.key==='0')this.fit();
    else if(event.key.startsWith('Arrow')){const axis=['ArrowLeft','ArrowRight'].includes(event.key)?0:1;this.view[axis]+=this.view[axis+2]*(event.key==='ArrowLeft'||event.key==='ArrowUp'?-.1:.1);this.changed=true;this.apply();}
    else return;event.preventDefault();
   });
   element.addEventListener('pointerdown',event=>{
    if(event.button!==0||event.target.closest('[role="button"]'))return;
    this.drag={id:event.pointerId,x:event.clientX,y:event.clientY,view:[...this.view]};element.setPointerCapture(event.pointerId);
   });
   element.addEventListener('pointermove',event=>{if(!this.drag||this.drag.id!==event.pointerId)return;
    const rect=element.getBoundingClientRect();this.view=[this.drag.view[0]-(event.clientX-this.drag.x)*this.view[2]/rect.width,
     this.drag.view[1]-(event.clientY-this.drag.y)*this.view[3]/rect.height,this.view[2],this.view[3]];this.changed=true;this.apply();});
   for(const name of ['pointerup','pointercancel','lostpointercapture'])element.addEventListener(name,()=>{this.drag=null;});
  }
  apply(){this.element.setAttribute('viewBox',this.view.join(' '));}
  fit(){this.view=[...this.bounds];this.changed=false;this.apply();}
  zoom(factor){const scale=this.bounds[2]/this.view[2],next=Math.max(.5,Math.min(8,scale*factor)),ratio=scale/next;
   const width=this.view[2]*ratio,height=this.view[3]*ratio;this.view=[this.view[0]+(this.view[2]-width)/2,this.view[1]+(this.view[3]-height)/2,width,height];this.changed=true;this.apply();}
  render(run,query='',showExcluded=false,selected=null){
   const projection=model(run,query,showExcluded),{root,nodes,links,positions}=projection,g=this.element;g.replaceChildren();
   const key=(run?.run_id||run?.subject_id||'')+'|'+query+'|'+showExcluded;
   this.bounds=projection.bounds;if(this.key!==key||!this.changed){this.key=key;this.fit();}else this.apply();
   const groups=new Map();for(const edge of links){const key=(edge.parent||edge.source)+'\n'+edge.target;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(edge);}
   for(const records of groups.values()){const edge=records.find(row=>row.type==='page_contains_email'||row.hard)||records[0];
    const a=positions.get(edge.parent||edge.source),b=positions.get(edge.target);if(a.x===b.x&&a.y===b.y)continue;
    const path=svg('path',{d:`M ${a.x} ${a.y} Q ${(a.x+b.x)/2+25} ${(a.y+b.y)/2-25} ${b.x} ${b.y}`,
     class:'connection'+(edge.hard?' sourced':''),fill:'none',tabindex:'0',role:'button',
     'aria-label':(edge.type||edge.mechanism||'Evidence')+' · '+(edge.quote||'No quote recorded')});
    path.append(svg('title',{},edge.quote||edge.reason||edge.type||'Recorded connection'));
    const choose=()=>this.onSelect({edge,edges:records});path.addEventListener('click',choose);
    path.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});g.append(path);
    const target=svg('g',{class:'edge-target',role:'button',tabindex:'0',transform:`translate(${(a.x+b.x)/2+12.5},${(a.y+b.y)/2-12.5})`,
     'aria-label':records.length+' evidence records for '+edge.target});
    target.append(svg('circle',{r:10}),svg('text',{y:3},records.length));target.addEventListener('click',choose);
    target.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});g.append(target);
   }
   const draw=(node,center=false)=>{const p=positions.get(node.url),label=node.identifier||node.handle||node.name||node.url;
    const group=svg('g',{transform:`translate(${p.x},${p.y})`,class:'account-node'+(center?' seed-node':'')+(selected===node.url?' selected':''),
     role:'button',tabindex:'0','aria-label':(center?'Seed: ':'')+(node.platform||node.kind||'Subject')+' · '+label});
    group.append(svg('circle',{r:center?34:25}),svg('text',{y:5,class:'node-mark'},center?'u·':String(node.platform||'web').slice(0,2).toUpperCase()),
     svg('text',{y:center?57:48,class:'node-label'},short(label)),
     svg('text',{y:center?74:64,class:'node-caption'},center?'PROVIDED SEED':node.namesake_status==='possible_namesake'?'Possible namesake':node.state||'Unverified lead'),
     svg('title',{},String(label)+' · '+(node.explanation||node.namesake_reason||node.kind||'')));
    const choose=()=>this.onSelect({node});group.addEventListener('click',choose);
    group.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});g.append(group);
   };
   if(run){draw(root,true);nodes.forEach(node=>draw(node));}
   return projection;
  }
 }
 return {model,View};
})();
if(typeof module!=='undefined'&&module.exports)module.exports=TenantGraph;
else window.TenantGraph=TenantGraph;
