# AschersLink 弱网参数收敛与整合包验收：实验方法、变量控制与有效性报告

- 日期：2026-12-31
- 作者账号：CelestNya（性能与联机优化负责）
- 源码提交：`CelestNya/Keel` 分支 `ascherslink-1.7.10`（上游基线 `chaoji233/Keel` MIT 许可 fork）
- 被测模组产物：`ascherslink-0.1.0+1.7.10-forge.jar`
  - 大小：`1,799,040` 字节
  - SHA-256：`3115ae3db20ca8da0b5d38e0bcaecf12b97e21e74f45cb1557b9a88f546add85`
- 被测整合包产物：基于官方上游 `v0.4.2` CurseForge zip（非本地 `perf` 实验版）构建的 `v0.4.3-ascherslink`
- 原始数据与脚本归档位置（开发机）：`mc_opt/ab_lab/AL_M3_CLEAN/`、`AL_M3_REFINE/`、`AL_RELEASE_VERIFY/`、`M4_DICT/`，脚本在 `mc_opt/scripts/`

> 本报告的核心原则：**所有结论连同其测量口径、变量控制手段、模型偏差和未控制的残余混淆一起给出**。凡测量口径有缺陷、样本量不足或某轮掉回 TCP 导致对照失效的，均在下文明确标出并撤回相应的过度解读，不拿瑕疵数据支撑默认参数。

---

## 1. 研究问题与假设

整合包联机场景以异地穿透 / FRP / 中继弱网为主。预先确定的指标优先级：

1. **弱网稳定度（第一优先）**：瞬时丢包 / 首 flight 受损 / NAT 抖动后，连接尽可能维持或恢复到 QUIC，不轻易永久弃用 QUIC，断流恢复不弹断线页。
2. **带宽（第二优先）**：受限下行管道下单位时间交付更多地形成块数据（等价原版未压缩负载吞吐、完成相同地形加载任务所需时间）。
3. **延迟（第三优先）**：满载时不让地形大包把交互与确认流量顶出长队（看 RTT 相对最小 RTT 的膨胀与中继出口端到端交付延迟）。

对应可证伪假设：

- H1：上游默认 `connect.tcpDelayMillis=250` 会在弱网（RTT 膨胀 + 抖动 + 丢包）下过早主动掐死 QUIC，使 QUIC 保持率趋近 0；适当增大 TCP 回退等待并同步放大 `connect.quicTimeoutMillis` 可提高 QUIC 保持率。
- H2：增大 `tcpDelayMillis` 的代价是「UDP 完全不通时回退 TCP 变慢」，该代价在 `t=1500ms` 量级仍可接受（总进服时间 < 4.5s）。
- H3：`compression.adaptive=true` 在**饱和受限链路**上降低 RTT 膨胀与排队延迟，且不明显牺牲有效吞吐。
- H4：拥塞控制 BBR 相比 Cubic 在地形批量传输中提供更高有效吞吐。
- H5：Keel 的 QUIC 流恢复（`resumeGraceSeconds` 配合 `idle_timeout=8s` 之外的重新拨号恢复原逻辑流）能在超过 8s 的全向 UDP 黑洞后存活且不弹断线。

---

## 2. 测试床拓扑、软硬件与版本事实

### 2.1 硬件与运行时

| 项目 | 实测值 / 配置 |
|---|---|
| CPU | 13th Gen Intel(R) Core(TM) i5-13450HX（未做物理核独占绑定） |
| 内存 | 31.8 GiB 物理内存（Windows 11/win32 宿主） |
| Java 运行时 | Eclipse Adoptium Temurin JRE `1.8.0_514`（64 位），路径 `C:\Program Files\Eclipse Adoptium\jre-8.0.514.1-hotspot\bin\java.exe` |
| 启动方式 | `net.minecraft.launchwrapper.Launch`（FML Tweaker），非官方启动器界面，固定 `accessToken` 占位、局域网离线验证（`onlineMode=false`） |
| 通用 JVM 参数 | `-Xverify:all -XX:+UseG1GC -XX:+PerfDisableSharedMem -Dlog4j2.formatMsgNoLookups=true -Dfml.queryResult=confirm -Dfml.doNotBackup=true` |
| 宿主（集成服务端）JVM | 普通 MC 客户端进程内加载单人世界后经 `SHARELAN` 开放局域网；`-Xmx6144m`；窗口 `1280x900` |
| 测试客户端 JVM | `-Xmx4096m`；窗口 `1280x900` |
| 网络路径 | 全程 `127.0.0.1` 回环；客户端与宿主均为独立 Java 进程；中继为独立 Python 3 进程（与测试端同机） |

### 2.2 拓扑与端口

```
客户端 JVM (ALTestClient1)                          宿主集成服务端 JVM (Celest_Nya)
  游戏连接目标: 127.0.0.1:28950                       LAN 监听: 127.0.0.1:28855 (TCP) + QUIC UDP
        |  UDP (源端口随机)                                 ^
        v                                                  | 源端口恒为 28950（同一 usock）
   +------------------- WeakNetRelay (Python) -------------+
   |  UDP: 单 socket usock 收发 + heapq 定时堆 + 令牌桶限速 |
   |  TCP: listen 28950 -> connect 28855，双向 pump 线程    |
   +------------------------------------------------------+
        ^
   测试控制/观测通道（仅测试探针，不进发行 zip）：
     宿主 PerfProbe TCP 28975（LOAD/SHARELAN/STATE/CHUNKCHECK）
     宿主 AlGuiProbe TCP 29011（SETADV/RUNCONSOLE/SQUEUE/STALLWATCH/SETVDV/ONLINE）
     客户端 PerfProbe TCP 28976（STATE/CONNECT）
     客户端 AlGuiProbe TCP 29012（QSTATS/LOADED25/DISCONNECT/EFFECTIVE）
```

**为什么中继必须是一个 UDP socket 同时跟两端通信**：若中继分别用两个 socket 收发 C→S 与 S→C，服务端回包的源端口会变成中继内部临时端口，QUIC 客户端校验四元组不匹配会直接丢弃。单 socket 保证客户端看到的 UDP 源地址恒为 `127.0.0.1:28950`。

### 2.3 模组集合（区分「参数收敛沙盒」与「发行整合包验收」）

这是两个不同的实验阶段，**不能混为一谈**：

| 阶段 | mods 目录构成 | 数量 | 是否改玩家配置默认值 |
|---|---|---|---|
| M3 参数收敛沙盒（clean / refine） | 整合包非网络模组 31 个 + `ascherslink.jar`；排除 `AschersRequiem-NetFix-1.0.jar`（功能已并入）、`fastchunkcodec-1.0.jar`（libdeflate 已并入）、`lumi-mc1.7.10-1.2.2.jar` 与 `tickindex-1.0.jar`（避免非网络性能变量干扰）；不含官方 Keel；外加 2 个测试探针 jar | 32 个游戏 mod + 2 探针 | 除显式 `SETADV` 自变量外，关闭 `autoReconnect` 与 `chunkCache.persistent` |
| 最终发行整合包验收 | **官方上游 `v0.4.2` 原版 32 jar** 中移除 `AschersRequiem-NetFix-1.0.jar`、加入 `ascherslink-0.1.0+1.7.10-forge.jar`；**不含** Lumi / FCC / TickIndex / Keel 额外 jar；测试插桩阶段仅额外放 2 个探针 | 32 个游戏 mod（发行 zip 纯净无探针） | 网络参数全部保持发行默认（AUTO），不改 `ascherslink-*.properties` |

最终 zip 与官方 `v0.4.2` zip 的成员级差异审计结果：**仅** 移除 1 个 jar、新增 1 个 jar、修改 `manifest.json`（version 字段）与 `modlist.html`（列表重生成），其余 `overrides/` 文件（含 HQM/QuestSheets 定制 jar、`options.txt`、config、资源包、光影）逐字节不变。`manifest.json` 保持 `name="灰烬余晖"`（拖入 PCL2 仍安装为同名版本）、`files=[]`、`overrides="overrides"`、Forge `10.13.4.1614`。

---

## 3. 存档、地形与跳点控制（以及一次关键的主线程卡顿排雷）

### 3.1 为什么必须修复测试存档的 `TerrainPopulated` 标记

最初使用母本存档 `ABMaster`（`.mca` 中共 1815 个已分配区块列，范围约 43×42 区块）做测试时，宿主频繁出现 `Can't keep up! Running 4746~7866ms behind`，单次进服卡顿可达 5–8s，甚至把 QUIC 登录拖到超时并误判成回退 TCP。

用探针 `STALLWATCH`（轮询 `MinecraftServer.field_71311_j` 最近 tick 耗时数组 checksum 变化，卡顿时抓取 `Server thread` 栈）配合 GC 日志定位：

- **GC 暂停 ≥200ms 次数 = 0**，排除垃圾回收；
- 栈顶落在 HBM 模组事件 `OreLayer3D.onDecorate`（单次 **4.99s**）与模组群系装饰事件（**3.34s**）调用的 `ChunkProviderGenerate.populate`：原因是有 **108 个区块在 `.mca` 里已生成方块但 `TerrainPopulated` 字节为 0**，玩家一进服/传送就现场矿化、种树、填结构；另有卸载区块 `AnvilChunkLoader.writeEntities` 同步写盘导致的 ~0.9s 停顿。

**处理方法（只改隔离副本，母本 `ABMaster` 只读未动）**：
- 离线 NBT 字节级解析 `.mca` 区块根 Compound，仅把缺失项的 `TerrainPopulated` / `LightPopulated` 置 `1`（共改写 193 个标记字节，不触碰任何方块数据），生成模板 `ABMasterPop`。
- 效果：修复后预检 `STALLWATCH 14s` 连续两轮服务端卡顿 **0 次（maxMs=0）**，玩家断开从服务端 `ONLINE` 清空由原先的 10s 超时/20–60s 残留降到平均 **~0.4s**。

### 3.2 13 个标准跳点与视距控制

跳点筛选算法（`find_pregen_points.py`）：
1. 直接读取 `.mca` 前 4096 字节 location table，取所有 offset≠0 的区块坐标（共 1815 列），不依赖游戏内 `chunkExists`；
2. 候选点要求周围 **11×11（半径 5 区块 = 80 格）内 1024 个区块全部已分配**；
3. 贪心挑选两两欧氏中心距 **≥160 格** 的点（≥10 区块间距，避免视距 5 的发送圆盘彼此重叠造成重复劳动）。

最终 13 个点（x,z）：
`(-280,-8), (-264,152), (-248,312), (-120,-56), (-104,104), (-88,264), (-72,424), (40,24), (56,184), (72,344), (168,472), (216,120), (232,280)`。

其他地形/角色控制：
- 所有传送坐标固定 `y=150`（空中悬停），玩家通过控制台 `gamemode 1 ALTestClient1` + 双端 `PlayerCapabilities`（`allowFlying/isFlying/disableDamage=true`）进入创造飞行，彻底消除早期测试「跨区块坠落虚空死亡弹 `GuiGameOver`」的污染；
- 服务端视距通过 `ServerConfigurationManager.func_152611_a(5)` 固定为 **5 区块**（`SETVD`/`SETVDV` 立即生效）；
- 客户端渲染距离 `renderDistance` 固定为 **8**（M3 沙盒；原版默认是 12），`options.txt` 写入 `pauseOnLostFocus:false`（防止同机其他并行测试窗口抢焦点时每 50ms 弹出 `GuiIngameMenu`——该现象在早期测试中实测发生并干扰结果）。

---

## 4. 自变量、因变量与精确测量口径

### 4.1 自变量与配对约束

