/* Optional lightweight JS tests of the v2 geographic presentation layer.
 * Run: node --test tests/test_control_map.js (Node.js >= 18).
 * No database writes, no browser and no network access.
 */
const {test}=require("node:test"), assert=require("node:assert/strict"), fs=require("node:fs"), path=require("node:path");
const m=require("../frontend/control_map.js");
const root=path.resolve(__dirname,".."), geo=JSON.parse(fs.readFileSync(path.join(root,"assets/brazil_uf.geojson"),"utf8"));
const f=m.geometryFeatures(geo), valid=new Set(f.map(x=>x.uf));
const parse=(name)=>{
  // This source export has a simple CSV shape, but support quoted values and escaped quotes.
  const lines=fs.readFileSync(path.join(root,"data",name),"utf8").trim().split(/\r?\n/);
  function row(line){let fields=[],value="",quoted=false;for(let i=0;i<line.length;i++){const c=line[i];if(c==='"'){if(quoted&&line[i+1]==='"'){value+='"';i++;}else{quoted=!quoted;}}else if(c===","&&!quoted){fields.push(value);value="";}else value+=c;}fields.push(value);return fields;}
  const columns=row(lines.shift());return lines.map(line=>Object.fromEntries(row(line).map((v,i)=>[columns[i],v])));
};
const flows=parse("flows.csv");
const ufs=parse("uf_monthly.csv");
test("27 UF polygons and representative points inside supplied geometry",()=>{
  assert.equal(f.length,27);assert.equal(valid.size,27);
  for(const feature of geo.features){const point=m.representativePoint(feature),polys=feature.geometry.type==="Polygon"?[feature.geometry.coordinates]:feature.geometry.coordinates;assert.ok(polys.some(p=>m.pointInRing(point,p[0])),feature.properties.uf);}
});
test("flow aggregate conserves total units, all, inbound and outbound in full dataset",()=>{
  for(const scope of ["all","inbound","outbound"]) {
    const eligible=flows.filter(r=>scope==="all"||r.kind===scope),routes=m.aggregateRoutes(flows,valid,scope);
    assert.equal(routes.reduce((a,r)=>a+r.units,0),eligible.reduce((a,r)=>a+Number(r.units),0));
    const keys=new Set(eligible.map(r=>[r.kind,r.origin.slice(-2),r.destination.slice(-2)].join("|")));
    assert.deepEqual(new Set(routes.map(r=>r.key)),keys);
    for(const r of routes)assert.equal(r.units,eligible.filter(row=>row.kind===r.kind&&row.origin.slice(-2)===r.origin_uf&&row.destination.slice(-2)===r.destination_uf).reduce((a,b)=>a+Number(b.units),0));
  }
});
test("filtered 2026 execution preserves 16 max visible, top-N by stage and volume",()=>{
  const filtered=flows.filter(r=>r.month.startsWith("2026"));
  for(const scope of ["all","inbound","outbound"]){
    const eligible=m.aggregateRoutes(filtered,valid,scope),{selected,totals}=m.selectRoutes(eligible,scope);
    assert.ok(selected.length<=16);
    for(const kind of ["inbound","outbound"]){
      const stage=eligible.filter(r=>r.kind===kind), visible=selected.filter(r=>r.kind===kind);
      assert.equal(totals[kind],stage.reduce((a,r)=>a+r.units,0));
      assert.deepEqual(new Set(visible.map(r=>r.key)),new Set(stage.slice(0,scope==="all"?8:16).map(r=>r.key)));
      for(const r of visible){assert.equal(r.volume_tier,r.relative>=2/3?"alto":r.relative>=1/3?"médio":"baixo");assert.equal(r.share,r.units/totals[kind]);}
    }
  }
});
test("region, month and product filter preserve exact route units and distinct stages",()=>{
  const filtered=flows.filter(r=>r.month==="2026-11"&&r.region==="Norte"&&r.product_id==="P001");
  const result=m.aggregateRoutes(filtered,valid,"all");
  for(const stage of ["inbound","outbound"]){assert.equal(result.filter(r=>r.kind===stage).reduce((s,r)=>s+r.units,0),filtered.filter(r=>r.kind===stage).reduce((s,r)=>s+Number(r.units),0));}
});
test("UF cost and weighted OTIF are aggregated from source, not averaged rates",()=>{
  const filtered=ufs.filter(r=>r.month.startsWith("2026")&&r.region==="Norte");
  const a=m.aggregateUfs(filtered);
  for(const [uf,v] of a){const rows=filtered.filter(r=>r.uf===uf),orders=rows.reduce((s,r)=>s+Number(r.orders),0),otif=rows.reduce((s,r)=>s+Number(r.otif_orders),0),cost=rows.reduce((s,r)=>s+Number(r.total_logistics_cost),0);assert.equal(v.orders,orders);assert.equal(v.otif,orders?otif/orders:null);assert.ok(Math.abs(v.cost-cost)<1e-7);}
  assert.equal(m.aggregateUfs([{uf:"AM",orders:0,otif_orders:0}]).get("AM").otif,null);
});
test("curve endpoints match UF points; intra-UF route loop closes, not fabricated GPS",()=>{
  const a=f.find(x=>x.uf==="AM").point,b=f.find(x=>x.uf==="SP").point;
  for(const kind of ["inbound","outbound"]){const r=m.routeCurve(a,b,kind);assert.equal(r.x[0],a[0]);assert.equal(r.y[0],a[1]);assert.equal(r.x.at(-1),b[0]);assert.equal(r.y.at(-1),b[1]);const loop=m.routeCurve(a,a,kind);assert.equal(loop.x[0],a[0]);assert.equal(loop.x.at(-1),a[0]);assert.ok(Math.abs(loop.y.at(-1)-a[1])<1e-9);assert.ok(loop.x.some(x=>x!==a[0]));}
});
test("unknown UFs and zero or invalid unit flows are ignored; tie order is deterministic",()=>{
  const testRows=[{kind:"inbound",origin:"Origem · AM",destination:"CD · SP",units:9},{kind:"inbound",origin:"Origem · AM",destination:"CD · GO",units:9},{kind:"inbound",origin:"Origem · XX",destination:"CD · SP",units:100},{kind:"outbound",origin:"CD · SP",destination:"RJ",units:0},{kind:"outbound",origin:"CD · SP",destination:"MG",units:"a"}];
  const r=m.aggregateRoutes(testRows,valid,"all");assert.equal(r.length,2);assert.equal(r[0].destination_uf,"GO");assert.equal(r[1].destination_uf,"SP");
});
