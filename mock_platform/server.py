"""模拟平台 HTTP 服务（TP-API-001，模拟专用）。

**本服务是 TaskPilot 本地模拟平台，不是真实业务平台（hnwb.net 等）。**
全部接口路径/字段/鉴权为 TaskPilot 自定义模拟约定；真实平台接口必须等
正式 OpenAPI 文档确定后在 real_api_adapter 中适配，不得把本服务接口
当作真实接口宣称。

接口清单（模拟专用）：
- GET  /health                          健康检查（无需鉴权）
- GET  /api/v1/tasks                    任务列表（分页 page/page_size；增量 updated_since）
- GET  /api/v1/tasks/{external_task_id} 任务详情
- POST /api/v1/tasks                    新增任务（重复 ID → 409）
- PUT  /api/v1/tasks/{external_task_id} 修改任务内容/时间/状态（updated_at 推进）
- POST /api/v1/tasks/{id}/pause|resume|stop|cancel  状态操作
- DELETE /api/v1/tasks/{id}             软删除（模拟专用；真实删除语义待文档）
- POST /api/v1/admin/fault              故障注入（模拟专用异常测试）
- POST /api/v1/admin/reset              重置 fixtures（模拟专用）

鉴权：X-API-Key 请求头精确匹配（/health 除外）。
统一错误响应：{"error": {"code", "message"}}；message 不含 Key。
时间：ISO8601 带 +08:00。仅标准库实现，可独立运行。
"""
import json
import logging
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from .auth import ApiKeyAuth, generate_demo_key
from .task_service import MockTaskService, FAULT_TYPES

logger = logging.getLogger("mock_platform")

TASK_PATH = re.compile(r"^/api/v1/tasks/([^/]+)$")
ACTION_PATH = re.compile(r"^/api/v1/tasks/([^/]+)/(pause|resume|stop|cancel)$")
ACTION_STATUS = {"pause": "paused", "resume": "pending", "stop": "stopped", "cancel": "cancelled"}


