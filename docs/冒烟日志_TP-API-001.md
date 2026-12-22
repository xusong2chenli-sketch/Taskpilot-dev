# TP-API-001 windows 真实平台冒烟原始日志

命令（cwd=仓库根，Python 3.14.6，QT_QPA_PLATFORM=windows，PYTHONPATH=仓库根）：

```
python -X utf8 tp_api001_shots.py docs/ui_screenshots_0.1.8
```

脚本流程：独立启动模拟平台 HTTP 服务（随机端口，内存库）→ TaskPilot 保存模拟 API 配置 → MainWindow 自动装配 HttpMockApiAdapter → 真实 HTTP 手动同步（26 条获取/21 条入库）→ 10 页截图 → HTTP 暂停 MOCK-API-001 后再同步（paused 落库）→ 注入 500 故障（错误提示可见、本地 21 条任务保留）→ 连接测试文案校验（不含 Key）→ 最大化/还原/缩放/安全关闭。截图输出目录本次为临时目录（交付截图为首次运行产物，docs/ui_screenshots_0.1.8/）。

原始输出（未删改）：

```
mock platform up: http://127.0.0.1:64803
http manual sync done: 21 tasks
http status change synced: MOCK-API-001 -> paused
同步失败：kind=server reason=HTTP 500：服务内部错误（模拟故障注入）
fault injection shown; tasks preserved: 21
test_mock_connection ok (wording checked)
resize smoke: 1280 -> 1060
close done hidden=True
SMOKE_OK pages=13
  01_工作台.png 1600x1000 175034B
  02_任务管理.png 1600x1000 172500B
  03_发送计划.png 1600x1000 151010B
  04_群配置管理.png 1600x1000 130789B
  05_平台数据同步_HTTP模拟.png 1600x1000 156391B
  06_发送记录.png 1600x1000 74902B
  07_人工核验.png 1600x1000 88254B
  08_节点设置.png 1600x1000 118357B
  09_软件授权.png 1600x1000 95922B
  10_系统设置.png 1600x1000 109506B
  12_任务管理_外部暂停已同步.png 1600x1000 171890B
  13_同步页_故障注入500错误提示.png 1600x1000 153072B
  11_最大化_工作台.png 1920x1001 176071B
http-sync/status-change/fault/maximize/restore/resize/close: OK

```
