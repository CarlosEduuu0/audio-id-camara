import argparse
import csv

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter

from audio_id.evaluation.metrics import KINDS, confusion_matrix, fit_model
from audio_id.matching.segmentation import DEFAULT_MATCHING

from common import RESULTS_DIR, write_csv

KIND_LABELS = ["Contido", "Editado", "Não encontrado"]
SHAPES = {"n": lambda v: v, "nlogn": lambda v: v * np.log2(v), "n2": lambda v: v**2, "logn": np.log2}
FFT_FIT_MIN_N = 256
MODEL_LABELS = {"n": "ajuste linear", "logn": "ajuste logarítmico"}
FIT_STYLES = {"n": ("--", "#3d3d3a"), "logn": (":", "#8a897f")}
SERIES_COLORS = {"naive_dft": "#2a78d6", "fft_radix2": "#eb6834", "numpy_fft": "#1baf7a"}
SERIES_MARKERS = {"naive_dft": "o", "fft_radix2": "s", "numpy_fft": "^"}
PRIMARY_COLOR = SERIES_COLORS["naive_dft"]
FIGURE_SIZE = (3.6, 2.5)
FITS: list[dict] = []

plt.rcParams.update(
    {
        "font.size": 8,
        "axes.labelsize": 8,
        "xtick.labelsize": 7.5,
        "ytick.labelsize": 7.5,
        "legend.fontsize": 7.5,
        "legend.frameon": False,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#8a897f",
        "axes.linewidth": 0.8,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": "#e4e3dc",
        "grid.linewidth": 0.6,
        "lines.linewidth": 1.4,
        "lines.markersize": 5,
    }
)


def decimal(value: float, places: int) -> str:
    return f"{value:.{places}f}".replace(".", ",")


def legend_inside(axis, order: list[str] | None = None, columns: int = 1) -> None:
    handles, labels = axis.get_legend_handles_labels()
    if order:
        position = {label: handle for handle, label in zip(handles, labels)}
        handles, labels = [position[label] for label in order], order
    axis.legend(
        handles, labels, loc="upper left", ncol=columns, handlelength=1.8, handletextpad=0.5, borderaxespad=0.3,
        columnspacing=1.0,
    )


def comma_ticks(axis) -> None:
    formatter = FuncFormatter(lambda value, _: f"{value:g}".replace(".", ","))
    axis.xaxis.set_major_formatter(formatter)
    axis.yaxis.set_major_formatter(formatter)


def measured_points(axis, x, y, error=None) -> None:
    axis.errorbar(
        x, y, yerr=error, fmt="o", color=PRIMARY_COLOR, markeredgecolor="white", markeredgewidth=0.6,
        capsize=2, elinewidth=0.9, label="medido", zorder=3,
    )


