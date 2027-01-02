# 基座失误勘误与 perf 血统恢复说明

日期：2027-01-01

## 1. 失误定性

此前打包的 `v0.4.3-ascherslink`（SHA-256 `b78e851f...`）基座选错：用了上游官方 `v0.4.2-cf.zip`（32 jar），而不是团队性能包基座 **`v0.4.2-perf`**（35 jar）。

### `v0.4.2-perf` 与官方 `v0.4.2` 的精确差异

经逐文件字节对比，`v0.4.2-perf.zip`（113,554,550 B，SHA-256 `dfa47c3f293f1dfcc315e4f6de8708fc9ada83552741b28f6cc4a24b86aa8bef`）与官方 `v0.4.2-cf.zip` **唯一的差异就是多 3 个模组 jar**，其余 185 个文件（含 `manifest.json`、全部配置）一字不差：

| 模组 jar | SHA-256 | 在 perf 版中的角色 | 在 AschersLink 定制版中的正确处理 |
|---|---|---|---|
| `fastchunkcodec-1.0.jar` | `76e2b447...` | FCC：libdeflate 区块 deflate 加速 | **不单独安装**——其 libdeflate 已内置于 AschersLink（`advanced.fcc.enabled` 默认 true），装两份会重复改 S21/S26 的 `deflate()` |
| `lumi-mc1.7.10-1.2.2.jar` | `27b82c72...` | Lumi 1.2.2：光照引擎优化 | **必须保留**（不属于 AschersLink 合并范围，之前被误丢） |
| `tickindex-1.0.jar` | `85ab5905...` | TickIndex：计划刻调度/空间索引（默认 `budget=true`） | **必须保留**（不属于 AschersLink 合并范围，之前被误丢） |

### 为什么之前仓库自检没发现

1. `v0.4.2-perf.zip` 只是本地脚本（`mc_opt/scripts/repack_v042_perf.py`）拼出的 zip，从未作为基座写进仓库配方或上传 Release，配方里只引用了上游官方 zip。
2. 旧配方只写 `remove_mods=[NetFix]` 和 `forbidden_mod_substrings`，没有正向声明 Lumi/TickIndex 必须存在；验收脚本只检查“jar 总数 == 32”，把错误的 32 jar 当成正确目标。
3. **连带影响（重要审计口径）**：此前所有 AschersLink 整合包级基准测试（包括官方 2M/80ms 三组对打里的 AschersLink 组）跑的都是**缺了 Lumi 和 TickIndex 的 32-jar 包**。后续若需代表完整 perf 包表现，应在恢复后的 34-jar 包上重测关键项。

## 2. 修正后的配方（`pack-recipe.json`）

- **基座**：`aschers-requiem-v0.4.2-perf.zip`，SHA-256 钉死为 `dfa47c3f...`（提供非 perf 基座会直接拒绝构建）。
- **移除**：`AschersRequiem-NetFix-1.0.jar`（网络栈被替换）、`fastchunkcodec-1.0.jar`（libdeflate 已内置进 AschersLink）。
- **加入**：`ascherslink-0.1.0+1.7.10-forge.jar`（SHA-256 `3115ae3d...`，子模块钉在 `55e181b`）。
- **新增 `required_mods` 正向硬门**：显式列出 Lumi 与 TickIndex 的文件名和 SHA-256，构建时缺一即报错、哈希不符即报错（本次故意删掉 Lumi、篡改 Lumi 字节、改用官方非 perf zip 三种反向测试均验证拦截成功）。
- **目标版本**：`v0.4.3`，共 **34 个模组 jar**。
- **输出 zip**：`aschers-requiem-v0.4.3-cf.zip`
  - 大小：115,237,956 B
  - 条目数：187
  - SHA-256：`79fe6e8ef6720f64f6060d4ab63e36635ded4e8f9192551a5294306efc658d1c`
  - 可复现性：两次独立临时目录构建 SHA-256 完全一致。

## 3. 本次验收结果（全部通过）

- **P0 zip 字节级审计**：与 `v0.4.2-perf.zip` 对比，严格只有：
  - 新增 `overrides/mods/ascherslink-0.1.0+1.7.10-forge.jar`
  - 删除 `overrides/mods/AschersRequiem-NetFix-1.0.jar` 与 `fastchunkcodec-1.0.jar`
  - 改动 `manifest.json`（版本号）与 `modlist.html`
  - 其余 185 个条目逐字节一致。
- **P1 纯净启动冒烟**：34 个 release jar 原样解出（`mods/` 零测试探针、零自定义 AL 配置），客户端正常进入主菜单，窗口标题 `Minecraft 1.7.10` 可见；日志确认 `KeelPlugin` 成功运行、`NetworkTransformer` 与 `AschersLinkTransformer` 注册、`LumiClassTransformer` 与 `TiClassTransformer` 注册、`lumi` 与 `tickindex` 收到 `FMLConstructionEvent`；`MixinApplyError=0`、`VerifyError=0`、`/FATAL]=0`，测试进程已清理（残留 0）。验证 JSON 见 `mc_opt/ab_lab/PERF_PACK_FIX_VERIFY.json`。
- **未做项（如实说明）**：本次只验证了纯净启动与模组共存，未重跑 34-jar 包的多人联机/弱网吞吐对打。

## 4. 验证边界与遗留提示

- **TickIndex 工业档验证边界**：其内部 `tickindex.budget` 默认值为 `true`（jar 字节码 `System.getProperty("tickindex.budget", "true")` 确认）。历史第 4 轮 ABBA 结论为“方向偏正但不显著、自身最大开销尖峰未达标”，随 perf 包保留是沿用既有 perf 基座决策，**不得单独把 TickIndex 写进已验证的性能宣传词**。
- **基座 zip 的长期可获取性**：`v0.4.2-perf.zip` 目前仍在本地 `releases/` 目录，尚未上传到远端 Release。在新机器仅凭 git 复现时需先取得该基座 zip 并核对上述 SHA-256；后续若确认发布流程，可将基座 zip 作为不可变资产挂到 fork 的独立基座 Release 并回填下载 URL。

## 当前状态对齐（2027-01-02 10:35）

- 本文前述“当前状态对齐（2027-01-01 22:50）”描述的是历史时点快照（当时 `pack` HEAD `287c313`、钉 `55e181b` / `3115ae3d…`、README 还要求 Java 8），**现已过时**，仅作为审计历史保留，各文档正文未回改。
- 当前交付为 `v0.4.3` PCL 单包：`pack-recipe.json` 与 `vendor/AschersLink` 钉 AschersLink `b7761b6` / jar SHA-256 `889dfa15…cdaf`（1,939,472 B），输出 `aschers-requiem-v0.4.3-pcl.zip` 预期 SHA-256 `b3df0a84…681b`（129,651,256 B，194 条目、34 个模组 jar、77 个 `libraries`），Java `[21,22)` 由 `PCL/Setup.ini` 选择；复现命令与 zlib 要求见本仓 `README.md`。
- 旧状态值 `55e181b` / `3115ae3d…` / `668f8888…`（旧 jar 字节数配方曾记 1,929,801 B、本文历史写 1,929,633 B）均已被后续提交取代，不再代表当前状态。
- **移交总索引**：`D:\Projects\aschers-requiem\docs\INDEX.md`；全部手尾留档：`D:\Projects\aschers-requiem\docs\HANDOFF_2027-01-02.md`；会话过程时间线：`mc_opt\HANDOFF.md`。
