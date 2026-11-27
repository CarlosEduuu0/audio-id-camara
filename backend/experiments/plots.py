import argparse
import csv

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np

from audio_id.evaluation.metrics import KINDS, confusion_matrix, fit_model
from audio_id.matching.segmentation import DEFAULT_MATCHING

from common import RESULTS_DIR, write_csv

KIND_LABELS = ["Contido", "Editado", "Não encontrado"]
SHAPES = {"n": lambda v: v, "nlogn": lambda v: v * np.log2(v), "n2": lambda v: v**2, "logn": np.log2}
FFT_FIT_MIN_N = 256
MODEL_LABELS = {"n": "a·n + b", "nlogn": "a·n·log₂n + b", "n2": "a·n² + b", "logn": "a·log₂n + b"}
FITS: list[dict] = []


def read(name: str) -> list[dict]:
    with open(RESULTS_DIR / name, encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def column(rows: list[dict], key: str) -> np.ndarray:
    return np.array([float(r[key]) for r in rows])


def save(figure, name: str) -> None:
    figure.tight_layout()
    figure.savefig(RESULTS_DIR / name, dpi=200)
    plt.close(figure)
    print(f"wrote {RESULTS_DIR / name}")


def add_fit(axis, x, y, model: str, figure_name: str, series: str, x_scale: float = 1.0, style: str = "--") -> None:
    result = fit_model(x, y, model)
    grid = np.linspace(x.min(), x.max(), 200)
    axis.plot(
        grid / x_scale,
        result.a * SHAPES[model](grid) + result.b,
        style,
        label=f"{series}: {MODEL_LABELS[model]} (R²={result.r2:.4f})",
    )
    FITS.append(
        {"figure": figure_name, "series": series, "model": model, "a": result.a, "b": result.b, "r2": result.r2}
    )


def plot_confusion() -> None:
    rows = read("accuracy_predictions.csv")
    for condition in sorted({r["degradation"] for r in rows}):
        subset = [r for r in rows if r["degradation"] == condition]
        matrix = confusion_matrix([r["expected"] for r in subset], [r["predicted"] for r in subset])
        figure, axis = plt.subplots(figsize=(4.6, 4))
        axis.imshow(matrix / np.maximum(matrix.sum(axis=1, keepdims=True), 1), cmap="Greens", vmin=0, vmax=1)
        for i in range(len(KINDS)):
            for j in range(len(KINDS)):
                share = matrix[i, j] / max(matrix[i].sum(), 1)
                axis.text(j, i, str(matrix[i, j]), ha="center", va="center", color="white" if share > 0.6 else "black")
        axis.set_xticks(range(3), KIND_LABELS, rotation=20)
        axis.set_yticks(range(3), KIND_LABELS)
        axis.set_xlabel("Veredito do sistema")
        axis.set_ylabel("Classe verdadeira")
        name = "clean" if condition == "clean" else "degraded"
        save(figure, f"fig_confusion_{name}.png")


def scaling_figure(rows, key, std_key, ylabel, name, models) -> None:
    x = column(rows, "hashes")
    y = column(rows, key)
    figure, axis = plt.subplots(figsize=(6, 4))
    error = column(rows, std_key) if std_key else None
    axis.errorbar(x / 1e6, y, yerr=error, fmt="o", capsize=3, label="medido")
    for model, style in zip(models, ("--", ":")):
        add_fit(axis, x, y, model, name, key, x_scale=1e6, style=style)
    axis.set_xlabel("Hashes na base, N (milhões)")
    axis.set_ylabel(ylabel)
    axis.legend(fontsize=8)
    save(figure, name)


def plot_scaling() -> None:
    rows = read("scaling_summary.csv")
    scaling_figure(
        rows, "load_and_build_s_mean", "load_and_build_s_std", "Tempo de carga e construção (s)", "fig_build_time.png",
        ["n"],
    )
    scaling_figure(
        rows, "mean_query_ms_mean", "mean_query_ms_std", "Tempo médio de consulta (ms)", "fig_query_time.png",
        ["n", "logn"],
    )
    scaling_figure(rows, "index_bytes", None, "Memória do índice (bytes)", "fig_memory.png", ["n"])
    scaling_figure(rows, "mean_candidates", None, "Candidatos examinados por consulta", "fig_candidates.png", ["n"])
    x = column(rows, "hashes") / 1e6
    figure, axis = plt.subplots(figsize=(6, 4))
    axis.plot(x, column(rows, "max_spurious_votes"), "o-", label="máximo")
    axis.plot(x, column(rows, "mean_spurious_votes"), "s--", label="média")
    axis.axhline(DEFAULT_MATCHING.min_votes, color="gray", linestyle=":", label="votos mínimos")
    axis.set_xlabel("Hashes na base, N (milhões)")
    axis.set_ylabel("Votos por acaso (consultas fora da base)")
    axis.set_ylim(bottom=0)
    axis.legend(fontsize=8)
    save(figure, "fig_spurious_votes.png")


def plot_fft() -> None:
    rows = read("fft_summary.csv")
    figure, axis = plt.subplots(figsize=(6.4, 4.4))
    series = [("naive_dft", "DFT ingênua", "n2"), ("fft_radix2", "FFT radix-2", "nlogn"), ("numpy_fft", "NumPy FFT", "nlogn")]
    measured = {}
    for key, label, model in series:
        subset = [r for r in rows if r["algorithm"] == key]
        x, y = column(subset, "n"), column(subset, "mean_s")
        measured[key] = dict(zip(x.tolist(), y.tolist()))
        line = axis.errorbar(x, y, yerr=column(subset, "std_s"), fmt="o", capsize=2, label=label)
        large = x >= FFT_FIT_MIN_N
        result = fit_model(x[large], y[large], model)
        fitted = result.a * SHAPES[model](x[large]) + result.b
        positive = fitted > 0
        axis.plot(x[large][positive], fitted[positive], "--", color=line[0].get_color(), linewidth=1,
                  label=f"{MODEL_LABELS[model]}, n ≥ {FFT_FIT_MIN_N} (R²={result.r2:.4f})")
        FITS.append({"figure": "fig_fft.png", "series": key, "model": model, "a": result.a, "b": result.b, "r2": result.r2})
    crossing = next(
        (n for n in sorted(measured["naive_dft"]) if measured["fft_radix2"][n] < measured["naive_dft"][n]), None
    )
    if crossing:
        axis.axvline(crossing, color="gray", linestyle=":", label=f"FFT radix-2 vence a partir de n = {int(crossing)}")
    axis.set_xscale("log", base=2)
    axis.set_yscale("log")
    axis.set_xlabel("Tamanho da entrada, n")
    axis.set_ylabel("Tempo (s)")
    axis.legend(fontsize=7)
    save(figure, "fig_fft.png")


def plot_extraction() -> None:
    rows = read("extraction_summary.csv")
    x = column(rows, "frames")
    figure, axis = plt.subplots(figsize=(6, 4))
    axis.errorbar(x / 1000, column(rows, "mean_s"), yerr=column(rows, "std_s"), fmt="o", capsize=3, label="medido")
    add_fit(axis, x, column(rows, "mean_s"), "n", "fig_extraction.png", "extração", x_scale=1000)
    axis.set_xlabel("Número de janelas, F (milhares)")
    axis.set_ylabel("Tempo de extração (s)")
    axis.legend(fontsize=8)
    save(figure, "fig_extraction.png")


PLOTS = {"confusion": plot_confusion, "scaling": plot_scaling, "fft": plot_fft, "extraction": plot_extraction}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("targets", nargs="*")
    args = parser.parse_args()
    unknown = set(args.targets) - set(PLOTS)
    if unknown:
        parser.error(f"unknown targets: {sorted(unknown)}")
    for target in args.targets or list(PLOTS):
        PLOTS[target]()
    if FITS:
        existing = read("fits.csv") if (RESULTS_DIR / "fits.csv").exists() else []
        updated = {(r["figure"], r["series"], r["model"]): r for r in existing + FITS}
        write_csv("fits.csv", list(updated.values()))


if __name__ == "__main__":
    main()
