#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
wxwork_push_sxjob.py — 把 TaskPilot 库中的泗县招聘网(sxjob)职位数据推送到企业微信群机器人。

说明：
- 只读打开 TaskPilot 本地数据库，不写入、不修改任何任务；
- 通过企业微信群机器人 Webhook 发送 markdown 消息（真实发送，群里可见）；
- Webhook 地址等同凭据，只从命令行/环境变量传入，本脚本与配置文件都不要提交 Git。

用法（在项目根目录执行）：
  # 方式一：环境变量（推荐，避免命令历史留痕）
  set WXWORK_WEBHOOK=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=你的key
  python tools\wxwork_push_sxjob.py --count 3

  # 方式二：命令行参数
  python tools\wxwork_push_sxjob.py --webhook "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx" --count 3

  # 只发一条连通性测试文本
  python tools\wxwork_push_sxjob.py --test

可选参数：
  --count N      推送最近同步的 N 条职位（默认 3，上限 20）
  --keyword 词   只推送标题包含该关键词的职位
  --db 路径      数据库位置（默认 C:\Users\小狮子\.taskpilot\taskpilot.db）
  --delay 秒     两条消息之间的间隔（默认 3.2 秒，机器人限频 20 条/分钟，勿调小）
"""
import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.request

DEFAULT_DB = os.path.join(os.path.expanduser("~"), ".taskpilot", "taskpilot.db")
MAX_MD_BYTES = 3800  # 企业微信 markdown 内容上限 4096 字节，留余量


def get_webhook(args):
    url = args.webhook or os.environ.get("WXWORK_WEBHOOK", "")
    if not url.startswith("https://qyapi.weixin.qq.com/cgi-bin/webhook/send"):
        sys.exit("错误：未提供有效的 Webhook 地址。请用 --webhook 参数或环境变量 WXWORK_WEBHOOK 传入"
                 "（在企业微信群设置→群机器人→添加机器人 中复制）。")
    return url


def post(webhook, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        webhook, data=body, method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        out = json.loads(resp.read().decode("utf-8"))
    if out.get("errcode") != 0:
        sys.exit(f"发送被企业微信拒绝：errcode={out.get('errcode')} errmsg={out.get('errmsg')}")
    return out


def truncate(text):
    b = text.encode("utf-8")
    if len(b) <= MAX_MD_BYTES:
        return text
    return b[:MAX_MD_BYTES].decode("utf-8", "ignore") + "\n…（内容过长已截断）"


def fetch_jobs(db_path, count, keyword):
    if not os.path.exists(db_path):
        sys.exit(f"错误：找不到 TaskPilot 数据库：{db_path}")
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = con.cursor()
    sql = ("select external_task_id, title, message from tasks "
           "where source='api' and external_task_id like 'sxjob:%'")
    params = []
    if keyword:
        sql += " and title like ?"
        params.append(f"%{keyword}%")
    sql += " order by id desc limit ?"
    params.append(min(count, 20))
    cur.execute(sql, params)
    rows = cur.fetchall()
    con.close()
    return rows


def main():
    ap = argparse.ArgumentParser(description="推送 sxjob 职位到企业微信群机器人")
    ap.add_argument("--webhook", default="", help="群机器人 Webhook 地址")
    ap.add_argument("--count", type=int, default=3, help="推送条数（默认3，上限20）")
    ap.add_argument("--keyword", default="", help="按职位名称过滤")
    ap.add_argument("--db", default=DEFAULT_DB, help="TaskPilot 数据库路径")
    ap.add_argument("--delay", type=float, default=3.2, help="消息间隔秒（默认3.2）")
    ap.add_argument("--test", action="store_true", help="只发一条测试文本")
    args = ap.parse_args()

    webhook = get_webhook(args)

    if args.test:
        post(webhook, {"msgtype": "markdown",
                       "markdown": {"content": "**TaskPilot 连通性测试**\n<font color=\"info\">此消息由推送脚本发出，收到即表示 Webhook 配置成功。</font>"}})
        print("测试消息已发送，请到企业微信群里确认。")
        return

    rows = fetch_jobs(args.db, args.count, args.keyword)
    if not rows:
        sys.exit("没有找到可推送的 sxjob 职位数据（请先在 TaskPilot「平台同步」页执行同步）。")

    print(f"将推送 {len(rows)} 条职位…")
    ok = 0
    for i, (ext_id, title, message) in enumerate(rows):
        content = truncate(message or f"【职位招聘】\n{title}")
        post(webhook, {"msgtype": "markdown", "markdown": {"content": content}})
        ok += 1
        print(f"[{ok}/{len(rows)}] 已发送：{title}（{ext_id}）")
        if i < len(rows) - 1:
            time.sleep(args.delay)
    print(f"完成：成功 {ok} 条。请打开企业微信群「测试群1/测试群2」核对。")


if __name__ == "__main__":
    main()
