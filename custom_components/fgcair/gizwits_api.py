"""API client for FGCair.

两层架构（2026-08 实测验证）:
- 登录/凭证:      https://app.fgcawx.com:20083（新平台 REST, Swagger 文档在此）
- 设备控制:      http://api.fgcawx.com/app/control/{did}（机智云旧网关 REST，实测生效）
- 状态读取:      m2m.fgcawx.com:8883（MQTT 3.1 over TLS，私有主题协议）

MQTT 认证必须使用新平台登录返回的 gizwitsUid + gizwitsToken，
旧网关 /app/login 返回的 uid/token 在 MQTT 上没有订阅权限。
"""

from __future__ import annotations

import asyncio
import logging
import ssl
import threading
import time
from typing import Any, Awaitable, Callable

import aiohttp

try:
    import paho.mqtt.client as mqtt
except ImportError:  # pragma: no cover
    mqtt = None  # type: ignore[assignment]

_LOGGER = logging.getLogger(__name__)

# Refresh token when less than this many seconds remain before expiry
TOKEN_REFRESH_MARGIN = 3600  # 1 hour

# ── 服务器端点（2026-08 实测） ─────────────────────────────────────
NEW_BASE = "https://app.fgcawx.com:20083"          # 新平台 REST（登录）
API_BASE = "http://api.fgcawx.com"                  # 机智云旧网关 REST（控制/bindings）
SITE_BASE = "http://site.fgcawx.com"                # 产品数据点定义
MQTT_HOST = "m2m.fgcawx.com"
MQTT_PORT = 8883

# 新平台 appid（登录 appKey）；登录成功后以返回的 appid 为准
DEFAULT_APPID = "56f717d9c96145a3a517d96c0e35853e"
FALLBACK_APPIDS = ("56f717d9c96145a3a517d96c0e35853e", "7afa8b3bb32740a79c8f0c8f040c52b6")

# 查询指令前缀（私有二进制协议，实测有效）
QUERY_PREFIX = bytes.fromhex("00 00 00 03 20 00 00 90 72 00 01 12")
QUERY_SUFFIX = bytes.fromhex("00 05 12 ff ff ff ff")

# MQTT mode code -> const.Mode 中文值
_MQTT_MODE = {0: "自动", 1: "制冷", 2: "除湿", 3: "通风", 4: "制热"}
# MQTT speed code (0-6) -> const.FanSpeed 中文值（顺序与 const.FanSpeed 一致）
_MQTT_SPEED = ["自动", "静音", "低速", "中低", "中速", "中高", "高速"]

_MQTT_CLIENT_ID_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def _mqtt_client_id(uid: str, unique: bool = False) -> str:
    """uid -> MQTT client id（hex 转 base62，前缀 usr，总长 23）。

    unique=True 时加时间戳后缀（官方 App 每次连接都生成不同 client_id，
    服务器拒绝重复 client_id 的并发连接，固定 client_id 会触发 rc=2）。
    """
    cleaned = "".join(ch for ch in uid if ch in _MQTT_CLIENT_ID_ALPHABET)
    if cleaned and all(ch in "0123456789abcdefABCDEF" for ch in cleaned) and len(cleaned) >= 16:
        value = int(cleaned, 16)
        suffix = ""
        while value:
            value, index = divmod(value, len(_MQTT_CLIENT_ID_ALPHABET))
            suffix = _MQTT_CLIENT_ID_ALPHABET[index] + suffix
        cleaned = suffix or "0"
    client_id = f"usr{cleaned[-20:].rjust(20, '0')}"
    if unique:
        return f"{client_id[:-4]}{int(time.time() * 1000) % 10000:04d}"
    return client_id


