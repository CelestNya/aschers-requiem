# 灰烬余晖（Aschers' Requiem）

Minecraft 1.7.10 · Forge 10.13.4.1614 的核科技主题整合包，以 HBM 的核科技（HBM-NTM 1.0.27_X5896）为核心，搭配 HQM 任务书提供章节式引导。

当前版本：**v0.4.3-ascherslink（联机网络栈 AschersLink 整合候选版，基于 v0.4.2）**

## 下载

前往 [Releases](../../releases/latest) 下载最新发布的整合包 zip（约 110 MB，CurseForge 整合包格式，可直接拖入 PCL2 窗口安装）。本候选版的预构建 zip 与实测报告见对应 PR 描述及 `CelestNya/aschers-requiem` 的预发布。

## 环境要求

- Windows 64 位
- Java 8（64 位）
- 启动器：PCL2（推荐，支持直接拖入 zip 安装；其他支持 1.7.10 Forge 的启动器也可手动安装）

## 安装步骤

1. 把整合包 zip **直接拖进 PCL2 窗口**，等待它识别为整合包。
2. 确认安装后，PCL2 会自动下载 Minecraft 1.7.10 与 Forge 10.13.4.1614，并把包内 `overrides/`（mods、config、光影等）释放到版本「灰烬余晖」。
3. 启动游戏前确认使用 **Java 8（64 位）**，且不要添加 `-Dfile.encoding=UTF-8`。
4. 进入游戏后**新建世界**，进入存档会自动收到任务书；打开任务书首页即为自定义封面，翻开即可看到序章、第一章、第二章与第三章任务（开启版本隔离时中文显示最稳妥）。

手动安装（可选）：zip 内 `overrides/` 就是完整的 `mods/`、`config/`、`falsepattern/`、`resourcepacks/`、`shaderpacks/` 与 `options.txt`，可自行解压到隔离的版本目录。

## 内容

- 游戏版本：Minecraft 1.7.10 / Forge 10.13.4.1614
- 核心 mod：HBM 的核科技（HBM-NTM 1.0.27_X5896）、HQM 任务书（The Journey 4.4.4）、Iron Backpacks、Storage Drawers
- 辅助 mod（共 32 个 jar，全部随包内置）：NotEnoughItems、JourneyMap 小地图、Mouse Tweaks、Inventory Tweaks、ShoulderSurfing、Waila/Wawla、SmoothFont、InputFix、I18nUpdateMod、AromaBackup、Angelica、Food Addition（羊肉等食物）、Backhand Unofficial（副手）、Lumy Skin Patch（皮肤修复）等，以及补丁 `AschersRequiem-FullscreenFix-1.0.jar`、`ascherslink-0.1.0+1.7.10-forge.jar`
- 任务共 73 个，章节之间按主线串联解锁：
  - **序章 10 个**：从石镐到钢板，带玩家完成 NTM 入门；
  - **第一章 29 个**：主线 21 个（铁砧、拔丝、高炉、坩埚铸造、电路与焊接，为石油线做准备）+ 支线 8 个（赤铁矿/孔雀石熔炼、青金石→钴工具、太阳能发电）；
  - **第二章 17 个**：主线 9 个（高速合金钻头 → 钻油塔 → 大型锅炉 → 炼油厂 → 化工厂 → 聚合物 → 离心机 → Desh 锭 → 催化裂化塔）+ 支线 8 个（分馏工艺、重油分馏 I/II/III、柴油发电、天然气火炬、便宜塑料（电木）、油品罐区）；
  - **第三章 17 个**：主线 10 个（合成橡胶 → 更猛的发电机（工业内燃机） → 慢化与吸收（石墨/硼） → 核燃料棒 → 锆诺克斯核反应堆 → 工业汽轮机 → 压力增产（水力压裂塔） → 向下钻探（大型采矿钻机） → 矿物清洗 → 矿物酸浸）+ 支线 7 个（辐射检测与防护、增殖燃料、核废料处理、锕系基岩矿、有机溶剂、洗矿废水电解回收）。
- 画面：内置 2 个光影包（BSL v10.1.9、Complementary Reimagined r5.10.1），默认启用 Complementary Reimagined r5.10.1；附带汉化资源包；任务书首页自定义封面。
- 定制补丁：HQM 与 QuestSheets 为修补版（任务图标显示所需数量、检测类任务实时进度、铁砧/铅砧任选判定、`/qs load` / `/qs save` 任务表导入导出、跨章节前置解锁等）；请勿用原版 jar 覆盖 `mods/` 中的 `[困难任务] HQM-The Journey-4.4.4.jar` 与 `QuestSheets-1.7.10-0.1.4.jar`。
- 全屏修复：1.7.10 自带的 LWJGL 2.9.1 在部分多显示器 / 虚拟显示器环境下按 F11 全屏会卡死整机（显示模式枚举耗时 10 秒以上甚至 30~60 秒）。`mods/AschersRequiem-FullscreenFix-1.0.jar` 是 coremod，启动时把全屏模式解析改为直接采用桌面显示模式，绕开慢枚举；对 LWJGL 2.9.1 与 2.9.4 均生效，请勿删除。