| 自变量 | 考察水平 | 必须配对/绑定的约束（源码依据） |
|---|---|---|
| `connect.tcpDelayMillis` (`td`) 与 `connect.quicTimeoutMillis` (`qt`) | 配对组 `250/1500`、`600/2000`、`1000/3000`、`1500/4000`，精细组加 `1800/4500`、`2000/5000` | `FallbackConnector` 用 `loop.schedule` 在 `td` 到点时若 QUIC 握手未完成则**主动 `quic.close()`**；而 `QuicChannel` 内部还有独立 `qt` 定时器超时 `fail`。若 `td > qt`（例如 `td=2000` 配默认 `qt=1500`），实际在 1500ms 就被内部超时截断，名义上测 `2000` 实际测的是 `1500`。因此两个参数必须成对设定。 |
| 服务端 `quic.congestion` | `bbr` vs `cubic` | 在 `LegacyNetwork.bind` / `QuicListeners.open` 创建监听器时一次性写入 quinn `TransportConfig`。**运行中 `SETADV` 改该项不会重建监听器**，所以测试通过**重启宿主 JVM、在 `SHARELAN` 之前设好参数**来切换（G1/G2 为 bbr，G3 重启宿主为 cubic）。 |
| 服务端 `quic.resumeGraceSeconds` | `0`（握手矩阵隔离流恢复） vs `15`（黑洞矩阵模拟生产默认） | 同样属于建监听时捕获的参数，靠重启宿主切换；测试客户端同步设置 `quic.resumeGraceSeconds` 保持一致。 |
| `compression.adaptive` | `false` vs `true` | 服务端读取于 `KeelSession.create`（每连接热生效）。仅在服务端 `compression.level=3` 时服务端把高档 codec 映射为 zstd level 6 并保留 capability；若服务端 `level≠3`，服务端握手会清掉 `CAPABILITY_ADAPTIVE_COMPRESSION` 位，客户端按 `self.capabilities &= hello.capabilities` 安全降级为不自适应（源码双向核实，不断连）。因此 `adaptive` 对比必须在 `level=3` 下进行。 |
| `chunks.targetQueueMillis` | `40`（默认）vs `20` / `120` | 通过 `ConnectionMetrics.terrainPressure` 影响 `setBandwidthLimited`：`terrainPressure = (queued >= 3072) || (minRtt > 0 && (rtt - minRtt) > targetMillis * 500L)`（µs 单位，`targetMillis=40` 对应 RTT 膨胀阈值 **20ms**）。在 legacy 1.7.10 中该参数**只用于此阈值**，不驱动现代版的 `ChunkPacer`。采样周期 50ms；`interactionAware=true` 且 `interacting(500ms)`（交互后 500ms 保持窗口）时强制不压缩降级。 |
| `pacing.enabled`（自研 `PacingHook`） | `true`（默认）vs `false` | 必须设在**宿主服务端** `H_GUI` 的 `serverProps`（`SETADV true pacing.enabled ...`），因为 `EntityPlayerMP` 区块发送钩子在服务端 JVM 执行；早期只在客户端设置是无效的，已纠正。 |

### 4.2 因变量与计算公式（逐项给出出处和误差来源）

| 指标 | 精确定义与公式 | 口径限制 / 量化误差 |
|---|---|---|
| `transport` | 客户端 `ConnectionMetrics.transport()` 返回值：`QUIC`、`Keel_TCP`、`Vanilla_TCP`（`QSTATS` 把空格替换成 `_`）。握手组在 `world=1` 后再等 1.0–1.2s 采样；带宽组在窗口**结束时刻**采样。 | 中途回退的组结束时刻会显示 TCP——这是识别「伪 QUIC 对照」的依据，不是误差。 |
| `join_s` | 控制端发出 `CONNECT 127.0.0.1 28950` 命令的时刻 `t0` 起，到客户端 `PerfProbe` 的 `STATE` 首次包含 `world=1`（`Minecraft.field_71441_e` 非空，即 `WorldClient` 已创建）的墙钟差。 | 轮询间隔 0.2–0.25s，存在 **±0.25s 量化步长**；含探针 socket 通信开销；`world=1` 只代表客户端世界对象已建立，不代表周边区块已传完。 |
| `wire_mbps_total`（下行线速率） | `8 * (relay.sc.out_bytes + relay.tcp_sc_bytes) / duration_s / 1e6`（Mbps，十进制百万）。其中 `relay.sc.out_bytes` 是中继实际 `sendto` 发给客户端的 UDP 字节累加，`tcp_sc_bytes` 是中继 TCP 泵 `sc` 方向 `sendall` 的字节累加。 | 只计**服务端→客户端下行**方向线字节，不含客户端上行 C→S 字节；含重传包与帧头开销。因为 `out_bytes` 在实际 `sendto` 后才计数，`blackhole` 或丢包丢弃的包不计入 `out_bytes`（记在 `in_bytes`）。 |
| `vanilla_equiv_mbps`（等价原版负载速率） | `ΔConnectionMetrics.vanillaBytesReceived() * 8 / duration_s / 1e6`：窗口前后差值，Keel 自统计的「若未压缩这些已交付包按原版编码相当于多少字节」。 | 仅 Keel 系链路有；旧包 A（纯原版+NetFix TCP）没有 `ConnectionMetrics`，所以跨新旧包对比不用它作主指标（见 §8 跨协议通用指标）。 |
| `vanilla_equiv_mb` | `ΔvanillaBytesReceived / 2^20`（MiB），20s 窗口内累计交付的等价原版负载总量。 | 同上，仅用于 QUIC 内部对照。 |
| `rtt_sample_p50/p95_ms`、`rtt_p50/p95_ms` | 窗口内每 ~0.5s 调一次 `QSTATS` 读取 `QuicStats.rttMicros()/1000.0` 组成样本数组，取排序后 `vals[round(p/100*(n-1))]` 分位值。 | 0.5s 抽样的平滑 RTT 估计，非逐包 RTT；20s 窗口约 30–40 个样本，p95 尾部样本稀疏；`rtt` 是 QUIC 的 smoothed RTT。 |
| `rtt_min_ms` 与 `rtt_infl_p50/p95_ms` | `minRtt` 取窗口结束时 `QuicStats.minRttMicros()/1000`；每次采样膨胀量 `infl = max(0, (rttUs - minRttUs)/1000)`，再对序列取 p50/p95。 | `minRttUs` 是**整条会话生命周期**的最小 RTT（含进服前空闲低载期），不是本 20s 窗口内的局部最小值。同组内会话时长结构一致时相对比较成立。 |
| `sc_delay_p50/p95/max_ms`（中继交付延迟） | 对每个成功入队、未被丢弃的 UDP 数据报，在中继收到瞬间记录：`delay_ms_measured = (deliver_at - now)*1000`，其中 `deliver_at - now = q_wait + tx_dur + delay_ms + U(0, jitter_ms)`，`q_wait = max(0, prev_next_tx - now)`、`tx_dur = pkt_bytes*8 / rate_bps`。 | **它包含固定传播延迟 `delay_ms`（如 30ms）+ 本包序列化 `tx_dur` + 令牌桶排队 `q_wait`**，不是「纯 bufferbloat 排队净增值」。比较组间差值时固定 `delay_ms` 相同可抵消；绝对值不能直接当作公网 ping 值。超过 `max_queue_s` 丢弃的包记为 `drop_queue` 而不计入延迟样本（存在幸存者截断偏差，故需同时看 `sc_drop_queue`）。 |
| `squeue_avg` / `squeue_max` | 每 ~0.5s 读取宿主服务端该玩家 `EntityPlayerMP.field_71129_f`（待发送区块队列 List）的 `size()`。 | 用于判断服务端是否有持续待发送积压（负载是否充足）；squeue=0 时不能区分「链路太快发完了」与「没有新区块可发」，需结合负载模型分析。 |
| `lost_pct` / `congEvents` | QUIC `QuicStats.lostPackets()/sentPackets()` 与 `congestionEvents` 的窗口前后差值。 | `lostPackets` 是 QUIC 协议栈判定丢失/超时重传的事件数，与网络层真实丢包率不完全等价（稀疏包延迟 ACK 等也会触发宣告丢失）。 |
| `resumptions_delta` | 黑洞前后 `QuicStats.resumptions()` 差值。Keel 在物理断流超阈值后通过重新拨号 QUIC 连接并恢复原逻辑流时递增（日志对应 `QUIC client resumed the existing stream`）。 | 计数器口径可靠，来自 Rust 状态机。 |
| `survived`（黑洞存活） | 黑洞期间（0.2s 轮询）与黑洞解除后观察期（8s 或 10s）内，未出现 `gui=GuiDisconnected`、`gui=GuiGameOver` 或 `world=0`，且最终 `STATE` 仍 `world=1`。测试前显式 `SETAUTORE false`（关闭自动重连）。 | 因关闭自动重连，存活完全归功于**原逻辑会话恢复**而非断线重连——这是刻意设计的严格检验。 |
| `flow_resumed_after_off_s` | 黑洞解除瞬间记录 `base_recv = udpBytesReceived`，之后每 ~0.2s 轮询，首次出现 `udpBytesReceived > base_recv` 时距解除时刻的秒数。 | **重要口径声明**：只要收到任意 1 个入站 UDP 数据报即触发，**包含 QUIC 的 keep-alive / ACK 帧**（Keel 配置 `keep_alive_interval=500ms`）。因此它证明的是「QUIC 传输层恢复双向报文收发」，**不等于地形包满速恢复所需时间**。此前未注明这一点，特此修正解释。 |
| `LOADED25`（包级 A/B 新增精确指标） | 在主线程反射 `World.field_73020_y`（`ChunkProviderClient`）调用 `func_73154_d(cx,cz)`，统计玩家所在区块周围 `dx,dz ∈ [-2,2]` 共 25 个区块中返回对象非 null 且类名不是 `net.minecraft.world.chunk.EmptyChunk` 的数量。 | 直接对应 1.7.10 客户端真实区块表 `LongHashMap field_73236_b` 中已存在的区块（未命中时 `func_73154_d` 返回构造器里那一个固定的 `EmptyChunk` 占位实例，已用 `instanceof` 排除）。单次调用仅 25 次哈希查表（微秒级），不扫描方块，几乎不给主线程加负担。 |

### 4.3 测量工具勘误（撤回两项旧读数的证明效力）

诚实记录两处我们在复核字节码后发现的工具/计数器口径问题：

1. **旧 `CHUNKCHECK` 的 `nonLoaded` 在客户端恒为 0，不能作为「区块全部加载完毕」的证据**。
   - 原因：`CHUNKCHECK` 调用 `World.func_72964_e`，javap 字节码确认其调用 `IChunkProvider.func_73154_d`，而 `ChunkProviderClient.func_73154_d` 未命中时返回非 null 的 `field_73238_a`（`EmptyChunk` 占位对象，构造器 `new EmptyChunk(world,0,0)` 只建一次、绝不放进 `LongHashMap`）。因此 `if (ch == null) nonLoaded++` 永远加不上。此外它统计 `nonAir < 100` 的 `empty` 字段时还扫了 25×16×128×16 ≈ 81.9 万次方块 ID 查询，放在高频轮询里会拖慢主线程。
   - 处理：本文报告不再引用旧 `nonLoaded=0` 证明加载完备；包级验收改用零方块扫描的 `LOADED25`。
2. **QUIC `queued`（`QuicStats.queuedBytes()`）在实测中恒为 0**。
   - 源码确认该值是 Keel 提交预算的信号量计数，写入后立即释放，因此不反映网络层排队字节。Keel 自带 `terrainPressure` 中的 `queued >= 3072` 分支因此基本不触发，真正起作用的是第二项 `rtt - minRtt > targetMillis*500`。
   - 连带影响我们的自研 `PacingHook`：它在第 75–78 行取 `max(Netty outboundBuffer.nioBufferSize(), quicStats.queuedBytes())`。在 QUIC 上 Netty 写入很快提交进 Rust 队列（Netty buffer 经常接近空），而 Rust `queuedBytes` 又恒为 0，导致 `PacingHook` 的水位信号（64KiB 开始按比例缩减、192KiB 且已刹车状态下降到保底 0.5 区块/tick）**在 QUIC 上很少触发刹车区**，大部分时候预算在 5 附近平滑波动（上限不超过 `2*vanillaLimit=10`、下限不低于 `0.5`）。
   - 这从机理上解释了后文 `pacing.enabled=true/false` 在 QUIC 上的观测差异很小——它不是强干预变量。`pacing.enabled` 的默认值保持 `true`（改动风险小），但**本次 M3 并未证明它带来显著净收益**。

---

## 5. 弱网损伤模型规范与近似偏差（`weaknet_relay.py`）

### 5.1 UDP 模型（精确定义）

设中继某方向 `d ∈ {cs, sc}` 的当前服务完时刻为 `T_d`（初值 `0`），收到长度为 `L` 字节的数据报时刻为 `now`：

