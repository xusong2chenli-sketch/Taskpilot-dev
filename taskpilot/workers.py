"""后台执行机制（0.1.2 新增）：基于 PySide6 QThread + worker moveToThread。

设计要点：
- 调度与同步各有一个常驻工作线程；GUI 线程的 QTimer 只负责发出触发信号，
  跨线程自动使用队列连接（queued connection），耗时操作不阻塞主界面；
- worker 的执行结果通过 Signal 回传 GUI 线程（同样为队列连接），UI 更新只发生在 GUI 线程；
- worker 内 busy 标志 + 工作线程事件循环串行执行，双重防止同步/调度重叠；
  调度器自身另有 _running 防重入守卫；
- 退出时（0.1.3 完善）：先停 QTimer 并断开触发信号 → 队列调用 worker.request_stop
  置停止标志（排队中的触发不再启动新任务）→ thread.quit() + wait() 限时等待收尾；
  超时不 terminate、不销毁线程，由 closeEvent 保持窗口并定时重试收尾；
- 数据库层每次操作独立连接（database.transaction），天然支持跨线程访问。

验证说明：PySide6 线程行为在 QT_QPA_PLATFORM=offscreen 环境测试（tests/test_gui.py），
offscreen 不等同真实桌面交互；服务层并发安全另由 threading 并发测试覆盖（见测试报告）。
"""
import logging

from PySide6.QtCore import QObject, QThread, Signal, Slot, QMetaObject, Qt

logger = logging.getLogger(__name__)


class SchedulerWorker(QObject):
    """在后台线程执行一轮调度扫描。信号均在 worker 线程发出、队列投递到接收方线程。"""
    finished = Signal(list)   # 本轮 outcomes 列表
    failed = Signal(str)      # 异常信息
    skipped = Signal()        # 上一轮尚未结束，本轮跳过

    def __init__(self, scheduler):
        super().__init__()
        self.scheduler = scheduler
        self._busy = False
        self._stopping = False  # 0.1.3：置位后不再接受新的调度任务

    @Slot()
    def request_stop(self):
        """由 GUI 线程经队列信号调用，在 worker 线程内置停止标志。"""
        self._stopping = True

    @Slot()
    def run_once(self):
        if self._stopping:
            return  # 关闭流程已启动：不触发新任务
        if self._busy:
            self.skipped.emit()
            return
        self._busy = True
        try:
            outcomes = self.scheduler.run_due()
            self.finished.emit(outcomes)
        except Exception as e:  # 后台异常不允许击穿线程；错误经信号回 UI
            logger.exception("后台调度执行异常")
            from .security_utils import sanitize_text
            self.failed.emit(sanitize_text(e))  # R3 §2：异常文本统一脱敏
        finally:
            self._busy = False


class SyncWorker(QObject):
    """在后台线程执行一次模拟同步（Mock 数据源，未连接外部平台）。"""
    finished = Signal(dict)   # sync_now 结果字典
    failed = Signal(str)
    skipped = Signal()        # 防重叠：上一次同步未结束时跳过

    def __init__(self, sync_service, extra_services=None):
        """TP-API-001-R2（用户要求8）：extra_services 为 {平台名: SyncService}
        附加平台；每轮先跑主服务再按注册顺序跑附加平台，同一线程串行执行
        （不新增线程）。任一平台异常/失败只记入该平台结果，不中断其余平台。
        缺省 extra_services=None 时行为与旧版完全一致（结果仍为主服务 dict）。"""
        super().__init__()
        self.sync = sync_service
        self.extra_services = dict(extra_services or {})
        self._busy = False
        self._stopping = False  # 0.1.3：置位后不再接受新的同步任务

    @Slot()
    def request_stop(self):
        """由 GUI 线程经队列信号调用，在 worker 线程内置停止标志。"""
        self._stopping = True

    @Slot()
    def run_once(self):
        if self._stopping:
            return  # 关闭流程已启动：不触发新任务
        if self._busy:
            self.skipped.emit()
            return
        self._busy = True
        try:
            result = self.sync.sync_now()
            if not self.extra_services:
                self.finished.emit(result)  # 旧语义零变化
                return
            # R2：逐平台隔离——单平台故障不得影响其余平台正常同步
            platforms = {None: result}
            for name, svc in self.extra_services.items():
                if self._stopping:
                    break  # 关闭流程已启动：不再发起新的平台同步
                try:
                    platforms[name] = svc.sync_now()
                except NotImplementedError:
                    continue  # 未配置数据源：占位语义，不计为故障
                except Exception as e:
                    logger.exception("后台同步执行异常（平台 %s，其余平台继续）", name)
                    from .security_utils import sanitize_text
                    platforms[name] = {"error": sanitize_text(e), "failed": 1}
            self.finished.emit({"multi": True, "platforms": platforms})
        except Exception as e:
            logger.exception("后台同步执行异常")
            from .security_utils import sanitize_text
            self.failed.emit(sanitize_text(e))  # R3 §2：异常文本统一脱敏
        finally:
            self._busy = False


