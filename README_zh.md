# demo-can-bus-analyzer

[English](README.md) | [简体中文](README_zh.md)

[![Quectel Pi](https://img.shields.io/badge/Platform-Quectel%20Pi-blue)](https://github.com/Quectel-Pi/)

CAN分析控制台在 Quectel Pi M2 上提供经典 CAN 和 CAN FD 的图形化调试界面，支持报文收发、筛选、信号解析、曲线和 CSV 记录。连接 HDMI 显示器和外部 CAN 收发器后，可与 CAN 传感器、其他 CAN 节点或 USB-CAN 调试器联调；未接总线时也能用内置模拟预览。

![Quectel Pi M2 上的 CAN分析控制台接收 CAN FD 报文](assets/can-bus-fd-live.png)

**演示视频**

https://github.com/user-attachments/assets/c8c0c6ee-b241-4dee-a047-f1c5c870b169

---

## 功能特性

- 支持经典 CAN 和 CAN FD、11 位标准 ID 和 29 位扩展 ID；可在界面设置总线速率、发送十六进制载荷以及选择 FD 的 BRS。
- 提供按 ID 汇总和实时报文两种视图；可按 CAN ID 和方向过滤，查看帧数、估算频率和载荷变化。
- 支持原始报文、经典 SAE J1939 报头查看、导入 DBC 和手动定义信号。不会自动识别厂商私有协议。
- 支持数值信号实时曲线、CSV 录制与导出，以及打开本应用生成的 CSV 离线查看。
- 支持内置模拟、中英文切换和全屏显示。

---

## 硬件配置

| 硬件 | 数量 | 说明 |
| --- | ---: | --- |
| Quectel Pi M2、电源 | 各 1 | 使用 Debian 13 图形镜像 |
| HDMI 显示器、HDMI 线、键鼠 | 各 1 套 | 用于板端操作 |
| 外部 CAN 收发器 | 1 | M2 侧 TXD/RXD 必须兼容 3.3 V；测试 FD 时收发器须明确支持 CAN FD |
| 电平转换模块 | 按需 | 仅在收发器逻辑电平不兼容 M2 的 3.3 V 接口时使用，须满足所用速率 |
| CAN 传感器或 USB-CAN 调试器和电脑 | 1 个对端 | 仅在外部总线模式下需要；FD 联调要求对端也支持 FD |
| 跳线、双绞线和终端电阻 | 按接线需要 | 总线物理两端各 120 Ω；模块已有终端时不重复添加 |

**硬件连接：** 断电后，将 M2 物理针脚 Pin 16（CAN0_TX）接收发器 TXD，Pin 18（CAN0_RX）接 RXD，Pin 9 接 GND。收发器 CANH、CANL 分别接对端 CANH、CANL，不可直接接 M2 排针。供电、电平转换和终端电阻详见[接线说明](docs/接线说明.md)。

![Quectel Pi M2 外部 CAN 总线接线示意](assets/can-bus-wiring.svg)

---

## 快速开始

使用 Quectel Pi M2 的 ARM64 Debian 13 图形桌面，板端在 Python 3.13 上验证。首次安装需要网络；缺少系统包时需有 `sudo` 权限。安装脚本会创建或复用项目内的 `.venv`，并安装 `requirements.txt` 中的依赖。

在 M2 桌面终端以普通用户执行：

```bash
mkdir -p ~/projects
git clone https://github.com/weltonjiang/demo-can-bus-analyzer.git ~/projects/demo-can-bus-analyzer
cd ~/projects/demo-can-bus-analyzer
bash install.sh
bash run_start.sh
```

如果没有 Git，可在 [GitHub 仓库](https://github.com/weltonjiang/demo-can-bus-analyzer)选择 **Code → Download ZIP**，将解压后的源码目录放到 `~/projects/demo-can-bus-analyzer/`，从 `cd` 一步继续。

**运行结果**

安装成功时会显示 `Install complete.`，并注册 **CAN分析控制台**（英文桌面为 **CAN Analysis Console**）应用菜单入口。无需连接硬件即可用 `bash run_start.sh --simulate --fd` 预览；窗口中会出现标准帧 `0x322` 和变化的 12 字节载荷。用 `bash run_start.sh --fullscreen` 启动全屏，按 Esc 退出全屏。

**使用说明**

首次连接外部总线前，运行 `ip -br link show can0`。若找不到接口，执行 `sudo qpi-config can0 enable` 后重启。打开应用，选择 **External CAN bus**，通过 **Show CAN Settings → Apply CAN settings…** 设置与对端一致的帧格式和速率，授权后点 **Connect**。台架可用经典 CAN 500 kbit/s，或 CAN FD 仲裁 500 kbit/s、数据 2 Mbit/s；实际以设备规格为准。`CAN traffic detected` 表示收到报文，不代表识别出具体设备。

- **收包与筛选：** 用 **By ID** 看统计，**Live Trace** 看逐帧记录。输入 ID 前缀后选完整 ID，可配合 **RX** 或 **TX** 筛选。
- **发包：** 在隔离台架的 **Send frame** 填写十六进制 ID 和载荷，按需勾选 **Extended**、**FD**、**BRS**，点 **Send**，在对端确认收到。
- **协议与信号：** 未知协议选 **Raw CAN**；已知是经典 J1939 时选 **SAE J1939** 查看报头；有 DBC 或厂商字段表时用 **Import DBC…** 或 **Manual Setup…**。可导入仓库中的 `bench.dbc`，解析 8 字节经典 CAN 标准帧 `0x530` 的 `Position` 和 `Sequence`。
- **详情与曲线：** 双击 **Live Trace** 中的报文，在 **Plot signal** 选择原始字节或解码信号。可直接使用已保留的匹配报文，勾选 **Follow this CAN ID** 后继续追加。
- **CSV：** **Record…** 持续录制；**Export CSV…** 导出筛选结果；断开后用 **Open CSV…** 离线查看本应用生成的 CSV。

**开发者文档**

- [CAN 接线说明](docs/接线说明.md)
- [Quectel Pi 平台资源](https://github.com/Quectel-Pi/)

---

## 项目结构

```text
demo-can-bus-analyzer/
├── assets/            # 界面截图、接线示意和演示视频
├── can_demo/          # PySide6 界面、SocketCAN 收发、报文解析与 CSV
├── docs/              # CAN 接线说明
├── bench.dbc          # 0x530 信号解析示例
├── requirements.txt  # Python 依赖
├── install.sh         # 一键安装与菜单注册
├── run_start.sh       # 图形应用启动入口
├── README.md          # 英文 README
└── README_zh.md       # 中文 README
```

---

## 报告问题

欢迎在[移远 Quectel Pi 官方论坛](https://forumschinese.quectel.com/c/quectel-pi/58)咨询，或在 [GitHub Issues](https://github.com/weltonjiang/demo-can-bus-analyzer/issues)反馈问题。请附上系统版本、收发器型号、两端 CAN 模式和速率，以及 `ip -details link show can0` 的输出。欢迎提交 Pull Request。
