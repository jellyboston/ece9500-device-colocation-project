"""TX-free CSI packet normalization and frequency-contiguous reduction helpers.

The helpers are used only by an exploratory dimensionality study.  They do
not alter the checked-in CSI or continuous inference paths.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


# WiSniff's layout is -26..-1 followed by +1..+26.  The two halves must never
# be pooled together because there is no DC subcarrier in the capture.
NEGATIVE = tuple(range(0, 26))
POSITIVE = tuple(range(26, 52))


@dataclass(frozen=True)
class PcaModel:
    mean: np.ndarray
    components: np.ndarray


def normalize(packets: np.ndarray, method: str) -> np.ndarray:
    """Normalize rows of nonzero-mean 52-tone magnitude packets independently."""
    packets = np.asarray(packets, dtype=float)
    if packets.ndim != 2 or packets.shape[1] != 52 or np.any(packets < 0) or np.any(packets.sum(axis=1) <= 0):
        raise ValueError("expected nonnegative packet-by-52-tone amplitudes with positive row sums")
    if method == "none":
        return packets.copy()
    if method == "mean":
        scale = packets.mean(axis=1, keepdims=True)
        return packets / scale
    if method == "median":
        scale = np.median(packets, axis=1, keepdims=True)
        return packets / scale
    if method == "l2":
        scale = np.linalg.norm(packets, axis=1, keepdims=True)
        return packets / scale
    # Captured magnitude vectors may contain individual zero tones.  log1p is
    # finite there and preserves ordering without rejecting packets accepted by
    # the established CSI gate.
    logged = np.log1p(packets)
    if method == "log_centered":
        return logged - logged.mean(axis=1, keepdims=True)
    if method == "robust_log":
        center = np.median(logged, axis=1, keepdims=True)
        mad = np.median(np.abs(logged - center), axis=1, keepdims=True)
        # A flat packet has no frequency-selective scale to standardize.  The
        # centered zero vector preserves that fact instead of dividing by zero.
        return (logged - center) / np.where(mad > 1e-12, mad, 1.0)
    raise ValueError(f"unknown normalization: {method}")


def contiguous_groups(width: int) -> tuple[tuple[int, ...], ...]:
    """Return same-side adjacent-tone groups, retaining end remainders."""
    if width < 1:
        raise ValueError("pool width must be positive")
    groups = []
    for half in (NEGATIVE, POSITIVE):
        groups.extend(tuple(half[start:start + width]) for start in range(0, len(half), width))
    return tuple(groups)


def representation_names() -> tuple[str, ...]:
    """Fixed, label-free representations in the dimensionality screen."""
    norms = ("none", "mean", "median", "l2", "log_centered", "robust_log")
    names = [f"full__{norm}" for norm in norms]
    names += [f"sub{step}_o{offset}__{norm}" for norm in norms for step in (2, 4) for offset in range(step)]
    names += [f"pool{width}_{stat}_{stage}__{norm}"
              for norm in norms for width in (2, 4, 13) for stat in ("mean", "median")
              for stage in ("packet", "stop")]
    # PCA is fit within each outer training fold.  It is limited to no-scale
    # and mean-scale packet inputs to keep the learned search constrained.
    names += ("pca13__none", "pca26__none", "pca13__mean", "pca26__mean")
    return tuple(names)


def parse_representation(name: str) -> dict:
    """Parse a name emitted by :func:`representation_names`."""
    base, normalization = name.split("__", 1)
    if base == "full":
        return {"kind": "full", "normalization": normalization}
    if base.startswith("sub"):
        step, offset = base[3:].split("_o")
        return {"kind": "subsample", "step": int(step), "offset": int(offset), "normalization": normalization}
    if base.startswith("pool"):
        pool, stat, stage = base.split("_")
        return {"kind": "pool", "width": int(pool[4:]), "stat": stat, "stage": stage, "normalization": normalization}
    if base.startswith("pca"):
        return {"kind": "pca", "components": int(base[3:]), "normalization": normalization}
    raise ValueError(f"unknown representation: {name}")


def fit_pca(packets: np.ndarray, components: int) -> PcaModel:
    """Fit an unsupervised PCA basis from training-fold packets only."""
    packets = np.asarray(packets, dtype=float)
    if packets.ndim != 2 or packets.shape[1] != 52 or len(packets) < components:
        raise ValueError("insufficient packet matrix for requested PCA components")
    mean = packets.mean(axis=0)
    _, _, right = np.linalg.svd(packets - mean, full_matrices=False)
    return PcaModel(mean=mean, components=right[:components])


def _pool(values: np.ndarray, groups, statistic: str) -> np.ndarray:
    method = np.mean if statistic == "mean" else np.median if statistic == "median" else None
    if method is None:
        raise ValueError(f"unknown pooling statistic: {statistic}")
    return np.stack([method(values[..., group], axis=-1) for group in groups], axis=-1)


def packet_representation(packets: np.ndarray, name: str, *, pca: PcaModel | None = None) -> np.ndarray:
    """Transform normalized packet vectors before stop aggregation."""
    spec = parse_representation(name)
    values = normalize(packets, spec["normalization"])
    if spec["kind"] == "full":
        return values
    if spec["kind"] == "subsample":
        return values[:, spec["offset"]::spec["step"]]
    if spec["kind"] == "pool":
        return _pool(values, contiguous_groups(spec["width"]), spec["stat"])
    if pca is None:
        raise ValueError("PCA representation needs a training-fold model")
    return (values - pca.mean) @ pca.components.T


def stop_representation(vector: np.ndarray, name: str, *, pca: PcaModel | None = None) -> np.ndarray:
    """Reduce a stop-level 52-tone vector after its packet statistic is formed."""
    spec = parse_representation(name)
    if spec["kind"] == "full":
        return vector.copy()
    if spec["kind"] == "subsample":
        return vector[spec["offset"]::spec["step"]].copy()
    if spec["kind"] == "pool":
        return _pool(vector[None, :], contiguous_groups(spec["width"]), spec["stat"])[0]
    if pca is None:
        raise ValueError("PCA representation needs a training-fold model")
    return (vector - pca.mean) @ pca.components.T


def stop_features(packets: np.ndarray, name: str, *, pca: PcaModel | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Return amplitude median and packet IQR for one device-stop cell.

    Pooling before the packet statistic and pooling the two resulting stop
    vectors are intentionally separate operations.  Subsampling is omitted
    from that comparison because coordinate selection commutes exactly with
    componentwise median and IQR.
    """
    spec = parse_representation(name)
    normalized = normalize(packets, spec["normalization"])
    if spec["kind"] == "pool" and spec["stage"] == "stop":
        median = np.median(normalized, axis=0)
        iqr = np.percentile(normalized, 75, axis=0) - np.percentile(normalized, 25, axis=0)
        return stop_representation(median, name, pca=pca), stop_representation(iqr, name, pca=pca)
    reduced = packet_representation(packets, name, pca=pca)
    return np.median(reduced, axis=0), np.percentile(reduced, 75, axis=0) - np.percentile(reduced, 25, axis=0)