def make_handler(service: MockTaskService, auth: ApiKeyAuth):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "TaskPilotMockPlatform/0.1.8"

        # ---- 基础工具 ----
        def log_message(self, fmt, *args):
            # 访问日志只记方法与路径，绝不记请求头（含 Key）
            logger.info("%s %s", self.command, self.path.split("?")[0])

        def _send(self, status: int, body: bytes, content_type="application/json; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload):
            self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

        def _error(self, status: int, code: str, message: str):
            self._json(status, {"error": {"code": code, "message": message}})

        def _read_body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("请求体必须是 JSON 对象")
            return data

        def _authed(self) -> bool:
            if auth.check(self.headers.get(ApiKeyAuth.HEADER)):
                return True
            self._error(401, "unauthorized", "API Key 缺失或错误")
            return False

        def _check_faults(self) -> bool:
            """故障注入优先于业务处理。返回 True 表示已响应（含挂起）。"""
            f = service.faults
            for name in ("unauthorized", "forbidden", "not_found", "rate_limited",
                         "server_error", "unavailable"):
                if f.consume(name):
                    status, code, msg = FAULT_TYPES[name]
                    self._error(status, code, msg)
                    return True
            if f.consume("timeout"):
                # 模拟网络超时：挂起不响应，客户端超时后放弃（连接最终关闭）
                time.sleep(f.hang_seconds)
                self.close_connection = True
                return True
            if f.consume("bad_json"):
                # 完整发送非法 JSON 后关闭连接（客户端解析失败→FORMAT 错误）
                self._send(200, b'{"tasks": [broken json,,,', "application/json; charset=utf-8")
                self.close_connection = True
                return True
            return False

        # ---- 路由 ----
        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/health":
                self._json(200, {"status": "ok", "service": "taskpilot-mock-platform",
                                 "simulated": True,
                                 "note": "TaskPilot 本地模拟平台，不是真实业务平台"})
                return
            if not self._authed():
                return
            if self._check_faults():
                return
            if path == "/api/v1/tasks":
                qs = parse_qs(parsed.query)
                try:
                    page = int(qs.get("page", ["1"])[0])
                    page_size = int(qs.get("page_size", ["10"])[0])
                except ValueError:
                    self._error(400, "bad_request", "page/page_size 必须是整数")
                    return
                if page < 1 or not (1 <= page_size <= 100):
                    self._error(400, "bad_request", "page>=1 且 1<=page_size<=100")
                    return
                updated_since = qs.get("updated_since", [None])[0]
                try:
                    result = service.list_tasks(page=page, page_size=page_size,
                                                updated_since=updated_since)
                except ValueError as e:
                    self._error(400, "bad_request", f"updated_since 非法：{e}")
                    return
                self._json(200, result)
                return
            m = TASK_PATH.match(path)
            if m:
                task = service.get_task(m.group(1))
                if task is None:
                    self._error(404, "not_found", "任务不存在")
                else:
                    self._json(200, {"task": task})
                return
            self._error(404, "not_found", "接口不存在（模拟平台）")

        def do_POST(self):
            parsed = urlparse(self.path)
            path = parsed.path
            if not self._authed():
                return
            if self._check_faults():
                return
            if path == "/api/v1/admin/fault":
                try:
                    body = self._read_body()
                except (ValueError, json.JSONDecodeError) as e:
                    self._error(400, "bad_request", f"请求体非法：{e}")
                    return
                fault_type = str(body.get("type", ""))
                times = body.get("times", 1)
                try:
                    service.faults.arm(fault_type, times=times,
                                       hang_seconds=body.get("hang_seconds"))
                except (ValueError, TypeError) as e:
                    self._error(400, "bad_request", str(e))
                    return
                self._json(200, {"armed": fault_type, "times": int(times),
                                 "note": "模拟专用故障注入，非真实平台能力"})
                return
            if path == "/api/v1/admin/reset":
                count = service.reset()
                self._json(200, {"reset": True, "loaded": count,
                                 "note": "模拟专用：重置为 fixtures 初始数据"})
                return
            if path == "/api/v1/tasks":
                try:
                    body = self._read_body()
                    task = service.create_task(body)
                except KeyError:
                    self._error(409, "duplicate", "外部任务 ID 已存在")
                    return
                except (ValueError, json.JSONDecodeError) as e:
                    self._error(400, "bad_request", str(e))
                    return
                self._json(201, {"task": task})
                return
            m = ACTION_PATH.match(path)
            if m:
                ext, action = m.group(1), m.group(2)
                try:
                    task = service.set_status(ext, ACTION_STATUS[action])
                except ValueError as e:
                    self._error(400, "bad_request", str(e))
                    return
                if task is None:
                    self._error(404, "not_found", "任务不存在")
                else:
                    self._json(200, {"task": task})
                return
            self._error(404, "not_found", "接口不存在（模拟平台）")

        def do_PUT(self):
            if not self._authed():
                return
            if self._check_faults():
                return
            m = TASK_PATH.match(urlparse(self.path).path)
            if not m:
                self._error(404, "not_found", "接口不存在（模拟平台）")
                return
            try:
                body = self._read_body()
                task = service.update_task(m.group(1), body)
            except (ValueError, json.JSONDecodeError) as e:
                self._error(400, "bad_request", str(e))
                return
            if task is None:
                self._error(404, "not_found", "任务不存在")
            else:
                self._json(200, {"task": task})

        def do_DELETE(self):
            if not self._authed():
                return
            if self._check_faults():
                return
            m = TASK_PATH.match(urlparse(self.path).path)
            if not m:
                self._error(404, "not_found", "接口不存在（模拟平台）")
                return
            if service.delete_task(m.group(1)):
                self._json(200, {"deleted": True,
                                 "note": "模拟专用软删除；真实平台删除语义待文档确定"})
            else:
                self._error(404, "not_found", "任务不存在")

    return Handler


class MockPlatformServer:
    """可独立运行的模拟平台服务封装（测试与命令行共用）。"""

    def __init__(self, host="127.0.0.1", port=0, api_key=None, db_path=":memory:",
                 load_fixtures=True):
        self.api_key = api_key or generate_demo_key()
        self.service = MockTaskService(db_path=db_path)
        if load_fixtures:
            self.service.load_fixtures()
        self._auth = ApiKeyAuth(self.api_key)
        self.httpd = ThreadingHTTPServer((host, port), make_handler(self.service, self._auth))
        self.httpd.daemon_threads = True
        self.host, self.port = self.httpd.server_address[:2]
        self._thread = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start_background(self):
        """后台线程启动（测试用）；命令行用 serve_forever。"""
        self._thread = threading.Thread(target=self.httpd.serve_forever,
                                        name="mock-platform", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self.service.close()


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(
        description="TaskPilot 本地模拟外部平台（模拟专用，不是真实业务平台）")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default="mock_platform_data.sqlite3",
                        help="模拟平台独立 SQLite 文件（与 TaskPilot 数据库分离）")
    parser.add_argument("--key", default=None,
                        help="演示 API Key（虚构值；缺省随机生成并打印，勿用真实凭据）")
    parser.add_argument("--no-fixtures", action="store_true",
                        help="不载入示例任务（使用已有数据库内容）")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    server = MockPlatformServer(host=args.host, port=args.port, api_key=args.key,
                                db_path=args.db, load_fixtures=not args.no_fixtures)
    print("=" * 60)
    print("TaskPilot 本地模拟平台已启动（模拟专用，不是真实业务平台）")
    print(f"基础地址：{server.base_url}")
    print(f"演示 API Key：{server.api_key}")
    print("（Key 为虚构演示值；请在 TaskPilot 同步页配置该地址与 Key）")
    print("=" * 60)
    try:
        server.httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())