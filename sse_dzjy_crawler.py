"""
上海证券交易所 - 大宗交易数据爬取工具

数据来源: https://www.sse.com.cn/disclosure/diclosure/block/deal/dzjyxx/
底层接口: https://query.sse.com.cn/commonQuery.do (JSONP)
"""

import re
import json
import time
import logging
import argparse
from datetime import datetime, timedelta

import requests
import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)

BASE_URL = "https://query.sse.com.cn/commonQuery.do"
REFERER = "https://www.sse.com.cn/disclosure/diclosure/block/deal/dzjyxx/"

HEADERS = {
    "Referer": REFERER,
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

FIELD_MAP = {
    "tradedate": "交易日期",
    "abbrname": "证券简称",
    "stockid": "证券代码",
    "tradeprice": "成交价(元)",
    "tradeamount": "成交金额(万元)",
    "tradeqty": "成交量",
    "branchbuy": "买入营业部",
    "branchsell": "卖出营业部",
    "ifZc": "是否为专场",
}

DESIRED_COLUMNS = [
    "交易日期", "证券简称", "证券代码", "成交价(元)",
    "成交金额(万元)", "成交量", "买入营业部", "卖出营业部", "是否为专场",
]

JSONP_RE = re.compile(r"jsonpCallback\d+\((.+)\)", re.DOTALL)


def _parse_jsonp(text: str) -> dict:
    """从 JSONP 响应中提取 JSON 数据。"""
    m = JSONP_RE.search(text)
    if not m:
        raise ValueError(f"无法解析 JSONP 响应: {text[:200]}")
    return json.loads(m.group(1))


def fetch_page(
    page_no: int = 1,
    page_size: int = 25,
    stock_id: str = "",
    start_date: str = "",
    end_date: str = "",
    sql_id: str = "COMMON_SSE_XXPL_JYXXPL_DZJYXX_L_1",
) -> dict:
    """拉取单页大宗交易数据。"""
    ts = int(time.time() * 1000)
    params = {
        "jsonCallBack": f"jsonpCallback{ts}",
        "isPagination": "true",
        "pageHelp.pageSize": str(page_size),
        "pageHelp.pageNo": str(page_no),
        "pageHelp.beginPage": str(page_no),
        "pageHelp.cacheSize": "1",
        "pageHelp.endPage": str(page_no),
        "sqlId": sql_id,
        "stockId": stock_id,
        "startDate": start_date,
        "endDate": end_date,
        "_": str(ts),
    }

    resp = requests.get(BASE_URL, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    return _parse_jsonp(resp.text)


def fetch_all(
    stock_id: str = "",
    start_date: str = "",
    end_date: str = "",
    page_size: int = 100,
    delay: float = 0.5,
) -> pd.DataFrame:
    """
    自动翻页拉取全部大宗交易数据。

    Args:
        stock_id:   证券代码 (如 "603986")，留空为全部
        start_date: 开始日期 YYYY-MM-DD
        end_date:   结束日期 YYYY-MM-DD
        page_size:  每页条数 (25/50/100)
        delay:      请求间隔秒数，避免触发限流
    """
    all_rows = []
    page_no = 1

    while True:
        log.info("正在拉取第 %d 页 ...", page_no)
        data = fetch_page(
            page_no=page_no,
            page_size=page_size,
            stock_id=stock_id,
            start_date=start_date,
            end_date=end_date,
        )

        page_help = data.get("pageHelp") or data.get("result") or {}
        rows = []

        if isinstance(page_help, dict):
            rows = page_help.get("data", [])
            total = int(page_help.get("total", 0))
            page_count = int(page_help.get("pageCount", 0))
        elif isinstance(page_help, list):
            rows = page_help
            total = len(rows)
            page_count = 1
        else:
            rows = data.get("result", [])
            total = len(rows)
            page_count = 1

        if not rows:
            log.info("第 %d 页无数据，停止翻页。", page_no)
            break

        all_rows.extend(rows)
        log.info(
            "第 %d/%d 页, 本页 %d 条, 累计 %d/%d 条",
            page_no, page_count, len(rows), len(all_rows), total,
        )

        if page_no >= page_count:
            break

        page_no += 1
        time.sleep(delay)

    if not all_rows:
        log.warning("未获取到任何数据。")
        return pd.DataFrame()

    df = pd.DataFrame(all_rows)
    df = _rename_columns(df)
    return df


def _rename_columns(df: pd.DataFrame) -> pd.DataFrame:
    """根据字段映射重命名列，只保留目标字段。"""
    rename_map = {k: v for k, v in FIELD_MAP.items() if k in df.columns}
    df = df.rename(columns=rename_map)

    cols = [c for c in DESIRED_COLUMNS if c in df.columns]
    return df[cols]


def main():
    parser = argparse.ArgumentParser(description="上交所大宗交易数据爬取工具")
    parser.add_argument("--stock", default="", help="证券代码, 如 603986")
    parser.add_argument(
        "--start",
        default="",
        help="开始日期 YYYY-MM-DD (默认: 近30天)",
    )
    parser.add_argument(
        "--end",
        default="",
        help="结束日期 YYYY-MM-DD (默认: 今天)",
    )
    parser.add_argument("--page-size", type=int, default=100, help="每页条数")
    parser.add_argument("--delay", type=float, default=0.5, help="请求间隔(秒)")
    parser.add_argument(
        "--output", "-o", default="", help="输出文件名 (支持 .csv / .xlsx)"
    )
    args = parser.parse_args()

    start_date = args.start
    end_date = args.end
    if not start_date and not end_date:
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
        log.info("未指定日期范围，默认拉取近30天: %s ~ %s", start_date, end_date)

    df = fetch_all(
        stock_id=args.stock,
        start_date=start_date,
        end_date=end_date,
        page_size=args.page_size,
        delay=args.delay,
    )

    if df.empty:
        log.warning("没有获取到数据。")
        return

    log.info("共获取 %d 条记录", len(df))
    print("\n" + df.to_string(index=False, max_rows=20))

    output = args.output
    if not output:
        output = f"dzjy_{start_date}_{end_date}.csv"

    if output.endswith(".xlsx"):
        df.to_excel(output, index=False, engine="openpyxl")
    else:
        df.to_csv(output, index=False, encoding="utf-8-sig")

    log.info("数据已保存至: %s", output)


if __name__ == "__main__":
    main()