1. `blackhole=True` 或 `udp_blackhole=True`：直接丢弃并记 `drop_loss += 1`。
2. 方向为 `cs` 且 `cs_drop_next > 0`：直接丢弃该数据报，`cs_drop_next -= 1`，记 `drop_loss += 1`（定向丢前 N 个客户端数据报）。
3. 独立随机丢包：`random.random() < loss` 时丢弃并记 `drop_loss`（双向各自独立抽样，故若 `loss=p`，往返路径「至少丢一次」的概率约为 `1-(1-p)^2`，30% 量级: p=0.03 时约 5.91%）。
4. 令牌桶限速（模拟固定带宽串行化）：
   - `start = max(now, T_d)`，`tx_dur = L * 8 / rate_bps`（秒），排队等待 `q_wait = start - now`。
   - 若 `q_wait > max_queue_s`：尾弃，记 `drop_queue`。
   - 否则更新 `T_d = start + tx_dur`，投递时刻 `deliver_at = start + tx_dur + delay_ms/1000 + U(0, jitter_ms)/1000`（秒），压入 `heapq` 最小堆，到点 `sendto`。
5. 中继 `SO_RCVBUF` 与 `SO_SNDBUF` 均设为 4 MiB；统计样本列表 `delays_ms` 保留最多 60000 条（超限时裁掉最早 20000 条——在 20s 窗口数据报总数通常低于 6 万时不会触发截断；大数据报吞吐场景若超 6 万包 p50 为近似滑窗值，如实注明）。

### 5.2 TCP 模型（必须披露的近似，不可当 netem 用）

TCP 本身保证字节流完整，中继**绝不读后丢弃字节**：
- **黑洞处理**：`blackhole=True` 时 TCP 泵停止调用 `src.recv()`（`sleep(0.05)` 循环空转），靠 TCP 接收窗口背压把字节留在对端内核缓冲里。早期版本曾在黑洞里 `recv` 后直接 `continue` 丢弃字节，造成字节流空洞引发 `DecoderException: Packet was larger than I expected` / `Bad packet id`——该缺陷已修复，本文所有干净数据均在修复后产生。
- **限速**：用独立的 `_next_tx['t'+d]` 令牌桶按 `len(data)*8/rate` 计算目标发送时刻并 `sleep` 等待（单次 sleep 封顶 2s）；两端 socket 均开启 `TCP_NODELAY=1`。
- **延迟与丢包近似（偏差最大处）**：
  - 每次 `src.recv(16384)` 返回一段字节 `data`（长度 1~16384 字节不等，取决于内核缓冲合并情况）后：
    - 传播延迟 `sleep(min(delay_ms/1000, 1.0))`——**按 recv 段施加，而非按 MSS 包施加**；
    - 丢包模拟：`random.random() < loss` 时额外 `sleep(0.25)`（模拟一次 RTO/重传停顿），字节仍全部发送；
    - `cs_drop_next` 消耗时额外 `sleep(0.6)` 一次（模拟 SYN/首段延迟）。
- **由此产生的模型偏差（读者解读数据时必须带上）**：
  - TCP 段的 `delay_ms` 是一次单向 sleep，且随 recv 分段粒度变化，因此 TCP 的等效 RTT 不严格等于 `2*delay_ms`；
  - TCP 在 `loss=0.03` 下按 16KB 段触发 250ms 停顿的惩罚很重（16KB 在 4Mbps 下串行化仅 ~33ms，却按 3% 概率额外卡 250ms），会**系统性拉低 TCP 吞吐**；
  - `cs_drop_next` 对 UDP 是真实丢数据报（QUIC 靠重传恢复），对 TCP 只是固定 600ms 停顿（**不等于真实 TCP SYN 丢失后的 1s/3s 指数退避重传**）。
  - **结论性约束**：因此本报告**不拿 QUIC 与 TCP 的直接吞吐 Mbps 比值当核心结论**，也不把 `punch` 场景夸大为「真实 NAT 打洞成功率」；`punch` 场景准确测量的是：**「C→S 初始若干 UDP 数据报丢失时，客户端侧 Keel 首连策略在 `tcpDelay` 截断前保住 QUIC 的能力」**。TCP 回退侧的吞吐数字仅作附带观察。

---

## 6. 控制变量与保证机制清单

| 控制项 | 具体做法与验证证据 |
|---|---|
| 构建与字节一致 | 被测 jar 固定为 SHA-256 `3115ae3d…6add85`；`./gradlew --offline :platform:legacy:1.7.10-forge:verifyModJar` 产物；离线 ASM 校验脚本 `run_verify.py` 输出 `ALL_OK`（16/16 PASS，钩子在构造器与目标方法签名上核对通过，无 notch 成员名误引用）。 |
| 消除幽灵会话污染（重大前置修复） | javap 证实原版 `Minecraft.func_71353_a(null,"")` 内部只调用 `NetHandlerPlayClient.func_147296_c()`（仅 4 条字节码：`aload_0; aconst_null; putfield WorldClient; return`），**不关闭底层 Netty Channel**。这导致早期实验中客户端回主菜单后旧 TCP/QUIC 仍在服务端在线 15–60s，下轮重连出现 `You logged in from another location` 互踢、旧连接吞吐混入中继字节计数。修复后探针 `DISCONNECT` 先调 `AutoReconnect.markUserCancel()` + 显式关闭 `AschersLink.CHANNELS` 内全部存活弱引用 Channel + 反射关闭 `NetworkManager` 内部 Netty Channel，再回菜单；并延迟清理异步弹出的断线页。验证：5 连断开自检互踢 0 次，clean/refine 全部几十局离开清理平均 ~0.4s。 |
| 消除 24h 链路记忆锁死（重大产品 bug 修复） | 原 Keel `LegacyNetwork.recordTransport` 把「250ms 超时回退 TCP」也作为失败调用 `ConnectRegistry.recordOutcome(false)`，写入 24 小时 `tcpOnlyUntil`，且后续已走 TCP 的成功连接仍调用 `recordOutcome(false)` 续期 24h——一次抖动会把玩家锁死在 TCP 上近永久。实测第 2 轮起连续回 TCP 正是此 bug 叠加。已改为：仅在「偏好 QUIC 且最终非 QUIC」的失败尝试时累计连败，**连续 3 次才记 10 分钟 `tcpOnlyUntil`，已处于 TCP 不续期，QUIC 成功或 `clearMemory` 清零**。离线单测 `LINKMEM_UNIT_ALL_OK` 通过。测试脚本每局握手前仍显式 `CLEAR_LINKMEM` 保证单变量。 |
| 配置优先级与 `keel.properties` 陷阱 | Keel `KeelConfig.load` 首次启动会把**上游全量默认值**写入 `config/keel.properties`（含 `tcpDelay=250`、`adaptive=false`）。原 `readKeelExplicit` 不过滤等于上游默认的值，导致一旦把新 AUTO 值写进 `AsConfig.defaults()`，就会被磁盘上自动生成的旧默认 `250` 全部覆盖。已改为：只把 `keel.properties` 中**值不等于上游 `LEGACY_DEFAULTS`** 的项视为用户显式覆盖。优先级链：`advanced.*`（GUI 高级页差值） > 偏离上游默认的 `keel.properties` > `AUTO_OVERRIDES`（本次写死项） > 上游 `LEGACY_DEFAULTS`。该链路由冒烟脚本断言实测验证（默认 1500/4000/true → advanced 改 777 → reset 回 1500 → `keel.properties` 非默认 1234 覆盖生效）。 |
| 断线重连干扰 | M3 参数收敛沙盒在客户端 `config/ascherslink-client.properties` 写 `chunkCache.persistent=false` 与 `autoReconnect=false`，并在 `join_clean` 和每局开始时反复 `SETAUTORE false`，确保「重连」和「磁盘缓存命中」不混入单会话指标。黑洞测试同样关自动重连以严格检验原会话存活。 |
| 24h 记忆与持久缓存磁盘残留 | 沙盒准备函数 `prepare_gdir_keep` 每次覆盖清空 `ascherslink-server.properties` / `ascherslink-client.properties` 并移除旧 `ascherslink-linkcache.properties`（后续客户端 JVM 启动均为新 JVM 或先 `CLEAR_LINKMEM` 清内存 `memoryLoaded` 缓存——仅删磁盘文件不够，因为 `ConnectRegistry` 内存缓存不重新读盘）。 |
| 存档与区块生成 | 所有实验复用只读模板副本 `ABMasterPop`（`shutil.copytree(..., dirs_exist_ok=True)` 覆盖到各宿主 `saves/ALSCRATCH`），杜绝实时生成地形导致的 HBM 主线程矿化卡顿；每次传送都在预生成圆盘内。 |
| 角色位置与生命状态 | 创造模式 + 双端飞行与无敌 capabilities + 固定 `y=150`；每局测量前统一先传送到 `HOPS[0]=(-280,-8)` 并静置 **2.0–2.5s** 让进服首波区块与初始突发流量稳定，之后才清零中继统计和 `ConnectionMetrics` 基线。 |
| 焦点与窗口干扰 | 测试机存在其他并行任务的游戏窗口（曾观测到 JDK21 `jdk21_fork` 测试实例抢焦点）。所有测试 gameDir 的 `options.txt` 均写 `pauseOnLostFocus:false`（有源码字符串核实 `GameSettings.pauseOnLostFocus`）。扫描器同时确认任何时刻没有其它测试残留 Java 进程占用同一 gameDir/端口（只清理 `--gameDir` 匹配本实验目录的 Java，绝不动 `jdk21_fork` 与 Gradle 守护进程）。 |
| 统计窗口纯净 | `reset_state(stats_only=False)` 清空中继两个方向的待发堆、`_next_tx` 服务时钟、`_client_addr`、全部计数器与延迟样本，并设 `_ignore_until = now + 0.4s` 丢弃残余在途包；调用方再 `sleep(0.45)` 后才开始新连接，杜绝上一局报文串入下一局。窗口起点（带宽组）在静置结束后调 `reset_state(stats_only=True)` 只清计数器不清队列（此时队列已排空）。 |
| 运行健康门禁 | 预检 `preflight` 要求连续进服/断开通过且 `STALLWATCH` 卡顿次数 ≤1、maxMs ≤1500，否则**直接中止整个实验不采集正式数据**。正式实验结束时对每个宿主与客户端进程跑 `sm.assert_clean`（检查 `BAD_PATTERNS` 中的致命崩溃、ASM 校验失败、协议解码异常等模式）并统计 `leftover_alive_procs`（本实验拉起的 Java 子进程残留数，实测所有正式矩阵均为 `[]`）。 |

---

## 7. 实验设计、样本量、顺序与随机化（如实披露未随机化处）

### 7.1 参数收敛矩阵设计表