class GizwitsAPI:
    """FGCAir API 客户端：新平台登录 + REST 控制 + MQTT 状态读取。"""

    def __init__(
        self,
        appid: str,
        username: str,
        password: str,
        device_id: str,
    ) -> None:
        self.username: str = username
        self.password: str = password
        self.device_id: str = device_id
        self.appid: str = appid or DEFAULT_APPID

        # 新平台凭证（MQTT 必需）
        self.gizwits_uid: str | None = None
        self.gizwits_token: str | None = None
        self.fuitsu_token: str | None = None
        self.expire_at: float = 0

        self._session: aiohttp.ClientSession | None = None

        # MQTT
        self._mqtt: Any | None = None
        self._mqtt_connected: bool = False
        self._mqtt_gateway: dict[str, Any] | None = None
        self._mqtt_devices: list[dict[str, Any]] = []
        self._mqtt_state: dict[str, dict[str, Any]] = {}   # mesh_id -> attrs
        self._mqtt_lock = threading.Lock()
        self._mqtt_task: asyncio.Task | None = None
        self._mqtt_stop = asyncio.Event()
        self._mqtt_loop: asyncio.AbstractEventLoop | None = None
        self._mqtt_client_id: str = ""
        self._query_interval: float = 60.0

    # ── session ───────────────────────────────────────────────────

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        """关闭会话与 MQTT。"""
        await self.async_stop_mqtt()
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None

    # ── 登录（新平台） ─────────────────────────────────────────────

    async def async_login(self) -> None:
        """通过新平台登录获取 gizwitsUid/gizwitsToken（REST 与 MQTT 共用）。"""
        last_err: Exception | None = None
        for app_key in dict.fromkeys((self.appid, *FALLBACK_APPIDS)):
            try:
                await self._async_login_new(app_key)
                _LOGGER.info("FGCAir 登录成功 appKey=%s uid=%s", app_key, self.gizwits_uid)
                return
            except Exception as err:  # noqa: BLE001
                last_err = err
                _LOGGER.warning("appKey %s 登录失败: %s", app_key, err)
        raise ConnectionError(f"FGCAir 登录失败: {last_err}") from last_err

    async def _async_login_new(self, app_key: str) -> None:
        url = f"{NEW_BASE}/app/user/core/login"
        body = {
            "appKey": app_key,
            "data": {"account": self.username, "password": self.password},
            "version": "1.0",
        }
        session = await self._get_session()
        # 新平台证书已过期，忽略校验
        async with session.post(
            url,
            json=body,
            timeout=aiohttp.ClientTimeout(total=15),
            ssl=False,
        ) as resp:
            if resp.status != 200:
                text = await resp.text()
                raise ConnectionError(f"新平台登录 HTTP {resp.status}: {text[:200]}")
            data = await resp.json()
        if data.get("code") != "200" or not data.get("data"):
            raise ConnectionError(f"新平台登录失败: {data}")
        d = data["data"]
        self.gizwits_uid = d.get("gizwitsUid")
        self.gizwits_token = d.get("gizwitsToken")
        self.fuitsu_token = d.get("fuitsuToken")
        self.expire_at = float(d.get("gizwitsExpireAt") or 0)
        if d.get("appid"):
            self.appid = d["appid"]
        if not self.gizwits_uid or not self.gizwits_token:
            raise ConnectionError(f"登录响应缺少凭证: {d}")

    async def async_ensure_token(self) -> None:
        now = time.time()
        if (
            not self.gizwits_token
            or (self.expire_at > 0 and now + TOKEN_REFRESH_MARGIN > self.expire_at)
        ):
            _LOGGER.info("gizwits token 刷新触发")
            await self.async_login()

    # ── REST 头 ────────────────────────────────────────────────────

    @property
    def _common_headers(self) -> dict[str, str]:
        return {
            "User-Agent": "GizWifiSDK (v21.23030112)",
            "X-Gizwits-Application-Id": self.appid,
            "X-Gizwits-User-token": self.gizwits_token or "",
        }

    @property
    def _post_headers(self) -> dict[str, str]:
        return {**self._common_headers, "Content-Type": "application/json"}

    # ── bindings / 设备信息 ────────────────────────────────────────

    async def async_get_bindings(self) -> list[dict[str, Any]]:
        """获取绑定设备列表（含网关与 mesh_id）。"""
        await self.async_ensure_token()
        url = f"{API_BASE}/app/bindings"
        session = await self._get_session()
        async with session.get(
            url,
            headers=self._common_headers,
            params={"show_disabled": 0, "limit": 200, "skip": 0},
            timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            if resp.status != 200:
                text = await resp.text()
                raise ConnectionError(f"bindings HTTP {resp.status}: {text[:200]}")
            # 旧网关 Content-Type 为 text/html，需强制解析 JSON
            data = await resp.json(content_type=None)
        return data.get("devices") or []

    async def async_get_gateway(self) -> dict[str, Any] | None:
        """从 bindings 找网关设备。"""
        bindings = await self.async_get_bindings()
        for dev in bindings:
            if dev.get("type") == "gateway" or dev.get("gw_did") is None and dev.get("did"):
                if dev.get("type") == "gateway":
                    return dev
        for dev in bindings:
            if str(dev.get("did")) == str(self.device_id) and dev.get("gw_did"):
                for g in bindings:
                    if str(g.get("did")) == str(dev["gw_did"]):
                        return g
        return None

    async def async_get_binding_for_device(self, did: str) -> dict[str, Any] | None:
        bindings = await self.async_get_bindings()
        for dev in bindings:
            if str(dev.get("did")) == str(did):
                return dev
        return None

    # ── 控制（旧网关 REST，实测生效） ──────────────────────────────

    async def async_set_attrs(self, attrs: dict[str, Any]) -> dict[str, Any] | None:
        """发送控制指令到设备。"""
        await self.async_ensure_token()
        url = f"{API_BASE}/app/control/{self.device_id}"
        data = {"attrs": attrs}
        _LOGGER.info("设置属性: %s", data)
        try:
            session = await self._get_session()
            async with session.post(
                url,
                headers=self._post_headers,
                json=data,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    _LOGGER.error("控制失败: HTTP %s, body=%s", resp.status, body[:500])
                    resp.raise_for_status()
                text = await resp.text()
                if text.strip() == "{}":
                    _LOGGER.info("控制指令已接受: %s", text)
                    # 本地影子状态
                    self._update_local_attrs(attrs)
                    return {}
                if resp.content_type == "application/json":
                    try:
                        return await resp.json()
                    except Exception:
                        return {"raw": text}
                return {"raw": text}
        except Exception as err:
            _LOGGER.error("设置属性错误: %s", err)
            raise ConnectionError("控制失败") from err

    def _update_local_attrs(self, attrs: dict[str, Any]) -> None:
        """控制后把目标值写入 MQTT 状态缓存（影子状态，等待设备上报覆盖）。"""
        binding = None
        for dev in self._mqtt_devices:
            if str(dev.get("did")) == str(self.device_id):
                binding = dev
                break
        mesh_id = (binding or {}).get("mesh_id") or (binding or {}).get("mac")
        if not mesh_id:
            return
        with self._mqtt_lock:
            entry = self._mqtt_state.setdefault(str(mesh_id), {})
            entry.update(attrs)

    async def async_set_temperature(self, temperature: float) -> dict[str, Any] | None:
        return await self.async_set_attrs({"Temp_indoor_PK4": temperature})

    async def async_set_mode(self, mode: str) -> dict[str, Any] | None:
        return await self.async_set_attrs({"Mode_indoor_PK4": mode})

    async def async_set_fan_mode(self, mode: str) -> dict[str, Any] | None:
        return await self.async_set_attrs({"Speed_indoor_PK4": mode})

    async def async_set_power(self, power: int) -> dict[str, Any] | None:
        return await self.async_set_attrs({"Power_indoor_PK4": power})

    # ── 状态读取（MQTT） ───────────────────────────────────────────

    async def async_start_mqtt(self, query_interval: float = 60.0) -> None:
        """启动 MQTT 监听：连接、订阅、周期下发查询指令。"""
        if mqtt is None:
            _LOGGER.error("未安装 paho-mqtt，无法读取 MQTT 状态")
            return
        await self.async_ensure_token()
        bindings = await self.async_get_bindings()
        self._mqtt_gateway = next(
            (d for d in bindings if d.get("type") == "gateway"), None
        )
        if not self._mqtt_gateway:
            _LOGGER.warning("bindings 中未找到网关设备，MQTT 无法启动")
            return
        self._mqtt_devices = [
            d for d in bindings
            if d.get("gw_did") == self._mqtt_gateway.get("did")
            and d.get("type") != "gateway"
        ]
        self._query_interval = max(10.0, float(query_interval))
        self._mqtt_loop = asyncio.get_running_loop()
        self._mqtt_stop.clear()
        self._mqtt_task = asyncio.create_task(
            self._mqtt_loop_task(), name="fgcair_mqtt"
        )
        _LOGGER.info(
            "MQTT 启动 gateway=%s 设备数=%d",
            self._mqtt_gateway.get("did"), len(self._mqtt_devices),
        )

    async def async_stop_mqtt(self) -> None:
        self._mqtt_stop.set()
        if self._mqtt:
            await asyncio.to_thread(self._mqtt_disconnect, self._mqtt)
            self._mqtt = None
        if self._mqtt_task:
            try:
                await self._mqtt_task
            except asyncio.CancelledError:
                pass
            self._mqtt_task = None

    async def _mqtt_loop_task(self) -> None:
        while not self._mqtt_stop.is_set():
            try:
                await self._mqtt_ensure_connected()
                if self._mqtt_connected:
                    for dev in self._mqtt_devices:
                        self._mqtt_publish_query(dev)
                await asyncio.sleep(self._query_interval)
            except asyncio.CancelledError:
                break
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("MQTT 循环错误: %s", err)
                await asyncio.sleep(5)

    async def _mqtt_ensure_connected(self) -> None:
        if self._mqtt is not None and self._mqtt.is_connected():
            return
        if not self.gizwits_uid or not self.gizwits_token:
            await self.async_login()
        if self._mqtt is not None:
            await asyncio.to_thread(self._mqtt_disconnect, self._mqtt)
        client_id = _mqtt_client_id(self.gizwits_uid, unique=True)
        self._mqtt_client_id = client_id
        username = f"2${self.appid}${self.gizwits_uid}"
        client = mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv31)
        client.username_pw_set(username, self.gizwits_token)
        client.tls_set(cert_reqs=ssl.CERT_NONE)
        client.tls_insecure_set(True)
        client.on_connect = self._on_mqtt_connect
        client.on_message = self._on_mqtt_message
        client.on_disconnect = self._on_mqtt_disconnect
        host = str(self._mqtt_gateway.get("host") or MQTT_HOST)
        port = int(self._mqtt_gateway.get("port_s") or MQTT_PORT)
        self._mqtt = client
        self._mqtt_connected = False
        await asyncio.to_thread(client.connect, host, port, keepalive=30)
        client.loop_start()
        for _ in range(50):  # 最多等 10s
            if self._mqtt_connected or self._mqtt_stop.is_set():
                break
            await asyncio.sleep(0.2)
        if not self._mqtt_connected:
            _LOGGER.warning("MQTT 连接超时 host=%s", host)

    def _on_mqtt_connect(self, _c, _u, _f, rc, *_x) -> None:
        rc = int(getattr(rc, "value", rc))
        if rc == 0:
            self._mqtt_connected = True
            cid = self._mqtt_client_id
            gw = self._mqtt_gateway.get("did") if self._mqtt_gateway else ""
            _c.subscribe(f"ser2cli_res/{cid}/#", qos=0)
            _c.subscribe(f"dev2app/{gw}", qos=0)
            _c.subscribe(f"dev2app/{gw}/{cid}", qos=0)
            _LOGGER.info("MQTT 已连接 client_id=%s 订阅 dev2app/%s", cid, gw)
        else:
            _LOGGER.warning("MQTT 连接被拒绝 rc=%s", rc)

    def _on_mqtt_disconnect(self, _c, _u, rc, *_x) -> None:
        self._mqtt_connected = False
        _LOGGER.debug("MQTT 断开 rc=%s", rc)

    def _on_mqtt_message(self, _c, _u, msg) -> None:
        attrs = self._parse_mqtt_payload(msg.payload)
        if not attrs:
            return
        mesh_id = attrs.pop("_mesh_id", None)
        with self._mqtt_lock:
            if mesh_id:
                entry = self._mqtt_state.setdefault(mesh_id, {})
                entry.update(attrs)
            else:
                # 短报文没有 mesh，广播到所有设备
                for entry in self._mqtt_state.values():
                    entry.update(attrs)
        _LOGGER.debug("MQTT 状态更新 mesh=%s attrs=%s", mesh_id, attrs)

    def _mqtt_publish_query(self, device: dict[str, Any]) -> None:
        mesh_id = str(device.get("mesh_id") or device.get("mac") or "")
        if not mesh_id or not self._mqtt or not self._mqtt_connected:
            return
        payload = QUERY_PREFIX + mesh_id.encode("ascii") + QUERY_SUFFIX
        cid = self._mqtt_client_id
        gw = self._mqtt_gateway.get("did") if self._mqtt_gateway else ""
        try:
            self._mqtt.publish(f"app2dev/{gw}/{cid}", payload, qos=0)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("MQTT 查询发送失败: %s", err)

    def _mqtt_disconnect(self, client: Any) -> None:
        try:
            client.disconnect()
        except Exception:  # noqa: BLE001
            pass
        try:
            client.loop_stop()
        except Exception:  # noqa: BLE001
            pass

    def _parse_mqtt_payload(self, payload: bytes) -> dict[str, Any] | None:
        """解析 MQTT 状态帧为 attrs（含 _mesh_id）。"""
        if len(payload) < 33 or payload[:4] != b"\x00\x00\x00\x03":
            return None
        if payload[4] == 0x28:
            return self._parse_mqtt_short(payload)
        if payload[4:6] != b"\xad\x01":
            return None
        mesh_len = payload[12]
        mesh_start = 13
        mesh_end = mesh_start + mesh_len
        if mesh_len <= 0 or len(payload) < mesh_end + 31:
            return None
        try:
            mesh_id = payload[mesh_start:mesh_end].decode("ascii")
        except UnicodeDecodeError:
            return None
        body = payload[mesh_end:]
        mode_flags = body[8]
        power = body[9]
        target = body[10] / 2 if 32 <= body[10] <= 60 else None
        room_raw = body[12]
        room = round(room_raw * 0.5 - 75, 1) if room_raw else None
        speed_code = body[7] * 2 + (1 if mode_flags & 0x80 else 0)
        mode_code = (mode_flags & 0x70) >> 4

        attrs: dict[str, Any] = {"_mesh_id": mesh_id}
        if mode_code in _MQTT_MODE:
            attrs["Mode_indoor_PK4"] = _MQTT_MODE[mode_code]
        if 0 <= speed_code <= 6:
            attrs["Speed_indoor_PK4"] = _MQTT_SPEED[speed_code]
        attrs["Power_indoor_PK4"] = bool(power & 0x01)
        if target is not None:
            attrs["Temp_indoor_PK4"] = target
        if room is not None:
            attrs["Roomtemp_indoor_PK4"] = room
        return attrs

    def _parse_mqtt_short(self, payload: bytes) -> dict[str, Any] | None:
        """短报文：模式/风速主动广播。"""
        if len(payload) < 38 or payload[11] != 0x12:
            return None
        try:
            mesh_id = payload[12:30].decode("ascii")
        except UnicodeDecodeError:
            return None
        selector = payload[35]
        value = payload[37]
        attrs: dict[str, Any] = {"_mesh_id": mesh_id}
        if selector == 0x08 and value in _MQTT_MODE:
            attrs["Mode_indoor_PK4"] = _MQTT_MODE[value]
        elif selector == 0x10 and 0 <= value <= 6:
            attrs["Speed_indoor_PK4"] = _MQTT_SPEED[value]
        return attrs if len(attrs) > 1 else None

    # ── 对外状态接口 ───────────────────────────────────────────────

    async def async_get_status(self) -> dict[str, Any] | None:
        """返回设备最新状态（MQTT 缓存 + 本地影子状态）。"""
        await self.async_ensure_token()
        mesh_id = self._mesh_id_for_device(self.device_id)
        with self._mqtt_lock:
            attrs = dict(self._mqtt_state.get(mesh_id, {})) if mesh_id else {}
        return {"did": self.device_id, "attr": attrs} if attrs else None

    def _mesh_id_for_device(self, did: str) -> str | None:
        for dev in self._mqtt_devices:
            if str(dev.get("did")) == str(did):
                return str(dev.get("mesh_id") or dev.get("mac") or "")
        return None

    async def async_test_connection(self) -> None:
        """测试连接：登录 + bindings。"""
        await self.async_login()
        await self.async_get_bindings()
