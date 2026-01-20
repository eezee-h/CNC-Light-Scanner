
import json, math
from dataclasses import dataclass
from typing import List, Tuple

import numpy as np

@dataclass
class Similarity:
    s: float                 # scale
    R: np.ndarray            # 2x2 rotation
    t: np.ndarray            # 2x1 translation

    def to_dict(self):
        return {
            "s": self.s,
            "R": self.R.tolist(),
            "t": self.t.reshape(-1).tolist(),
        }

    @staticmethod
    def from_dict(d):
        return Similarity(
            s=float(d["s"]),
            R=np.array(d["R"], dtype=float),
            t=np.array(d["t"], dtype=float).reshape(2,1)
        )

    def apply(self, pts: np.ndarray) -> np.ndarray:
        """pts: (N,2). returns (N,2) machine XY"""
        return (self.s * (self.R @ pts.T) + self.t).T

def fit_similarity(src: np.ndarray, dst: np.ndarray) -> Similarity:
    """Fit 2D similarity (s,R,t) from src->dst using SVD (Umeyama).
    src, dst: (N,2), N>=2 (권장 N>=3).
    """
    assert src.shape == dst.shape
    n = src.shape[0]
    mu_src = src.mean(axis=0)
    mu_dst = dst.mean(axis=0)
    X = src - mu_src
    Y = dst - mu_dst
    cov = X.T @ Y / n
    U, D, Vt = np.linalg.svd(cov)
    S = np.eye(2)
    if np.linalg.det(U @ Vt) < 0:
        S[-1, -1] = -1
    R = U @ S @ Vt
    var_src = (X**2).sum() / n
    s = np.trace(np.diag(D) @ S) / var_src
    t = mu_dst.reshape(2,1) - s * (R @ mu_src.reshape(2,1))
    return Similarity(s=s, R=R, t=t)

def save_similarity(path: str, sim: Similarity):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sim.to_dict(), f, indent=2)

def load_similarity(path: str) -> Similarity:
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    return Similarity.from_dict(d)

# Plane z = ax + by + c
@dataclass
class Plane:
    a: float
    b: float
    c: float

    def z(self, x: float, y: float) -> float:
        return self.a * x + self.b * y + self.c

    def to_dict(self):
        return {"a": self.a, "b": self.b, "c": self.c}

    @staticmethod
    def from_dict(d):
        return Plane(a=float(d["a"]), b=float(d["b"]), c=float(d["c"]))

def fit_plane(xyz: np.ndarray) -> Plane:
    """xyz: (N,3). return plane z=ax+by+c in least squares."""
    X = np.c_[xyz[:,0], xyz[:,1], np.ones(len(xyz))]
    y = xyz[:,2]
    coeff, *_ = np.linalg.lstsq(X, y, rcond=None)
    a,b,c = coeff
    return Plane(a=float(a), b=float(b), c=float(c))