| 实验块 | 因子与水平 | 每档重复次数 | 组内执行顺序 | 对照有效性说明 |
|---|---|---|---|---|
| clean G1 握手 mild | `mild`: 单向延迟 45ms + 抖动 0–20ms + 丢包 3% + 上下行带宽上限 8/20 Mbps；`td/qt` 4 档：`250/1500, 600/2000, 1000/3000, 1500/4000`；客户端 `resumeGraceSeconds=0` | n=3/档（共 12 局） | **固定顺序**（每轮 t250→t600→t1000→t1500，3 轮） | 非拉丁方/完全随机化。`t250` 总是最先跑，存在顺序与 JVM JIT 预热混杂（见 §7.3 讨论）。`grace=0` 排除流恢复干扰首连。 |
| clean G1 握手 punch1 / punch2 | 同 mild 基础上 `delay=50ms, jitter=25, loss=2%`，`cs_drop_next=1`（punch1）或 `2`（punch2） | punch1 n=3/档，punch2 n=2/档 | **固定顺序**（同上） | 样本量小（punch2 仅 n=2），只作粗筛；后续 refine 加大 n 复测。 |
| clean G1 带宽 4 Mbps | 中继 `delay=30, jitter=5, loss=1%, cs/sc_rate=4Mbps, max_queue_s=2.5s`；base(n=2)、adaptive(n=2)、tq20+adaptive(n=1)、tq120+adaptive(n=1)、pacing_off(n=2)、level5(n=1)、level5+adaptive(n=1) | 见左 | 固定顺序，base 最先跑 | **未饱和**：4 Mbps 管道下 `wire` 只有 ~2.6 Mbps，`vanilla_equiv` ~2.7 Mbps；服务端被原版 `S26PacketMapChunkBulk.func_149258_c()=5`（每 tick 最多 5 区块 = 理论 100 区块/s）与视距 5 圆盘大小节流。因此 4 Mbps 块**只用来确认基线形态和 Cubic 对比，不用来证明 adaptive 在满负载下的效果**。`bw4_lvl5` 结束时 `transport=Keel_TCP`，属掉到 TCP 的无效对照。 |
| clean G2 / G3 | G2：重启宿主 bbr + `grace=15`，黑洞 3/6/9/12s（自动重连关闭）各 n=1；G3：重启宿主 cubic + `grace=15`，4 Mbps 带宽 4 组（各 n=1）+ 9s 黑洞 n=1 | n=1（小样本） | 按时长递增固定顺序 | G2 的 12s 组客户端开局掉了 TCP（当时未给客户端固定 `td`，默认 250ms 在黑洞前建链窗口叠加了延迟/丢包干扰）——该组 QUIC 结论由 refine 固定 QUIC 重测替代。G3 cubic 带宽各 n=1 且按固定顺序排在同一宿主后段，cubic vs bbr 不是严格同时段交错对照（见 §7.3）。 |
| refine 饱和 2 Mbps 带宽 | 中继下行 `sc_rate=2Mbps`、上行 `cs_rate=8Mbps`，`delay=30, jitter=5, loss=1%, max_queue_s=2.0s`；客户端固定 `td/qt=1500/4000` 防止非自变量掉 TCP | base vs adaptive **各 n=3**（`s2_base_r1, s2_adapt_r1, s2_base_r2, ...` **ABABAB 交替**）；`tq20` n=1、`tq120` n=1、`pacing_off` n=2 | base 与 adaptive **交替配对**；其余探索组固定排在交替序列之后 | 饱和验证：`squeue_avg` 在 base/adapt 为 62–80（`squeue_max` 154–169），服务端队列持续有积压，供载超过 2 Mbps 下行能力。`base` vs `adaptive` 是**全报告最稳健的组间对比**；`tq20/tq120/pacing_off` 样本量不足且 `s2_pacing_off_r2` 掉到 `Keel_TCP`（有效 QUIC 仅 n=1），不用于改默认值。 |
| refine 精细握手 | `udpbh`（`udp_blackhole=True` 只封 UDP 放 TCP，`delay=30`）：`t250/q1500, t1000/q3000, t1500/q4000, t1800/q4500, t2000/q5000`；`punch1`（`loss=2%, delay=50, jitter=25, cs_drop_next=1`）后 4 档；`punch2`（`cs_drop_next=2`）后 4 档 | udpbh n=3/档；punch1 n=6/档；punch2 n=4/档 | udpbh 每组 `t250` 放最后，前 4 档固定顺序；punch 组固定顺序 `t1000→t1500→t1800→t2000` | `punch1/punch2` 合计样本量为 `n=3`（clean）或 `n=6/4`（refine）各自独立统计（本文同时列出干净口径下各自的比例，不做跨脚本不当合并；综合合计数单独注明来自两次独立运行合并）。 |
| refine 黑洞边界 | 宿主 bbr + `grace=15`；客户端固定 `td/qt=1500/4000`、`resumeGraceSeconds=15`；基线弱网 `delay=30, jitter=5, loss=0.5%, 上下行限速 20Mbps` | 12s n=2，15s n=1，17s n=1 | 固定顺序 `12s_a, 12s_b, 15s, 17s` | 样本量小（n=1/档的时长点只报告观测事实，不外推概率分布）；全部保持 QUIC。 |

### 7.2 跳点顺序随机化方式

- clean 与 refine 的 `run_bw` 中，跳点序列取 `order = HOPS[1:] + HOPS[:1]`（13 个点的循环序列），用 `random.Random(zlib.crc32(name.encode('utf-8'))).shuffle(order)` 按**场景名称字符串的 CRC32 作为确定性种子**打乱。
- 每 1.2s 发出一次 `tp ALTestClient1 hx 150 hz`（由服务端控制台 `RUNCONSOLE` 执行，主线程 teleport），持续 20s（发出约 16–17 次传送），同时每 0.5s 采样一次指标（循环体 `sleep(0.04)`，实际循环周期约 0.52–0.55s 含探针 RPC 时间）。
- 注意：不同 rep（`r1/r2/r3`）因场景名不同而**跳点顺序不同**——这消除了「固定同一顺序」的偏差，但代价是各 rep 的跳点顺序未做同序区组控制，属于已声明的残余随机噪声。

### 7.3 关于「固定顺序 vs 随机顺序」与 JIT 预热混杂的诚实评估

握手矩阵中 `t250` 总是先跑、`t1500` 后跑，同一客户端 JVM 连续运行数十局，JIT 编译与 JVM 内 JIT 缓存/堆状态逐步变热。评估这一混杂是否颠覆结论：

1. **H1（t250 过早掐死 QUIC）不受影响**：`t250` 与 `t1500` 的差异表现为 **0/3 对 3/3（mild）、0/6 对 5/6（punch1）**，即大量 `t250` 局在客户端日志中是明确在 250ms 定时器到点触发 `quic.close()` 后走 TCP 回退——这是机制上确定发生的定时器事件（可在日志中看到 `QUIC connected` 缺失而 TCP 回退成功），不是「快 50ms 导致状态不同」。方向性结论稳健。
2. **相邻高档之间（`t1500` vs `t1800`）差距小，不能过度解读**：例如 `punch2` 下 `t1500` 2/4、`t1800` 2/4（refine 单脚本），二者合计均 7/10。我们选 `t1500` 而非 `t1800` 的依据不是「保持率碾压」，而是**帕累托折中**：保持率同水平下，`t1500` 进服更快（mild/punch 均值更低）且 UDP 全封死时的 TCP 回退耗时更短（3.78s vs 4.15s，省 0.37s）。这一取舍逻辑不依赖对细微计数差的统计显著性夸大。

---

## 8. 整合包级验收实验设计（包 A vs 包 B）

为了回答「我们一直在开发整合包」，除了单模组沙盒收敛，还要在**官方发布的整合包整体**上验证：

### 8.1 对比对象

- **包 A（基线）**：官方上游 `v0.4.2` CF zip 原封不动（32 个 mod jar，含 `AschersRequiem-NetFix-1.0.jar`）。宿主与客户端都装包 A（当前玩家实际使用的形态）。
- **包 B（新整合包）**：`v0.4.3-ascherslink` CF zip（移除 `AschersRequiem-NetFix-1.0.jar`、加入 `ascherslink-0.1.0+1.7.10-forge.jar`，仍为 32 个 mod jar）。宿主与客户端都装包 B，且**全部网络配置保持开箱 AUTO 默认**（不写 `ascherslink-*.properties` 覆盖、不改 `connect.tcpDelayMillis`、不关 `compression.adaptive`）。

### 8.2 验证层级

1. **P0 zip 成员差异审计**：逐文件比对 A zip 与 B zip 的 185 个成员 CRC/字节内容，断言差异集合严格等于 `{删 NetFix jar, 增 AschersLink jar, manifest.json, modlist.html}`，且 B 内 AschersLink jar SHA-256 精确等于 `3115ae3d…6add85`。
2. **P1 零测试 jar 纯净启动**：把 B zip 的 `overrides/` 原样释放到全新隔离 gameDir，`mods/` **不放任何测试探针 jar**（仅把 `options.txt` 的 `pauseOnLostFocus` 设为 false 防外部窗口抢焦点，`renderDistance` 保留包默认 12），启动客户端进程，要求：
   - 进程在观测窗口内存活无退出；
   - 系统存在该 PID 的可见顶层窗口 `Minecraft 1.7.10`；
   - 日志出现贴图集拼接完成行（`Created:`）与 OpenAL 初始化完成行；
   - FML 日志包含 `ascherslink` 加载记录；
   - 日志无 `/FATAL]`、`Exception in thread`、`NoClassDefFoundError`、`VerifyError`（明确排除 Mixin 对未安装可选 mod 的 `ClassNotFoundException` WARN 与离线环境 Forge Version Check 的网络报错）。
3. **双向兼容性（证明整合包升级不破坏联机生态）**：
   - `newClient_to_oldServer`：B 客户端（装 AschersLink）连接 A 服务端（无 AschersLink，仅原版+NetFix）经中继，验证进服 `world=1` 且 8 个跳点的 `LOADED25` 均能达 25/25。
   - `oldClient_to_newServer`：A 客户端（未装 AschersLink）连接 B 服务端（AschersLink 宿主）经中继 TCP，验证同样完成进服与地形加载。
4. **全模组包级 A/B（核心新增数据）**：
   - 测试实例的 `mods/` 在 32 个发行 jar 之外**仅额外加 2 个测试控制探针 jar**（`zz_packprobe_ab.jar` 与 `alguiprobe-test.jar`，用于发传送/查询状态和通用控制台命令；它们不向 Keel/网络协议管线注入任何逻辑，且 A/B 两边放的探针 jar 字节完全相同）。
   - 链路模型：`delay_ms=45, jitter_ms=20, loss=0.03, cs_rate=4Mbps, sc_rate=4Mbps, max_queue_s=2.5s`（模拟 ~90ms RTT、3% 双向各自丢包、4 Mbps 上下行受限的穿透链路）。
   - **顺序平衡设计**：8 局冷启动序列固定为 **`[A, B, B, A, B, A, A, B]`**（ABBA BAAB，每个包 n=4）。A 落在第 1、4、5、8 位，B 落在第 2、3、6、7 位——前半段 A2 次 B2 次、后半段 A2 次 B2 次，位置与先后顺序对称抵消。
   - **每局全新冷客户端进程**：每局都在新的 gameDir（从对应 zip 重新释放 `overrides/`，只改 `options.txt` 的 `pauseOnLostFocus:false` 和固定 `renderDistance:8`，两边完全一致）启动新客户端 JVM，测完即关闭。这样客户端的磁盘缓存、内存区块缓存、链路记忆 `tcpOnlyUntil` 全部是**真冷启动**，也消除了同一客户端 JVM 反复 `DISCONNECT` 后 `closeAllClientChannels` 顺手把 `autoReconnect` 设为 false 的副作用——**每局 `autoReconnect` 都恢复为该包的出厂默认**。
   - **宿主处理**：A 宿主与 B 宿主分别使用各自包的 gameDir，在序列切换包时关闭旧宿主并新起对应包宿主（开局前 `LOAD` 同一模板副本 `ABMasterPop` 并 `SETVDV 5`）。宿主 JVM 因此不是每次全新（连续服务的同包局共享宿主进程），这一点作为残余控制项如实披露。
   - **协议无关负载与指标**（因为 A 包没有 Keel `ConnectionMetrics`，不能用 `vanillaBytesReceived`）：
     - `join_s`：从 `CONNECT` 发出到 `world=1`（口径同 §4.2）。
     - **8 跳地形完成巡回（串行 completion-driven workload）**：依次向固定顺序的前 8 个预生成点（`HOPS[:8]`，对每个包和每一局**顺序完全相同**，不做打乱）执行服务端 `tp ALTestClient1 x 150 z`：
       - 每次从发出 `tp` 起，每 0.12s 轮询一次 `LOADED25`，直到返回 `loaded=25`（记录该跳完成耗时 `t_load25_s`，超时上限 20s）；
       - 每次达到 25/25 后固定 `sleep(0.5)` 秒收尾再发下一跳；
       - 记录整趟巡回的墙钟总耗时 `tour_wall_s`、完成 25/25 的跳数 `hops_completed_25of25`（满分 8）、各跳平均耗时 `hop_t_load_mean_s` 与最大跳耗时 `hop_t_load_max_s`；
       - 记录整个巡回窗口内中继下发到客户端方向的总线字节 `batch_sc_wire_mb`（UDP `sc.out_bytes` + TCP `tcp_sc_bytes` 增量之和，MiB）。它衡量**完成完全相同的地形加载任务，网络向玩家设备推送了多少原始字节**——在任务完成度相同（8/8 且 `LOADED25` 全满）前提下，越低说明压缩/缓存效率越高、占用的中继带宽配额越少；同时配合 `tour_wall_s` 区分「字节少但慢」与「又快又省」。
     - 巡回过程中持续检查 `STATE` 是否出现 `GuiDisconnected`（`saw_disconnect_during_tour`），结束时读取 `QSTATS` 的 `transport_end`（B 包），并检查双端日志致命模式（`assert_clean`）。

