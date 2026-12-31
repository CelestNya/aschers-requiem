# AschersLink 弱网与整合包基准复现脚本说明

本目录收录产生 `docs/AschersLink_M3实验方法与整合包验收报告_2026-12-31.md` 中数据的原始测试工具。所有测试均须在与玩家真实实例隔离的 gameDir 中进行，**切勿在正式游戏实例目录上跑**。

## 目录结构

- `weaknet_relay.py`：纯 Python 标准库实现的 UDP + TCP 弱网中继器。可独立运行/导入，无第三方依赖。
  - UDP：单 socket 收发，令牌桶限速、`heapq` 定时投递、`delay_ms + U(0, jitter_ms)` 延迟、双向独立伯努利丢包、`max_queue_s` 尾弃、`cs_drop_next` 首包丢失、`blackhole`（全向断流）与 `udp_blackhole`（仅断 UDP）。
  - TCP：双 pump 线程，令牌桶限速、段延迟与 RTO 停顿模拟；黑洞时暂停 `recv` 靠背压蓄流（不丢字节）。
- `reference/`：实验当天在开发机上实际执行的完整脚本与参考探针源码（**归档原样保留**，便于审计测量逻辑；其中的 gameDir/端口/路径常量在 `al_smoke.py`（未随包附带，属测试机基础设施）与 `al_lab_common.py` 中写死，跨机器复现需先改这些路径常量）。
  - `al_m3_clean.py`：M3 第一轮干净矩阵（含预检 `STALLWATCH` 门禁、握手矩阵、4 Mbps 带宽矩阵、黑洞与 Cubic 对照）。
  - `al_m3_refine.py`：M3 第二轮精细矩阵（2 Mbps 饱和 ABAB 交替 `adaptive` 对照、细粒度 `tcpDelay` 权衡、`udp_blackhole` TCP 回退代价、固定 QUIC 的 12/15/17s 黑洞）。
  - `al_lab_common.py`：共用的宿主/客户端启动、AUTO 清理、断开与跳点辅助函数。
  - `al_release_verify.py`：最终整合包 CF zip 验收（zip 差异审计、零测试 jar 纯净启动、双向兼容、`ABBA BAAB` 冷客户端包级 A/B）。
  - `AlGuiProbe.java`：测试专用观察/控制探针源码（不进入发行 zip），包含 `QSTATS`、`LOADED25`（排除 `EmptyChunk` 占位对象的真实区块计数）、`DISCONNECT`（显式关闭 Netty Channel）、`STALLWATCH`、`CPUWATCH`、`SQUEUE` 等命令。
  - `ast_undef_check.py`：Python 脚本全局未定义名静态检查器（实验纪律工具）。

## 最小独立复现中继行为示例

```python
from weaknet_relay import WeakNetRelay
# 监听本地 28950（UDP+TCP），转发到目标服务端 28855
r = WeakNetRelay(28950, 28855)
r.configure(delay_ms=45, jitter_ms=20, loss=0.03, cs_rate_bps=4_000_000, sc_rate_bps=4_000_000)
# ... 客户端连接 127.0.0.1:28950 ...
snap = r.snapshot()  # 含 sc/cs out_bytes、drop_loss、drop_queue、delay_p50/p95/max_ms、tcp_sc_bytes
r.close()
```

## 2027-01-01 追加：审计勘误与官方口径对打参考脚本

- 详细勘误（含旧巡回数据作废原因）见 `docs/AschersLink_审计交接与基准勘误_2027-01-01.md`。
- 新增 `reference/bench_official_claims_v3.py` + `analyze_official_v3.py` + `pregen_query.py`：对齐官方对称 2 Mbps/80ms/0 丢包口径的三组（无优化 / 原版 Keel / AschersLink）对打，以及 N 客户端人数-吞吐测试。
  - 归档版 `bench_official_claims_v3.py` 已修正 `load_per_client_mib` 漏加上行增量的公式笔误（新增 `load_per_client_mib_fixed` 键）；落盘的 `keel_official_results_v3.json` 中该字段仍为旧公式值。
  - 运行该脚本需测试机上的 `win_ports.py`（在 `mc_opt/scripts/` 下，未随包附带）以及 `build_probe.py` 编译出的实验室探针 jar（`asm_check` 源码已更新至含 `LOADLIST`/`streamTx` 版本并归档在 `reference/`）。
- `reference/al_keel_vs_ascherslink.py` 文件头已加作废警告：其 `do_tour` 巡回判据有误，仅保留用于核对历史原始 JSON，切勿复用其巡回指标。
