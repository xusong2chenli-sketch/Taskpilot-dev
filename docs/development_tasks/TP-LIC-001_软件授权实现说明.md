# TP-LIC-001 软件授权 — 实现与协议说明

日期：2026-12-23 ｜ 版本：0.2.1 候选 ｜ 分支：feature/TP-UI-STD-002-ui004-redesign（本地，未提交）

## 1. 真实边界（必读）

- **授权服务器尚未部署**。签发由本地模拟签发器完成
  （`taskpilot/services/license_service.py::mock_issue_activation_code`、
  命令行工具 `tools/license_mock_issue.py`），激活码载荷 `src` 恒为 `mock`。
  UI 与本报告一律标注「模拟签发，非生产授权」。**不得声称生产授权已完成。**
- 未配置校验密钥（环境变量 `TASKPILOT_LICENSE_SECRET` 或
  `TASKPILOT_LICENSE_SECRET_FILE` 指向的本地密钥文件）时，服务退化为
  **占位模式**：不校验、不限制功能、UI 如实显示占位，绝不谎报已授权。
- 密钥绝不硬编码、绝不写入 Git、绝不明文落库；错误消息不泄露密钥与令牌原文。

## 2. 激活码协议（自包含签名令牌）

格式：`TP1-<payload_b64url>.<sig_b64url>`

- `sig = Base64URL( HMAC-SHA256( key, payload_b64url ) )`，
  `key = SHA256("taskpilot.license.keyscope.v1|" + 密钥文本)`（长度归一化派生）。
- payload（JSON，键排序）字段：
  - `v`：令牌版本（=1）；`cid`：激活码指纹（前 9 字节，供吊销/对账，非机密）
  - `dev`：绑定设备指纹（64 位 hex SHA-256）
  - `iss`：签发时间（Asia/Shanghai，`%Y-%m-%dT%H:%M:%S`）
  - `exp`：有效期截止（可为 null=长期）
  - `rb`：服务器复验期限（可为 null=无复验要求）
  - `src`：签发来源（当前恒为 `mock`）；`edition`：版本标识
- 校验失败分类：`activation_code_format_invalid` / `signature_invalid` /
  `device_fingerprint_mismatch` / `license_expired` / `clock_rollback_detected` /
  `offline_grace_exceeded` / `state_corrupted` / `signing_key_missing`。

## 3. 设备指纹（单机绑定）

`taskpilot/services/device_id.py`：
- 主锚点 Windows HKLM `MachineGuid`（重装系统会变化→需重新激活，属预期）；
  非 Windows 用 MAC+平台+架构回退，状态标记 `bind_source=dev_fallback`（弱绑定，UI 如实提示）。
- 只落盘单向加盐哈希（64 位 hex），**不保存/不输出原始敏感串**；UI 仅展示前 8 位。

## 4. 防时间回拨与离线宽限

- 持久化单调水位线（最近校验看到的业务时间，Asia/Shanghai）；当前时间比水位线早超过
  300 秒容忍 → `clock_rollback_detected` 挂起。仅靠改本地时间无法延长有效期：
  `exp/rb` 由签名锁定，回拨反而触发挂起。
- 断网（当前等价：服务器未部署）：超过复验期限 `rb` 后进入 **7 天离线宽限**
  （`OFFLINE_GRACE_DAYS=7`，自上次成功校验 `validated_at` 起算）；宽限内
  `licensed=True, offline_grace=True`；超期挂起，需重新激活续验。
- 状态存 `app_settings.license_state`（JSON）；工作台只读刷新用
  `status(persist=False)` 不回写，避免频繁 IO。

## 5. UI 接入

- 授权页（`license_page.py`）：授权状态/激活码输入/设备绑定（含弱绑定提示）/
  有效期/离线宽限/服务器连接六项均读真实校验结果；占位模式禁用激活并说明原因。
- 侧栏授权卡与顶栏芯片（`main_window._refresh_license_badges`）：占位/未激活/已授权
  （模拟）三态如实；激活/解除后即时联动刷新。
- 工作台系统状态「授权服务」格（`workbench_service._license_state`）：真实三态，
  占位模式显示 `ok=None` 未接入语义，绝不伪造正常。

## 6. 威胁与失败场景

| 场景 | 行为 |
| --- | --- |
| 篡改激活码任意字段 | 验签失败 → `signature_invalid`，拒绝 |
| 换机使用（dev 不符） | `device_fingerprint_mismatch`，拒绝 |
| 重装系统（MachineGuid 变） | 指纹变 → 需重新激活（设计预期） |
| 把本地时间调后 | `exp/rb` 到期即失效，无法靠回拨续命 |
| 把本地时间调回 | 早于水位线 → 挂起 `clock_rollback_detected` |
| 删除本机授权记录 | 等同未激活；令牌仍在手可重新激活（本地存储威胁，生产服务器上线后由服务端 `cid` 台账约束） |
| 多用户/多设备共用一码 | 每码绑一机指纹，异机拒绝 |
| 授权服务器不可用 | 宽限期内有效，超期挂起；服务器未部署期间签发即本地，不受影响 |
| 状态文件损坏 | `state_corrupted` → 提示重新激活，不崩溃 |

## 7. 测试证据（功能测试，全部真实执行）

`tests/test_license_service.py`：**20/20 通过**（`python -m unittest tests.test_license_service`）：
合法激活、长期有效、篡改拒绝、异密钥拒绝、格式非法、设备不符、过期、
宽限内/超宽限、离线校验入口、回拨检测、微小漂移容忍、状态损坏、解除激活、
密钥文件加载、指纹稳定且只落哈希、绑定来源标记、错误消息不泄密。

回归：`test_license_service+test_sync_service+test_task_group_service+test_group_mapping_service`
108/108；`test_workbench_tp_ui003+test_workbench_ui_tp_ui003` 71 项通过；
`test_ui_framework` 全量通过（其中授权页用例已按 TP-LIC-001 新口径更新断言）。
整机 offscreen 冒烟：占位→未激活→已授权→解除 四态联动正常，只读刷新不写库。

## 8. 遗留事项

- 生产授权服务器（签发 API、`cid` 吊销台账、联网续验端点）待后续部署；
  届时仅需替换签发来源与增加服务器通信适配器，令牌校验框架可复用。
- 授权状态当前不强制拦截功能（开发测试模式，符合任务书"不阻塞开发"边界）；
  是否启用"未授权禁止发送"门控由项目负责人在发布阶段决定。

## 9. 修改文件清单

- 新增 `taskpilot/services/device_id.py`、`tools/license_mock_issue.py`、
  `tests/test_license_service.py`
- 重写 `taskpilot/services/license_service.py`（9 行占位 → 完整实现，保留占位语义于未配置密钥场景）
- 更新 `taskpilot/ui/pages/license_page.py`（接入真实状态）、
  `taskpilot/ui/main_window.py`（授权服务实例+徽章联动）、
  `taskpilot/services/workbench_service.py`（授权格真实三态）、
  `tests/test_workbench_tp_ui003.py`、`tests/test_ui_framework.py`（断言按新口径修订）
- 另：恢复被意外截断的 `taskpilot/adapters/sxjob_api_adapter.py` 至 HEAD 完整版
  （修复应用无法启动的 `SxjobReadonlyClient` 导入断裂，非本任务功能改动）
