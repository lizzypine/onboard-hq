"""Standalone plotting artifact; no prompts, credentials, models or export calls."""

import io
import os
import tempfile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from evals.report import ComparisonReport


def comparison_chart(report: "ComparisonReport") -> bytes:
    os.environ.setdefault(
        "MPLCONFIGDIR", os.path.join(tempfile.gettempdir(), "onboard-eval-matplotlib")
    )
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axis = plt.subplots(figsize=(8, 4.5))
    figure.subplots_adjust(left=0.12, right=0.98, bottom=0.22, top=0.88)
    try:
        labels = ["Deterministic", "LLM judge", "Combined"]
        colors = {"baseline": "#2f6b4f", "variant": "#be8940"}
        for offset, (variant, summary) in enumerate(report.variants.items()):
            numerators = [
                summary.deterministic_passed,
                summary.judge_passed,
                summary.passed,
            ]
            denominators = [
                summary.deterministic_graded,
                summary.judge_graded,
                summary.passed + summary.failed,
            ]
            positions = [index + (offset - 0.5) * 0.36 for index in range(3)]
            bars = axis.bar(
                positions,
                [
                    100 * value / total if total else 0
                    for value, total in zip(numerators, denominators, strict=True)
                ],
                width=0.34,
                label=variant.title(),
                color=colors[variant],
            )
            axis.bar_label(
                bars,
                labels=[
                    f"{value}/{total}" if total else "N/A"
                    for value, total in zip(numerators, denominators, strict=True)
                ],
                padding=3,
            )
        axis.set_xticks(range(3), labels)
        axis.set_ylim(0, 115)
        axis.set_ylabel("Pass rate among graded responses (%)")
        axis.set_title("Extraction evaluation: baseline vs prompt variant")
        axis.legend(loc="upper center", ncols=2)
        axis.spines[["top", "right"]].set_visible(False)
        figure.text(
            0.01,
            0.01,
            "One response per case/run. Labels show passed/graded; execution failures remain separate.",
            fontsize=8,
        )
        output = io.BytesIO()
        figure.savefig(output, format="svg", metadata={"Date": None})
        return output.getvalue()
    finally:
        plt.close(figure)
