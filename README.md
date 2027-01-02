# 灰烬余晖（Aschers' Requiem）

> **Fork 提示（CelestNya/aschers-requiem）**：下方“上游原文”段保留 `v0.4.2-cf.zip` / Java 8 的旧说明，仅作上游版本历史。本 fork 的**当前候选版**为 `v0.4.3` PCL 单包（JDK21 + 分代 ZGC，35 个模组 jar，含 Hodgepodge 2.8.43-pre），产物由下方命令在本地构建并校验，尚未建 v0.4.3 Release 或上传该资产；当前构建与校验说明见下方「AschersLink 定制版」。「上游原文」以下到分隔线 `---` 为上游原文，不作改动。

Minecraft 1.7.10 · Forge 10.13.4.1614 的核科技主题整合包，以 HBM 的核科技（HBM-NTM 1.0.27_X5896）为核心，搭配 HQM 任务书提供章节式引导。

当前版本：**v0.4.2 · 序章 + 第一章 + 第二章 + 第三章体验版（联机优化与皮肤修复）**

## 下载

前往 [Releases](../../releases/latest) 下载 `aschers-requiem-v0.4.2-cf.zip`（约 108 MB，CurseForge 整合包格式，可直接拖入 PCL2 窗口安装）。

## 环境要求

- Windows 64 位
- Java 8（64 位）
- 启动器：PCL2（推荐，支持直接拖入 zip 安装；其他支持 1.7.10 Forge 的启动器也可手动安装）

## 安装步骤

1. 把 `aschers-requiem-v0.4.2-cf.zip` **直接拖进 PCL2 窗口**，等待它识别为整合包。
2. 确认安装后，PCL2 会自动下载 Minecraft 1.7.10 与 Forge 10.13.4.1614，并把包内 `overrides/`（mods、config、光影等）释放到版本「灰烬余晖」。
3. 启动游戏前确认使用 **Java 8（64 位）**，且不要添加 `-Dfile.encoding=UTF-8`。
4. 进入游戏后**新建世界**，进入存档会自动收到任务书；打开任务书首页即为自定义封面，翻开即可看到序章、第一章、第二章与第三章任务（开启版本隔离时中文显示最稳妥）。

手动安装（可选）：zip 内 `overrides/` 就是完整的 `mods/`、`config/`、`falsepattern/`、`resourcepacks/`、`shaderpacks/` 与 `options.txt`，可自行解压到隔离的版本目录。

## 内容

- 游戏版本：Minecraft 1.7.10 / Forge 10.13.4.1614
- 核心 mod：HBM 的核科技（HBM-NTM 1.0.27_X5896）、HQM 任务书（The Journey 4.4.4）、Iron Backpacks、Storage Drawers
- 辅助 mod（共 32 个 jar，全部随包内置）：NotEnoughItems、JourneyMap 小地图、Mouse Tweaks、Inventory Tweaks、ShoulderSurfing、Waila/Wawla、SmoothFont、InputFix、I18nUpdateMod、AromaBackup、Angelica、Food Addition（羊肉等食物）、Backhand Unofficial（副手）、Lumy Skin Patch（皮肤修复）等，以及补丁 `AschersRequiem-FullscreenFix-1.0.jar`、`AschersRequiem-NetFix-1.0.jar`
- 任务共 73 个，章节之间按主线串联解锁：
  - **序章 10 个**：从石镐到钢板，带玩家完成 NTM 入门；
  - **第一章 29 个**：主线 21 个（铁砧、拔丝、高炉、坩埚铸造、电路与焊接，为石油线做准备）+ 支线 8 个（赤铁矿/孔雀石熔炼、青金石→钴工具、太阳能发电）；
  - **第二章 17 个**：主线 9 个（高速合金钻头 → 钻油塔 → 大型锅炉 → 炼油厂 → 化工厂 → 聚合物 → 离心机 → Desh 锭 → 催化裂化塔）+ 支线 8 个（分馏工艺、重油分馏 I/II/III、柴油发电、天然气火炬、便宜塑料（电木）、油品罐区）；
  - **第三章 17 个**：主线 10 个（合成橡胶 → 更猛的发电机（工业内燃机） → 慢化与吸收（石墨/硼） → 核燃料棒 → 锆诺克斯核反应堆 → 工业汽轮机 → 压力增产（水力压裂塔） → 向下钻探（大型采矿钻机） → 矿物清洗 → 矿物酸浸）+ 支线 7 个（辐射检测与防护、增殖燃料、核废料处理、锕系基岩矿、有机溶剂、洗矿废水电解回收）。