- 联机优化（AschersLink）：`mods/ascherslink-0.1.0+1.7.10-forge.jar` 取代原 `AschersRequiem-NetFix-1.0.jar`，是基于 Keel 1.7.10 fork（MIT）的单私有整合模组：合并 NetFix 的实用补丁思路（TCP_NODELAY、读超时放宽、5 字节帧长 varint、每 tick 收包上限提升，改用精确方法签名 ASM 转换）、FastChunkCodec 的 libdeflate 本地压缩与 Better LAN 面板。默认 AUTO 开启 QUIC（自动回退 TCP）、自适应压缩与链路整形；实测收敛默认 `connect.tcpDelayMillis=1500`、`connect.quicTimeoutMillis=4000`、`compression.adaptive=true`，并修复了单次回退 TCP 就锁死链路 24 小时不用 QUIC 的记忆缺陷。双方都装时走完整优化链路；客户端可连接未装 AschersLink 的服务器（自动回退），新服务端也可接受未装的旧客户端。请勿再同时放入官方 Keel、独立 NetFix 或 FCC jar。
- 皮肤修复：`mods/LumySkinPatch-1.0.13.jar` 为纯客户端模组，修复 1.7.10 旧皮肤服务器失效导致的正版无皮肤 / 默认皮肤问题，并支持局域网主机皮肤（外层与纤细手臂受旧协议限制不显示）。
- 副手与食物：`backhand-1.9.2.jar` 提供 1.7.10 副手（默认 F 键切换主副手）；`Food.Addition-2.4.jar` 提供羊肉等食物（默认关闭草掉小麦、红糖、烤制食物等会破坏开局节奏的选项）；汉化资源包 `AschersRequiem-zh_CN-Patch.zip` 补全 Angelica 设置界面等中文并修复字体测试界面崩溃，默认启用。

## 说明

- 当前包含序章、第一章、第二章与第三章体验内容，后续章节开发中。
- 章节解锁关系：完成序章「钢板」解锁第一章「砧上添钢」；完成第一章「霉菌雷达」解锁第二章「高速合金钻头」；完成第二章「催化裂化」解锁第三章「合成橡胶」。
- 第二章已移除原「更多塑料I」（橡胶）任务，「合成橡胶」移至第三章主线第 1 个任务；原「更多塑料II」更名为「便宜塑料」。
- 若此前装过旧版本，本包会安装为同名版本「灰烬余晖」（覆盖该版本目录，存档不受影响）；由于任务调整与新增，旧存档中的任务进度可能错位，建议新建世界体验。
- 整合包为非商业同好分享；其中各 mod 版权归原作者所有，请勿用于商业用途。
- 遇到问题或有建议，欢迎提交 Issue。

## 联机网络栈说明（AschersLink）

- **开服与联机**：服务端与客户端使用同一个整合包即可，无需额外安装 Keel、独立 NetFix 或 FCC jar。原版「对局域网开放」面板已扩展端口、最大人数、白名单与在线模式/正版验证设置；进入游戏后可通过网络设置界面（游戏选项与局域网面板入口）的高级页逐项覆盖 AUTO 默认（差值生效，重置恢复 jar 内置 AUTO 默认），也可使用服务端/玩家命令 `/ascherslink status|get|set|reset`（管理权限）。
- **热生效边界**：`connect.tcpDelayMillis`、`compression.adaptive` 等连接级参数对新连接立即生效；`quic.congestion`（拥塞算法）与 `quic.resumeGraceSeconds`（流恢复宽限）在监听器创建时绑定，服务端改动后需重新开局域网/重启服务端生效。
- **兼容与共存红线**：不要再把官方 Keel jar、`AschersRequiem-NetFix-1.0.jar`、`fastchunkcodec-1.0.jar` 与 AschersLink 放进同一个 `mods/`。
- **实验方法、变量控制与数据口径**：详见 `docs/AschersLink_M3实验方法与整合包验收报告_2026-12-31.md`（含弱网模型近似边界、样本量、测量勘误、有效性边界与可复现构建脚本 `scripts/build_ascherslink_release.py`）。
