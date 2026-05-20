"""
批量拉取过去两年的上交所大宗交易数据。

策略：按月分批拉取，每月单独保存，最后合并为总文件。
- 避免单次请求数据量过大导致接口超时
- 每月文件独立保存，即使中途中断也不丢失已拉取的数据
- 支持断点续拉：跳过已存在的月度文件
"""

import os
import sys
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from sse_dzjy_crawler import fetch_all

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)

DATA_DIR = Path(__file__).parent / "sse_data"


def month_ranges(start: str, end: str) -> list[tuple[str, str]]:
    """将日期区间拆分为按月的子区间列表。"""
    s = datetime.strptime(start, "%Y-%m-%d")
    e = datetime.strptime(end, "%Y-%m-%d")
    ranges = []

    cur = s
    while cur <= e:
        month_end_day = (cur.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        chunk_end = min(month_end_day, e)
        ranges.append((cur.strftime("%Y-%m-%d"), chunk_end.strftime("%Y-%m-%d")))
        cur = (chunk_end + timedelta(days=1))

    return ranges


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = "2024-01-01"

    log.info("=" * 60)
    log.info("拉取范围: %s ~ %s", start_date, end_date)
    log.info("数据保存目录: %s", DATA_DIR.resolve())
    log.info("=" * 60)

    ranges = month_ranges(start_date, end_date)
    log.info("共 %d 个月度批次需要拉取", len(ranges))

    total_rows = 0
    failed_months = []

    for i, (ms, me) in enumerate(ranges, 1):
        month_label = ms[:7]
        month_file = DATA_DIR / f"sse_dzjy_{month_label}.csv"

        if month_file.exists() and month_file.stat().st_size > 100:
            existing = pd.read_csv(month_file)
            n = len(existing)
            total_rows += n
            log.info(
                "[%d/%d] %s 已存在 (%d 条)，跳过",
                i, len(ranges), month_label, n,
            )
            continue

        log.info("[%d/%d] 正在拉取 %s (%s ~ %s) ...", i, len(ranges), month_label, ms, me)

        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                df = fetch_all(
                    start_date=ms,
                    end_date=me,
                    page_size=100,
                    delay=0.6,
                )
                break
            except Exception as exc:
                log.warning(
                    "  第 %d 次尝试失败: %s", attempt, exc,
                )
                if attempt < max_retries:
                    wait = attempt * 5
                    log.info("  等待 %d 秒后重试 ...", wait)
                    time.sleep(wait)
                else:
                    log.error("  %s 拉取失败，已达最大重试次数", month_label)
                    failed_months.append(month_label)
                    df = pd.DataFrame()

        if df.empty:
            log.info("[%d/%d] %s 无数据", i, len(ranges), month_label)
            empty = pd.DataFrame(columns=[
                "交易日期", "证券简称", "证券代码", "成交价(元)",
                "成交金额(万元)", "成交量", "买入营业部", "卖出营业部", "是否为专场",
            ])
            empty.to_csv(month_file, index=False, encoding="utf-8-sig")
            continue

        df.to_csv(month_file, index=False, encoding="utf-8-sig")
        total_rows += len(df)
        log.info(
            "[%d/%d] %s 完成: %d 条, 累计 %d 条",
            i, len(ranges), month_label, len(df), total_rows,
        )

        time.sleep(1)

    log.info("=" * 60)
    log.info("所有月度批次拉取完成，正在合并 ...")

    all_dfs = []
    csv_files = sorted(DATA_DIR.glob("sse_dzjy_????-??.csv"))
    for f in csv_files:
        df = pd.read_csv(f, dtype=str)
        if not df.empty:
            all_dfs.append(df)

    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        actual_start = combined["交易日期"].min().replace("-", "")
        actual_end = combined["交易日期"].max().replace("-", "")
        final_file = DATA_DIR / f"sse_dzjy_{actual_start}_{actual_end}.csv"
        combined.to_csv(final_file, index=False, encoding="utf-8-sig")
        log.info("合并完成: 共 %d 条记录", len(combined))
        log.info("总文件: %s", final_file.resolve())
    else:
        log.warning("未获取到任何数据。")

    log.info("月度文件保存在: %s/sse_dzjy_YYYY-MM.csv", DATA_DIR.resolve())

    if failed_months:
        log.warning("以下月份拉取失败，可重新运行脚本自动续拉: %s", ", ".join(failed_months))

    log.info("=" * 60)
    log.info("完成!")


if __name__ == "__main__":
    main()
