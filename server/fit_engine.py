"""
Try-On Commerce Fit-Confidence & Return-Risk Reduction Engine.
Predicts optimal garment size + merchant return-rate savings from shopper measurements.
"""

from typing import Dict

SIZE_CHART_CM: Dict[str, Dict[str, float]] = {
    "XS": {"chest": 84.0, "waist": 68.0, "shoulder": 40.0},
    "S":  {"chest": 90.0, "waist": 74.0, "shoulder": 42.0},
    "M":  {"chest": 96.0, "waist": 80.0, "shoulder": 44.5},
    "L":  {"chest": 103.0, "waist": 87.0, "shoulder": 47.0},
    "XL": {"chest": 111.0, "waist": 95.0, "shoulder": 49.5},
}

FIT_DRAPE_EASE = {
    "slim": 0.0,
    "regular": 2.5,
    "relaxed": 5.5,
}


def evaluate_fit_confidence(
    chest_cm: float,
    waist_cm: float,
    shoulder_cm: float,
    fit_style: str = "regular",
    baseline_return_rate_pct: float = 28.0,
) -> Dict[str, object]:
    if chest_cm <= 50 or waist_cm <= 40 or shoulder_cm <= 25:
        raise ValueError("measurements out of valid adult sizing bounds")
    if fit_style not in FIT_DRAPE_EASE:
        raise ValueError(f"unsupported fit_style: {fit_style}")

    ease = FIT_DRAPE_EASE[fit_style]
    scored = []
    for size, spec in SIZE_CHART_CM.items():
        chest_diff = abs((spec["chest"] + ease * 0.4) - chest_cm)
        waist_diff = abs((spec["waist"] + ease * 0.4) - waist_cm)
        shoulder_diff = abs((spec["shoulder"] + ease * 0.2) - shoulder_cm)
        penalty = chest_diff * 1.4 + waist_diff * 1.1 + shoulder_diff * 1.8
        confidence = round(max(42.0, min(99.2, 100.0 - penalty * 1.35)), 1)
        scored.append((confidence, size, round(penalty, 2)))

    scored.sort(key=lambda x: (-x[0], x[2]))
    best_conf, best_size, _ = scored[0]

    # Try-On Commerce ROI: virtual try-on + fit confidence reduces size-mismatch returns
    relative_reduction = round(min(0.46, max(0.18, (best_conf / 100.0) * 0.44)), 3)
    projected_return_rate = round(baseline_return_rate_pct * (1.0 - relative_reduction), 2)

    return {
        "recommended_size": best_size,
        "fit_confidence_pct": best_conf,
        "fit_style": fit_style,
        "baseline_return_rate_pct": baseline_return_rate_pct,
        "projected_return_rate_pct": projected_return_rate,
        "return_reduction_pct": round(relative_reduction * 100.0, 1),
        "runner_up_size": scored[1][1],
    }
