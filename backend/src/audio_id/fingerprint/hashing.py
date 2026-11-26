import numpy as np

from audio_id.fingerprint.config import FingerprintConfig


def pack_hash(f1: np.ndarray, f2: np.ndarray, dt: np.ndarray, cfg: FingerprintConfig) -> np.ndarray:
    high = np.asarray(f1, dtype=np.uint32) << np.uint32(cfg.f_bits + cfg.dt_bits)
    middle = np.asarray(f2, dtype=np.uint32) << np.uint32(cfg.dt_bits)
    return high | middle | np.asarray(dt, dtype=np.uint32)


def unpack_hash(h: np.ndarray, cfg: FingerprintConfig) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    f_mask = np.uint32(2**cfg.f_bits - 1)
    dt_mask = np.uint32(2**cfg.dt_bits - 1)
    f1 = (h >> np.uint32(cfg.f_bits + cfg.dt_bits)) & f_mask
    f2 = (h >> np.uint32(cfg.dt_bits)) & f_mask
    return f1, f2, h & dt_mask


def generate_hashes(peaks: np.ndarray, cfg: FingerprintConfig) -> tuple[np.ndarray, np.ndarray]:
    frames, bins = peaks[:, 0], peaks[:, 1]
    used = np.zeros(len(peaks), dtype=np.int64)
    active = np.arange(len(peaks))
    hashes: list[np.ndarray] = []
    anchors: list[np.ndarray] = []
    step = 1
    while len(active):
        active = active[active + step < len(peaks)]
        targets = active + step
        dt = frames[targets] - frames[active]
        in_range = dt <= cfg.target_dt_max
        active, targets, dt = active[in_range], targets[in_range], dt[in_range]
        df = bins[targets] - bins[active]
        chosen = (dt >= cfg.target_dt_min) & (np.abs(df) <= cfg.target_df_max)
        picked = active[chosen]
        if len(picked):
            hashes.append(
                pack_hash(bins[picked] - cfg.low_bin, bins[targets[chosen]] - cfg.low_bin, dt[chosen], cfg)
            )
            anchors.append(frames[picked].astype(np.uint32))
            used[picked] += 1
        active = active[used[active] < cfg.fan_out]
        step += 1
    if not hashes:
        return np.empty(0, dtype=np.uint32), np.empty(0, dtype=np.uint32)
    all_hashes, all_anchors = np.concatenate(hashes), np.concatenate(anchors)
    order = np.argsort(all_anchors, kind="stable")
    return all_hashes[order], all_anchors[order]