- 画面：内置 2 个光影包（BSL v10.1.9、Complementary Reimagined r5.10.1），默认启用 Complementary Reimagined r5.10.1；附带汉化资源包；任务书首页自定义封面。
- 定制补丁：HQM 与 QuestSheets 为修补版（任务图标显示所需数量、检测类任务实时进度、铁砧/铅砧任选判定、`/qs load` / `/qs save` 任务表导入导出、跨章节前置解锁等）；请勿用原版 jar 覆盖 `mods/` 中的 `[困难任务] HQM-The Journey-4.4.4.jar` 与 `QuestSheets-1.7.10-0.1.4.jar`。
- 全屏修复：1.7.10 自带的 LWJGL 2.9.1 在部分多显示器 / 虚拟显示器环境下按 F11 全屏会卡死整机（显示模式枚举耗时 10 秒以上甚至 30~60 秒）。`mods/AschersRequiem-FullscreenFix-1.0.jar` 是 coremod，启动时把全屏模式解析改为直接采用桌面显示模式，绕开慢枚举；对 LWJGL 2.9.1 与 2.9.4 均生效，请勿删除。

- 联机优化：`mods/AschersRequiem-NetFix-1.0.jar` 是自研 coremod，针对 1.7.10 联机（尤其是异地穿透 / FRP / 加速器等高延迟链路）做了四组补丁：开启 TCP_NODELAY（消除小包 40~200ms 粘滞延迟）、读超时 20/30 秒延长到 120 秒、协议帧长 varint 扩为 5 字节（突破单包 2 MiB 上限）、每 tick 收包上限 1000→5000，并兜底把 `fml.readTimeout` 设为 120 秒。小包线上格式与原版一致；双方都装时体验最佳，对端未装也能正常连接。请勿删除。
- 皮肤修复：`mods/LumySkinPatch-1.0.13.jar` 为纯客户端模组，修复 1.7.10 旧皮肤服务器失效导致的正版无皮肤 / 默认皮肤问题，并支持局域网主机皮肤（外层与纤细手臂受旧协议限制不显示）。
- 副手与食物：`backhand-1.9.2.jar` 提供 1.7.10 副手（默认 F 键切换主副手）；`Food.Addition-2.4.jar` 提供羊肉等食物（默认关闭草掉小麦、红糖、烤制食物等会破坏开局节奏的选项）；汉化资源包 `AschersRequiem-zh_CN-Patch.zip` 补全 Angelica 设置界面等中文并修复字体测试界面崩溃，默认启用。

## 说明

- 当前包含序章、第一章、第二章与第三章体验内容，后续章节开发中。
- 章节解锁关系：完成序章「钢板」解锁第一章「砧上添钢」；完成第一章「霉菌雷达」解锁第二章「高速合金钻头」；完成第二章「催化裂化」解锁第三章「合成橡胶」。
- 第二章已移除原「更多塑料I」（橡胶）任务，「合成橡胶」移至第三章主线第 1 个任务；原「更多塑料II」更名为「便宜塑料」。
- 若此前装过旧版本，本包会安装为同名版本「灰烬余晖」（覆盖该版本目录，存档不受影响）；由于任务调整与新增，旧存档中的任务进度可能错位，建议新建世界体验。
- 整合包为非商业同好分享；其中各 mod 版权归原作者所有，请勿用于商业用途。
- 遇到问题或有建议，欢迎提交 Issue。

---

## AschersLink 定制版（本 fork `CelestNya/aschers-requiem` 维护说明）

> 上面主体内容与上游 `LeHon-HCl/aschers-requiem` 原版 README 保持一致，避免上游更新 README 时产生冲突。本节说明本 fork 的定制版如何分发与构建。

