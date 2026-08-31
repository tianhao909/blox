# Blox 可复现性检查表

> 环境：conda env `blox-qoder`，Python 3.9.25，numpy 1.23.5，pandas 1.3.0，protobuf 3.20.3，grpcio 1.78.0
> 检查时间：2026-03-03

---

## 一、环境安装（Readme.md § Installation）

| # | Readme 步骤 | 结果 | 备注 |
|---|------------|------|------|
| 1 | `pip install grpcio` | ✅ 成功 | 安装 grpcio 1.78.0 |
| 2 | `pip install matplotlib` | ✅ 成功 | 安装 matplotlib 3.9.4 |
| 3 | `pip install pandas==1.3.0` | ⚠️ 需补充 | pandas 1.3.0 与 numpy≥2.0 二进制不兼容，**必须额外安装 `numpy<1.24`**（如 1.23.5） |
| 4 | `pip install grpcio-tools` | ✅ 成功 | 安装 grpcio-tools 1.78.0 |
| 5 | （未列出）protobuf 版本 | ⚠️ 需补充 | 默认安装 protobuf 6.x，但 gRPC stubs 用旧 API 生成，需要 **protobuf≤3.20.x**，或者命令前缀 `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python` |
| 6 | （未列出）redis | ⚠️ 缺失 | `node_manager.py`（Cluster Mode）需要 `redis` 包，Readme 未提及 |

### 安装补丁建议
```bash
pip install 'numpy==1.23.5'
pip install 'protobuf==3.20.3'
pip install redis          # 仅 Cluster Mode 需要
```

---

## 二、Readme.md — Simulation Mode

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| S1 | **Terminal 1** `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator_simple.py --cluster-job-log ./cluster_job_log --sim-type trace-synthetic --jobs-per-hour 1 --exp-prefix test` | ❌ 路径错误 → ⚠️ 修正后成功 | `./cluster_job_log` 不存在；实际路径为 `./trace-data/cluster_job_log`。使用错误路径时 simulator 启动但 workload 初始化失败（`AttributeError: 'SimulatorRunner' object has no attribute 'workload'`）。**修正路径后 gRPC 服务正常启动。** |
| S2 | **Terminal 2** `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python las_scheduler.py --simulate --load 1 --exp-prefix test` | ✅ 成功（路径修正后） | 配合 S1 修正路径后，scheduler 通过 gRPC 连接 simulator，正常调度 job，输出 Metric Data。LAS 调度逻辑运行正确。 |

---

## 三、Readme.md — Reproducing Artifacts（Figure 6/7）

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| A1 | **Terminal 1** `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator.py --cluster-job-log ./cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix test` | ❌ 路径错误 → ⚠️ 修正后成功 | 同上，`./cluster_job_log` 应为 `./trace-data/cluster_job_log`。修正后 simulator.py 正常启动。 |
| A2 | **Terminal 2** `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python blox_new_flow_multi_run.py --simulate --load 6 --exp-prefix test` | ❌ 文件不存在 → ⚠️ 修正后成功 | `blox_new_flow_multi_run.py` 不在根目录，实际在 `blox_examples/blox_new_flow_multi_run.py`。且需要设置 `PYTHONPATH` 包含项目根目录。修正命令：`PYTHONPATH=. python blox_examples/blox_new_flow_multi_run.py --simulate --load 6 --exp-prefix test`。修正后正常运行，调度 job 并输出 Metric Data。 |

---

## 四、Readme.md — Figure 12（Acceptance Policy）

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| B1 | **Terminal 1** `python simulator_acceptance_policy.py ...` | ❌ 文件不存在 | `simulator_acceptance_policy.py` 不在根目录，实际在 `simulator_runner/simulator_acceptance_policy.py`。 |
| B2 | **Terminal 2** `python blox_new_flow_multi_run.py ...` | ❌ 同 A2 | 同上，文件在 `blox_examples/` 下。 |

---

## 五、Readme.md — Figure 12/13（Dual Load）

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| C1 | **Terminal 1** `python simulator_dual_load.py --cluster-job-log ./cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix test` | ❌ 路径错误 → ⚠️ 修正后成功 | `./cluster_job_log` → `./trace-data/cluster_job_log`。修正后 `simulator_dual_load.py` 启动正常。 |
| C2 | **Terminal 2** `python blox_new_flow_multi_run.py --simulate --load 6 --exp-prefix test` | ❌ 路径+运行时错误 | 文件路径同 A2。修正路径和 PYTHONPATH 后启动，但遇到 `AssertionError: GPU UUIDs 1  GPUs on node 4`（cluster_state.py 中断言失败）。**simulator_dual_load.py 的集群配置与 blox_new_flow_multi_run.py 不完全兼容。** |