---

## 9. 有效性威胁与外推边界总表

| 类别 | 威胁/边界 | 影响方向与读者应如何正确解读 |
|---|---|---|
| 外部效度：回环 ≠ 公网 | 全部链路跑在 `127.0.0.1`，没有物理网卡排队、没有真实路由器 NAT 映射、没有运营商 QoS 或真实 FRP 服务端 CPU 转发瓶颈。中继排队全部由我们的令牌桶模型产生。 | 适用于**筛选 AschersLink 内部参数相对优劣**（机制同源、处理一致），不能直接外推为「在某某公网 FRP 上实测速度是 X Mbps」。真实公网收益需在真实穿透节点复测。 |
| 外部效度：模拟打洞丢包 ≠ NAT 打洞 | `cs_drop_next=1/2` 只是丢弃建链开始后的前 1/2 个客户端 UDP 数据报；不模拟 NAT 映射端口变化、对称型 NAT 地址端口依赖过滤、NAT 会话表老化。 | `t1500` 在 `punch1` 的 `5/6` 应表述为「首 flight 丢 1 包工况下的 QUIC 首连保持率」，**不可宣传为「NAT 打洞成功率从 X% 提升到 Y%」**。真实打洞成功率取决于 NAT 类型与穿透服务器行为，本次未测。 |
| 内部效度：TCP 损伤模型偏差 | TCP 用每 16KB recv 段 sleep 250ms（概率 `loss`）模拟丢包停顿，`cs_drop_next` 仅 sleep 600ms。 | QUIC vs TCP 的直接吞吐对比受模型偏差影响（偏大或偏小），故本报告不以「QUIC 吞吐比 TCP 高 X%」作为核心论据。`t1500` 的推荐依据主要是 **QUIC 保持率本身** 与 **UDP 完全封死时的 TCP 回退总耗时**（该耗时模型简单透明：TCP 泵仅 30ms 段延迟、0% 丢包，无随机停顿）。 |
| 内部效度：固定顺序与 JVM 预热 | 握手矩阵档间顺序固定，同一客户端 JVM 连续跑几十局，JIT 逐渐变热；4 Mbps 组 base 在最前。 | `t250` 0/3 vs `t1500` 3/3 的 H1 差异由 250ms 定时器硬截断机制驱动，方向稳健；但相邻参数档之间 1 次计数差不宜过度解读。`tq20/tq120/pacing_off` 因样本少 + 排在序列后段，不据此调参。 |
| 内部效度：服务端 `ChunkCache` 跨会话缓存 | 收敛沙盒重启连接时不重启宿主，Keel 服务端语义区块缓存 `ChunkCache` 的内存条目会跨会话存活（仅重启宿主组之间完全清空）。 | `refine` 的 base/adaptive 采用 ABABAB 交替，缓存变暖的机会均摊到两组，缓解了这一混杂；而 clean 4 Mbps 组 base 最先跑，若缓存未预热可能略吃亏，这也是只信 refine ABAB 组而不夸大 clean 4 Mbps 微小差异的原因之一。`csSavedB` 实测全为 0（只统计特定持久缓存路径），无法直接用该计数剥离缓存贡献。 |
| 构念效度：指标只代表特定侧面 | `flow_resumed_after_off_s` 含 500ms 保活包；`sc_delay` 含固定传播延迟与序列化时间；`vanillaBytesReceived` 是 Keel 自统计口径。 | 按 §4.2 逐项声明的含义解读，不把「保活恢复 1.0s」写成「地形恢复满速 1.0s」，不把「中继交付延迟 p95」写成「公网 ping p95」。 |
| 负载边界：黑洞期间静止 | 黑洞测试在 `sleep(2.0)` 静置后原地站立触发黑洞，黑洞期间不移动、不传送。 | 黑洞结果证明「低流量/静止会话在全向断流 12–17s 后仍存活并通过流恢复重建 QUIC 通道」；未直接测试「边高速跑图跨区块边遭遇 15s 全断流」的恢复极限。 |
| 非默认运行开关差异 | M3 收敛沙盒关掉了 `autoReconnect` 与 `chunkCache.persistent`；正式发行包两者默认开启。 | 关闭它们是为了隔离「重连成功」和「持久缓存命中」对「首连保持率/单会话带宽」的混淆。关闭重连让存活结论更严格；生产开启重连时极端情况多一层重连兜底。包级验收 B 保持出厂默认，验证真实开箱体验。 |
| 统计功效与单机共租户噪声 | 多数参数组 n=3–6（部分 n=1–2），未做参数区间假设检验（小样本正态假设不成立）；中继是 Python 单进程（UDP 循环有锁），Windows 默认定时器粒度（未显式 `timeBeginPeriod(1)`，睡眠粒度约 15.6ms 量级，虽然令牌桶短 sleep 与循环 select 超时会交织）可能给延迟投递带来毫秒级抖动；CPU 未绑核，后台存在空闲 Gradle 守护进程（PID 51536）与系统调度噪声。 | 报告均值/中位数与原始单次数值并附样本量；对 n≤2 的组一律标注探索性，不写「显著证明」。Python 中继时钟用 `time.monotonic()` 计时与定时投递，测量窗口时长按实测墙钟差（`duration_s`）计算，避免固定标称 20s 带来的系统性时长误差。 |
| 服务端参数热生效边界 | `quic.congestion` 与 `quic.resumeGraceSeconds` 在监听器 `bind` 时捕获。 | 测试通过重启宿主切换它们，结论对应「服务端开服时采用该配置」；玩家在开服运行中改这两项需重开 LAN/重启服务端才完全生效（客户端改 `tcpDelay/adaptive` 等连接级参数对新连接即时生效）。 |

---

## 10. M4 Rust 增强候选的预登记门槛与测量方法

立项纪律（铁律 5）：**无实测显著收益不为「全 Rust」而 Rust**。M4 预设两个候选方向及量化否决线：

### 10.1 预热 Zstd 字典（方向一，需显著冷启动/整段收益才接入）

- **设计设想（设计方案 1.4）**：上下行分别训练字典打进 jar；握手交换字典版本 + 哈希；不一致或对端为官方 Keel 时回退普通流式 Zstd。
- **关键协议事实（源码核实）**：
  - `ZstdCompressor` 生产编码参数：`level`（默认 3）、`WindowLog(window_log)`（Keel `window_log=22`，即 4 MiB 窗口）、`ChecksumFlag(false)`、`ContentSizeFlag(false)`、`DictIdFlag(false)`；每个批次上限 `MAX_BATCH_LEN` 分片，长度 `<= RAW_LIMIT` 走 `FrameKind::Raw` 原样发送，否则 `FrameKind::Data` 走 zstd 压缩后 `flush`（不关闭 stream，字典/历史跨批次连续保留）。解码器设 `WindowLogMax(window_log)`，同样流式连续解压。
  - **`DictIdFlag(false)` 意味着 zstd 帧头里根本不写字典 ID**：如果两端字典不一致，解码器不会报「字典 ID 不匹配」，而是轻则解压失败、重则**静默解出错误字节**。因此生产接入字典绝不可省略握手的字典哈希协商与回退（走 `hello.rs` 预留的 `ext_len:u16 | extensions` 扩展区携带哈希，不改固定头布局）。
  - **上行乐观发送问题**：客户端在收到 `ServerHello` 之前已经开始压缩并上行数据。上行若从第 0 字节用字典压缩，面对不支持该字典的官方 Keel 服务端必然解不开，除非等到 `ServerHello` 确认能力位后再切换上行（可参照 `CAPABILITY_COMPACT_UPLINK` 的协商后开启模式，或在帧中加分流标记）。相比之下，下行在 `ServerHello` 发出前服务端已完成握手确认，天然可在第 0 字节安全带字典。
- **离线 bench 方法（不先写进正式 jar，先做数据裁决）**：
  - 用 Keel 自带 `TraceWriter`（`.nttrace` 格式：`magic | u32 frame_count | [u64 timestamp_nanos][u8 op] ...`，由 `keel-tools` 的 `Trace::open` + `Trace::batches()` 还原为 Keel 批次字节序列）在真实宿主服务端录制两段独立会话：
    - 训练会话 A：7.69 MB 原始 trace（客户端实例 1 完整会话）；
    - 留出测试会话 B：7.94 MB 原始 trace（**重启全新客户端 JVM**，避免客户端内存缓存命中偏差与 A 高度同分布的假象）。
  - 交叉双向留出验证（防过拟合自证）：**A 训练字典 → B 测试**，以及反向 **B 训练字典 → A 测试**。
  - 字典训练：Rust `zstd` crate `dict::from_samples(samples, capacity)`（启用 `zdict_builder` 特性仅在离线工具 `keel-tools` 上，正式 JNI `keel-jni` 的 `zstd` 依赖树经 `cargo tree -p keel-jni -i zstd -e features` 核实**不含** `zdict_builder`）；字典尺寸档位 `16384, 32768, 65536, 114688` 字节。
  - 回放编码与正式代码**逐项一致**：`level=3, window_log=22, ChecksumFlag(false), ContentSizeFlag(false), DictIdFlag(false)`，复刻 `ZstdCompressor` 的 `run`/`flush` 循环与 `RAW_LIMIT` 分流、批次帧头格式。
  - **正确性校验**：对每个字典编码结果同时用对应字典初始化的 `raw::Decoder` 逐帧流式解压，与原始批次 payload 做 **逐字节相等断言**（任一不一致立即报错退出，确保收益数据来自合法可解码流）。
  - 测量指标：基线（无字典）总线字节 vs 字典总线字节的百分比变化，以及冷启动前缀（未压缩流前 16 KiB / 64 KiB / 256 KiB 分段）的字节节省。
  - 样本与工具源码归档：离线工具源码 `dict-bench.rs` 已归档至开发机 `mc_opt/scripts/m4_archive/dict-bench.rs`（测量后从仓库 `keel-tools` 中移除并还原 `Cargo.toml`，保持交付 jar 的 native 源码树干净；`native/` 下 `git status` 为空）。测试 trace 与字典文件保留在 `mc_opt/ab_lab/M4_DICT/`。

### 10.2 `AnvilLayers` / `DeltaCodec` 等 Java 编码下沉 Rust（方向二，预设 ≥10% CPU 占比门槛）

- 门槛规则：先用 profile 证明 Java 侧区块编码占高压区块发送期 CPU 时间 **≥10%**，否则不立项。
- 初测方法及局限（诚实披露）：测试探针 `CPUWATCH` 每 20ms 对所有 JVM 线程做 `Thread.getAllStackTraces()` 快照，仅统计 `RUNNABLE` 且栈中含 `dev.keel` 的样本并归类。
  - 在 22s 高负载窗口（跳点 57 次，`squeue` 峰值 169）只捕获到 `activeKeelSamples=21` 个 Keel 活跃样本（`jni_session_or_other=11`、`keel_java_other=10`，`java_chunk_encode` 0 个；`otherTop` 里多是 `fillInStackTrace`、`Inflater.end`、selector wakeup 等）。
  - **统计局限**：`getAllStackTraces()` 触发 JVM 安全点（safepoint），对极短的编码方法存在观测偏差，且分母仅 21——按「0 事件 rule-of-three」估算，95% 置信上界约为 `3/21 ≈ 14%`，**21 个样本不足以严格证明占比 <10%**。
  - 已知源码结构事实：`PaletteCodec` 的网格核心编码调用 Rust `NativeGrid`（已在 Rust），Java 侧主要是层布局/差分包装。为给出足够统计功效的严谨结论，正式结论采用后文用 JFR（Java Flight Recorder 自带 `ExecutionSample` 执行采样器，非安全点栈轮询）重测的样本数与占比（见 §12.2.2）。

---

# 第 11–12 节：原始实测数据汇总（由脚本直接从 `results.json` 生成）

> 以下表格由 `generate_m3_report_tables.py` 读取原始 JSON 自动计算，未做手工删改。区间格式为 `均值（最小~最大）`；样本量 n 明确标在单元格或列头。原始 JSON 已归档在仓库 `docs/ascherslink_bench_data/`。

## 11.1 参数收敛执行健康度与预检门禁

