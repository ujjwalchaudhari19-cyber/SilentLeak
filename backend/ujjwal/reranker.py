import json
from math import log1p

from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

from .schemas import Alert, Mode


def features(a: Alert):
    return {
        "drop": abs(a.drop_pts) / 100,
        "volume": log1p(a.attempts),
        "loss": log1p(a.daily_loss_inr),
        "severity": a.severity,
        **{"tag:" + tag: 1 for tag in a.tags},
    }


def rank(conn, owner, alerts: list[Alert], minimum: int) -> Mode:
    labels = conn.execute(
        "SELECT alert_id,start_date,verdict,features FROM feedback_weights WHERE owner=? ORDER BY alert_id,start_date",
        (owner,),
    ).fetchall()
    verdicts = {(l["alert_id"], l["start_date"]): l["verdict"] for l in labels}
    for a in alerts:
        verdict = verdicts.get((a.alert_id, a.leak_dates[0].isoformat()))
        a.status = "confirmed_leak" if verdict == "real_leak" else verdict or "open"
    target = [int(l["verdict"] == "real_leak") for l in labels]
    mode = "rupee_loss"
    scores = {}
    if alerts and min(target.count(0), target.count(1)) >= minimum:
        model = make_pipeline(
            DictVectorizer(), LogisticRegression(class_weight="balanced", max_iter=500)
        )
        model.fit([json.loads(l["features"]) for l in labels], target)
        probabilities = model.predict_proba([features(a) for a in alerts])[:, 1]
        scores = {a.alert_id: p for a, p in zip(alerts, probabilities)}
        mode = "scikit_learn"
    alerts.sort(
        key=lambda a: (-scores.get(a.alert_id, 0), -a.daily_loss_inr, a.alert_id)
    )
    for index, a in enumerate(alerts, 1):
        a.rank = index
    return mode
