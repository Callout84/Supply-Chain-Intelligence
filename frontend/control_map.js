/* SCI 2.0 — mapa de fluxos agregados. Renderização offline sobre geometria local.
 * As coordenadas são representativas das UFs, nunca de instalações/veículos.
 * Entrada e saída são etapas distintas, não volumes físicos únicos.
 */
(function(root) {
  "use strict";
  const BLUE = "#22D3EE", PALE = "#93B8D3";
  const fmtInt = new Intl.NumberFormat("pt-BR",{maximumFractionDigits:0});
  const fmtMoney = new Intl.NumberFormat("pt-BR",{style:"currency",currency:"BRL",maximumFractionDigits:2});
  const fmtPct = new Intl.NumberFormat("pt-BR",{style:"percent",minimumFractionDigits:1,maximumFractionDigits:1});
  const fmtShort = n => new Intl.NumberFormat("pt-BR",{notation:"compact",maximumFractionDigits:1}).format(n);
  const esc = v => String(v ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const number = v => Number.isFinite(Number(v)) ? Number(v) : 0;
  const polygons = f => f.geometry?.type==="Polygon" ? [f.geometry.coordinates] : f.geometry?.type==="MultiPolygon" ? f.geometry.coordinates : [];
  const normalizeScope = s => ["inbound","outbound","all"].includes(s) ? s : "all";
  const normalizeMode = m => ["routes","cost","otif"].includes(m) ? m : "routes";
  const stageName = k => k === "inbound" ? "Entrada · fornecedor → CD" : "Saída · CD → UF";
  const stageColor = k => k === "inbound" ? "#80B5FA" : BLUE;
  const featureCache = new WeakMap();
  const touchBound = new WeakSet();

  function signedArea(ring) {
    let s=0;
    for(let i=0;i<ring.length;i++) {
      const [x,y]=ring[i], [u,v]=ring[(i+1)%ring.length];
      s+=x*v-u*y;
    }
    return s/2;
  }
  function pointInRing([x,y],ring) {
    let inside=false;
    for(let i=0,j=ring.length-1;i<ring.length;j=i++) {
      const [xi,yi]=ring[i], [xj,yj]=ring[j];
      if((yi>y)!==(yj>y) && x<(xj-xi)*(y-yi)/(yj-yi)+xi) inside=!inside;
    }
    return inside;
  }
  function representativePoint(feature) {
    // Use the mainland/largest ring by area; polygon centroid if interior.
    const candidates=polygons(feature).map(p=>p[0]).filter(r=>r?.length>=3);
    const ring=candidates.sort((a,b)=>Math.abs(signedArea(b))-Math.abs(signedArea(a)))[0];
    if(!ring) return null;
    let cx=0,cy=0,s=0,xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
    for(let i=0;i<ring.length;i++) {
      const [x,y]=ring[i],[u,v]=ring[(i+1)%ring.length],cr=x*v-u*y;
      s+=cr;cx+=(x+u)*cr;cy+=(y+v)*cr;
      xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y);
    }
    const centroid=Math.abs(s)>1e-12?[cx/(3*s),cy/(3*s)]:[(xmin+xmax)/2,(ymin+ymax)/2];
    if(pointInRing(centroid,ring)) return centroid;
    // A concave polygon can have exterior centroid. Search an interior point
    // on a deterministic 25×25 grid, nearest area centroid.
    let best=null,dist=Infinity;
    for(let i=0;i<25;i++) for(let j=0;j<25;j++) {
      const test=[xmin+(i+.5)*(xmax-xmin)/25,ymin+(j+.5)*(ymax-ymin)/25];
      if(!pointInRing(test,ring)) continue;
      const d=(test[0]-centroid[0])**2+(test[1]-centroid[1])**2;
      if(d<dist){best=test;dist=d;}
    }
    return best||ring[0].slice(0,2);
  }
  function geometryFeatures(geometry) {
    if(!geometry || typeof geometry!=="object") return [];
    if(featureCache.has(geometry)) return featureCache.get(geometry);
    const features=(geometry.features||[]).map(f=>{
      const point=representativePoint(f),x=[],y=[];
      for(const poly of polygons(f)) for(const ring of poly) {
        for(const pt of ring) {x.push(pt[0]);y.push(pt[1]);}
        x.push(null);y.push(null);
      }
      return {uf:f.properties?.uf,name:f.properties?.name,region:f.properties?.region,point,x,y};
    }).filter(f=>f.uf&&f.point&&f.x.length);
    featureCache.set(geometry,features);
    return features;
  }
  function parseUf(s) {
    const match=String(s||"").trim().match(/(?:^|\s·\s)([A-Z]{2})$/);
    return match ? match[1] : null;
  }
  function aggregateUfs(geoRows) {
    const sums=new Map();
    for(const r of geoRows||[]) {
      const uf=String(r.uf||"");
      if(!uf)continue;
      let a=sums.get(uf);
      if(!a){a={uf,orders:0,otif_orders:0,delivered_orders:0,on_time_orders:0,demand_units:0,fulfilled_units:0,freight_cost:0,cost:0};sums.set(uf,a);}
      a.orders+=number(r.orders);a.otif_orders+=number(r.otif_orders);
      a.delivered_orders+=number(r.delivered_orders);a.on_time_orders+=number(r.on_time_orders);
      a.demand_units+=number(r.demand_units);a.fulfilled_units+=number(r.fulfilled_units);
      a.freight_cost+=number(r.freight_cost);a.cost+=number(r.total_logistics_cost);
    }
    for(const a of sums.values()) a.otif=a.orders>0?a.otif_orders/a.orders:null;
    return sums;
  }
  function aggregateRoutes(flowRows,validUfs,scope="all") {
    scope=normalizeScope(scope);
    const grouped=new Map();
    for(const r of flowRows||[]) {
      const kind=r.kind,origin_uf=parseUf(r.origin),destination_uf=parseUf(r.destination),units=number(r.units);
      if(!["inbound","outbound"].includes(kind)||!(scope==="all"||scope===kind)||units<=0||!validUfs.has(origin_uf)||!validUfs.has(destination_uf))continue;
      const key=[kind,origin_uf,destination_uf].join("|");
      let a=grouped.get(key);
      if(!a){a={key,kind,origin_uf,destination_uf,units:0,origins:new Set(),destinations:new Set()};grouped.set(key,a);}
      a.units+=units;a.origins.add(String(r.origin));a.destinations.add(String(r.destination));
    }
    return [...grouped.values()].map(a=>({key:a.key,kind:a.kind,origin_uf:a.origin_uf,destination_uf:a.destination_uf,units:a.units,
      origin:[...a.origins].sort().join("; "),destination:[...a.destinations].sort().join("; ")}))
      .sort((a,b)=>b.units-a.units||(a.key<b.key?-1:a.key>b.key?1:0));
  }
  function selectRoutes(eligible,scope="all") {
    scope=normalizeScope(scope);
    const limit=scope==="all"?8:16;
    const selected=[],totals={inbound:0,outbound:0};
    for(const kind of ["inbound","outbound"]) {
      const subset=eligible.filter(r=>r.kind===kind),max=subset[0]?.units||0;
      totals[kind]=subset.reduce((s,r)=>s+r.units,0);
      for(const route of subset.slice(0,limit)) {
        const relative=max?route.units/max:0;
        selected.push({...route,volume_tier:relative>=2/3?"alto":relative>=1/3?"médio":"baixo",relative,
          share:totals[kind]>0?route.units/totals[kind]:0});
      }
    }
    // Plot smaller lines first so larger flows remain legible.
    return {selected:selected.sort((a,b)=>a.units-b.units||(a.key<b.key?-1:a.key>b.key?1:0)),totals};
  }
  function routeCurve(start,end,kind) {
    const [x0,y0]=start,[x1,y1]=end,dx=x1-x0,dy=y1-y0,dist=Math.hypot(dx,dy),x=[],y=[];
    if(dist<1e-8) {
      // Intra-UF flow. A small schematic loop, not a geographic trajectory.
      let rad=kind==="inbound"?0.76:.51;
      for(let i=0;i<=36;i++) {
        const a=i*2*Math.PI/36;
        x.push(x0+rad*(1-Math.cos(a))*(kind==="inbound"?-1:1));
        y.push(y0+rad*Math.sin(a));
      }
    } else {
      const bend=Math.min(4.5,Math.max(.45,dist*.19))*(kind==="inbound"?1:-1);
      const cx=(x0+x1)/2-dy/dist*bend,cy=(y0+y1)/2+dx/dist*bend;
      for(let i=0;i<=36;i++) {const t=i/36;x.push((1-t)**2*x0+2*(1-t)*t*cx+t*t*x1);y.push((1-t)**2*y0+2*(1-t)*t*cy+t*t*y1);}
    }
    return {x,y};
  }
  function stateTip(f,a) {
    const header="<b>"+esc(f.name||f.uf)+" ("+esc(f.uf)+")</b><br>"+esc(f.region||"");
    if(!a)return header+"<br>Sem indicadores de entrega neste recorte.";
    return header+"<br>Pedidos destinados à UF: "+fmtInt.format(a.orders)+"<br>Unidades demandadas: "+fmtInt.format(a.demand_units)+"<br>Unidades atendidas: "+fmtInt.format(a.fulfilled_units)+"<br>OTIF: "+(a.otif===null?"Sem pedidos":fmtPct.format(a.otif))+"<br>Custo logístico: "+fmtMoney.format(a.cost);
  }
  // Label offsets for dense state boundaries in the northeast / southeast,
  // using a short connector to the geometry-derived representative point.
  const EXTERNAL_LABELS={RN:[-33.1,-4.8],PB:[-33.2,-6.1],PE:[-33.3,-7.6],AL:[-33.4,-9.2],SE:[-33.8,-11],DF:[-46.2,-16.2],ES:[-38.8,-19.6],RJ:[-41,-24.2]};
  function installTouchHover(el) {
    // Plotly fixed-range scatter maps do not consistently surface native hover
    // on touchscreens. On a stationary touch, use real trace coordinates (not
    // extra fabricated map points), and ask Plotly to show that point tooltip.
    if(touchBound.has(el))return;
    touchBound.add(el);
    let origin=null;
    el.addEventListener("pointerdown",ev=>{
      if(ev.pointerType==="touch")origin={x:ev.clientX,y:ev.clientY};
    },true);
    el.addEventListener("pointercancel",()=>{origin=null;},true);
    el.addEventListener("pointerup",ev=>{
      if(ev.pointerType!=="touch"||!origin)return;
      const distance=Math.hypot(ev.clientX-origin.x,ev.clientY-origin.y);origin=null;
      if(distance>12||ev.target.closest?.(".legend,.modebar"))return; // allow scroll and Plotly legend controls
      const layout=el._fullLayout,xa=layout?.xaxis,ya=layout?.yaxis;
      if(!xa||!ya)return;
      const bbox=el.getBoundingClientRect(),x=ev.clientX-bbox.left-xa._offset,y=ev.clientY-bbox.top-ya._offset;
      if(x<0||x>xa._length||y<0||y>ya._length)return;
      let best=null,min=22*22;
      for(let i=0;i<el.data.length;i++){
        const trace=el.data[i],role=trace.meta?.role;
        if(trace.visible===false||trace.visible==="legendonly"||!["route","hubs","endpoints","uf-labels"].includes(role))continue;
        for(let j=0;j<trace.x.length;j++){
          const dx=xa.l2p(trace.x[j])-x,dy=ya.l2p(trace.y[j])-y;
          const d=dx*dx+dy*dy;
          if(d<min){min=d;best={curveNumber:i,pointNumber:j};}
        }
      }
      if(!best){
        // A tap inside the larger fill of any UF should open its state detail
        // even well away from the selected label or a visible route.
        const xy=[xa.p2l(x),ya.p2l(y)],labelsIndex=el.data.findIndex(t=>t.meta?.role==="uf-labels"&&t.visible!==false&&t.visible!=="legendonly");
        if(labelsIndex>=0){
          for(let i=el.data.length-1;i>=0&&!best;i--){
            const t=el.data[i];if(t.meta?.role!=="uf"||t.visible===false||t.visible==="legendonly")continue;
            let ring=[],inside=false;
            for(let j=0;j<t.x.length;j++){
              if(t.x[j]===null){if(ring.length>=3&&pointInRing(xy,ring))inside=true;ring=[];}
              else ring.push([t.x[j],t.y[j]]);
            }
            if(ring.length>=3&&pointInRing(xy,ring))inside=true;
            if(inside){const j=el.data[labelsIndex].text.indexOf(t.meta.uf);if(j>=0)best={curveNumber:labelsIndex,pointNumber:j};}
          }
        }
      }
      // Wait until the browser/Plotly has processed this pointer event.
      setTimeout(()=>{if(!el.isConnected||!el._fullLayout)return;if(best)root.Plotly.Fx.hover(el,[best]);else root.Plotly.Fx.unhover(el);},40);
    },true);
  }
  function renderControlMap(id,opts={}) {
    const el=typeof id==="string"?document.getElementById(id):id;
    if(!el)return Promise.resolve();
    const mode=normalizeMode(opts.mode),scope=normalizeScope(opts.scope),features=geometryFeatures(opts.geometry),validUfs=new Set(features.map(f=>f.uf)),byUf=new Map(features.map(f=>[f.uf,f]));
    const states=aggregateUfs(opts.geoRows),allRoutes=aggregateRoutes(opts.flowRows,validUfs,scope),selection=selectRoutes(allRoutes,scope),selected=mode==="routes"?selection.selected:[];
    const selectedUnits=selection.selected.reduce((s,r)=>s+r.units,0),routeTotalUnits=allRoutes.reduce((s,r)=>s+r.units,0);
    const endpointUfs=new Set(selected.flatMap(r=>[r.origin_uf,r.destination_uf]));
    const mapHubs=(opts.hubs||root.SCI_DATA?.hubs||[]).filter(h=>byUf.has(h.uf));
    const mapHubUfs=new Set(mapHubs.map(h=>h.uf));
    el.dataset.mapMode=mode;el.dataset.mapScope=scope;el.dataset.mapRouteCount=String(selected.length);el.dataset.mapRouteTotal=String(allRoutes.length);
    el.dataset.mapRouteUnits=String(mode==="routes"?selectedUnits:0);el.dataset.mapTotalUnits=String(routeTotalUnits);
    const maxCost=Math.max(0,...[...states.values()].map(a=>a.cost));
    const costTiers=[
      {label:"Até 25% do maior custo",color:"#12364A"},
      {label:"25%–50% do maior custo",color:"#15536A"},
      {label:"50%–75% do maior custo",color:"#197D90"},
      {label:"Acima de 75% do maior custo",color:"#2EAAC0"}
    ];
    const otifTiers=[
      {label:"OTIF < 60%",color:"#813A4D"},
      {label:"OTIF 60%–<75%",color:"#A25250"},
      {label:"OTIF 75%–<90%",color:"#9A7833"},
      {label:"OTIF ≥ 90%",color:"#126F60"}
    ];
    const traces=[],seen=new Set(),stateMeta=[];
    for(const f of features) {
      const a=states.get(f.uf),cost=a?.cost??null,otif=a?.otif??null;
      let color="#101E2D",name="Sem dados",showlegend=mode!=="routes";
      if(mode==="routes") {
        color=a?"#0B2A3C":endpointUfs.has(f.uf)?"#0B2635":"#101D29";
        if(endpointUfs.has(f.uf))color="#103F50";
        name="Limites estaduais";showlegend=false;
      } else if(mode==="cost"&&a) {
        const tier=maxCost?Math.max(0,Math.min(3,Math.ceil(cost/maxCost*4)-1)):0;
        color=costTiers[tier].color;name=costTiers[tier].label;
      } else if(mode==="otif"&&otif!==null) {
        const tier=otif<.6?0:otif<.75?1:otif<.9?2:3;
        color=otifTiers[tier].color;name=otifTiers[tier].label;
      }
      const meta={role:"uf",uf:f.uf,cost,otif,orders:a?.orders??null,units:a?.fulfilled_units??null};
      stateMeta.push(meta);
      traces.push({type:"scatter",mode:"lines",name,x:f.x,y:f.y,line:{color:mode==="routes"?(endpointUfs.has(f.uf)?"#299BB0":"#2B5268"):"#548498",width:.78},
        fill:"toself",fillcolor:color,hoveron:"fills",text:stateTip(f,a),hoverinfo:"text",meta,
        legendgroup:"uf-tier-"+name,showlegend:showlegend&&!seen.has(name)});
      seen.add(name);
    }
    if(mode==="routes") {
      const firstKind=new Set();
      for(const r of selected) {
        const cur=routeCurve(byUf.get(r.origin_uf).point,byUf.get(r.destination_uf).point,r.kind),width=r.volume_tier==="alto"?3.0:r.volume_tier==="médio"?2.0:1.1;
        const tip="<b>"+esc(stageName(r.kind))+"</b><br>"+esc(r.origin)+" → "+esc(r.destination)+"<br>Volume no recorte: <b>"+fmtInt.format(r.units)+" un.</b><br>"+fmtPct.format(r.share)+" do volume filtrado da etapa<br>Faixa relativa: "+esc(r.volume_tier)+(r.origin_uf===r.destination_uf?"<br>Fluxo dentro da mesma UF.":"")+"<br>Conexão esquemática simulada.";
        // Slight halo for the highest volumes, no glow/hover beyond the curve.
        if(r.volume_tier==="alto") traces.push({type:"scatter",mode:"lines",name:stageName(r.kind),x:cur.x,y:cur.y,line:{color:stageColor(r.kind),width:width+3.5,dash:r.kind==="inbound"?"dash":"solid"},opacity:.09,hoverinfo:"skip",showlegend:false,legendgroup:"route-"+r.kind,meta:{role:"route-halo",kind:r.kind}});
        traces.push({type:"scatter",mode:"lines",name:stageName(r.kind),x:cur.x,y:cur.y,line:{color:stageColor(r.kind),width,dash:r.kind==="inbound"?"dash":"solid"},opacity:r.volume_tier==="baixo"?.60:.91,
          text:cur.x.map(()=>tip),hovertemplate:"%{text}<extra></extra>",hoveron:"points",
          customdata:cur.x.map(()=>[r.kind,r.origin_uf,r.destination_uf,r.units,r.volume_tier]),
          meta:{role:"route",kind:r.kind,origin_uf:r.origin_uf,destination_uf:r.destination_uf,origin:r.origin,destination:r.destination,units:r.units,volume_tier:r.volume_tier,share:r.share},
          legendgroup:"route-"+r.kind,showlegend:!firstKind.has(r.kind)});
        firstKind.add(r.kind);
      }
      const hubs=mapHubs;
      const hubUfs=new Set(hubs.map(h=>h.uf));
      const visibleEndpoints=[...endpointUfs].filter(uf=>!hubUfs.has(uf)).sort();
      if(visibleEndpoints.length)traces.push({type:"scatter",mode:"markers",name:"UF com conexão visível",
        x:visibleEndpoints.map(uf=>byUf.get(uf).point[0]),y:visibleEndpoints.map(uf=>byUf.get(uf).point[1]),
        marker:{color:"#6CF0FF",size:4.5,line:{width:.5,color:"#CFFAFE"}},
        text:visibleEndpoints.map(uf=>stateTip(byUf.get(uf),states.get(uf))+"<br>Ponto representativo da UF."),
        hovertemplate:"%{text}<extra></extra>",showlegend:true,legendgroup:"endpoints",meta:{role:"endpoints",ufs:visibleEndpoints}});
      if(hubs.length){
        const hubRows=hubs.map(h=>{
          const inUnits=allRoutes.filter(r=>r.kind==="inbound"&&r.destination_uf===h.uf).reduce((s,r)=>s+r.units,0);
          const outUnits=allRoutes.filter(r=>r.kind==="outbound"&&r.origin_uf===h.uf).reduce((s,r)=>s+r.units,0);
          return {...h,inbound_units:inUnits,outbound_units:outUnits,active:inUnits+outUnits>0,point:byUf.get(h.uf).point};
        });
        const visibleHubs=hubRows.filter(h=>h.active);
        if(visibleHubs.length)traces.push({type:"scatter",mode:"markers",name:"Centros de distribuição simulados",
          x:visibleHubs.map(h=>h.point[0]),y:visibleHubs.map(h=>h.point[1]),marker:{size:18,color:"rgba(34,211,238,.18)",line:{width:1,color:"rgba(34,211,238,.30)"}},
          hoverinfo:"skip",showlegend:false,legendgroup:"hubs",meta:{role:"hub-halo"}});
        traces.push({type:"scatter",mode:"markers",name:"Centros de distribuição simulados",
          x:hubRows.map(h=>h.point[0]),y:hubRows.map(h=>h.point[1]),marker:{size:hubRows.map(h=>h.active?9.5:6),color:hubRows.map(h=>h.active?"#EEFDFF":"#426178"),line:{width:1.5,color:hubRows.map(h=>h.active?BLUE:"#7890A3")}},
          text:hubRows.map(h=>"<b>"+esc(h.cd)+" · "+esc(h.uf)+"</b><br>"+esc(h.region)+"<br>"+(scope!=="outbound"?"Entradas selecionadas: "+fmtInt.format(h.inbound_units)+" un.<br>":"")+(scope!=="inbound"?"Saídas selecionadas: "+fmtInt.format(h.outbound_units)+" un.<br>":"")+(h.active?"Fluxo contabilizado no filtro.":"Sem fluxo para escopo/filtro.")+"<br>Centro fictício; ponto representativo da UF."),
          customdata:hubRows.map(h=>[h.cd,h.uf,h.region,h.inbound_units,h.outbound_units,h.active]),
          hovertemplate:"%{text}<extra></extra>",showlegend:true,legendgroup:"hubs",meta:{role:"hubs",hubs:hubRows.map(({point,...h})=>h)}});
      }
    }
    const labelX=[],labelY=[],labels=[],hover=[],leadX=[],leadY=[];
    for(const f of features){
      const pos=EXTERNAL_LABELS[f.uf]||(mode==="routes"&&(mapHubUfs.has(f.uf)||endpointUfs.has(f.uf))?[f.point[0],f.point[1]-(mapHubUfs.has(f.uf)?1.65:1.1)]:f.point);
      labelX.push(pos[0]);labelY.push(pos[1]);labels.push(f.uf);hover.push(stateTip(f,states.get(f.uf)));
      if(EXTERNAL_LABELS[f.uf]) {leadX.push(f.point[0],pos[0],null);leadY.push(f.point[1],pos[1],null);}
    }
    traces.push({type:"scatter",mode:"lines",name:"Siglas de UF",x:leadX,y:leadY,line:{color:"#537A90",width:.65},hoverinfo:"skip",showlegend:false,legendgroup:"uf-labels",meta:{role:"uf-label-leaders"}});
    traces.push({type:"scatter",mode:"text",name:"Siglas de UF",x:labelX,y:labelY,text:labels,customdata:hover,textfont:{color:"#D4EAF4",size:el.clientWidth<510?7.4:9},hovertemplate:"%{customdata}<extra></extra>",showlegend:true,legendgroup:"uf-labels",meta:{role:"uf-labels",states:stateMeta}});
    const wide=el.clientWidth>=650;
    let notes=[];
    if(mode==="routes") {
      notes.push({text:selected.length?("<b>"+fmtInt.format(selected.length)+"/"+fmtInt.format(allRoutes.length)+" conexões</b><br>"+fmtShort(selectedUnits)+" de "+fmtShort(routeTotalUnits)+" un.<br>"+(scope==="all"?"Soma de etapas":"Etapa filtrada")):"<b>Sem fluxos para o recorte</b>",xref:"paper",yref:"paper",x:wide?.012:0,y:.995,xanchor:"left",yanchor:"top",showarrow:false,align:"left",font:{size:wide?10:8.2,color:"#D2E9F3"},bgcolor:"rgba(6,11,20,.68)",borderpad:4,bordercolor:"rgba(34,211,238,.12)"});
      if(wide&&selected.length)notes.push({text:"Espessura relativa ao maior<br>fluxo de cada etapa<br><span style='color:#22D3EE'>baixo ━ médio ━ alto</span>",xref:"paper",yref:"paper",x:.012,y:.77,xanchor:"left",yanchor:"top",showarrow:false,align:"left",font:{size:9,color:"#93B8D3"}});
    } else if(mode==="cost"&&states.size) {
      notes.push({text:"<b>Maior custo por UF</b><br>"+fmtMoney.format(maxCost),xref:"paper",yref:"paper",x:.012,y:.995,xanchor:"left",yanchor:"top",showarrow:false,align:"left",font:{size:wide?10:8.2,color:"#D2E9F3"}});
    }
    const layout={autosize:true,showlegend:true,paper_bgcolor:"rgba(0,0,0,0)",plot_bgcolor:"rgba(6,11,20,.08)",font:{family:"Inter, Segoe UI, Arial, sans-serif",color:"#CDE7F3",size:11},margin:{l:3,r:3,t:3,b:wide?4:48,pad:0},
      xaxis:{range:[-75.8,-27.2],visible:false,fixedrange:true,domain:wide?[.10,1]:[0,1],constrain:"domain"},
      yaxis:{range:[-35,6.6],visible:false,fixedrange:true,scaleanchor:"x",scaleratio:1,constrain:"domain"},
      legend:{orientation:wide?"v":"h",x:wide?.008:0,y:wide?.025:-.045,yanchor:wide?"bottom":"top",xanchor:"left",font:{size:wide?9:8, color:"#C9E3EE"},bgcolor:"rgba(6,11,20,.84)",borderwidth:1,bordercolor:"rgba(34,211,238,.22)",groupclick:"togglegroup",itemclick:"toggle",itemdoubleclick:"toggleothers",tracegroupgap:0},
      annotations:notes,dragmode:false,hovermode:"closest",hoverdistance:16,hoverlabel:{bgcolor:"#10243B",bordercolor:BLUE,font:{size:11,color:"#EFFAFF",family:"Inter, Segoe UI, Arial, sans-serif"}}};
    el.setAttribute("aria-label",mode==="routes"?"Mapa brasileiro das conexões agregadas simuladas; "+selected.length+" de "+allRoutes.length+" conexões mostradas; "+mapHubs.length+" centros fictícios.":mode==="cost"?"Mapa brasileiro de custos logísticos por UF no recorte.":"Mapa brasileiro de OTIF por UF no recorte.");
    el.removeAttribute("data-ready");
    return Promise.resolve(root.Plotly.react(el,traces,layout,{displayModeBar:false,displaylogo:false,responsive:true,scrollZoom:false,doubleClick:false})).then(()=>{installTouchHover(el);el.setAttribute("data-ready","true");return el;});
  }
  // Expose pure functions to reproducible Node tests without a DOM or Plotly.
  const api={representativePoint,pointInRing,geometryFeatures,parseUf,aggregateUfs,aggregateRoutes,selectRoutes,routeCurve,renderControlMap};
  root.SCIControlMap=api;
  root.renderControlMap=renderControlMap;
  if(typeof module==="object"&&module.exports)module.exports=api;
})(typeof window!=="undefined"?window:globalThis);