- clean 预检 `preflight.ok` = **True**；轮次记录：
  - 预检第 1 轮：`joined=True`，`transport=Keel_TCP`，`join_s=7.72`，`leave_ok=True`，`leave_s=0.44`，`STALLWATCH` 卡顿 `count=0, maxMs=0`。
  - 预检第 2 轮：`joined=True`，`transport=Keel_TCP`，`join_s=2.53`，`leave_ok=True`，`leave_s=0.46`，`STALLWATCH` 卡顿 `count=0, maxMs=0`。
- clean 日志干净断言 `assertions.logs_clean` = **True**；宿主/客户端日志错误条目：G1 `log_errors=0`，G3 `log_errors=0`，refine `g1.log_errors=0`、`g2_bh.log_errors=0`。
- 实验结束本实验拉起 Java 残留进程数：clean `leftover_alive_procs=[]`，refine `leftover=[]`；两脚本 `fatal` 异常均为 `None` / `None`。

## 11.2 建链保持率矩阵（clean G1，宿主 bbr、`resumeGraceSeconds=0`）

| 场景（链路模型） | `td/qt` 档位 | 总次数 n | QUIC 次数 | QUIC 保持率（Wilson 95% CI） | 全部进服成功次数 | `join_s` 均值（区间） | 断开后服务端清理成功次数 |
|---|---|---:|---:|---:|---:|---|---:|
| mild（45ms+0~20ms 抖动，3% 丢包） | `t250_q1500` | 3 | 0 | 0% (0/3) `0.0%–56.2%` | 3 | 2.71（2.5~3.09） | 3 |
| mild（45ms+0~20ms 抖动，3% 丢包） | `t600_q2000` | 3 | 3 | 100% (3/3) `43.8%–100.0%` | 3 | 2.91（2.39~3.23） | 3 |
| mild（45ms+0~20ms 抖动，3% 丢包） | `t1000_q3000` | 3 | 3 | 100% (3/3) `43.8%–100.0%` | 3 | 2.88（2.85~2.92） | 3 |
| mild（45ms+0~20ms 抖动，3% 丢包） | `t1500_q4000` | 3 | 3 | 100% (3/3) `43.8%–100.0%` | 3 | 3.13（2.67~3.92） | 3 |
| punch1（50ms+25ms，2% 丢包，丢首 1 C→S 数据报） | `t250_q1500` | 3 | 0 | 0% (0/3) `0.0%–56.2%` | 3 | 2.82（2.63~3.16） | 3 |
| punch1（50ms+25ms，2% 丢包，丢首 1 C→S 数据报） | `t600_q2000` | 3 | 0 | 0% (0/3) `0.0%–56.2%` | 3 | 3.02（2.99~3.05） | 3 |
| punch1（50ms+25ms，2% 丢包，丢首 1 C→S 数据报） | `t1000_q3000` | 3 | 0 | 0% (0/3) `0.0%–56.2%` | 3 | 3.55（3.4~3.72） | 3 |
| punch1（50ms+25ms，2% 丢包，丢首 1 C→S 数据报） | `t1500_q4000` | 3 | 2 | 67% (2/3) `20.8%–93.9%` | 3 | 3.74（3.51~3.89） | 3 |
| punch2（同左但丢首 2 C→S 数据报） | `t250_q1500` | 2 | 0 | 0% (0/2) `0.0%–65.8%` | 2 | 2.69（2.66~2.72） | 2 |
| punch2（同左但丢首 2 C→S 数据报） | `t600_q2000` | 2 | 0 | 0% (0/2) `0.0%–65.8%` | 2 | 3.05（2.93~3.17） | 2 |
| punch2（同左但丢首 2 C→S 数据报） | `t1000_q3000` | 2 | 0 | 0% (0/2) `0.0%–65.8%` | 2 | 3.55（3.5~3.6） | 2 |
| punch2（同左但丢首 2 C→S 数据报） | `t1500_q4000` | 2 | 2 | 100% (2/2) `34.2%–100.0%` | 2 | 4.1（3.92~4.28） | 2 |

## 11.3 精细握手权衡（refine G1，服务端 bbr）

### 11.3.1 纯封 UDP（`udp_blackhole=true`，只断 UDP 放行 TCP）下 TCP 回退总进服耗时（n=3/档）

| 档位 `td/qt` | 次数 | QUIC 次数 | `Keel_TCP` 次数 | 进服总耗时均值（区间，s） |
|---|---:|---:|---:|---|
| `base_t250_q1500` | 3 | 0 | 3 | 2.53（2.48~2.62） |
| `t1000_q3000` | 3 | 0 | 3 | 3.32（3.29~3.35） |
| `t1500_q4000` | 3 | 0 | 3 | 3.78（3.69~3.83） |
| `t1800_q4500` | 3 | 0 | 3 | 4.15（4.04~4.24） |
| `t2000_q5000` | 3 | 0 | 3 | 4.33（4.27~4.4） |

### 11.3.2 首 flight 丢包 `punch1`（n=6/档）与 `punch2`（n=4/档）QUIC 保持率

| 档位 | punch1 QUIC（n=6） | punch1 保持率（Wilson 95% CI） | punch1 `join_s` 均值 | punch2 QUIC（n=4） | punch2 保持率 | punch2 `join_s` 均值 | refine 内 punch1+punch2 合计保持 |
|---|---|---|---|---|---|---|---|
| `t1000_q3000` | 0/6 | 0% (0/6) `0.0%–39.0%` | 3.68s | 0/4 | 0% (0/4) | 3.71s | 0/10 |
| `t1500_q4000` | 5/6 | 83% (5/6) `43.6%–97.0%` | 3.94s | 2/4 | 50% (2/4) | 4.1s | 7/10 |
| `t1800_q4500` | 5/6 | 83% (5/6) `43.6%–97.0%` | 4.08s | 2/4 | 50% (2/4) | 4.33s | 7/10 |
| `t2000_q5000` | 4/6 | 67% (4/6) `30.0%–90.3%` | 4.22s | 3/4 | 75% (3/4) | 4.18s | 7/10 |

## 11.4 2 Mbps 饱和下行带宽矩阵（refine G1，客户端固定 `td/qt=1500/4000` 防非自变量掉 TCP）

### 11.4.1 `compression.adaptive`（ABABAB 交替，各 n=3，核心结论来源）

| 组别 | 传输协议 | `vanilla_equiv_mbps` 各轮 / 均值 | `wire_mbps_total` 均值 | `rtt_infl_p50` 均值 ms（区间） | `rtt_infl_p95` 均值 ms（区间） | `sc_delay_p95` 均值 ms（区间） | `squeue_avg` 均值 |
|---|---|---|---|---|---|---|---|
| `s2_base`（adaptive=false） | QUIC | 2.11 / 2.144 / 2.009 → **2.09** | 1.91 | 362.5（351.2~371.4） | 934.73（779.2~1015.2） | 1110.4（873.3~1239.8） | 68.73 |
| `s2_adapt`（adaptive=true） | QUIC | 2.059 / 2.01 / 2.087 → **2.05** | 1.92 | 313.13（272.4~335.4） | 790.1（702.8~891.2） | 940.73（903.5~974.8） | 66.73 |

- 相对变化（adapt 均值相对 base 均值）：有效负载吞吐 **-1.9%**（2.09 → 2.05 Mbps）；RTT 膨胀 p50 **-13.6%**（362.5 → 313.13 ms）；RTT 膨胀 p95 **-15.5%**（934.73 → 790.1 ms）；中继出口交付延迟 p95 **-15.3%**（1110.4 → 940.73 ms）。
- 配对逐对方向统计（共 3/3、3/3、2/3）：`adaptive` 的 RTT 膨胀 p50 在 3/3 对更低，RTT 膨胀 p95 在 3/3 对更低，中继交付延迟 p95 在 2/3 对更低（见下表第 2 对的中继 p95 为 adapt 903.5 > base 873.3，并非每对都赢）。有效负载吞吐差值 `-0.040 Mbps`（-1.9%）在 n=3 抖动范围内，结论是**吞吐基本打平**（不宣称精确无损）；延迟改善属于**均值与 3 对配对方向占优的趋势性证据**（n=3 小样本，未做大样本显著性检验），方向支持开启 AUTO，但置信程度应与 §9 的样本量声明一并理解。

| 配对组 | base p50 infl | adapt p50 infl | base p95 infl | adapt p95 infl | base 中继p95 | adapt 中继p95 |
|---|---|---|---|---|---|---|
| 第 1 对 | 364.9 | 272.4 | 1009.8 | 702.8 | 1218.1 | 943.9 |
| 第 2 对 | 351.2 | 335.4 | 779.2 | 776.3 | 873.3 | 903.5 |
| 第 3 对 | 371.4 | 331.6 | 1015.2 | 891.2 | 1239.8 | 974.8 |

### 11.4.2 其余探索组（小样本 + 含掉 TCP 组，**不据此改默认值**）

| 组别 | 传输协议 | `vanilla_equiv_mbps` | RTT 膨胀 p50 / p95 (ms) | 中继 `sc_delay_p95` (ms) | `squeue_avg` | 备注 |
|---|---|---|---|---|---|---|
| `s2_tq20_adapt` | `QUIC` | 2.03 | 402.0 / 906.2 | 1172.3 | 69.0 | n=1 探索样本 |
| `s2_tq120_adapt` | `QUIC` | 1.838 | 247.8 / 829.9 | 1017.0 | 93.1 | n=1 探索样本 |
| `s2_pacing_off_r1` | `QUIC` | 2.02 | 265.9 / 783.3 | 848.9 | 69.0 | n=1 探索样本 |
| `s2_pacing_off_r2` | `Keel_TCP` | 2.118 | 0.0 / 0.0 | 0.0 | 83.1 | 结束时掉到 `Keel_TCP`，**非有效 QUIC 对照** |

> 注：`squeue_avg` 全部在 62–93 区间（队列持续积压），确认 2 Mbps 下行管道已满载。
## 11.5 clean 4 Mbps 带宽矩阵与 BBR / Cubic 对照（含无效对照披露）

| 组别 | 宿主拥塞算法 | 结束时 `transport` | `vanilla_equiv_mbps` | 是否有效 QUIC 对照 |
|---|---|---|---|---|
| `bw4_base_r1` | BBR（G1） | `QUIC` | 2.676 | 是（但 4 Mbps 管道未完全打满） |
| `bw4_base_r2` | BBR（G1） | `QUIC` | 2.713 | 是（但 4 Mbps 管道未完全打满） |
| `bw4_adapt_r1` | BBR（G1） | `QUIC` | 2.671 | 是（但 4 Mbps 管道未完全打满） |
| `bw4_adapt_r2` | BBR（G1） | `QUIC` | 2.63 | 是（但 4 Mbps 管道未完全打满） |
| `bw4_tq20_adapt` | BBR（G1） | `QUIC` | 2.628 | 是（但 4 Mbps 管道未完全打满） |
| `bw4_tq120_adapt` | BBR（G1） | `QUIC` | 2.692 | 是（但 4 Mbps 管道未完全打满） |
| `bw4_pacing_off_r1` | BBR（G1） | `QUIC` | 2.61 | 是（但 4 Mbps 管道未完全打满） |
| `bw4_pacing_off_r2` | BBR（G1） | `QUIC` | 2.616 | 是（但 4 Mbps 管道未完全打满） |
| `bw4_lvl5` | BBR（G1） | `Keel_TCP` | 2.736 | **否（掉到 `Keel_TCP`）** |
| `bw4_lvl5_adapt` | BBR（G1） | `QUIC` | 2.658 | 是（但 4 Mbps 管道未完全打满） |
| `cub_bw4_base_r1` | Cubic（G3） | `QUIC` | 1.503 | 是（但 4 Mbps 管道未完全打满） |
| `cub_bw4_base_r2` | Cubic（G3） | `QUIC` | 1.604 | 是（但 4 Mbps 管道未完全打满） |
| `cub_bw4_adapt_r1` | Cubic（G3） | `QUIC` | 1.564 | 是（但 4 Mbps 管道未完全打满） |
| `cub_bw4_adapt_r2` | Cubic（G3） | `QUIC` | 1.548 | 是（但 4 Mbps 管道未完全打满） |

## 11.6 黑洞恢复矩阵汇总（`autoReconnect=false` 严格观察原会话恢复）

