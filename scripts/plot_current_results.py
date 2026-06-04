from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
FIG_DIR = ROOT / "docs" / "figures"


CHUNK_2X2 = {
    "Foundry + hybrid": {
        "file_precision": 0.513889,
        "line_precision": 0.112217,
        "file_coverage": 0.888889,
        "line_coverage": 0.863036,
        "auc_line": 0.749634,
        "redundancy_line": 0.676264,
    },
    "Foundry + graph": {
        "file_precision": 0.475000,
        "line_precision": 0.105202,
        "file_coverage": 0.888889,
        "line_coverage": 0.607717,
        "auc_line": 0.457425,
        "redundancy_line": 0.290423,
    },
    "Claude Code + hybrid": {
        "file_precision": 0.463636,
        "line_precision": 0.081610,
        "file_coverage": 0.944444,
        "line_coverage": 0.863036,
        "auc_line": 0.726173,
        "redundancy_line": 0.084227,
    },
    "Claude Code + graph": {
        "file_precision": 0.443182,
        "line_precision": 0.148359,
        "file_coverage": 0.888889,
        "line_coverage": 0.863036,
        "auc_line": 0.598086,
        "redundancy_line": 0.144614,
    },
}


BACKEND_READY = {
    "Flask": {
        "no_retrieval": {
            "resolved": 1,
            "turns": 6,
            "input_tokens": 45620,
            "file_f1": 0.666667,
            "line_f1": 0.061417,
        },
        "hybrid_flat": {
            "resolved": 1,
            "turns": 4,
            "input_tokens": 21728,
            "file_f1": 1.000000,
            "line_f1": 0.143911,
        },
        "graph_pack": {
            "resolved": 1,
            "turns": 4,
            "input_tokens": 26222,
            "file_f1": 0.500000,
            "line_f1": 0.131757,
        },
    },
    "Seaborn": {
        "no_retrieval": {
            "resolved": 0,
            "turns": 20,
            "input_tokens": 522330,
            "file_f1": 0.363636,
            "line_f1": 0.090000,
        },
        "hybrid_flat": {
            "resolved": 0,
            "turns": 20,
            "input_tokens": 448911,
            "file_f1": 0.285714,
            "line_f1": 0.088275,
        },
        "graph_pack": {
            "resolved": 0,
            "turns": 20,
            "input_tokens": 466169,
            "file_f1": 0.666667,
            "line_f1": 0.136669,
        },
    },
}


PALETTE = {
    "Foundry + hybrid": "#2F6DB3",
    "Foundry + graph": "#C75B39",
    "Claude Code + hybrid": "#3A9D5D",
    "Claude Code + graph": "#8A4FB3",
    "no_retrieval": "#7A8794",
    "hybrid_flat": "#2F6DB3",
    "graph_pack": "#C75B39",
}


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    plot_chunk_2x2()
    plot_backend_quality()
    plot_backend_efficiency()


def plot_chunk_2x2() -> None:
    labels = list(CHUNK_2X2.keys())
    precision_metrics = ["file_precision", "line_precision"]
    coverage_metrics = ["file_coverage", "line_coverage", "auc_line", "redundancy_line"]
    fig, axes = plt.subplots(1, 2, figsize=(15, 6))

    x = np.arange(len(labels))
    width = 0.34
    for idx, metric in enumerate(precision_metrics):
        offsets = x + (idx - 0.5) * width
        values = [CHUNK_2X2[label][metric] for label in labels]
        axes[0].bar(offsets, values, width=width, label=metric.replace("_", " ").title())
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(labels, rotation=20, ha="right")
    axes[0].set_ylim(0, 1.05)
    axes[0].set_ylabel("Score")
    axes[0].set_title("Chunk-0 Precision Metrics")
    axes[0].legend(frameon=False)

    metric_x = np.arange(len(coverage_metrics))
    width2 = 0.18
    for idx, label in enumerate(labels):
        offsets = metric_x + (idx - 1.5) * width2
        values = [CHUNK_2X2[label][metric] for metric in coverage_metrics]
        axes[1].bar(offsets, values, width=width2, label=label, color=PALETTE[label])
    axes[1].set_xticks(metric_x)
    axes[1].set_xticklabels(
        ["File Cov", "Line Cov", "AUC Line", "Redundancy"],
        rotation=0,
    )
    axes[1].set_ylim(0, 1.05)
    axes[1].set_ylabel("Score")
    axes[1].set_title("Chunk-0 Coverage / Process Metrics")
    axes[1].legend(frameon=False, fontsize=9)

    fig.suptitle("RepoGraphPack Chunk-0 2x2 Comparison", fontsize=14, y=1.02)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "chunk000_2x2_metrics.png", dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_backend_quality() -> None:
    tasks = list(BACKEND_READY.keys())
    conditions = ["no_retrieval", "hybrid_flat", "graph_pack"]
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))

    for ax, metric, title in [
        (axes[0], "file_f1", "Backend-Ready File F1"),
        (axes[1], "line_f1", "Backend-Ready Line F1"),
    ]:
        x = np.arange(len(tasks))
        width = 0.22
        for idx, condition in enumerate(conditions):
            offsets = x + (idx - 1) * width
            values = [BACKEND_READY[task][condition][metric] for task in tasks]
            ax.bar(offsets, values, width=width, label=condition, color=PALETTE[condition])
        ax.set_xticks(x)
        ax.set_xticklabels(tasks)
        ax.set_ylim(0, 1.05 if metric == "file_f1" else 0.2)
        ax.set_ylabel("Score")
        ax.set_title(title)
        ax.legend(frameon=False)

    fig.suptitle("Backend-Ready Subset Retrieval Quality", fontsize=14, y=1.02)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "backend_ready_quality.png", dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_backend_efficiency() -> None:
    tasks = list(BACKEND_READY.keys())
    conditions = ["no_retrieval", "hybrid_flat", "graph_pack"]
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))

    for ax, metric, title, scale in [
        (axes[0], "input_tokens", "Backend-Ready Input Tokens", 1),
        (axes[1], "turns", "Backend-Ready Turns", 1),
    ]:
        x = np.arange(len(tasks))
        width = 0.22
        for idx, condition in enumerate(conditions):
            offsets = x + (idx - 1) * width
            values = [BACKEND_READY[task][condition][metric] / scale for task in tasks]
            ax.bar(offsets, values, width=width, label=condition, color=PALETTE[condition])
        ax.set_xticks(x)
        ax.set_xticklabels(tasks)
        ax.set_ylabel("Count")
        ax.set_title(title)
        ax.legend(frameon=False)

    fig.suptitle("Backend-Ready Subset Efficiency", fontsize=14, y=1.02)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "backend_ready_efficiency.png", dpi=220, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
