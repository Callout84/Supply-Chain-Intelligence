"""Reproducible demand experiments and inventory policy approximation."""
from __future__ import annotations
import argparse
from math import ceil, exp, pi, sqrt
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

MODELS = ("naive_ultimo", "media_3_meses", "sazonal_12_meses", "ridge_sazonal")
TARGET_COVERAGE = .90
KEYS = ["product_id", "region"]
REQUIRED = ["month", *KEYS, "demand_units", "ending_stock", "unit_cost", "lead_days", "orders", "delivered_orders", "freight_cost"]
ROOT = Path(__file__).resolve().parents[1]


def validate_monthly(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Check balanced monthly observations, no fabricated imputation or hidden gaps."""
    absent = set(REQUIRED) - set(frame)
    if absent:
        raise ValueError(f"Campos ausentes: {sorted(absent)}")
    frame = frame.copy()
    if frame.empty or frame[["month", *KEYS]].isna().any().any():
        raise ValueError("Chave mensal ausente")
    frame["month"] = pd.PeriodIndex(frame["month"], freq="M")
    if frame.duplicated(["month", *KEYS]).any():
        raise ValueError("Chaves mensais duplicadas")
    for col in REQUIRED[3:]:
        frame[col] = pd.to_numeric(frame[col], errors="raise")
        if not np.isfinite(frame[col]).all() or (frame[col] < 0).any():
            raise ValueError(f"Valor ausente, infinito ou negativo: {col}")
    if (frame["lead_days"] <= 0).any():
        raise ValueError("Prazo de reposição deve ser positivo")
    pivot = frame.pivot(index="month", columns=KEYS, values="demand_units").sort_index().sort_index(axis=1)
    if not pivot.index.equals(pd.period_range(pivot.index[0], pivot.index[-1], freq="M")):
        raise ValueError("Série mensal descontínua")
    if pivot.isna().any().any():
        raise ValueError("Painel mensal desbalanceado")
    if len(pivot) < 47:
        raise ValueError("Experimento exige ao menos 47 meses")
    return frame, pivot


def features(periods: pd.PeriodIndex, idx: np.ndarray, lag: np.ndarray, groups: int) -> np.ndarray:
    t = np.asarray(idx, float)
    angle = (periods[idx].month.to_numpy() - 1) * 2 * pi / 12
    # Time-major row order: every group represented at each month.
    base = np.column_stack((t / 12, np.sin(angle), np.cos(angle)))
    return np.column_stack((
        np.repeat(base, groups, axis=0),
        lag.reshape(-1),
        np.tile(np.eye(groups), (len(idx), 1)),
    ))


def predict_all(y: np.ndarray, periods: pd.PeriodIndex, horizon: int) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Fit using solely the input history; all horizon <=12 uses actual lag-12 values before origin."""
    length, groups = y.shape
    if length < 24 or not (1 <= horizon <= 12):
        raise ValueError("Mínimo de 24 meses de treino e horizonte de 1 a 12")
    scale = np.maximum(y.mean(axis=0), 1.)
    out = {
        "naive_ultimo": np.tile(y[-1], (horizon, 1)),
        "media_3_meses": np.tile(y[-3:].mean(axis=0), (horizon, 1)),
        "sazonal_12_meses": y[-12:-12+horizon] if horizon < 12 else y[-12:].copy(),
    }
    normalized = y / scale
    idx = np.arange(12, length)
    model = Ridge(alpha=5.)
    model.fit(features(periods, idx, normalized[idx-12], groups), normalized[idx].reshape(-1))
    future = pd.period_range(periods[0], periods=length+horizon, freq="M")
    out_idx = np.arange(length, length+horizon)
    matrix = features(future, out_idx, normalized[out_idx-12], groups)
    out["ridge_sazonal"] = np.maximum(0, model.predict(matrix).reshape(horizon, groups) * scale)
    return out, scale


def score(actual: np.ndarray, pred: np.ndarray) -> tuple[float, float]:
    err = np.abs(actual-pred)
    # WAPE undefined with zero total demand; never replace with arbitrary 0%.
    denom = float(np.abs(actual).sum())
    return float(err.mean()), float(100 * err.sum() / denom) if denom else float("nan")


def radius_from_residuals(actual, pred, scale, target=TARGET_COVERAGE) -> float:
    residual = np.sort((np.abs(actual-pred) / scale).reshape(-1))
    # Finite-sample order statistic, but temporal dependence precludes exchangeability guarantees.
    rank = min(len(residual), ceil((len(residual)+1)*target))
    return float(residual[rank-1])


def detail_rows(columns, periods, model, split, pred, actual=None, bounds=None) -> list[dict]:
    rows = []
    for t, month in enumerate(periods):
        for j, (product, region) in enumerate(columns):
            row = dict(month=str(month), product_id=product, region=region, forecast_units=float(pred[t,j]), model=model)
            if actual is not None:
                row.update(split=split, actual_units=float(actual[t,j]))
            row.update(lower=float(bounds[0][t,j]) if bounds else None, upper=float(bounds[1][t,j]) if bounds else None)
            rows.append(row)
    return rows


def evaluate_forecast(pivot: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """Fixed-origin development (H6), calibration (H6), final holdout (H11); final refit H12."""
    dates = pivot.index
    y = pivot.to_numpy(dtype=float)
    # Split falls relative to dataset end; 2026-11 cutoff -> 2025Jan-Jun dev,
    # 2025Jul-Dec calibration and 2026Jan-Nov holdout.
    dev_start = len(y)-23
    cal_start = dev_start+6
    test_start = cal_start+6
    if dev_start < 24:
        raise ValueError("Jan/2023–nov/2026 ou pelo menos 47 meses necessários")
    metrics, details = [], []

    def assess(model, split, start, pred, bounds=None):
        actual = y[start:start+len(pred)]
        mae, wape = score(actual, pred)
        coverage = float(100*np.mean((actual>=bounds[0])&(actual<=bounds[1]))) if bounds else None
        row = dict(model=model, mae=mae, wape=wape, coverage=coverage, split=split, n=int(actual.size))
        metrics.append(row)
        details.extend(detail_rows(pivot.columns, dates[start:start+len(pred)], model, split, pred, actual, bounds))
        return wape

    dev_predictions, _ = predict_all(y[:dev_start], dates[:dev_start], 6)
    values = {name:assess(name, "development", dev_start, dev_predictions[name]) for name in MODELS}
    winner = min(MODELS, key=lambda name: values[name] if np.isfinite(values[name]) else np.inf)
    cal_predictions, cal_scale = predict_all(y[:cal_start], dates[:cal_start], 6)
    cal_pred = cal_predictions[winner]
    radius = radius_from_residuals(y[cal_start:test_start], cal_pred, cal_scale)
    cal_bounds = (np.maximum(0, cal_pred-radius*cal_scale), cal_pred+radius*cal_scale)
    assess(winner, "calibration", cal_start, cal_pred, cal_bounds)
    test_predictions, test_scale = predict_all(y[:test_start], dates[:test_start], len(y)-test_start)
    for name in MODELS:
        pred = test_predictions[name]
        bounds = (np.maximum(0, pred-radius*test_scale), pred+radius*test_scale) if name == winner else None
        assess(name, "holdout", test_start, pred, bounds)

    predictions, future_scale = predict_all(y, dates, 12)
    pred = predictions[winner]
    bounds = (np.maximum(0,pred-radius*future_scale), pred+radius*future_scale)
    future = pd.period_range(dates[-1]+1, periods=12, freq="M")
    forecast = pd.DataFrame(detail_rows(pivot.columns, future, winner, "forecast", pred, bounds=bounds))
    forecast = forecast[["month","product_id","region","forecast_units","lower","upper","model"]]
    backtest = pd.DataFrame(details)[["month","product_id","region","actual_units","forecast_units","lower","upper","model","split"]]
    summary = dict(model=winner, target_coverage=TARGET_COVERAGE, scaled_radius=radius,
                   development=[str(dates[dev_start]), str(dates[cal_start-1])],
                   calibration=[str(dates[cal_start]),str(dates[test_start-1])],
                   holdout=[str(dates[test_start]),str(dates[-1])],
                   forecast=[str(future[0]),str(future[-1])])
    return forecast, pd.DataFrame(metrics), backtest, summary


def normal_cdf(x: float) -> float:
    # Abramowitz-Stegun 26.2.17 approximation, maximum error about 7.5e-8.
    if abs(x) > 10:
        return 1. if x > 0 else 0.
    t = 1/(1+.2316419*abs(x))
    poly = t*(.319381530+t*(-.356563782+t*(1.781477937+t*(-1.821255978+t*1.330274429))))
    value = 1-exp(-x*x/2)/sqrt(2*pi)*poly
    return value if x>=0 else 1-value


def normal_quantile(p: float) -> float:
    if not (0 < p < 1):
        raise ValueError("Probabilidade normal deve estar entre zero e um")
    low, high = -10.,10.
    for _ in range(64):
        mid = (low+high)/2
        if normal_cdf(mid) < p: low=mid
        else: high=mid
    return (low+high)/2


def service(stock: float, mean: float, sigma: float, days: float) -> float:
    dispersion = sigma*sqrt(days)
    if dispersion <= 1e-12:
        return float(stock >= mean*days)
    return normal_cdf((stock-mean*days)/dispersion)


def simulate_supply(inputs: dict) -> dict:
    defaults = dict(demandMultiplier=1, serviceLevel=.95, reviewDays=7, freightReduction=0)
    a = {**defaults, **inputs}
    numeric = ("meanDailyDemand", "dailyDemandStd", "leadDays", "unitCost", "endingStock", "monthlyOrders", "freightCostPerOrder", *defaults)
    for key in numeric:
        try:
            a[key] = float(a[key])
        except (KeyError,ValueError,TypeError) as error:
            raise ValueError(f"Parâmetro inválido: {key}") from error
        if not np.isfinite(a[key]):
            raise ValueError(f"Parâmetro inválido: {key}")
        if a[key]<0:
            raise ValueError(f"Parâmetro negativo: {key}")
    if not 0 < a["leadDays"] <= 365 or not 0 <= a["reviewDays"] <= 365:
        raise ValueError("Prazos inválidos")
    if not .5 <= a["serviceLevel"] < 1 or not 0 <= a["freightReduction"] <= 1:
        raise ValueError("Nível de serviço ou redução de frete inválido")
    multiplier = a["demandMultiplier"]
    mean = a["meanDailyDemand"]*multiplier
    sigma = a["dailyDemandStd"]*multiplier
    lead = a["leadDays"]
    z = max(0,normal_quantile(a["serviceLevel"]))
    safety = ceil(z*sigma*sqrt(lead))
    reorder = ceil(mean*lead+z*sigma*sqrt(lead))
    horizon = lead+a["reviewDays"]
    target = ceil(mean*horizon+z*sigma*sqrt(horizon))
    capital = target*a["unitCost"]
    freight = a["monthlyOrders"]*a["freightCostPerOrder"]
    projected_orders = a["monthlyOrders"]*multiplier
    projected_freight = projected_orders*a["freightCostPerOrder"]*(1-a["freightReduction"])
    return dict(safetyStock=safety,reorderPoint=reorder,targetStock=target,
                recommendedOrder=max(0,ceil(target-a["endingStock"])), inventoryCapital=capital,
                capitalChange=capital-a["endingStock"]*a["unitCost"],baseFreightCost=freight,
                projectedFreightCost=projected_freight,freightSaving=freight-projected_freight,
                serviceAtCurrentStock=service(a["endingStock"],mean,sigma,horizon),
                modeledService=service(target,mean,sigma,horizon),dailyDemand=mean,monthlyOrders=projected_orders)


def create_policies(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (product, region), group in frame.groupby(KEYS, sort=True):
        recent = group.sort_values("month").tail(12)
        latest = recent.iloc[-1]
        days = recent["month"].dt.days_in_month.to_numpy(dtype=float)
        demand = recent["demand_units"].to_numpy(dtype=float)
        rates = demand/days
        mean = demand.sum()/days.sum()
        # Conditional Poisson daily counts + between-month rate variability proxy.
        sigma = sqrt(max(0.,mean+float(np.average((rates-mean)**2,weights=days))))
        orders = float(recent["delivered_orders"].sum())
        cost = float(recent["freight_cost"].sum())
        lead=float(latest["lead_days"])
        stock=float(latest["ending_stock"])
        unit=float(latest["unit_cost"])
        p = simulate_supply(dict(meanDailyDemand=mean,dailyDemandStd=sigma,leadDays=lead,unitCost=unit,endingStock=stock,monthlyOrders=orders/len(recent),freightCostPerOrder=cost/orders if orders else 0.,reviewDays=0))
        rows.append(dict(product_id=product,region=region,mean_daily_demand=mean,daily_demand_std=sigma,
                         lead_days=lead,unit_cost=unit,ending_stock=stock,safety_stock=p["safetyStock"],
                         reorder_point=p["reorderPoint"],service_level=.95,monthly_orders=orders/len(recent),
                         freight_cost_per_order=cost/orders if orders else 0.,coverage_days=stock/mean if mean else None,
                         modeled_service_current=p["serviceAtCurrentStock"]))
    return pd.DataFrame(rows)


def run(input_path: Path, output_dir: Path) -> dict:
    import json
    frame,pivot=validate_monthly(pd.read_csv(input_path))
    forecast,metrics,backtest,summary=evaluate_forecast(pivot)
    policies=create_policies(frame)
    output_dir.mkdir(parents=True,exist_ok=True)
    for name,table in (("forecast",forecast),("forecast_metrics",metrics),("forecast_backtest",backtest),("policies",policies)):
        table.to_csv(output_dir/f"{name}.csv",index=False, float_format="%.10f")
    (output_dir/"forecast_manifest.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False))
    print(metrics.to_string(index=False))
    return summary


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,default=ROOT/"data/monthly.csv")
    parser.add_argument("--output-dir",type=Path,default=ROOT/"data")
    args=parser.parse_args()
    run(args.input,args.output_dir)
