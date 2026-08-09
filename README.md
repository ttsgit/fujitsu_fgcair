# 富士通 FGCAir Home Assistant 集成

将富士通 FGCAir（机智云私有云）空调设备接入 Home Assistant，支持温度、模式、风速的远程控制与**实时状态同步**（MQTT）。

## 功能

- 温度控制（16°C - 30°C，0.5°C 步进）
- HVAC 模式：自动、制冷、制热、除湿、通风
- 风速：自动、静音、低速、中低、中速、中高、高速
- 开关机控制
- **当前室温 / 目标温度 / 模式 / 风速实时同步**（MQTT 主动查询 + 设备广播）
- 云端轮询兜底（默认 60 秒，可调）

## 架构（2026-08 实测）

FGCAir 官方 App 使用的服务器拓扑（与早期版本有变化）：

| 功能 | 端点 | 说明 |
|---|---|---|
| 登录 | `https://app.fgcawx.com:20083/app/user/core/login` | 新平台 REST，返回 `gizwitsUid` + `gizwitsToken`（Swagger 文档在 `/v2/api-docs`） |
| 设备控制 | `http://api.fgcawx.com/app/control/{did}` | 机智云旧网关 REST（**HTTP 80**；443 的 HTTPS 证书已过期） |
| 设备列表 | `http://api.fgcawx.com/app/bindings` | 含网关 did、mesh_id、MQTT 地址 |
| **状态读取** | `m2m.fgcawx.com:8883` | **MQTT 3.1 over TLS**，私有主题协议 |
| 数据点定义 | `http://site.fgcawx.com/v2/datapoint` | 产品 datapoint 元数据 |

### 为什么需要 MQTT

早期集成通过 `GET /app/devdata/{did}/latest` 轮询状态，**该接口现已返回空数据**（服务器端废弃）。官方 App 改为通过 MQTT 通道接收设备状态：

1. 连接 `m2m.fgcawx.com:8883`（TLS，证书过期但可用）
2. 认证：用户名 `2$<appid>$<gizwitsUid>`，密码 = `gizwitsToken`（**必须是新平台登录返回的 uid/token**，旧网关 /app/login 的 token 在 MQTT 上无权限）
3. 向 `app2dev/{网关did}/{client_id}` 发布二进制查询指令
4. 设备在 `dev2app/{网关did}` 上报状态帧

### 已知限制

- 空调**关机状态下不响应 MQTT 查询**，开机后立即上报（控制后影子状态会先记录目标值）
- 新平台 REST 无普通用户的实时状态接口（`/app/repairer/repair/device/status/{gatewayId}` 需要维修工账号）
- `api.fgcawx.com` 走 HTTP 明文（与官方 App 抓包一致），用户名密码仅在登录时使用

## 安装

### 手动安装

```bash
cd /path/to/homeassistant/config
mkdir -p custom_components
cp -r fujitsu_fgcair/custom_components/fgcair custom_components/
```

重启 Home Assistant。首次加载会自动安装依赖 `aiohttp`、`paho-mqtt`。

> 如果 HA 安装依赖失败（无外网），可将 `paho-mqtt` 手动安装到 HA 的 Python 环境：
> `pip install paho-mqtt -i https://pypi.tuna.tsinghua.edu.cn/simple`

## 配置

1. 在 Home Assistant 中进入 **设置 → 设备与服务 → 添加集成**
2. 搜索 "FGCAir Conditioner"
3. 填写参数：

| 参数 | 说明 | 默认值 |
|---|---|---|
| App ID | 机智云应用 ID（新平台 appid） | `56f717d9c96145a3a517d96c0e35853e` |
| Username | FGCAir App 登录账号（手机号） | - |
| Password | FGCAir App 登录密码 | - |
| Device ID | 室内机 did（可从 bindings 接口获取） | - |

> App ID 说明：集成登录时会依次尝试配置的 appid 与内置备用 appid，登录成功后以服务器返回的 appid 为准。`device_id` 为要接入的**室内机 did**（如 `Sk8BDu7JCsByVjU6cGqAn9`），可从 `GET http://api.fgcawx.com/app/bindings` 获取。

### 获取 Device ID

```bash
# 1. 登录拿 token
curl -X POST "http://api.fgcawx.com/app/login" \
  -H "Content-Type: application/json" \
  -H "X-Gizwits-Application-Id: 56f717d9c96145a3a517d96c0e35853e" \
  -d '{"username":"<账号>","password":"<密码>"}'

# 2. 用返回的 token 查设备列表（室内机 product_name 含"室内机"）
curl "http://api.fgcawx.com/app/bindings?show_disabled=0&limit=200&skip=0" \
  -H "X-Gizwits-Application-Id: 56f717d9c96145a3a517d96c0e35853e" \
  -H "X-Gizwits-User-token: <token>"
```

## Token 管理

- 登录使用新平台 `/app/user/core/login`，返回 `gizwitsToken`（约 7 天有效）
- 集成在 token 过期前 1 小时自动重新登录
- 控制（REST）与 MQTT 状态读取共用同一 gizwitsToken

## 测试脚本

```bash
# 需要 paho-mqtt（已装入项目 venv）
.env/bin/python test.py 56f717d9c96145a3a517d96c0e35853e <账号> <密码> <室内机did>
```

`test.py` 会依次测试：新平台登录 → 状态读取（MQTT）→ token 自动刷新 → 开机指令。

## 故障排查

| 现象 | 原因 | 解决 |
|---|---|---|
| 登录失败 `appid invalid` | App ID 错误 | 使用 `56f717d9c96145a3a517d96c0e35853e` |
| 登录失败 `username or password error` | 账号/密码错误 | 确认是 FGCAir App 的登录账号密码 |
| HTTPS 证书报错 | `api.fgcawx.com` 443 证书过期 | 集成默认走 HTTP 80，无需处理 |
| 状态一直为空 | 空调关机 | 开机后设备才会响应 MQTT 查询 |
| 状态长时间不更新 | MQTT 连接断开 | 检查网络，重启集成 |
| 无 MQTT 日志 | paho-mqtt 未安装 | 手动安装 `pip install paho-mqtt` |

## 项目结构

```
custom_components/fgcair/
├── __init__.py        # 集成入口（登录 + 启动 MQTT 监听）
├── climate.py         # 空调实体
├── config_flow.py     # UI 配置流程
├── const.py           # 常量与枚举
├── coordinator.py     # 数据更新协调器
├── gizwits_api.py     # 新平台登录 / REST 控制 / MQTT 状态
├── manifest.json      # 集成元信息（依赖 aiohttp、paho-mqtt）
└── translations/      # 翻译文件
    ├── en.json
    └── zh.json
```
