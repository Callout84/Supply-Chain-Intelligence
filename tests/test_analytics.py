"""Unit, statistical separation and cross-language simulation checks."""
from __future__ import annotations
import json
import math
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from src import analytics as a

ROOT=Path(__file__).resolve().parents[1]


def sample():
    periods=pd.period_range("2023-01","2026-11",freq="M")
    rows=[]
    for t,d in enumerate(periods):
        for i in range(2):
            for j in range(2):
                units=int(100+j*30+i*50+5*t+20*np.sin(d.month*2*np.pi/12))
                rows.append(dict(month=str(d),product_id=f"P{i}",region=f"R{j}",demand_units=units,ending_stock=20+i,unit_cost=15,lead_days=8,orders=20,delivered_orders=16,freight_cost=240))
    return pd.DataFrame(rows)


def inputs(**kwargs):
    return dict(meanDailyDemand=10,dailyDemandStd=4,leadDays=5,unitCost=30,endingStock=60,monthlyOrders=80,freightCostPerOrder=17,**kwargs)


class TestAnalytics(unittest.TestCase):
    def test_validation_balance(self):
        frame,pivot=a.validate_monthly(sample())
        self.assertEqual(pivot.shape,(47,4))
        self.assertEqual(len(frame),188)

    def test_missing_cells_rejected(self):
        with self.assertRaises(ValueError):
            a.validate_monthly(sample().iloc[1:])

    def test_duplicate_rejected(self):
        frame=sample()
        with self.assertRaises(ValueError):
            a.validate_monthly(pd.concat([frame,frame.iloc[:1]]))

    def test_invalid_numeric_rejected(self):
        frame=sample()
        for col,value in [("demand_units",-1),("lead_days",0),("freight_cost",np.nan),("unit_cost",np.inf)]:
            broken=frame.copy()
            broken[col]=broken[col].astype(float)
            broken.loc[0,col]=value
            with self.subTest(col=col),self.assertRaises(ValueError):
                a.validate_monthly(broken)

    def test_short_series_rejected(self):
        with self.assertRaises(ValueError):
            a.validate_monthly(sample().query("month > '2023-02'"))

    def test_baselines(self):
        _,pivot=a.validate_monthly(sample())
        y=pivot.to_numpy()[:24]
        p,scale=a.predict_all(y,pivot.index[:24],12)
        np.testing.assert_allclose(p["sazonal_12_meses"],y[-12:])
        np.testing.assert_allclose(p["media_3_meses"],np.tile(y[-3:].mean(0),(12,1)))
        np.testing.assert_allclose(p["naive_ultimo"],np.tile(y[-1],(12,1)))
        np.testing.assert_allclose(scale,y.mean(0))
        self.assertTrue((p["ridge_sazonal"]>=0).all())

    def test_split_and_intervals(self):
        _,pivot=a.validate_monthly(sample())
        forecast,metrics,details,summary=a.evaluate_forecast(pivot)
        self.assertEqual(summary["development"],["2025-01","2025-06"])
        self.assertEqual(summary["calibration"],["2025-07","2025-12"])
        self.assertEqual(summary["holdout"],["2026-01","2026-11"])
        self.assertEqual(summary["forecast"],["2026-12","2027-11"])
        self.assertEqual(len(forecast),48)
        self.assertEqual(len(metrics),9)
        self.assertEqual(len(details),4*(4*6+6+4*11))
        self.assertTrue((forecast.lower>=0).all())
        self.assertTrue((forecast.lower<=forecast.forecast_units).all())
        self.assertTrue((forecast.upper>=forecast.forecast_units).all())
        self.assertEqual(forecast.model.nunique(),1)

    def test_holdout_no_leakage(self):
        _,pivot=a.validate_monthly(sample())
        _,_,base,summary=a.evaluate_forecast(pivot)
        perturbed=pivot.copy()
        perturbed.iloc[-11:]*=9
        _,_,after,summary2=a.evaluate_forecast(perturbed)
        self.assertEqual(summary["model"],summary2["model"])
        self.assertEqual(summary["scaled_radius"],summary2["scaled_radius"])
        np.testing.assert_allclose(base.forecast_units,after.forecast_units)
        np.testing.assert_allclose(base.lower,after.lower,equal_nan=True)

    def test_metric_reconciliation(self):
        _,pivot=a.validate_monthly(sample())
        _,metrics,details,_=a.evaluate_forecast(pivot)
        for _,row in metrics.iterrows():
            group=details[(details.model==row.model)&(details.split==row.split)]
            err=(group.actual_units-group.forecast_units).abs()
            self.assertAlmostEqual(err.mean(),row.mae)
            self.assertAlmostEqual(100*err.sum()/group.actual_units.sum(),row.wape)
            self.assertEqual(len(group),row.n)
            if pd.notna(row.coverage):
                self.assertAlmostEqual(100*((group.actual_units>=group.lower)&(group.actual_units<=group.upper)).mean(),row.coverage)

    def test_wape_zero_denominator(self):
        mae,wape=a.score(np.zeros((2,1)),np.ones((2,1)))
        self.assertEqual(mae,1)
        self.assertTrue(math.isnan(wape))

    def test_policies(self):
        frame,pivot=a.validate_monthly(sample())
        policy=a.create_policies(frame)
        self.assertEqual(len(policy),4)
        self.assertTrue((policy.freight_cost_per_order==15).all())
        self.assertTrue((policy.monthly_orders==16).all())
        self.assertTrue((policy.reorder_point>=policy.safety_stock).all())
        self.assertTrue((policy.modeled_service_current.between(0,1)).all())
        expected=frame.query("product_id=='P0' and region=='R0'").tail(12)
        mean=expected.demand_units.sum()/expected.month.dt.days_in_month.sum()
        self.assertAlmostEqual(policy.iloc[0].mean_daily_demand,mean)

    def test_simulator_finance_and_policy(self):
        result=a.simulate_supply(inputs(reviewDays=0,freightReduction=.25))
        self.assertEqual(result["safetyStock"],math.ceil(1.6448536*4*math.sqrt(5)))
        self.assertEqual(result["reorderPoint"],math.ceil(50+1.6448536*4*math.sqrt(5)))
        self.assertEqual(result["targetStock"],result["reorderPoint"])
        self.assertEqual(result["recommendedOrder"],max(0,result["targetStock"]-60))
        self.assertEqual(result["inventoryCapital"],result["targetStock"]*30)
        self.assertEqual(result["capitalChange"],result["inventoryCapital"]-1800)
        self.assertAlmostEqual(result["baseFreightCost"],1360)
        self.assertAlmostEqual(result["projectedFreightCost"],1020)
        self.assertAlmostEqual(result["freightSaving"],340)
        self.assertGreaterEqual(result["modeledService"],.95)

    def test_simulator_monotonicity(self):
        base=a.simulate_supply(inputs())
        for tweak in ({"leadDays":10},{"serviceLevel":.98},{"reviewDays":20},{"demandMultiplier":1.4}):
            x=inputs(); x.update(tweak)
            scenario=a.simulate_supply(x)
            self.assertGreaterEqual(scenario["targetStock"],base["targetStock"])
            self.assertGreaterEqual(scenario["inventoryCapital"],base["inventoryCapital"])

    def test_simulator_zero_demand(self):
        x=inputs(demandMultiplier=0)
        result=a.simulate_supply(x)
        self.assertEqual(result["safetyStock"],0)
        self.assertEqual(result["recommendedOrder"],0)
        self.assertEqual(result["modeledService"],1)
        self.assertEqual(result["projectedFreightCost"],0)

    def test_simulator_invalid_inputs(self):
        for tweak in ({"leadDays":0},{"serviceLevel":1},{"reviewDays":-1},{"freightReduction":2},{"unitCost":None},{"monthlyOrders":float("nan")}):
            x=inputs();x.update(tweak)
            with self.subTest(tweak=tweak),self.assertRaises(ValueError):
                a.simulate_supply(x)

    @unittest.skipUnless(shutil.which("node"),"Node.js indisponível")
    def test_cross_language_simulator(self):
        scenarios=[]
        for level in [.8,.9,.95,.99]:
            for multiplier in [.5,1,1.5]:
                for review in [0,7,20]:
                    for freight in [0,.2,.5]:
                        scenarios.append(inputs(serviceLevel=level,demandMultiplier=multiplier,reviewDays=review,freightReduction=freight))
        script="const {simulateSupply}=require('./frontend/simulator.js');const s=JSON.parse(require('fs').readFileSync(0,'utf8'));console.log(JSON.stringify(s.map(simulateSupply)));"
        output=subprocess.check_output(["node","-e",script],input=json.dumps(scenarios),text=True,cwd=ROOT)
        discrete={"safetyStock","reorderPoint","targetStock","recommendedOrder"}
        for x,js in zip(scenarios,json.loads(output)):
            py=a.simulate_supply(x)
            self.assertEqual(set(py),set(js))
            for key in py:
                if key in discrete:
                    self.assertEqual(py[key],js[key])
                else:
                    self.assertAlmostEqual(py[key],js[key],places=10)

    def test_release_forecast_metric_evidence(self):
        data=ROOT/"data"
        monthly=pd.read_csv(data/"monthly.csv")
        _,pivot=a.validate_monthly(monthly)
        forecast=pd.read_csv(data/"forecast.csv")
        metrics=pd.read_csv(data/"forecast_metrics.csv")
        details=pd.read_csv(data/"forecast_backtest.csv")
        manifest=json.loads((data/"forecast_manifest.json").read_text())
        self.assertEqual(len(forecast),12*len(pivot.columns))
        self.assertEqual(set(forecast.model),{manifest["model"]})
        self.assertEqual(metrics.query("split=='development'").sort_values("wape").iloc[0].model,manifest["model"])
        self.assertFalse(forecast.duplicated(["month","product_id","region"]).any())
        self.assertTrue((forecast.lower<=forecast.forecast_units).all())
        self.assertTrue((forecast.forecast_units<=forecast.upper).all())
        self.assertEqual(forecast.month.min(),str(pivot.index[-1]+1))
        master=pivot.stack(level=["product_id","region"],future_stack=True)
        for _,row in metrics.iterrows():
            cell=details[(details.model==row.model)&(details.split==row.split)]
            keys=pd.MultiIndex.from_arrays([pd.PeriodIndex(cell.month,freq="M"),cell.product_id,cell.region])
            np.testing.assert_allclose(cell.actual_units,master.reindex(keys))
            err=(cell.actual_units-cell.forecast_units).abs()
            self.assertAlmostEqual(err.mean(),row.mae,places=8)
            self.assertAlmostEqual(100*err.sum()/cell.actual_units.sum(),row.wape,places=8)
            self.assertEqual(len(cell),row.n)
            if pd.notna(row.coverage):
                self.assertAlmostEqual(100*((cell.actual_units>=cell.lower)&(cell.actual_units<=cell.upper)).mean(),row.coverage,places=8)

    def test_release_policies_reconciliation(self):
        data=ROOT/"data"
        frame,pivot=a.validate_monthly(pd.read_csv(data/"monthly.csv"))
        expected=a.create_policies(frame)
        stored=pd.read_csv(data/"policies.csv")
        self.assertEqual(len(stored),len(pivot.columns))
        pd.testing.assert_frame_equal(expected,stored,check_dtype=False,rtol=1e-8,atol=1e-9)

    def test_cli_artifacts(self):
        with TemporaryDirectory() as path:
            path=Path(path)
            sample().to_csv(path/"monthly.csv",index=False)
            a.run(path/"monthly.csv",path)
            for name in ("forecast","forecast_metrics","forecast_backtest","policies"):
                self.assertFalse(pd.read_csv(path/f"{name}.csv").empty)
            self.assertEqual(json.loads((path/"forecast_manifest.json").read_text())["forecast"],["2026-12","2027-11"])

if __name__ == "__main__":
    unittest.main()