---

## 六、Readme_figure.md — Figure 6/7

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| F1 | 同 A1 | ❌→⚠️ | 同 §三，路径问题 |
| F2 | 同 A2 | ❌→⚠️ | 同 §三，文件路径问题 |

---

## 七、Readme_figure.md — Figure 12/13

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| G1 | 同 C1 | ❌→⚠️ | 同 §五 |
| G2 | 同 C2 | ❌ | 同 §五，AssertionError |

---

## 八、Readme_figure.md — Figure 14 & 15b

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| H1 | **Terminal 1** `python simulator_dual_load.py ...` | ⚠️ 修正路径后成功 | 同上 |
| H2 | **Terminal 2** `python blox_new_flow_dynamic_policy.py --cluster-job-log ... --sim-type ... --jobs-per-hour 6 --exp-prefix test` | ❌ 多个问题 | **问题1**：文件在 `blox_examples/` 下，不在根目录。**问题2**：依赖 `predict_simulation` 模块在 `simulator_runner/` 下，需额外 PYTHONPATH。**问题3**：Readme 给的参数 `--cluster-job-log`、`--sim-type`、`--jobs-per-hour` 该脚本不支持（`unrecognized arguments`）。**问题4**：即使用正确参数 `--simulate --load 6 --exp-prefix test`，`BloxManager.__init__` 也报 `AttributeError: 'Namespace' object has no attribute 'node_manager_port'`（argparse 缺少必要参数定义）。 |

---

## 九、Readme_figure.md — Figure 15a

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| I1 | **Terminal 1** `python simulator_dual_load_small_large.py ...` | ❌ 文件不存在 | 不在根目录，实际在 `simulator_runner/simulator_dual_load_small_large.py`。设置 `PYTHONPATH=.` 后 import OK，gRPC 服务可启动。 |
| I2 | **Terminal 2** `python blox_new_flow_dynamic_policy.py ...` | ❌ 同 H2 | 同 §八的所有问题 |

---

## 十、Readme.md — Cluster Mode

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| K1 | `python las_scheduler_cluster.py --round-duration 30 ...` | ✅ import 成功 | 脚本可正常 import，未实际运行（需真实集群） |
| K2 | `python node_manager.py --ipaddr ... --interface ...` | ❌ 缺少依赖 | `ModuleNotFoundError: No module named 'redis'`。Readme 提到需要 `redis-server`，但未列出 `pip install redis`。 |

---

## 十一、Readme.md — Parallel Simulation

| # | 命令 | 结果 | 问题说明 |
|---|------|------|---------|
| P1 | `python simulator_simple.py ... --simulator-rpc-port 50511` | ✅ 参数可识别 | 支持 `--simulator-rpc-port` 参数 |
| P2 | `python las_scheduler.py ... --simulator-rpc-port 50511` | ✅ 参数可识别 | 支持 `--simulator-rpc-port` 参数 |

---

## 汇总

### 共性问题
1. **Trace 路径错误**：所有命令中 `--cluster-job-log ./cluster_job_log` 应为 `--cluster-job-log ./trace-data/cluster_job_log`
2. **脚本路径错误**：`blox_new_flow_multi_run.py`、`blox_new_flow_dynamic_policy.py` 在 `blox_examples/` 下；`simulator_acceptance_policy.py`、`simulator_dual_load_small_large.py`、`predict_simulation.py` 在 `simulator_runner/` 下
3. **缺少 PYTHONPATH 说明**：从子目录运行脚本时需要 `PYTHONPATH=.`（项目根目录）
4. **依赖不完整**：缺少 `numpy` 版本约束、`protobuf` 版本约束、`redis` 包

### 按严重程度分类

| 等级 | 数量 | 描述 |
|------|------|------|
| 🔴 阻塞（无法运行） | 5 | 文件路径不存在、缺少模块依赖 |
| 🟡 需修正（修正后可运行） | 4 | trace 路径错误、需 PYTHONPATH |
| 🟢 可运行 | 3 | Simulation Mode（修正后）、Parallel Mode、Cluster scheduler import |
| ⚪ 代码 Bug | 2 | `blox_new_flow_dynamic_policy.py` argparse 不完整、`simulator_dual_load.py` 集群配置断言 |
