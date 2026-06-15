"""
FGCAir API 测试脚本 — 通过用户名密码登录获取 token

用法:
  python3 test.py <appid> <username> <password> <device_id>
  python3 test.py  # 交互式输入

环境变量:
  export FGCAIR_APPID=xxx
  export FGCAIR_USERNAME=xxx
  export FGCAIR_PASSWORD=***  export FGCAIR_DEVICE_ID=xxx
  python3 test.py
"""

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "custom_components", "fgcair"))

from gizwits_api import GizwitsAPI


def get_credentials():
    args = sys.argv[1:]
    if len(args) >= 4:
        return args[0], args[1], args[2], args[3]

    appid = os.environ.get("FGCAIR_APPID") or input("App ID: ").strip()
    username = os.environ.get("FGCAIR_USERNAME") or input("Username: ").strip()
    password = os.environ.get("FGCAIR_PASSWORD") or input("Password: ").strip()
    device_id = os.environ.get("FGCAIR_DEVICE_ID") or input("Device ID: ").strip()

    if not all([appid, username, password, device_id]):
        print("❌ 缺少参数，用法: python3 test.py <appid> <username> <password> <device_id>")
        sys.exit(1)

    return appid, username, password, device_id


def mask(s: str, keep: int = 4) -> str:
    if len(s) <= keep * 2:
        return "*" * len(s)
    return s[:keep] + "*" * (len(s) - keep * 2) + s[-keep:]


async def test_login(api: GizwitsAPI):
    """测试登录获取 token."""
    print(f"\n{'='*60}")
    print("[1] 登录获取 Token (POST /app/login)")
    try:
        await api.async_login()
        print(f"✅ 登录成功")
        print(f"   token:      {mask(api._token, 6)}")
        print(f"   expire_at:  {api._expire_at}")
    except Exception as e:
        print(f"❌ 登录失败: {e}")
        return False
    return True


async def test_get_status(api: GizwitsAPI):
    """测试获取设备状态."""
    print(f"\n{'='*60}")
    print("[2] 获取设备状态 (GET /app/devdata/{did}/latest)")
    print(f"    使用 _common_headers（不含 Content-Type）")

    data = await api.async_get_status()
    if data is not None:
        print("✅ 成功:")
        print(json.dumps(data, indent=2, ensure_ascii=False))
        attr = data.get("attr", {})
        if attr:
            print(f"\n设备状态:")
            for key, value in attr.items():
                print(f"  {key}: {value}")
    else:
        print("❌ 获取失败，请查看上方日志")


async def test_auto_refresh(api: GizwitsAPI):
    """测试 token 自动刷新."""
    print(f"\n{'='*60}")
    print("[3] 测试 Token 自动刷新机制")

    old_token = api._token
    old_expire = api._expire_at

    # 伪造 token 即将过期，触发刷新
    api._expire_at = 1  # Unix epoch 1 = 已过期
    print(f"   旧 token: {mask(old_token, 6)}")
    print(f"   伪造 expire_at = 1 → 强制触发刷新")

    data = await api.async_get_status()
    new_token = api._token
    new_expire = api._expire_at

    if new_token != old_token:
        print(f"✅ Token 自动刷新成功")
        print(f"   新 token: {mask(new_token, 6)}")
        print(f"   新 expire_at: {new_expire}")
    else:
        print(f"⚠️  Token 未变化（可能未触发刷新或 API 仍返回相同 token）")


async def test_control(api: GizwitsAPI):
    """测试开机指令."""
    print(f"\n{'='*60}")
    print("[4] 发送开机指令 (POST /app/control/{did})")
    try:
        result = await api.async_set_power(1)
        print(f"✅ 指令已发送")
        if result:
            print(json.dumps(result, indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"❌ 失败: {e}")


async def main():
    appid, username, password, device_id = get_credentials()

    print(f"\n{'='*60}")
    print("FGCAir API 测试 (用户名密码登录)")
    print(f"App ID:    {mask(appid)}")
    print(f"Username:  {username}")
    print(f"Password:  {mask(password)}")
    print(f"Device ID: {device_id}")

    api = GizwitsAPI(
        appid=appid,
        username=username,
        password=password,
        device_id=device_id,
    )

    try:
        if not await test_login(api):
            return

        await test_get_status(api)
        await test_auto_refresh(api)
        await test_control(api)
    finally:
        await api.close()

    print(f"\n{'='*60}")
    print("测试完成")


if __name__ == "__main__":
    asyncio.run(main())
