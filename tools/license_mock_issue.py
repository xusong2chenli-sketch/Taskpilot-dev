"""模拟激活码签发工具（TP-LIC-001，非生产授权服务器）。

用途：授权服务器部署前，项目负责人在本机为指定设备签发功能验证用激活码。
密钥必须与软件运行环境的 TASKPILOT_LICENSE_SECRET 同值。

用法示例：
    set TASKPILOT_LICENSE_SECRET=<与软件一致的密钥>
    python tools/license_mock_issue.py --days 365 --revalidate-days 30
    python tools/license_mock_issue.py --device <设备指纹> --days 30

注意：
- 密钥只能来自环境变量或 --secret-file 指向的本地密钥文件，禁止写进命令行历史/源码；
- 本脚本签发的激活码 src 恒为 mock，UI 与交付文档必须标注为模拟签发；
- 严禁将本脚本与真实生产签发系统混同：生产服务器尚未开发部署。
"""
import argparse
import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from taskpilot.services.device_id import device_fingerprint  # noqa: E402
from taskpilot.services import license_service as ls  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="TaskPilot 模拟激活码签发（非生产授权）")
    ap.add_argument("--device", default=None, help="目标设备指纹（默认本机）")
    ap.add_argument("--days", type=int, default=None, help="有效天数（缺省长期有效）")
    ap.add_argument("--revalidate-days", type=int, default=None,
                    help="服务器复验期限天数（缺省无复验要求）")
    ap.add_argument("--secret-file", default=None, help="从本地密钥文件读取密钥")
    ap.add_argument("--edition", default="standard", help="授权版本标识")
    args = ap.parse_args()

    secret = os.environ.get(ls.ENV_SECRET, "").strip()
    if not secret and args.secret_file:
        with open(args.secret_file, "r", encoding="utf-8") as fh:
            secret = fh.read().strip()
    if not secret:
        secret = getpass.getpass("签发密钥（与软件 TASKPILOT_LICENSE_SECRET 同值，输入不回显）: ").strip()
    if not secret:
        print("错误：未提供签发密钥，拒绝签发。")
        return 2

    device = args.device or device_fingerprint()
    code = ls.mock_issue_activation_code(
        secret, device,
        valid_days=args.days,
        revalidate_after_days=args.revalidate_days,
        edition=args.edition)
    print("设备指纹：", device)
    print("激活码（模拟签发，非生产授权）：")
    print(code)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
