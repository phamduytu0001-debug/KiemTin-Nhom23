"""S05 §§19–22, 33–34. Bộ phân loại cặp M01–M07 dùng TF-IDF thưa."""
from pathlib import Path
import warnings

import joblib
import numpy as np
from scipy.sparse import hstack
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.frozen import FrozenEstimator
from sklearn.naive_bayes import MultinomialNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC
from sklearn.tree import DecisionTreeClassifier

from backend.app.hop_dong import LABELS


class PairFeatures(TransformerMixin, BaseEstimator):
    """Giữ số một chữ số, dấu so sánh, phủ định và dấu tiếng Việt."""

    def __init__(self, max_features=20000):
        self.max_features = max_features

    def fit(self, X, y=None):
        self.tfidf_ = TfidfVectorizer(
            token_pattern=r"(?u)\w+|[^\w\s]", ngram_range=(1, 2),
            max_features=self.max_features, dtype=np.float32)
        self.tfidf_.fit(text for pair in X for text in pair)
        return self

    def transform(self, X):
        claims, evidence = zip(*X, strict=True)
        u = self.tfidf_.transform(claims)
        v = self.tfidf_.transform(evidence)
        return hstack([u, v, abs(u - v), u.multiply(v)], format="csr")


class Classic:
    device = "cpu"

    def __init__(self, estimator, config):
        self.estimator = estimator
        self.config = config

    def predict_proba(self, pairs):
        if tuple(self.estimator.classes_) != tuple(range(len(LABELS))):
            raise ValueError("CLASS_ORDER")
        return self.estimator.predict_proba(pairs)

    def save(self, folder: Path):
        joblib.dump(self, folder / "classic.joblib", compress=1)


def fit_classic(model_id, pairs, labels, *, seed, smoke, calibration=None):
    tree_count = 12 if smoke else 100
    classifier = {
        "M01": LogisticRegression(max_iter=500, random_state=seed),
        "M02": MultinomialNB(),
        "M03": LinearSVC(max_iter=5000, random_state=seed),
        "M04": DecisionTreeClassifier(random_state=seed),
        "M05": RandomForestClassifier(n_estimators=tree_count, n_jobs=1, random_state=seed),
        "M06": KNeighborsClassifier(n_neighbors=5, metric="cosine", algorithm="brute", n_jobs=1),
        "M07": MLPClassifier(hidden_layer_sizes=(16, 8) if smoke else (128, 64),
                             max_iter=12 if smoke else 50, random_state=seed),
    }[model_id]
    features = PairFeatures()
    estimator = Pipeline([("pair", features), ("classifier", classifier)])
    config = dict(adapter="PairFeatures-TFIDF-v1", max_features=features.max_features,
                  parameters=classifier.get_params(), smoke=smoke)
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always", ConvergenceWarning)
        estimator.fit(pairs, labels)
        if model_id == "M03":
            if not calibration:
                raise ValueError("SEPARATE_CALIBRATION_REQUIRED")
            # QD04. Chỉ học sigmoid trên calibration. Cố định cả IDF lẫn SVM.
            frozen = FrozenEstimator(estimator)
            estimator = CalibratedClassifierCV(frozen, method="sigmoid", cv=3, ensemble=False)
            estimator.fit(*calibration)
            config.update(method="sigmoid", frozen_pipeline=True, cv=3, ensemble=False)
    config["warnings"] = [str(w.message) for w in captured]
    # Chuẩn hóa kiểu tuple thành danh sách JSON trước khi lưu và đối chiếu.
    config["parameters"] = {k: list(v) if isinstance(v, tuple) else v
                            for k, v in config["parameters"].items()}
    return Classic(estimator, config)