class PlatformQueryWorker(QObject):
    """TP-API-001-R1：后台执行一次平台只读查询（连接探测/群列表/职位消息）。

    GUI 线程把可调用对象（闭包，内部只做只读 GET 与本地缓存写入）放入
    _pending，经队列信号触发 run_once；结果经 finished/failed 队列回 GUI。
    busy 标志防重叠；request_stop 后不再接受新任务。绝不发起写入请求。"""
    finished = Signal(dict)
    failed = Signal(str)
    skipped = Signal()

    def __init__(self):
        super().__init__()
        self._pending = None
        self._busy = False
        self._stopping = False

    def submit(self, fn) -> bool:
        """GUI 线程调用：登记待执行查询（已有任务时拒绝，防重叠）。"""
        if self._busy or self._pending is not None or self._stopping:
            return False
        self._pending = fn
        return True

    @Slot()
    def request_stop(self):
        self._stopping = True

    @Slot()
    def run_once(self):
        if self._stopping:
            return
        if self._busy or self._pending is None:
            self.skipped.emit()
            return
        fn = self._pending
        self._pending = None
        self._busy = True
        try:
            result = fn()
            self.finished.emit(result if isinstance(result, dict) else {"ok": True})
        except Exception as e:
            logger.exception("后台平台只读查询异常")
            from .security_utils import sanitize_text
            self.failed.emit(sanitize_text(e))  # R3 §2：异常文本统一脱敏
        finally:
            self._busy = False


class BackgroundRunner:
    """持有一个 QThread 与移入其中的 worker；提供启动与安全停止。

    用法：runner = BackgroundRunner(worker)；GUI 信号 connect 到 worker.run_once
    （跨线程自动队列连接）；退出时 runner.stop()。
    """

    def __init__(self, worker: QObject, parent=None):
        self.worker = worker
        self.thread = QThread(parent)
        worker.moveToThread(self.thread)
        self.thread.start()

    def stop(self, wait_ms: int = 2000) -> bool:
        """安全停止（0.1.3）：
        ① QMetaObject.invokeMethod 以队列方式在 worker 线程执行 request_stop，
           置停止标志——排队中的触发信号此后不再启动新任务；
        ② thread.quit() 请求事件循环在处理完当前事件后退出；
        ③ wait(wait_ms) 限时等待正在执行的任务自然收尾。
        不使用 terminate（避免破坏数据库事务）；超时返回 False，由调用方
        （MainWindow.closeEvent）保持窗口存活并定时重试收尾，绝不带运行线程销毁 QThread。"""
        QMetaObject.invokeMethod(self.worker, "request_stop", Qt.QueuedConnection)
        self.thread.quit()
        ok = self.thread.wait(wait_ms)
        if not ok:
            logger.warning("后台线程 %s 毫秒内未结束（不强制终止，等待调用方重试收尾）", wait_ms)
        return ok
