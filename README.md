# 富士通 FGCAir Home Assistant 集成

将富士通 FGCAir（机智云平台）空调设备接入 Home Assistant，支持温度、模式、风速的远程控制和状态同步。

## 支持的功能

- 温度控制（16°C - 30°C，0.5°C 步进）
- HVAC 模式：自动、制冷、制热、除湿、通风
- 风速：自动、静音、低速、中低、中速、中高、高速
- 开关机控制
- 当前室温显示
- 云端轮询同步（60 秒间隔）

## 安装

### 手动安装

```bash
cd /path/to/homeassistant/config
mkdir -p custom_components
cp -r fujitsu_fgcair/custom_components/fgcair custom_components/
```

重启 Home Assistant。

### HACS 安装（待发布）

## 配置

1. 在 Home Assistant 中进入 **设置** → **设备与服务** → **添加集成**
2. 搜索 "FGCAir Conditioner"
3. 填写以下参数：

| 参数 | 说明 |
|------|------|
| App ID | 机智云平台分配的 App ID |
| Username | 机智云用户名（注册邮箱/手机号/用户名） |
| Password | 机智云登录密码 |
| Device ID | 设备 MAC 地址 |

### 如何获取凭证

App ID 可在机智云开发者中心的"应用配置"中获取。Username 和 Password 为机智云 App 的登录账号密码。Device ID 可通过抓包或 FGCair App 获取。

## Token 管理

Token 通过 `/app/login` 接口自动获取，默认 7 天过期。本集成会在 token 过期前 1 小时自动刷新，无需手动维护。

## 注意事项

- 本集成通过云端 API 轮询设备状态（每 60 秒），不依赖局域网通信
- 首次配置时会自动测试连接，请确保 Home Assistant 能访问 `api.fgcawx.com`
- 如果配置后设备显示不可用，请检查 App ID、Token 和 Device ID 是否正确

## 项目结构

```
custom_components/fgcair/
├── __init__.py        # 集成入口
├── climate.py         # 空调实体
├── config_flow.py     # UI 配置流程
├── const.py           # 常量与枚举
├── coordinator.py     # 数据更新协调器
├── gizwits_api.py     # 机智云 API 客户端
├── manifest.json      # 集成元信息
└── translations/      # 翻译文件
    ├── en.json
    └── zh.json
```