| 来源组 | 场景 | 黑洞时长(s) | 黑洞前协议 | 存活（未弹断线/未退世界） | `resumptions` 增量 | 解除后首入站 UDP 报文耗时(s)* | 结束后协议 |
|---|---|---:|---|---|---:|---:|---|
| clean G2 (bbr,grace=15) | `bh_3s` | 3 | `QUIC` | **True** | 0 | 0.12 | `QUIC` |
| clean G2 (bbr,grace=15) | `bh_6s` | 6 | `QUIC` | **True** | 0 | 0.33 | `QUIC` |
| clean G2 (bbr,grace=15) | `bh_9s` | 9 | `QUIC` | **True** | 1 | 1.5 | `QUIC` |
| clean G2 (bbr,grace=15) | `bh_12s` | 12 | `Keel_TCP` | **True** | 0 | - | `Keel_TCP` |
| clean G3 (cubic,grace=15) | `cub_bh_9s` | 9 | `QUIC` | **True** | 1 | 1.46 | `QUIC` |
| refine G2 (bbr,grace=15,固定td=1500) | `bh_12s_a` | 12 | `QUIC` | **True** | 1 | 1.01 | `QUIC` |
| refine G2 (bbr,grace=15,固定td=1500) | `bh_12s_b` | 12 | `QUIC` | **True** | 1 | 1.3 | `QUIC` |
| refine G2 (bbr,grace=15,固定td=1500) | `bh_15s` | 15 | `QUIC` | **True** | 1 | 1.09 | `QUIC` |
| refine G2 (bbr,grace=15,固定td=1500) | `bh_17s` | 17 | `QUIC` | **True** | 1 | 2.09 | `QUIC` |

*注：`flow_resumed_after_off_s` 是黑洞解除到收到**第一个任意入站 UDP 数据报**的时间（含 500ms 周期 keep-alive/ACK 帧），证明 QUIC 传输层恢复双向通信，不代表地形数据满速恢复耗时。clean G2 的 `bh_12s` 黑洞前/结束后协议显示为 TCP（开局即因未固定 `td` 掉到 TCP），refine 固定 `td=1500` 后 12s 两次均保持 QUIC 并通过 1 次流恢复存活。

## 12.1 整合包发行 zip 验收结果（官方上游 `v0.4.2` 为基线）

### 12.1.1 P0 zip 成员差异审计
- `ok` = **True**；被移除文件：`['overrides/mods/AschersRequiem-NetFix-1.0.jar']`；新增文件：`['overrides/mods/ascherslink-0.1.0+1.7.10-forge.jar']`；内容变更文件：`['manifest.json', 'modlist.html']`。
- B 包 mod jar 数量：**32**；包内 AschersLink jar SHA-256：`3115ae3db20ca8da0b5d38e0bcaecf12b97e21e74f45cb1557b9a88f546add85`；`manifest.json` version = `v0.4.3-ascherslink`（`name` 保持「灰烬余晖」不变）。
- 最终发行 zip（`aschers-requiem-v0.4.3-ascherslink-cf.zip`，185 个条目，115,024,641 字节）SHA-256：`b78e851f92f6df5c225eb52c1d5978943eb92e81d819eb37e08cb7de90790b4b`（构建脚本固定所有 zip 条目 `date_time=(1980,1,1,0,0,0)`，已用不同输出目录独立重打验证两次 zip 字节 SHA-256 完全一致）。

### 12.1.2 P1 零测试探针纯净 `mods/` 启动验收
- `ok` = **True**；`mods/` 内 jar 数 = **32**；不含测试探针 jar = **True**；日志记录 AschersLink 加载 = **True**；可见主窗口标题 = `['Minecraft 1.7.10']`；致命错误样本数 = **0**。
- 启动完成证据日志行（原文摘录）：
  - `[18:40:55] [Client thread/INFO]: Created: 64x64 textures/blocks-atlas`
  - `[18:41:00] [Client thread/INFO]: Created: 16x16 textures/items-atlas`
  - `[18:40:55] [Thread-14/INFO] [STDOUT]: [paulscode.sound.SoundSystemLogger:message:69]: Initializing LWJGL OpenAL`
  - `[18:40:55] [Thread-14/INFO] [STDOUT]: [paulscode.sound.SoundSystemLogger:message:69]:     (The LWJGL binding of OpenAL.  For more information, see http://www.lwjgl.org)`

### 12.1.3 新旧版本双向兼容性
| 方向 | `ok` | `joined` | `transport` | 完成 25/25 区块跳数 | 平均 `t_load25_s`(s) | 巡回线字节(MiB) | 客户端日志错误数 | 宿主日志错误数 |
|---|---|---|---|---:|---:|---:|---:|---:|
| `newClient_to_oldServer` | **True** | True | `Vanilla_TCP` | 8 | 0.42 | 1.977 | 0 | 0 |
| `oldClient_to_newServer` | **True** | True | `Vanilla_or_NetFix_TCP` | 8 | 0.29 | 1.9 | 0 | 0 |

### 12.1.4 包级 A/B：官方 `v0.4.2`（NetFix） vs `v0.4.3-ascherslink`（AschersLink AUTO）
- 中继弱网配置：`{'delay_ms': 45, 'jitter_ms': 20, 'loss': 0.03, 'cs_rate_bps': 4000000, 'sc_rate_bps': 4000000, 'max_queue_s': 2.5}`；执行顺序：`['A', 'B', 'B', 'A', 'B', 'A', 'A', 'B']`（ABBA BAAB，n=4/包）；每局均为**全新冷客户端 JVM + 全新释放 `overrides/`**；网络参数全部保持各包出厂默认。

| 序号 | 包 | `join_s` | 结束时协议 | 完成跳数(25/25) | 8跳巡回总耗时(s) | 单跳平均耗时(s) | 巡回线字节(MiB) | 巡回中见断线页 | 客户端日志错误数 | 有效完整完成 |
|---:|---|---:|---|---:|---:|---:|---:|---|---:|---|
| 1 | **A** | 5.75 | `Vanilla_or_NetFix_TCP` | 8 | 8.03 | 0.5 | 2.172 | False | 0 | **True** |
| 2 | **B** | 5.51 | `QUIC` | 8 | 7.69 | 0.46 | 2.424 | False | 0 | **True** |
| 3 | **B** | 5.53 | `QUIC` | 8 | 6.44 | 0.3 | 1.832 | False | 0 | **True** |
| 4 | **A** | 6.18 | `Vanilla_or_NetFix_TCP` | 8 | 7.92 | 0.49 | 2.33 | False | 0 | **True** |
| 5 | **B** | 5.66 | `QUIC` | 8 | 6.54 | 0.32 | 2.093 | False | 0 | **True** |
| 6 | **A** | 5.52 | `Vanilla_or_NetFix_TCP` | 8 | 5.17 | 0.15 | 1.444 | False | 0 | **True** |
| 7 | **A** | 6.01 | `Vanilla_or_NetFix_TCP` | 8 | 6.21 | 0.28 | 1.453 | False | 0 | **True** |
| 8 | **B** | 5.78 | `QUIC` | 8 | 7.24 | 0.41 | 2.19 | False | 0 | **True** |

- **包 A（官方 v0.4.2（NetFix））**：进服成功 `4/4`；8 跳完整完成 `4/4`。
  - `join_s`（全部已进服局）：`5.87（5.52~6.18）` s；若按全部 4 局含未进服超时值另算见原始 JSON。
  - 8 跳巡回总耗时（仅完整完成局）：`6.83（5.17~8.03）` s；单跳平均耗时：`0.35（0.15~0.5）` s；巡回线字节：`1.85（1.44~2.33）` MiB。
- **包 B（v0.4.3-ascherslink（AUTO））**：进服成功 `4/4`；8 跳完整完成 `4/4`。
  - `join_s`（全部已进服局）：`5.62（5.51~5.78）` s；若按全部 4 局含未进服超时值另算见原始 JSON。
  - 8 跳巡回总耗时（仅完整完成局）：`6.98（6.44~7.69）` s；单跳平均耗时：`0.37（0.3~0.46）` s；巡回线字节：`2.13（1.83~2.42）` MiB。
- 实验结束 `fatal` = `None`，`leftover` 残留进程 = `[]`。

#### 包级 A/B 的诚实解读（不夸大效果）

1. **B 包在包级对比中明确胜出的点是「冷启动 QUIC 保持」**：在 45ms+20ms 抖动、3% 丢包中继下，B 包 4/4 全新冷客户端**全部拿到 `QUIC`**，且实测开箱 `EFFECTIVE connect.tcpDelayMillis` 全为 `OK 1500`（其余两项 `quicTimeout=4000`、`adaptive=true` 在兼容阶段同样验证为出厂默认）。作为对照，旧包 A 全程为原版/NetFix TCP；而上游 Keel 默认 `tcpDelay=250` 在 M3 clean 同等级 mild 弱网下为 **0/3 QUIC**。
2. **8 跳核心区块完成耗时与线字节未分出显著高下**：A 包 8 跳巡回均值 6.83s（区间 5.17~8.03s），B 包均值 6.98s（区间 6.44~7.69s），两组区间明显重叠；B 的单跳均值与巡回线字节均值（0.37s vs 0.35s；2.13 vs 1.85 MiB）也略高（字节均值高约 +15%）。可能原因包括线字节统计了巡回窗口内除 5×5 核心区块外的服务端附带发送（视距 5 外圈区块、实体与同步包）以及 Keel 协议开销，而样本量仅 n=4 不足以分解这些来源。**因此我们不宣称新整合包「下载速度比旧包快 X%」或「比旧包省 X% 流量」**，包级实测支持的是：开箱全默认即可稳定走 QUIC、完整加载、无断线互踢、与未升级客户端/服务端互通。
3. 注意包级 A/B 用的是「以核心 5×5 区块加载完成为判据的 8 跳短巡回」（单跳平均仅 ~0.3–0.4s 即达到 25/25，随后只等 0.5s 固定收尾），统计的是**短脉冲完成耗时与伴随字节**，不是持续满载稳态吞吐——所以 M3 饱和带宽对 `adaptive` 的结论仍应基于第 11.4 节的 2 Mbps 满载测试。
## 12.2 M4 预热字典交叉验证与 Java 区块编码实测原始结果

### 12.2.1 预热 Zstd 字典交叉留出验证原始输出（生产 `zstd.rs` 同参数回放 + 逐字节解码校验通过）

