<!-- badges -->
<p align="center">
  <a href="https://github.com/msr-fiddle/blox"><img src="https://img.shields.io/badge/GitHub-msr--fiddle%2Fblox-blue?logo=github" alt="GitHub"></a>
  <a href="LICENSE.txt"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Python-3.8%2B-blue?logo=python" alt="Python 3.8+">
  <img src="https://img.shields.io/badge/EuroSys-2024-orange" alt="EuroSys 2024">
  <a href="Readme.md"><img src="https://img.shields.io/badge/lang-English-blue" alt="English"></a>
</p>

# Blox：模块化深度学习调度器工具包

> **论文：** *Blox: A Modular Toolkit for Deep Learning Schedulers* — EuroSys 2024
> Saurabh Agarwal (UW-Madison), Amar Phanishayee (MSR), Shivaram Venkataraman (UW-Madison)
> 隶属于 Microsoft Research [Project Fiddle](https://aka.ms/msr-fiddle)

Blox 是一个**模块化、可组合的框架**，用于构建、比较和快速原型化深度学习集群调度器。它将调度器分解为七个可插拔的抽象组件，使研究者能够以**极少的代码改动**（通常 < 300 行）实现新的调度策略，并通过内置仿真或真实集群部署进行评估。

---

## 目录

- [架构概览](#架构概览)
- [核心抽象](#核心抽象)
- [已实现的调度器](#已实现的调度器)
- [安装指南](#安装指南)
- [快速开始 — 仿真模式](#快速开始--仿真模式)
- [论文实验复现](#论文实验复现)
- [进阶用法](#进阶用法)
- [项目结构](#项目结构)
- [常见问题 (FAQ)](#常见问题-faq)
- [引用](#引用)
- [开源协议](#开源协议)

---

## 架构概览

Blox 将深度学习调度器分解为 **七个可插拔的抽象**，以轮次制（round-based）调度循环的方式协同工作。CentralScheduler 负责所有调度决策，WorkerManager 在各节点上执行任务，BloxClientLibrary 收集应用级指标。

```
┌─────────────────────────────────────────────────────────────────┐
│                      CentralScheduler                           │
│                                                                 │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌────────────┐  │
│  │  任务准入  │──▶│ 任务调度  │──▶│ 任务放置  │──▶│ 任务启动    │  │
│  │   策略    │   │   策略    │   │   策略    │   │  与抢占     │  │
│  └──────────┘   └──────────┘   └──────────┘   └─────┬───────┘  │
│        ▲              ▲              ▲               │          │
│        │         ┌────┴────┐         │               │          │
│        └─────────│  指标    │─────────┘               │          │
│                  │  收集器  │                          │          │
│                  └────┬────┘                          │          │
│                       ▲                              │          │
│                  ┌────┴────┐                         │          │
│                  │  集群   │                          │          │
│                  │  管理器 │                          │          │
│                  └─────────┘                         │          │
└──────────────────────────────────────────────────────┼──────────┘
                                               gRPC   │
                      ┌────────────────────────────────┘
                      ▼
        ┌─────────────────────────┐
        │    WorkerManager (×N)   │
        │  ┌─────┐ ┌─────┐       │
        │  │ GPU │ │ GPU │ ...   │
        │  └──┬──┘ └──┬──┘       │
        │     │       │          │
        │  ┌──┴───────┴──┐      │
        │  │BloxClient   │      │
        │  │   Library   │      │
        │  └─────────────┘      │
        └─────────────────────────┘
```

---

## 核心抽象

| 抽象 | 职责 | 输入 | 输出 |
|---|---|---|---|
| **任务准入策略** (Job Admission) | 对新到达的任务进行准入控制 | 新任务, ClusterState, JobState | 被接受的任务 |
| **集群管理** (Cluster Management) | 跟踪节点的添加/移除/故障 | 新节点, ClusterState | — |
| **任务调度策略** (Job Scheduling) | 决定本轮**哪些**任务运行 | ClusterState, JobState | 任务优先级列表 |
| **任务放置策略** (Job Placement) | 决定每个任务在**哪里**运行 | 优先级列表, ClusterState, JobState | 分配方案, 抢占列表 |
| **任务启动与抢占** (Launch & Preemption) | 启动/检查点恢复任务 | 分配方案, ClusterState, JobState | — |
| **指标收集** (Metric Collection) | 收集每轮迭代/系统级指标 | JobState, ClusterState | — |
| **负载生成** (Workload Generation) | 为仿真合成任务到达流 | trace 配置 | 任务流 |

---

## 已实现的调度器

| 调度器 | 策略类型 | 修改的模块 | 新增代码行数 | 来源 |
|---|---|---|---|---|
| **FIFO** | 先进先出 | Scheduling | 12 | Philly [ATC '19] |
| **LAS** | 最少已获服务 | Scheduling | 12 | — |
| **SRTF** | 最短剩余时间优先 | Scheduling | ~30 | — |
| **Tiresias** | 离散化 LAS + 放置 | Scheduling, Placement | 295 | NSDI '19 |
| **Optimus** | 边际收益 + Loss | Scheduling, Placement, Metric | 246 | EuroSys '18 |
| **Gavel** | 异构感知 LAS | Scheduling, Placement, Metric | 539 | OSDI '20 |
| **Pollux** | 最大 Goodput（弹性） | Scheduling, Metric, Workload | 1157 | OSDI '21 |
| **Themis** | 完成时间公平性 | Scheduling, Metric | 745 | NSDI '20 |
| **Synergy** | 资源敏感 FIFO | Scheduling, Placement, Workload | 1137 | OSDI '22 |

### 准入策略

| 策略 | 文件 | 说明 |
|---|---|---|
| Accept All | `admission_control/accept_all.py` | 接受所有到达的任务 |
| Load-Based Accept | `admission_control/load_based_accept.py` | 当 GPU 需求达到可配置阈值（如 1.2×、1.4×）时停止准入 |

### 放置策略

| 策略 | 文件 | 说明 |
|---|---|---|
| Consolidated | `placement/consolidated.py` | 最大化节点内聚合放置 |
| Application-Determined | `placement/placement.py` | 尊重任务自身的放置偏好 |
| Synergy | `placement/synergy_placement.py` | CPU + 内存感知放置 |

---

## 安装指南

### 前置要求

- Python 3.8 – 3.10（已在 3.9 上测试）
- `conda`（推荐）或 `virtualenv`

### 创建环境并安装依赖

```bash
# 创建 conda 环境
conda create -n blox python=3.9 -y
conda activate blox

# 核心依赖
pip install grpcio
pip install grpcio-tools
pip install matplotlib
pip install pandas==1.3.0
pip install numpy==1.23.5         # 必须：pandas 1.3.0 与 numpy >= 2.0 的 C 扩展不兼容

# 仅集群模式需要（可选）
pip install redis
```

> **注意：** 所有仿真器/调度器命令都需要添加环境变量前缀
> `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python`，因为预生成的 gRPC stubs
> 使用了旧版 protobuf 描述符 API。

---

## 快速开始 — 仿真模式

Blox 仿真需要**两个终端窗口**：一个运行仿真器（Simulator，负责任务生成和集群模拟），另一个运行调度器（Scheduler，负责调度逻辑）。

### 1. LAS 调度器（最简示例）

**终端 1 — 仿真器：**
```bash
cd /path/to/blox
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python simulator_simple.py \
    --cluster-job-log ./trace-data/cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 1 \
    --exp-prefix las_test
```

**终端 2 — 调度器：**
```bash
cd /path/to/blox
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python las_scheduler.py \
    --simulate \
    --load 1 \
    --exp-prefix las_test
```

> **重要：** 确保两个命令的 `--exp-prefix` 一致。
> 同一台机器默认只能运行一组仿真器+调度器（默认 gRPC 端口：50050）。如需并行运行多组，请参考[并行仿真](#并行仿真)。

### 2. 运行多调度器对比 (FIFO, LAS, Optimus)

**终端 1 — 仿真器（多调度器模式）：**
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python simulator.py \
    --cluster-job-log ./trace-data/cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 6 \
    --exp-prefix multi_test
```

**终端 2 — 多调度器运行脚本：**
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  PYTHONPATH=.:$PYTHONPATH \
  python blox_examples/blox_new_flow_multi_run.py \
    --simulate \
    --load 6 \
    --exp-prefix multi_test
```

> 该实验约需 8 小时，将生成 FIFO、LAS、Optimus 的 CDF、JCT 及运行时指标。

---

## 论文实验复现

所有图表复现命令均遵循双终端模式。**Trace 文件**位于 `./trace-data/cluster_job_log`。

### Figure 6 & 7 — 调度策略对比（JCT 与响应性）

| 终端 | 命令 |
|---|---|
| **T1**（仿真器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig6` |
| **T2**（调度器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python blox_examples/blox_new_flow_multi_run.py --simulate --load 6 --exp-prefix fig6` |

预计运行时间：约 8 小时。输出：FIFO / Tiresias / Optimus 的 JCT CDF 分布图和平均响应性。

### Figure 12 — 组合准入策略 + 调度策略

| 终端 | 命令 |
|---|---|
| **T1**（仿真器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python simulator_runner/simulator_acceptance_policy.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig12` |
| **T2**（调度器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python blox_examples/blox_new_flow_multi_run.py --simulate --load 6 --exp-prefix fig12` |

### Figure 12 & 13 — 双负载准入控制

| 终端 | 命令 |
|---|---|
| **T1**（仿真器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator_dual_load.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig13` |
| **T2**（调度器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python blox_examples/blox_new_flow_multi_run.py --simulate --load 6 --exp-prefix fig13` |

### Figure 14 & 15 — 自动调度器合成器

| 终端 | 命令 |
|---|---|
| **T1**（仿真器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator_dual_load.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig14` |
| **T2**（调度器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:simulator_runner:$PYTHONPATH python blox_examples/blox_new_flow_dynamic_policy.py --simulate --load 6 --exp-prefix fig14` |

> **注意：** `blox_new_flow_dynamic_policy.py` 依赖 `simulator_runner/` 中的 `predict_simulation` 模块。

### Figure 15a — 突发负载（小任务/大任务）

| 终端 | 命令 |
|---|---|
| **T1**（仿真器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python simulator_runner/simulator_dual_load_small_large.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig15a` |
| **T2**（调度器） | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:simulator_runner:$PYTHONPATH python blox_examples/blox_new_flow_dynamic_policy.py --simulate --load 6 --exp-prefix fig15a` |

---

## 进阶用法

### 并行仿真

通过指定不同的 gRPC 端口，可以在同一台机器上运行多组仿真：

```bash
# 仿真 A（端口 50511）
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python simulator_simple.py \
    --cluster-job-log ./trace-data/cluster_job_log \
    --sim-type trace-synthetic --jobs-per-hour 1 \
    --exp-prefix simA --simulator-rpc-port 50511

PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python las_scheduler.py \
    --simulate --load 1 \
    --exp-prefix simA --simulator-rpc-port 50511

# 仿真 B（端口 50501）— 在另外的终端中运行
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python simulator_simple.py \
    --cluster-job-log ./trace-data/cluster_job_log \
    --sim-type trace-synthetic --jobs-per-hour 1 \
    --exp-prefix simB --simulator-rpc-port 50501

PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python las_scheduler.py \
    --simulate --load 1 \
    --exp-prefix simB --simulator-rpc-port 50501
```

### 集群模式（真实部署）

集群模式需要在每个 Worker 节点上运行 `redis-server`。

```bash
# 额外依赖
pip install redis

# 1. 调度器节点
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python las_scheduler_cluster.py \
    --round-duration 30 \
    --start-id-track 0 \
    --stop-id-track 10

# 2. 每个 Worker 节点
redis-server                              # 先启动 Redis
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python node_manager.py \
    --ipaddr <调度器节点IP> \
    --interface <网络接口>                 # 如 eth0, enp94s0f0
```

使用 `ip a` 命令查看可用的网络接口名称。

### 实现新的调度器

```python
from blox import ClusterState, JobState, BloxManager
import schedulers, admission_control
from placement import placement

# 1. 定义调度策略
admission_policy = admission_control.acceptAll(args)
scheduling_policy = schedulers.Las(args)       # ← 在此替换为你的策略
placement_policy = placement.JobPlacement(args)

# 2. 调度主循环
blox_mgr = BloxManager(args)
cluster_state = ClusterState(blox_mgr, args)
job_state = JobState(blox_mgr, args)

while not blox_mgr.terminate:
    blox_mgr.update_cluster(cluster_state)
    blox_mgr.update_metrics(cluster_state, job_state)
    blox_mgr.prune_completed_jobs(cluster_state, job_state)

    new_jobs = blox_mgr.pop_wait_queue(args.simulate)
    accepted = admission_policy.accept(new_jobs, cluster_state, job_state)
    job_state.add_new_jobs(accepted)

    schedule = scheduling_policy.schedule(job_state, cluster_state)
    to_launch, to_suspend = placement_policy.place(schedule, cluster_state, job_state)
    blox_mgr.exec_jobs(to_launch, to_suspend, cluster_state, job_state)
```

完整的工作示例请参考 `las_scheduler.py`。

---

## 项目结构

```
blox/
├── blox/                    # 核心库
│   ├── blox_manager.py      #   BloxManager — 中央协调器
│   ├── cluster_state.py     #   ClusterState 数据结构
│   ├── job_state.py         #   JobState 数据结构
│   ├── utils.py             #   工具函数
│   └── deployment/          #   gRPC stubs、服务端/客户端实现
├── schedulers/              # 调度策略（FIFO, LAS, SRTF, Optimus, Tiresias, …）
├── placement/               # 放置策略（Consolidated, Synergy, …）
├── admission_control/       # 准入策略（AcceptAll, LoadBased, …）
├── workload/                # 负载 trace 解析与任务生成
├── models/                  # 模型性能数据（ResNet, BERT, LSTM, …）
├── blox_examples/           # 多调度器 & 动态策略示例脚本
├── simulator_runner/        # 扩展仿真器变体 & 预测模块
├── trace-data/              # Philly 集群 trace 数据（cluster_job_log）
├── simulator.py             # 多调度器仿真器主入口
├── simulator_simple.py      # 单调度器仿真器
├── simulator_dual_load.py   # 双负载仿真器（突发负载场景）
├── las_scheduler.py         # LAS 调度器入口
├── las_scheduler_cluster.py # LAS 调度器（集群模式）
├── srtf_scheduler.py        # SRTF 调度器入口
└── node_manager.py          # Worker 节点管理器（集群模式）
```

---

## 常见问题 (FAQ)

<details>
<summary><b>Q: 出现 <code>TypeError: Descriptors cannot be created directly</code></b></summary>

这是因为预生成的 gRPC stubs 使用了旧版 protobuf API。**请务必**在命令前添加：
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python
```
</details>

<details>
<summary><b>Q: 导入 pandas 时报 <code>ValueError: numpy.dtype size changed</code></b></summary>

`pandas==1.3.0` 与 `numpy >= 2.0` 存在二进制不兼容。解决方法：
```bash
pip install numpy==1.23.5
```
</details>

<details>
<summary><b>Q: 仿真器启动后调度器获取到空配置 (load=-1)</b></summary>

Trace 文件路径错误。请使用 `--cluster-job-log ./trace-data/cluster_job_log`（而非 `./cluster_job_log`）。
</details>

<details>
<summary><b>Q: 运行 <code>blox_examples/</code> 中的脚本时报 <code>ModuleNotFoundError: No module named 'schedulers'</code></b></summary>

子目录中的脚本需要将项目根目录加入 PYTHONPATH：
```bash
PYTHONPATH=.:$PYTHONPATH python blox_examples/blox_new_flow_multi_run.py ...
```
</details>

<details>
<summary><b>Q: 能否在同一台机器上运行多组仿真？</b></summary>

可以。使用 `--simulator-rpc-port` 指定不同的端口。详见[并行仿真](#并行仿真)。
</details>

<details>
<summary><b>Q: 报 <code>ModuleNotFoundError: No module named 'redis'</code></b></summary>

`redis` 仅在**集群模式**下需要。安装命令：`pip install redis`。
</details>

---

## 引用

```bibtex
@inproceedings{agarwal2024blox,
  title     = {Blox: A Modular Toolkit for Deep Learning Schedulers},
  author    = {Agarwal, Saurabh and Phanishayee, Amar and Venkataraman, Shivaram},
  booktitle = {Proceedings of the European Conference on Computer Systems (EuroSys)},
  year      = {2024}
}
```

---

## 开源协议

本项目基于 [MIT License](LICENSE.txt) 开源。
