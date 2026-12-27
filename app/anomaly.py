"""Frozen IsolationForest model fit only on separate normal-reference samples."""
from __future__ import annotations
import numpy as np
from sklearn.ensemble import IsolationForest
from app.telemetry import feature_row

class AnomalyDetector:
    def __init__(self, training: dict):
        self.models={}
        for service,rows in sorted(training.items()):
            x=np.array([feature_row(row) for row in rows], dtype=np.float64)
            model=IsolationForest(n_estimators=80, contamination=0.025, random_state=47, n_jobs=1)
            model.fit(x)
            self.models[service]=model

    def flags(self, service: str, rows: list[dict]) -> list[bool]:
        if not rows:return []
        result=self.models[service].predict(np.array([feature_row(row) for row in rows], dtype=np.float64))
        return [int(v)==-1 for v in result]