```text
=== Train A -> Test B (held-out session on fresh client JVM) ===
$ dict-bench --train <sessA_server-20261231-175106-127.0.0.1_53025-1.nttrace> --test <sessB_server-20261231-175336-127.0.0.1_49310-2.nttrace> --sizes 16384,32768,65536,114688
exit=0
train batches=12735 samples=347 test batches=13205 test uncompressed=7.42 MiB
baseline level=3 wlog=22: wire=6868.24 KiB (90.4% of raw), encode=33.2 ms
  baseline cumulative wire at input milestones: 64KiB=40.0KiB 256KiB=170.6KiB 512KiB=420.9KiB 1MiB=854.9KiB 4MiB=3704.3KiB
dict size=16384 (actual 16384 bytes): wire=6911.86 KiB (-0.64% saved vs baseline stream), encode=35.3 ms
  64KiB wire=40.4KiB (-1.1% saved)  256KiB wire=170.5KiB (+0.0% saved)  512KiB wire=420.5KiB (+0.1% saved)  1MiB wire=853.3KiB (+0.2% saved)  4MiB wire=3719.3KiB (-0.4% saved)
dict size=32768 (actual 32768 bytes): wire=6902.05 KiB (-0.49% saved vs baseline stream), encode=34.0 ms
  64KiB wire=40.3KiB (-0.7% saved)  256KiB wire=170.0KiB (+0.3% saved)  512KiB wire=419.2KiB (+0.4% saved)  1MiB wire=849.5KiB (+0.6% saved)  4MiB wire=3707.7KiB (-0.1% saved)
dict size=65536 (actual 65536 bytes): wire=6893.33 KiB (-0.37% saved vs baseline stream), encode=33.8 ms
  64KiB wire=40.3KiB (-0.7% saved)  256KiB wire=169.9KiB (+0.4% saved)  512KiB wire=418.6KiB (+0.5% saved)  1MiB wire=850.0KiB (+0.6% saved)  4MiB wire=3700.6KiB (+0.1% saved)
dict size=114688 (actual 114688 bytes): wire=6876.41 KiB (-0.12% saved vs baseline stream), encode=35.7 ms
  64KiB wire=39.6KiB (+1.0% saved)  256KiB wire=168.7KiB (+1.1% saved)  512KiB wire=417.3KiB (+0.9% saved)  1MiB wire=844.3KiB (+1.2% saved)  4MiB wire=3683.7KiB (+0.6% saved)
  wrote dictionary -> C:\Users\CelestNya\WorkBuddy\系统空间\mc_opt\ab_lab\M4_DICT\prewarm_s2c_112k.dict


=== Train B -> Test A (reverse cross-validation) ===
$ dict-bench --train <sessB_server-20261231-175336-127.0.0.1_49310-2.nttrace> --test <sessA_server-20261231-175106-127.0.0.1_53025-1.nttrace> --sizes 32768,65536,114688
exit=0
train batches=13205 samples=363 test batches=12735 test uncompressed=7.18 MiB
baseline level=3 wlog=22: wire=6346.97 KiB (86.3% of raw), encode=36.0 ms
  baseline cumulative wire at input milestones: 64KiB=40.0KiB 256KiB=172.8KiB 512KiB=437.0KiB 1MiB=866.7KiB 4MiB=3683.1KiB
dict size=32768 (actual 32768 bytes): wire=6626.53 KiB (-4.40% saved vs baseline stream), encode=33.7 ms
  64KiB wire=40.3KiB (-0.7% saved)  256KiB wire=172.6KiB (+0.1% saved)  512KiB wire=436.7KiB (+0.1% saved)  1MiB wire=865.3KiB (+0.2% saved)  4MiB wire=3687.6KiB (-0.1% saved)
dict size=65536 (actual 65536 bytes): wire=6614.48 KiB (-4.21% saved vs baseline stream), encode=35.7 ms
  64KiB wire=40.1KiB (-0.2% saved)  256KiB wire=172.5KiB (+0.2% saved)  512KiB wire=436.1KiB (+0.2% saved)  1MiB wire=862.8KiB (+0.5% saved)  4MiB wire=3675.5KiB (+0.2% saved)
dict size=114688 (actual 114688 bytes): wire=6608.40 KiB (-4.12% saved vs baseline stream), encode=34.9 ms
  64KiB wire=39.5KiB (+1.2% saved)  256KiB wire=171.4KiB (+0.8% saved)  512KiB wire=435.1KiB (+0.4% saved)  1MiB wire=861.7KiB (+0.6% saved)  4MiB wire=3669.0KiB (+0.4% saved)
```

### 12.2.2 Java 区块编码工作量实测（以确定性内置计数为准）与方法审计记录

**裁决依据（非采样、直接读取服务端会话内置计数器）**：通过探针 `HOSTENC` 直接读取 Keel 服务端会话集合 `StreamTotals.servers`（只含 `InetSocketAddress` 远端玩家会话）中所有 `isOpen` 会话的 `ConnectionMetrics.chunkStats()`（底层即 `ChunkCache.stats(channel)`）的 `packets()` 与 `transformNanos()`，配合宿主 JVM `OperatingSystemMXBean.getProcessCpuTime()` 进程总 CPU 时间增量对照：

| 会话路径与窗口 | 服务端会话协议 | 窗口时长(s) | 窗口内传送次数 | 客户端收到等价原版量(MiB) | 服务端 `packets()` 增量 | 服务端 `transformNanos()` 增量 | 宿主 CPU 时间(s) / 均核数 | `STALLWATCH` 卡顿 |
|---|---|---:|---:|---:|---:|---:|---|---|
| `first_tour_13hops` | `QUIC` | 26.073 | 13 | 5.42 | **0** | **0** | 26.516s / 1.02 核 | `OK count=0 maxMs=0 ::` |
| `revisit_tour_13hops` | `QUIC` | 26.104 | 13 | 6.02 | **0** | **0** | 20.016s / 0.77 核 | `OK count=0 maxMs=0 ::` |
| `Keel_TCP 回退对照窗口` | `Keel_TCP` | 24.031 | 16 | 6.95 | **0** | **0** | 21.375s / 0.89 核 | 未测（同预生成模板） |

上述窗口全部在严格 `SETVDV 5`（服务端视距 5，完全落在预生成半径内）执行，宿主未发生实时地形生成卡顿（QUIC 组 `STALLWATCH` 明确 `count=0, maxMs=0`），客户端也确实收到了数 MiB 地形包（QUIC 下流式 Zstd 压缩由 Rust `NativeSession`/`quicWriteSession` 路径完成，在栈观察与源码中均确认）。

- **可以严格得出的结论**：在这些会话中，Java `ChunkCache`（含其内部的 `AnvilLayers`、`ChunkEncoder`、`DeltaCodec` 层）的**有效转换计数 `packets()` 为 0、转换耗时 `transformNanos()` 为 0**——即 Java 区块层编码器在这些会话里**没有发生转换工作**。因此「把 `AnvilLayers`/`DeltaCodec` 从 Java 下沉到 Rust 以获得服务端 ≥10% CPU 收益」的前提（这些 Java 编码器正在承担 ≥10% 负载）不成立，**M4 第二项正式判定不立项**。
- **口径边界（不夸大表述）**：`packets`/`transformNanos` 是 `ChunkCache` 自身分支内的计数器（只有进入 `cache != null && cache.manifest != null && eligible(size)` 且完成 layout 编码才累加），它的 0 严格证明的是「`ChunkCache` 这条 Java 区块转换链没有干活」，不等于「服务端整个网络栈没有任何 Java CPU 开销」（Java 侧仍有序列化、Netty 字节缓冲与 Rust JNI 写入开销，这些不依赖 `AnvilLayers`/`DeltaCodec` 下沉）。

**方法审计记录（哪些测量尝试被否决及原因，供后续复盘）**：为防止后人重复踩坑，如实记录为测 M4 CPU 占比试过的几种采样方法及其各自发现的偏差，均未采纳作为最终裁决依据：

1. **JFR `jdk.ExecutionSample` 单开**：HotSpot JFR 的 `ExecutionSample` 只采 `_thread_in_java` 状态线程，Keel 大量压缩在 Rust JNI 内（线程处于 `_thread_in_native`）导致其几乎不被采到；且默认采样周期下 28s 仅得 411 个样本、其中 Keel 相关栈极少，样本量不足以证明 `<10%`。
2. **JFR 追加 `jdk.NativeMethodSample`**：实测该事件会把「阻塞在 native socket poll/accept 里睡觉」的线程一并采入（2,297 个 native 样本中 `PackProbe-Control`、`ALGuiProbe-Socket`、多个 Netty 线程各自恰好 280 个样本，栈顶全是 selector poll），属于阻塞时间而非 CPU 时间，不能直接当 CPU 分母。
3. **自研 50ms 区间 CPU 增量加权 + 事后抓栈（`CPUTRACE`）**：用 `getThreadCpuTime` 过滤区间内有 CPU 增量的线程后再抓栈，但「区间结束再抓栈」会把刚干完活已返回 `Unsafe.park`/`Thread.sleep`/`poll0` 的线程错归到睡眠叶帧（实测 `topOtherLeaves` 大量是 `Unsafe.park` 7.9s、`Thread.sleep` 2.4s）。
4. **自定义 ASM 括号计时 coremod（`TimerPlugin`）尝试**：因 Keel 类在 coremod 阶段加载，普通 `@Mod` 阶段注册来不及织入；改成 `IFMLLoadingPlugin` 后试跑宿主在卸载阶段遇到一次 Angelica `EntityRenderer` 空指针崩溃（栈在 `skipRenderWhenIconified`/`EntityRenderer.func_78480_b`，与计时器无关，但属宿主插桩额外变量），为避免为次要测量继续污染实验环境而终止该路线，回归确定性内置计数。

## 12.3 最终证据分级与交付清单总表

| 结论 | 证据强度 | 支撑数据位置 | 是否已写进交付默认值 |
|---|---|---|---|
| 默认 `tcpDelay=250ms` 在轻度弱网/首包丢包下过早掐死 QUIC；改 `1500`（配 `quicTimeout=4000`）显著提高 QUIC 保持率，纯封 UDP 回退代价仅 +1.25s | **较强（同机制硬定时截断 + 多次独立重复）** | §11.2、§11.3（n=3~6/档） | **是（AUTO 默认 1500/4000）** |
| `compression.adaptive=true`（level=3）在 2 Mbps 饱和下行下吞吐基本打平（-1.9%），RTT 膨胀与中继延迟均值改善 ~13–15% | **中等（ABAB 交替各 n=3，配对方向多数占优但样本小）** | §11.4.1 | **是（AUTO 默认 true）** |
| BBR 优于 Cubic（4 Mbps 下 Cubic 有效负载 ~1.55 Mbps vs BBR ~2.69 Mbps） | **中等（有效 QUIC 对照但不同宿主批次非严格同时交错，机制亦支持）** | §11.5 | **保持默认 `bbr`** |
| 9–17s 全向 UDP 黑洞可经流恢复存活（12/15/17s 全 `resumptions+1`，首入站 UDP 1.0–2.1s） | **中等（存活率 100% 但时长档样本 n=1~2，且静止负载）** | §11.6 | **保持默认 `resumeGraceSeconds=15`** |
| `targetQueueMillis=20/120` 优于默认 40 | **不成立（各 n=1 探索样本）** | §11.4.2 | **否（保持 40）** |
| `pacing.enabled=false` 有明确净收益 | **不成立（有效 QUIC 样本仅 n=1 且机理上 QUIC 刹车水位很少触发）** | §11.4.2、§4.3 | **否（保持默认 true）** |
| 预热 Zstd 字典能显著省流量 | **否决（交叉留出验证反向反而变大 4.1–4.4%，正向最好 -0.12%，冷启动前 64KiB 只省 ~0.4KiB）** | §12.2.1 原始输出 | **否（未并入 jar，仓库代码已清理）** |
| `AnvilLayers`/`DeltaCodec` 下沉 Rust 有 ≥10% CPU 收益 | **前提不成立（这些 Java 编码器在会话上 `packets=0`）** | §12.2.2 | **否（不立项）** |
| 整合包 zip 完整性、32 jar 纯净启动、双向兼容、4/4 冷启动 AUTO 拿 QUIC | **强（精确文件审计 + 实测全过 + 零日志致命错误）** | §12.1.1–§12.1.4 | **是（交付整合包 `v0.4.3-ascherslink`）** |


## 13. 复现命令与产物索引

### 13.1 模组 jar 构建与离线 ASM 验证

源码位于 fork 仓库 `CelestNya/Keel` 分支 `ascherslink-1.7.10`（目录布局为 Stonecutter 工程，模块 `:platform:legacy:1.7.10-forge`）：

```bash
./gradlew --offline :platform:legacy:1.7.10-forge:verifyModJar --console=plain
# 输出：platform/legacy/versions/1.7.10-forge/build/libs/ascherslink-0.1.0+1.7.10-forge.jar
```

本机实测构建参数：`JAVA_HOME` 指向 JDK 21（仅用于 Gradle 构建工具链，产物 target Java 8；游戏运行实测在 Temurin JRE 8u514 上进行），`RUSTUP_TOOLCHAIN=stable-x86_64-pc-windows-msvc`，`GRADLE_USER_HOME` 指向离线缓存。离线 ASM 钩子与字节码校验脚本 `run_verify.py` 输出 `ALL_OK`（16/16 PASS）。

### 13.2 整合包 zip 构建与字节级复现

```bash
python scripts/build_ascherslink_release.py   --base-zip aschers-requiem-v0.4.2-cf.zip   --al-jar ascherslink-0.1.0+1.7.10-forge.jar   --out-dir ./build/v0.4.3-ascherslink   --out-zip ./aschers-requiem-v0.4.3-ascherslink-cf.zip
```

脚本固定了 zip 条目时间戳，因此相同输入 jar 与 base zip 任意两次、任意目录运行均产出相同 SHA-256：
`b78e851f92f6df5c225eb52c1d5978943eb92e81d819eb37e08cb7de90790b4b`。

### 13.3 原始数据文件索引

所有表格来源 JSON 与哈希清单位于 `docs/ascherslink_bench_data/`（`SHA256SUMS.txt` 校验各原始文件字节哈希）；完整报告与本机同步副本另存于 `docs/` 下。
