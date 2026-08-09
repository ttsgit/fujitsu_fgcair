"""
FGCAir API 测试脚本 — 新平台登录 + MQTT 状态读取 + REST 控制

用法:
  python3 test.py <appid> <username> <password> <device_id>
  python3 test.py  # 交互式输入

环境变量:
  export FGCAIR_APPID=xxx
  export FGCAIR_USERNAME=xxx
  export FGCAIR_PASSWORD=xxx
  export FGCAIR_DEVICE_ID=xxx
  python3 test.py
"""

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "custom_components", "fgcair"))

from gizwits_api import GizwitsAPI

DEFAULT_APPID = "56f717d9c96145a3a517d96c0e35853e"


def get_credentials():
    args = sys.argv[1:]
    if len(args) >= 4:
        return args[0], args[1], args[2], args[3]

    appid = os.environ.get("FGCAIR_APPID") or input(f"App ID [{DEFAULT_APPID}]: ").strip() or DEFAULT_APPID
    username = os.environ.get("FGCAIR_USERNAME") or input("Username: ").strip()
    password = os.environ.get("FGCAIR_PASSWORD") or input("Password: ").strip()
    device_id = os.environ.get("FGCAIR_DEVICE_ID") or input("Device ID (室内机 did): ").strip()

    if not all([username, password, device_id]):
        print("❌ 缺少参数，用法: python3 test.py <appid> <username> <password> <device_id>")
        sys.exit(1)

    return appid, username, password, device_id


def mask(s: str, keep: int = 4) -> str:
    if s is None:
        return "None"
    if len(s) <= keep * 2:
        return "*" * len(s)
    return s[:keep] + "*" * (len(s) - keep * 2) + s[-keep:]


async def test_login(api: GizwitsAPI):
    """测试新平台登录."""
    print(f"\n{'='*60}")
    print("[1] 新平台登录 (POST app.fgcawx.com:20083/app/user/core/login)")
    try:
        await api.async_login()
        print(f"✅ 登录成功")
        print(f"   gizwitsUid:  {api.gizwits_uid}")
        print(f"   gizwitsToken:{mask(api.gizwits_token, 6)}")
        print(f"   fuitsuToken: {mask(api.fuitsu_token, 6)}")
        print(f"   appid:       {api.appid}")
        print(f"   expire_at:   {api.expire_at}")
    except Exception as e:
        print(f"❌ 登录失败: {e}")
        return False
    return True


async def test_get_status(api: GizwitsAPI):
    """测试 MQTT 状态读取."""
    print(f"\n{'='*60}")
    print("[2] 状态读取（MQTT 8883，需空调开机才响应）")
    print(f"    查询间隔 15s，等待 45s ...")
    try:
        await api.async_start_mqtt(query_interval=15)
        for i in range(3):
            await asyncio.sleep(15)
            data = await api.async_get_status()
            if data and data.get("attr"):
                print("✅ 收到状态:")
                print(json.dumps(data, indent=2, ensure_ascii=False))
                return True
            print(f"    第 {i+1} 轮未收到状态（空调可能关机）")
        print("❌ 45s 内未收到状态，请确认空调已开机")
        return False
    finally:
        await api.async_stop_mqtt()


async def test_auto_refresh(api: GizwitsAPI):
    """测试 token 自动刷新."""
    print(f"\n{'='*60}")
    print("[3] 测试 Token 自动刷新机制")

    old_token = api.gizwits_token
    old_expire = api.expire_at

    api.expire_at = 1  # 伪造过期，触发刷新
    print(f"   旧 token: {mask(old_token, 6)}")
    print(f"   伪造 expire_at = 1 → 强制触发刷新")

    await api.async_ensure_token()
    new_token = api.gizwits_token
    new_expire = api.expire_at

    if new_token != old_token:
        print(f"✅ Token 自动刷新成功")
        print(f"   新 token: {mask(new_token, 6)}")
        print(f"   新 expire_at: {new_expire}")
    else:
        print(f"⚠️  Token 未变化（可能未触发刷新或服务器返回相同 token）")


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
    print("FGCAir API 测试（新平台登录 + MQTT 状态 + REST 控制）")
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
