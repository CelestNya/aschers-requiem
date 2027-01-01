# AschersLink 发布前审查修复（2027-01-01）

本记录对应模组仓库 `CelestNya/Keel` 的审查修复分支 `fix/review-hardening`（PR #1），以及本仓库的同步配方更新。它不修改此前的基线、实验数据和历史验收结论。

## 模组变更

基于 `55e181b` 之后的四个独立提交：

| 提交 | 内容 |
|---|---|
| `a7f466c` | `GuiDisconnected` 在字段赋值之后读取断线原因；自动重连每轮 2s/5s/10s 次数在重新进服或手动重连后复位；Esc 等任意键标记手动取消 |
| `14f3d9e` | 未激活 Keel 会话的原版回退 TCP：长度前缀上限 5 字节、单帧上限 8 MiB（编解码两侧检查）；Keel 会话保持 3 字节分帧 |
| `8eb998b` | coremod 启动时设置 `fml.readTimeout=120`（不覆盖显式用户值） |
| `3581c49` | 链路记忆按 `(主地址, UDP 加速地址)` 组合键记录/读取 |

当前模组提交：`3581c49b6304376c77a8b4f6441fd19fb30a4b3f`。

## 新产物

- `ascherslink-0.1.0+1.7.10-forge.jar`
  - 大小：1,802,577 字节
  - SHA-256：`822dd337bb7befe0a015bb38482a83959e39ccf18b803df609aeb96339f39148`
- 整合包 `aschers-requiem-v0.4.3-cf.zip`（基座仍为 `v0.4.2-perf`，34 个模组 jar）
  - 大小：115,236,236 字节
  - SHA-256：`58a976b6ec466a50bb00fa08e41463d5af7014d46826b93a50188413da155695`

两次独立目录的构建结果一致；该哈希在 Python 3.15.0b1 / zlib-ng 1.3.1 环境生成。不同 Python/zlib 可能产生不同的压缩字节，跨环境复现前需固定工具链。

## 验证范围

- 模组定向测试 18 项全部通过，`BUILD SUCCESSFUL`（测试类见模组 PR #1）。
- 整合包构建脚本的正常校验模式通过：基座哈希、jar 哈希与字节数、子模块 HEAD、34 个模组 jar、输出哈希均匹配。
- 与 `v0.4.2-perf` 的 zip 成员差异严格为：新增 AschersLink jar、删除 NetFix 与 fastchunkcodec、更新 `manifest.json` 与 `modlist.html`。
- 尚未在真实 1.7.10 Forge 客户端中做断线重连、大包传输和双端互通的游戏内冒烟。