- **定位**：本 fork 是「在官方整合包基础上用 AschersLink 替换原 `AschersRequiem-NetFix-1.0.jar`」的**配方与构建仓**。按上游惯例，约 110 MB 的整合包 zip 属于构建产物，只发布在本 fork 的 [Releases](https://github.com/CelestNya/aschers-requiem/releases)，不提交进 git。
- **当前候选版**：`v0.4.3` PCL 单包（基于 **`v0.4.2-perf`** 性能基座，完整保留 Lumi 与 TickIndex；FCC 的 libdeflate 已内置于 AschersLink，NetFix 被替换，共 35 个模组 jar，其中包含新合入的 `hodgepodge-2.8.43-pre.jar` 与 ZGC 特性配置；JDK21 + RFB + lwjgl3ify 3.1.3 + Netty 4.1.93 库层由 `PCL/Setup.ini` 与 Maven 坐标声明；`Setup.ini` 写入 `VersionAdvanceGC:1`，由 PCL 在 Java 21 的 `[21,22)` 下选择分代 ZGC）。当前钉 AschersLink `b7761b6` / jar SHA-256 `889dfa15…cdaf`（1,939,472 B），输出 `aschers-requiem-v0.4.3-pcl.zip` 的预期 SHA-256 为 `410e52e4…e583`（130,911,196 B，197 条目）。
  - 注意：旧预发布 `v0.4.3-ascherslink` 曾误用上游非 perf `v0.4.2` 基座导致丢失 Lumi/TickIndex，**已作废**，勘误与验收证据见 `docs/AschersLink_perf基座恢复说明.md`。
  - 上游 PR #1 已主动撤回，待本 fork 内整理与审计完成、实测达标后再评估是否向上游提交。
- **配方文件**：根目录 `pack-recipe.json` 用文本明确记录基座上游 zip 的 SHA-256、移除/加入的模组、模组 jar 的来源 commit 与 SHA-256、`replacement_mods`/`extra_overrides` 的输入与哈希，以及预期输出 `aschers-requiem-v0.4.3-pcl.zip` 的 SHA-256。
- **可复现构建（PCL 单包，当前交付）**：

  ```bash
  python -X utf8 scripts/build_pcl_single_pack.py \
    --lab-dir /path/to/mc_opt/jdk21_fork \
    --base-zip /path/to/aschers-requiem-v0.4.2-perf.zip \
    --al-jar /path/to/ascherslink-0.1.0+1.7.10-forge.jar \
    --out-dir ./build/v0.4.3-pcl
  ```

  脚本读取根目录 `pack-recipe.json`，默认版本参考 JSON 为仓库内 `scripts/reference/pcl_single_pack_1.7.10.json`（不读取本机真实 PCL2 实例）。`--lab-dir` 可用环境变量 `PACK_PCL_LAB_DIR` 代替；`--base-zip`/`--al-jar` 默认相对整合包父目录的 `runtime/jdk21_lab/base/` 与 `dist/`，在独立 worktree 或其他机器请显式传入。基座 zip、AschersLink jar、`replacement_mods`、`extra_overrides`、lab 资产与参考 JSON 均先复制到私有快照；其中基座、AschersLink、替换/附加输入和配方 `lab_input_sha256` 固定值（reference JSON、classpath、version.json、java9args、lwjgl3ify 与 2 个 compat jar）会校验 SHA-256，缺失或格式错误的必填 `sha256` 直接失败（`--no-verify-output-hash` 也不能跳过）；未固定的 lab 输入只记录哈希；输入路径不得逃出仓库根，目标路径不得为绝对路径或含 `..`，`extra_overrides` 不得写入 `mods/`、`PCL/` 或版本 JSON/jar。`extra_mods` 是除 AschersLink 之外额外合入的固定模组（当前为 `hodgepodge-2.8.43-pre.jar`，输入 `pack_inputs/mods/hodgepodge-2.8.43-pre.jar`，SHA-256 `d0a38466…2541`，1,436,348 B），同样经私有快照、必填 SHA-256、目标路径与字节数校验后复制到 `mods/`。验证用 Hodgepodge 配置随 `extra_overrides` 写入版本身份目录 `config/hodgepodge.cfg` 与 `config/hodgepodgeEarly.properties`（均固定 SHA-256）。

  **逐字节复现要求 CPython 链接标准上游 zlib，而非 zlib-ng**：本机实测 Python 3.14.3 / zlib 1.3.2（msys2 `D:/Dev/msys2/ucrt64/bin/python.exe`）重建得到配方预期 `410e52e4…e583`（130,911,196 B）；默认 Python 3.15 / zlib-ng 1.3.1.zlib-ng 会生成不同压缩流（`40fa1d17…3860`），脚本会报错并提示，且不发布 zip。仅需检查非发布构建时才加 `--no-verify-output-hash`。校验产物：`python -X utf8 scripts/verify_pcl_single_pack.py --zip <zip>`。回归测试：`python -X utf8 -m unittest scripts.test_build_ascherslink_release scripts.test_build_pcl_single_pack`（10 + 19 项）。
- **历史/备用：CurseForge 格式构建器（`scripts/build_ascherslink_release.py`）**：2027-01-02 上午之前使用，输出 `-cf.zip`，脚本与 9 项回归仍保留。它把基座 `overrides/` 铺平并重写 `manifest.json`、`modlist.html`，**不能**用于产出当前 PCL 单包或校验其 `expected_output_sha256`；仅在有需要恢复 CF 格式时参考。命令示例：

  ```bash
  python -X utf8 scripts/build_ascherslink_release.py \
    --base-zip /path/to/aschers-requiem-v0.4.2-perf.zip \
    --al-jar /path/to/ascherslink-0.1.0+1.7.10-forge.jar \
    --out-dir ./build/v0.4.3-cf \
    --out-zip ./build/aschers-requiem-v0.4.3-cf.zip
  ```
- **第二轮（2027-01-02）新增配方字段**：`replacement_mods` 用 `pack_inputs/mods/` 中的新 jar 替换基座自带模组（当前为 `tickindex-1.0.jar`，SHA-256 `6b84ddf5…713f`，preInit 默认不再运行重型 selfTest/预链接，诊断用 `-Dtickindex.selfTest=true`）；`extra_overrides` 把 `pack_inputs/falsepattern/` 的 JDK21 依赖缓存（`xyz.wagyourtail.jvmdowngrader-jvmdowngrader-java-api-1.3.5-downgraded-17.jar` 及 `.sha512`）写入 `overrides/falsepattern/`（`downgraded-8` 仍保留）。2027-01-02 晚些的 ZGC/Hodgepodge feat 追加：`extra_mods` 合入已验证的 `hodgepodge-2.8.43-pre.jar`（34 → 35 个模组 jar），PCL 构建器在 `Setup.ini` 写入 `VersionAdvanceGC:1`（分代 ZGC feat，不向 `VersionAdvanceJvm` 注入 GC 参数），并带入 `pack_inputs/config/` 的 `hodgepodge.cfg`（79,801 B，`bec822eb…a1c85`）与 `hodgepodgeEarly.properties`（244 B，`1f8461bb…6f9c`）。`pack_inputs/` 与 `pack-recipe.json` 的 SHA-256 均为构建硬校验输入。
- **输入来源**：`ascherslink-0.1.0+1.7.10-forge.jar` 由 `--al-jar` 传入，不提交进仓库，对应 `vendor/AschersLink` @ `b7761b6`（PR #2 分支 `fix/mainline-jdk21-review` 的 `:platform:legacy:1.7.10-forge:build` 产物，1,939,472 字节，SHA-256 `889dfa15…cdaf`）；`pack_inputs/mods/tickindex-1.0.jar` 为 TickIndexer 源码（工作机 `mc_opt/tickindex`，非 git 仓库）以 `python build.py` 重建的产物；`pack_inputs/falsepattern/` 两份文件来自 JDK21 实机 DepLoader 缓存并经 `.sha512` 校验。基座 `aschers-requiem-v0.4.2-perf.zip`（SHA-256 `dfa47c3f…8bef`）不随仓库分发，本轮曾从本机回收站恢复后放入 `runtime/jdk21_lab/base/` 作为构建输入。
- **JDK21 库层交付形态**：`aschers-requiem-v0.4.3-pcl.zip` 为 PCL 普通压缩包单包（顶层 `versions/灰烬余晖/` 与 `libraries/`），版本 JSON 与 Maven 库坐标已包含 JDK21 + RFB + lwjgl3ify 3.1.3 + Netty 4.1.93 全套（77 个 `libraries`）；仅 3 个自建兼容件随包，标准库由 PCL 内建补库。`PCL/Setup.ini` 选择 Java `[21,22)` 并写 `VersionAdvanceGC:1` 启用分代 ZGC，`PCL/config.json` 设 `InstanceMigratedJava: true`，不打包 JDK。本配方中的 `replacement_mods` / `extra_mods` / `extra_overrides` 也已纳入单包（TickIndex 瘦身、`downgraded-17` 缓存、Hodgepodge 2.8.43-pre 与其验证用配置）。
- **分支约定**：`main` 为本 fork 定制版配方与文档主线；`upstream` remote 仅用于只读跟踪上游，已在本地配置禁止向 `upstream` 推送（push URL 设为 `DISABLED`）。
- **文档入口**：
  - perf 基座恢复与失误勘误（必读）：`docs/AschersLink_perf基座恢复说明.md`
  - 审计交接与基准勘误（含已撤回结论，优先阅读）：`docs/AschersLink_审计交接与基准勘误_2027-01-01.md`
  - M3 实验方法与整合包验收报告：`docs/AschersLink_M3实验方法与整合包验收报告_2026-12-31.md`
  - 构建与复现脚本说明：`scripts/ascherslink_bench/README.md`

### 仓库关系：主仓 + 子模块（固定模组版本）

本仓库是整合包主仓，通过 git 子模块把模组源码固定在确切 commit 上：

- 子模块路径：`vendor/AschersLink` → `https://github.com/CelestNya/Keel.git`（分支提示 `ascherslink-1.7.10`，真正生效的是钉死的 commit SHA）。
- **双保险固定版本**：
  1. 子模块钉死模组**源码 commit**（子模块绝不自动跟随模组分支更新）；
  2. `pack-recipe.json` 钉死实际装进整合包的 **jar 文件 SHA-256**（以及可选的 `jar_url`）。
  - 校验：CF 构建器强制校验子模块当前 HEAD 等于配方中的 `source_commit`；当前 PCL 构建器校验传入 `--al-jar` 的 jar 哈希等于配方 `sha256`、字节数等于 `bytes`（不检查子模块 HEAD，升级时需自行保证子模块与配方同步）。
- **开发者拉取本仓**：用 `git clone --recursive https://github.com/CelestNya/aschers-requiem.git`；已 clone 的仓库执行一次 `git submodule update --init`。普通玩家只下载 Release 的整合包 zip，无需关心子模块。
- **升级模组的标准流程（模组更新由整合包主动吸收）**：
  1. 模组在模组仓开发、验证并 push 到 `CelestNya/Keel`；定版打模组 tag（如 `al-0.2.0`），把测过的正式 jar 传到该 tag 的模组 Release 资产。
  2. 在本仓内执行 `cd vendor/AschersLink && git fetch origin && git checkout <新模组commit或tag>` 后回到仓库根目录。
  3. 更新 `pack-recipe.json` 里的 `source_commit`、jar `sha256`（若模组 Release 已上传 jar 则同时填 `jar_url`）和预期的 `target_version` / `expected_output_sha256`。
  4. 跑 `scripts/build_pcl_single_pack.py --lab-dir <lab> ...`（可加 `--no-verify-output-hash` 首次获取新 zip 哈希并回填配方），提交一个独立的“升级模组到 X” commit，打整合包 tag，把构建出的 zip 发到本仓 Release。

### 建 worktree 的规范位置与命令

- **公共 worktree 目录**：统一放在仓库外面的 `D:\Projects\worktrees\` 下，不要把 worktree 建在别的 git 仓库内部，也不要和测试运行目录 `runtime\` 混用。
- **规则**：同一个分支不能同时被两个 worktree checkout。所以给 worktree 加新功能分支时统一用 `-b feat/<名字>` 新建分支（基于主线最新提交）。
- **模组仓 worktree**（主工作区在 `D:\Projects\aschers-requiem\mod`，基线 worktree 在 `keel-baseline-wt`）：

  ```bash
  git -C D:/Projects/aschers-requiem/mod worktree add D:/Projects/worktrees/mod-<名字> -b feat/<名字> ascherslink-1.7.10
  ```

- **整合包仓 worktree**（主工作区在 `D:\Projects\aschers-requiem\pack`）：

  ```bash
  git -C D:/Projects/aschers-requiem/pack worktree add D:/Projects/worktrees/pack-<名字> -b feat/<名字> main
  # 若该 worktree 里需要子模块源码：
  git -C D:/Projects/worktrees/pack-<名字> submodule update --init
  ```

- **用完移除**：用 `git -C <主仓路径> worktree remove D:/Projects/worktrees/<目录>` 标准移除（不要直接删文件夹；若已手删，执行一次 `git worktree prune` 清理登记）。

## 当前状态对齐（2027-01-02 10:35）

- 本 fork 当前交付为 `v0.4.3` PCL 单包：`pack-recipe.json` 与 `vendor/AschersLink` 钉 AschersLink `b7761b6`（分支 `fix/mainline-jdk21-review`）/ jar SHA-256 `889dfa15…cdaf`（1,939,472 B）；输出 `aschers-requiem-v0.4.3-pcl.zip` 预期 SHA-256 `410e52e4…e583`（130,911,196 B，197 条目、35 个模组 jar（含 Hodgepodge 2.8.43-pre）、77 个 `libraries`）；`PCL/Setup.ini` 选择 Java `[21,22)` 并写 `VersionAdvanceGC:1` 启用分代 ZGC，不再要求 Java 8。
- 上面「上游原文」段（Java 8 / `v0.4.2-cf.zip`）仅为上游历史，旧 `-cf.zip` 构建流程标注为历史/备用。旧状态值 `55e181b` / `3115ae3d…` / `668f8888…`（旧 jar 字节数配方曾记 1,929,801 B、历史文档写 1,929,633 B，均属旧钉版）已被后续提交取代，不再代表当前状态。
- **移交总索引**：`D:\Projects\aschers-requiem\docs\INDEX.md`；全部手尾留档：`D:\Projects\aschers-requiem\docs\HANDOFF_2027-01-02.md`；会话过程时间线：`mc_opt\HANDOFF.md`。
