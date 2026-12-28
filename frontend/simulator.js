/* Educational inventory policy model; equations mirrored by src/analytics.py. */
(function (root) {
  'use strict';
  function normalCdf(x) {
    if (Math.abs(x)>10) return x>0 ? 1 : 0;
    const t=1/(1+.2316419*Math.abs(x));
    const poly=t*(.319381530+t*(-.356563782+t*(1.781477937+t*(-1.821255978+t*1.330274429))));
    const value=1-Math.exp(-x*x/2)/Math.sqrt(2*Math.PI)*poly;
    return x>=0 ? value : 1-value;
  }
  function normalQuantile(p) {
    if (!(p>0&&p<1)) throw new RangeError('Probabilidade normal inválida.');
    let low=-10,high=10;
    for (let i=0;i<64;i++) { const mid=(low+high)/2; if(normalCdf(mid)<p)low=mid; else high=mid; }
    return (low+high)/2;
  }
  function service(stock,mean,sigma,days) {
    const dispersion=sigma*Math.sqrt(days);
    if(dispersion<=1e-12)return Number(stock>=mean*days);
    return normalCdf((stock-mean*days)/dispersion);
  }
  function simulateSupply(inputs) {
    const defaults={demandMultiplier:1,serviceLevel:.95,reviewDays:7,freightReduction:0};
    const a={...defaults,...inputs};
    const keys=['meanDailyDemand','dailyDemandStd','leadDays','unitCost','endingStock','monthlyOrders','freightCostPerOrder',...Object.keys(defaults)];
    for(const key of keys) {
      if(a[key]===undefined||a[key]===null||a[key]===''||!Number.isFinite(Number(a[key]))||Number(a[key])<0)
        throw new RangeError('Parâmetro inválido: '+key);
      a[key]=Number(a[key]);
    }
    if(!(a.leadDays>0&&a.leadDays<=365&&a.reviewDays<=365))throw new RangeError('Prazos inválidos.');
    if(!(a.serviceLevel>=.5&&a.serviceLevel<1&&a.freightReduction<=1))throw new RangeError('Nível de serviço ou redução de frete inválido.');
    const mean=a.meanDailyDemand*a.demandMultiplier,sigma=a.dailyDemandStd*a.demandMultiplier;
    const z=Math.max(0,normalQuantile(a.serviceLevel));
    const safety=Math.ceil(z*sigma*Math.sqrt(a.leadDays));
    const reorder=Math.ceil(mean*a.leadDays+z*sigma*Math.sqrt(a.leadDays));
    const horizon=a.leadDays+a.reviewDays;
    const target=Math.ceil(mean*horizon+z*sigma*Math.sqrt(horizon));
    const capital=target*a.unitCost,freight=a.monthlyOrders*a.freightCostPerOrder;
    const projectedOrders=a.monthlyOrders*a.demandMultiplier;
    const projectedFreight=projectedOrders*a.freightCostPerOrder*(1-a.freightReduction);
    return {
      safetyStock:safety,reorderPoint:reorder,targetStock:target,
      recommendedOrder:Math.max(0,Math.ceil(target-a.endingStock)),inventoryCapital:capital,
      capitalChange:capital-a.endingStock*a.unitCost,baseFreightCost:freight,
      projectedFreightCost:projectedFreight,freightSaving:freight-projectedFreight,
      serviceAtCurrentStock:service(a.endingStock,mean,sigma,horizon),
      modeledService:service(target,mean,sigma,horizon),dailyDemand:mean,monthlyOrders:projectedOrders
    };
  }
  root.simulateSupply=simulateSupply;
  if(typeof module!=='undefined'&&module.exports)module.exports={simulateSupply};
})(typeof window!=='undefined'?window:globalThis);
