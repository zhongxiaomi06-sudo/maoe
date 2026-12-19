"""CLI for the offline ledger benchmark, included in the installed package."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import click

from maoe.benchmarks.fixture import CASES
from maoe.benchmarks.runner import PROFILES, STRATEGIES, run_suite

__all__ = ["benchmark"]


def markdown(report: dict) -> str:
    lines = [
        "# MAOE 本地调度评测",
        "",
        f"MAOE {report['maoe']} · Python {report['python']} · {report['started_utc']}",
        "",
        "全部模型均为确定性替身，无外部调用。耗时是引擎运行实测墙时，包含合成等待。"
        "Token 和积分由字节数及模拟费率计算，不能推断实际模型质量、延迟或费用。",
        "",
        "每次重复都计入分母。验收要求全图成功且最终对账 JSON 精确匹配独立答案。"
        "复核列统计未通过次数和总复核次数。重试、升级、用量与积分为全组累计值。",
        "",
        "| 配置 | 调度 | 样本 | 完成 | 验收 | 复核失败/总数 | 重试 | 升级 | "
        "平均 ms | 中位 ms | 模拟 Token | 模拟积分 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in report["summary"]:
        lines.append(
            "| {profile} | {strategy} | {trials} | {completed} | {accepted} | "
            "{review_failures}/{review_calls} | {retries} | {escalations} | "
            "{mean_ms:.3f} | {median_ms:.3f} | {synthetic_tokens} | {simulated_credits} |".format(
                **row
            )
        )
    lines.extend(["", "见 [配置与金标准](report.json) 和 [逐次运行及调用记录](runs.jsonl)。", ""])
    return "\n".join(lines)


@click.command()
@click.option(
    "-p", "--profile", type=click.Choice([*PROFILES, "all"]), default="default", show_default=True
)
@click.option(
    "--strategy", type=click.Choice([*STRATEGIES, "all"]), default="ready", show_default=True
)
@click.option("-t", "--task", type=click.Choice(list(CASES)), help="Omit for all cases.")
@click.option("--repeat", type=click.IntRange(1, 100), default=1, show_default=True)
@click.option(
    "-o",
    "--output",
    type=click.Path(file_okay=False, path_type=Path),
    default="benchmarks/results",
    show_default=True,
)
@click.option("-v", "--verbose", is_flag=True, help="Print trial progress to stderr.")
@click.option("--json", "json_output", is_flag=True, help="Print the report as JSON.")
def benchmark(
    profile: str,
    strategy: str,
    task: str | None,
    repeat: int,
    output: Path,
    verbose: bool,
    json_output: bool,
) -> None:
    """Compare real engine runs on a synthetic ledger with a deterministic model double."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = output / f"benchmark-{stamp}-{uuid4().hex[:8]}"
    path.mkdir(parents=True)
    report = asyncio.run(
        run_suite(
            path,
            list(PROFILES) if profile == "all" else [profile],
            list(STRATEGIES) if strategy == "all" else [strategy],
            [task] if task else list(CASES),
            repeat,
            verbose,
        )
    )
    text = json.dumps(report, indent=2, allow_nan=False, ensure_ascii=False)
    human = markdown(report)
    (path / "report.json").write_text(text + "\n", encoding="utf-8")
    (path / "report.md").write_text(human, encoding="utf-8")
    click.echo(
        json.dumps({"directory": str(path), **report}) if json_output else f"{path}\n{human}"
    )
    if not all(row["usage_reconciled"] for row in report["summary"]):
        raise click.ClickException("Usage evidence incomplete. See runs.jsonl.")