def read(name: str) -> list[dict]:
    with open(RESULTS_DIR / name, encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def column(rows: list[dict], key: str) -> np.ndarray:
    return np.array([float(r[key]) for r in rows])


def save(figure, name: str) -> None:
    figure.tight_layout()
    figure.savefig(RESULTS_DIR / name, dpi=300)
    plt.close(figure)
    print(f"wrote {RESULTS_DIR / name}")


def add_fit(axis, x, y, model: str, figure_name: str, series: str, x_scale: float = 1.0, y_scale: float = 1.0) -> None:
    result = fit_model(x, y, model)
    grid = np.linspace(x.min(), x.max(), 200)
    style, color = FIT_STYLES[model]
    axis.plot(
        grid / x_scale,
        (result.a * SHAPES[model](grid) + result.b) / y_scale,
        style,
        color=color,
        linewidth=1.1,
        label=f"{MODEL_LABELS[model]} (R² = {decimal(result.r2, 3)})",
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
        axis.grid(False)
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


def scaling_figure(rows, key, std_key, ylabel, name, models, y_scale: float = 1.0) -> None:
    x = column(rows, "hashes")
    y = column(rows, key)
    figure, axis = plt.subplots(figsize=FIGURE_SIZE)
    error = column(rows, std_key) / y_scale if std_key else None
    measured_points(axis, x / 1e6, y / y_scale, error)
    for model in models:
        add_fit(axis, x, y, model, name, key, x_scale=1e6, y_scale=y_scale)
    axis.set_xlabel("Hashes na base, N (milhões)")
    axis.set_ylabel(ylabel)
    axis.set_xlim(left=0)
    axis.set_ylim(bottom=0)
    axis.set_ylim(top=axis.get_ylim()[1] * 1.2)
    comma_ticks(axis)
    legend_inside(axis)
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
    scaling_figure(rows, "index_bytes", None, "Memória do índice (MB)", "fig_memory.png", ["n"], y_scale=1e6)
    scaling_figure(
        rows, "mean_candidates", None, "Candidatos por consulta (milhares)", "fig_candidates.png", ["n"], y_scale=1e3
    )
    x = column(rows, "hashes") / 1e6
    figure, axis = plt.subplots(figsize=FIGURE_SIZE)
    axis.plot(x, column(rows, "max_spurious_votes"), "o-", color=SERIES_COLORS["naive_dft"], label="máximo")
    axis.plot(x, column(rows, "mean_spurious_votes"), "s-", color=SERIES_COLORS["fft_radix2"], label="média")
    axis.axhline(DEFAULT_MATCHING.min_votes, color="#3d3d3a", linestyle="--", linewidth=1.1, label="votos mínimos")
    axis.set_xlabel("Hashes na base, N (milhões)")
    axis.set_ylabel("Votos por acaso (fora da base)")
    axis.set_ylim(bottom=0)
    axis.set_ylim(top=DEFAULT_MATCHING.min_votes * 1.5)
    comma_ticks(axis)
    legend_inside(axis)
    save(figure, "fig_spurious_votes.png")


def record_fit(series: str, model: str, a: float, b: float, r2: float) -> None:
    FITS.append({"figure": "fig_fft.png", "series": series, "model": model, "a": a, "b": b, "r2": r2})


def plot_fft() -> None:
    rows = read("fft_summary.csv")
    figure, axis = plt.subplots(figsize=FIGURE_SIZE)
    series = [
        ("naive_dft", "DFT ingênua", ["n2"], "n2", "referência n²", "--"),
        ("fft_radix2", "FFT radix-2", ["nlogn", "n"], "nlogn", "referência n log n", ":"),
        ("numpy_fft", "FFT NumPy", ["nlogn"], None, None, None),
    ]
    for key, label, models, reference, reference_label, reference_style in series:
        subset = [r for r in rows if r["algorithm"] == key]
        x, y = column(subset, "n"), column(subset, "mean_s")
        axis.errorbar(
            x, y, yerr=column(subset, "std_s"), fmt=f"{SERIES_MARKERS[key]}-", color=SERIES_COLORS[key],
            markeredgecolor="white", markeredgewidth=0.6, capsize=2, elinewidth=0.9, label=label, zorder=3,
        )
        large = x >= FFT_FIT_MIN_N
        for model in models:
            result = fit_model(x[large], y[large], model)
            record_fit(key, model, result.a, result.b, result.r2)
        slope, intercept = np.polyfit(np.log2(x[large]), np.log2(y[large]), 1)
        residual = np.log2(y[large]) - (slope * np.log2(x[large]) + intercept)
        spread = np.log2(y[large]) - np.log2(y[large]).mean()
        record_fit(key, "loglog_slope", 2**intercept, slope, 1 - (residual @ residual) / (spread @ spread))
        if reference:
            scale = np.exp(np.mean(np.log(y[large] / SHAPES[reference](x[large]))))
            axis.plot(
                x[large], scale * SHAPES[reference](x[large]), reference_style, color="#1f1f1d", linewidth=1.1,
                label=reference_label, zorder=4,
            )
    axis.set_xscale("log", base=2)
    axis.set_yscale("log")
    axis.set_xticks([2**k for k in range(4, 15, 2)])
    axis.set_ylim(top=300)
    axis.set_xlabel("Tamanho da janela, n")
    axis.set_ylabel("Tempo por transformada (s)")
    legend_inside(axis, ["DFT ingênua", "FFT radix-2", "FFT NumPy", "referência n²", "referência n log n"], 2)
    save(figure, "fig_fft.png")


def plot_extraction() -> None:
    rows = read("extraction_summary.csv")
    x = column(rows, "frames")
    figure, axis = plt.subplots(figsize=FIGURE_SIZE)
    measured_points(axis, x / 1000, column(rows, "mean_s"), column(rows, "std_s"))
    add_fit(axis, x, column(rows, "mean_s"), "n", "fig_extraction.png", "extração", x_scale=1000)
    axis.set_xlabel("Número de janelas, F (milhares)")
    axis.set_ylabel("Tempo de extração (s)")
    axis.set_xlim(left=0)
    axis.set_ylim(bottom=0)
    axis.set_ylim(top=3.2)
    comma_ticks(axis)
    legend_inside(axis)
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
