<!-- badges -->
<p align="center">
  <a href="https://github.com/msr-fiddle/blox"><img src="https://img.shields.io/badge/GitHub-msr--fiddle%2Fblox-blue?logo=github" alt="GitHub"></a>
  <a href="LICENSE.txt"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Python-3.8%2B-blue?logo=python" alt="Python 3.8+">
  <img src="https://img.shields.io/badge/EuroSys-2024-orange" alt="EuroSys 2024">
  <a href="Readme_zh.md"><img src="https://img.shields.io/badge/lang-中文-red" alt="中文"></a>
</p>

# Blox: A Modular Toolkit for Deep Learning Schedulers

> **Paper:** *Blox: A Modular Toolkit for Deep Learning Schedulers* — EuroSys 2024
> Saurabh Agarwal (UW-Madison), Amar Phanishayee (MSR), Shivaram Venkataraman (UW-Madison)
> Part of Microsoft Research's [Project Fiddle](https://aka.ms/msr-fiddle)

Blox is a **modular, composable framework** for building, comparing, and prototyping deep learning cluster schedulers. By decomposing schedulers into seven swappable abstractions, Blox enables researchers to implement new policies with **minimal code changes** (often < 300 LOC) and evaluate them via built-in simulation or real cluster deployment.

---

## Table of Contents

- [Architecture](#architecture)
- [Key Abstractions](#key-abstractions)
- [Implemented Schedulers](#implemented-schedulers)
- [Installation](#installation)
- [Quick Start — Simulation Mode](#quick-start--simulation-mode)
- [Experiment Reproduction (Paper Figures)](#experiment-reproduction-paper-figures)
- [Advanced Usage](#advanced-usage)
- [Project Structure](#project-structure)
- [FAQ](#faq)
- [Citation](#citation)
- [License](#license)

---

## Architecture

Blox decomposes a DL scheduler into **seven pluggable abstractions** connected in a round-based scheduling loop. The CentralScheduler orchestrates all decisions, while WorkerManagers execute jobs on each node and a BloxClientLibrary collects application-level metrics.

```
┌─────────────────────────────────────────────────────────────────┐
│                      CentralScheduler                           │
│                                                                 │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌────────────┐  │
│  │   Job     │──▶│   Job    │──▶│   Job    │──▶│ Job Launch  │  │
│  │ Admission │   │Scheduling│   │Placement │   │ & Preempt   │  │
│  │  Policy   │   │  Policy  │   │  Policy  │   │             │  │
│  └──────────┘   └──────────┘   └──────────┘   └─────┬───────┘  │
│        ▲              ▲              ▲               │          │
│        │         ┌────┴────┐         │               │          │
│        └─────────│  Metric │─────────┘               │          │
│                  │Collector│                          │          │
│                  └────┬────┘                          │          │
│                       ▲                              │          │
│                  ┌────┴────┐                         │          │
│                  │ Cluster │                         │          │
│                  │ Manager │                         │          │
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

## Key Abstractions

| Abstraction | Role | Input | Output |
|---|---|---|---|
| **Job Admission Policy** | Gate-keep newly arriving jobs | new-jobs, ClusterState, JobState | accepted-jobs |
| **Cluster Management** | Track node add / remove / failure | new-nodes, ClusterState | — |
| **Job Scheduling Policy** | Decide *which* jobs run this round | ClusterState, JobState | job-priority-list |
| **Job Placement Policy** | Decide *where* each job runs | priority-list, ClusterState, JobState | allocations, preemptions |
| **Job Launch & Preemption** | Start / checkpoint-resume jobs | allocations, ClusterState, JobState | — |
| **Metric Collection** | Gather per-iteration / system metrics | JobState, ClusterState | — |
| **Workload Generation** | Synthesize job arrivals for simulation | trace config | job stream |

---

## Implemented Schedulers

| Scheduler | Policy Type | Modules Modified | LOC Added | Source |
|---|---|---|---|---|
| **FIFO** | First In First Out | Scheduling | 12 | Philly [ATC '19] |
| **LAS** | Least Attained Service | Scheduling | 12 | — |
| **SRTF** | Shortest Remaining Time First | Scheduling | ~30 | — |
| **Tiresias** | Discrete-LAS + Placement | Scheduling, Placement | 295 | NSDI '19 |
| **Optimus** | Marginal-Gain + Loss | Scheduling, Placement, Metric | 246 | EuroSys '18 |
| **Gavel** | Heterogeneity-Aware LAS | Scheduling, Placement, Metric | 539 | OSDI '20 |
| **Pollux** | Max-Goodput (elastic) | Scheduling, Metric, Workload | 1157 | OSDI '21 |
| **Themis** | Finish-Time Fairness | Scheduling, Metric | 745 | NSDI '20 |
| **Synergy** | Resource-Sensitive FIFO | Scheduling, Placement, Workload | 1137 | OSDI '22 |

### Admission Policies

| Policy | File | Description |
|---|---|---|
| Accept All | `admission_control/accept_all.py` | Accept every incoming job |
| Load-Based Accept | `admission_control/load_based_accept.py` | Admit jobs until GPU demand reaches a configurable threshold (e.g., 1.2×, 1.4×) |

### Placement Policies

| Policy | File | Description |
|---|---|---|
| Consolidated | `placement/consolidated.py` | Maximize intra-node consolidation |
| Application-Determined | `placement/placement.py` | Respect per-job placement preference |
| Synergy | `placement/synergy_placement.py` | CPU + Memory aware placement |

---

## Installation

### Prerequisites

- Python 3.8 – 3.10 (tested on 3.9)
- `conda` (recommended) or `virtualenv`

### Create Environment & Install Dependencies

```bash
# Create conda environment
conda create -n blox python=3.9 -y
conda activate blox

# Core dependencies
pip install grpcio
pip install grpcio-tools
pip install matplotlib
pip install pandas==1.3.0
pip install numpy==1.23.5         # required: pandas 1.3.0 is incompatible with numpy >= 2.0

# Cluster Mode only (optional)
pip install redis
```

> **Note:** All simulator / scheduler commands require the environment variable prefix
> `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python` because the pre-generated gRPC stubs
> use the legacy protobuf descriptor API.

---

## Quick Start — Simulation Mode

Blox simulation requires **two terminal windows**: one for the Simulator (job generator + cluster emulator) and one for the Scheduler (scheduling logic).

### 1. LAS Scheduler (simplest example)

**Terminal 1 — Simulator:**
```bash
cd /path/to/blox
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python simulator_simple.py \
    --cluster-job-log ./trace-data/cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 1 \
    --exp-prefix las_test
```

**Terminal 2 — Scheduler:**
```bash
cd /path/to/blox
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python las_scheduler.py \
    --simulate \
    --load 1 \
    --exp-prefix las_test
```

> **Important:** Ensure `--exp-prefix` matches across both commands.
> Only one simulator + scheduler pair per machine (default gRPC port: 50050). See [Parallel Simulation](#parallel-simulations) for running multiple.

### 2. Running Multiple Schedulers (FIFO, LAS, Optimus)

**Terminal 1 — Simulator (multi-scheduler):**
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python simulator.py \
    --cluster-job-log ./trace-data/cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 6 \
    --exp-prefix multi_test
```

**Terminal 2 — Multi-Scheduler Runner:**
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  PYTHONPATH=.:$PYTHONPATH \
  python blox_examples/blox_new_flow_multi_run.py \
    --simulate \
    --load 6 \
    --exp-prefix multi_test
```

> This takes ~8 hours and generates CDF, JCT, and runtime metrics for FIFO, LAS, and Optimus.

---

## Experiment Reproduction (Paper Figures)

All figure reproduction commands follow the two-terminal pattern. **Trace file** is located at `./trace-data/cluster_job_log`.

### Figure 6 & 7 — Scheduling Policy Comparison (JCT & Responsiveness)

| Terminal | Command |
|---|---|
| **T1** (Simulator) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig6` |
| **T2** (Scheduler) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python blox_examples/blox_new_flow_multi_run.py --simulate --load 6 --exp-prefix fig6` |

Expected runtime: ~8 hours. Outputs: CDF of JCT, Average Responsiveness for FIFO / Tiresias / Optimus.

### Figure 12 — Composing Admission + Scheduling (Acceptance Policy)

| Terminal | Command |
|---|---|
| **T1** (Simulator) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python simulator_runner/simulator_acceptance_policy.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig12` |
| **T2** (Scheduler) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python blox_examples/blox_new_flow_multi_run.py --simulate --load 6 --exp-prefix fig12` |

### Figure 12 & 13 — Dual Load with Admission Control

| Terminal | Command |
|---|---|
| **T1** (Simulator) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator_dual_load.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig13` |
| **T2** (Scheduler) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python blox_examples/blox_new_flow_multi_run.py --simulate --load 6 --exp-prefix fig13` |

### Figure 14 & 15 — Automatic Scheduler Synthesizer

| Terminal | Command |
|---|---|
| **T1** (Simulator) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator_dual_load.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig14` |
| **T2** (Scheduler) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:simulator_runner:$PYTHONPATH python blox_examples/blox_new_flow_dynamic_policy.py --simulate --load 6 --exp-prefix fig14` |

> **Note:** `blox_new_flow_dynamic_policy.py` depends on `predict_simulation` module in `simulator_runner/`.

### Figure 15a — Bursty Load (Small/Large Jobs)

| Terminal | Command |
|---|---|
| **T1** (Simulator) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:$PYTHONPATH python simulator_runner/simulator_dual_load_small_large.py --cluster-job-log ./trace-data/cluster_job_log --sim-type trace-synthetic --jobs-per-hour 6 --exp-prefix fig15a` |
| **T2** (Scheduler) | `PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python PYTHONPATH=.:simulator_runner:$PYTHONPATH python blox_examples/blox_new_flow_dynamic_policy.py --simulate --load 6 --exp-prefix fig15a` |

---

## Advanced Usage

### Parallel Simulations

Run multiple simulations on the same machine by specifying different gRPC ports:

```bash
# Simulation A (port 50511)
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python simulator_simple.py \
    --cluster-job-log ./trace-data/cluster_job_log \
    --sim-type trace-synthetic --jobs-per-hour 1 \
    --exp-prefix simA --simulator-rpc-port 50511

PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python las_scheduler.py \
    --simulate --load 1 \
    --exp-prefix simA --simulator-rpc-port 50511

# Simulation B (port 50501) — in separate terminals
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

### Cluster Mode (Real Deployment)

Cluster mode requires additional setup: `redis-server` on each worker node.

```bash
# Additional dependency
pip install redis

# 1. Scheduler node
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python las_scheduler_cluster.py \
    --round-duration 30 \
    --start-id-track 0 \
    --stop-id-track 10

# 2. Each worker node
redis-server                              # start Redis first
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python \
  python node_manager.py \
    --ipaddr <scheduler_ip> \
    --interface <network_interface>        # e.g., eth0, enp94s0f0
```

Use `ip a` to find the appropriate network interface.

### Implementing a New Scheduler

```python
from blox import ClusterState, JobState, BloxManager
import schedulers, admission_control
from placement import placement

# 1. Define your policies
admission_policy = admission_control.acceptAll(args)
scheduling_policy = schedulers.Las(args)       # ← swap your policy here
placement_policy = placement.JobPlacement(args)

# 2. Scheduling loop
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

For a complete working example, see `las_scheduler.py`.

---

## Project Structure

```
blox/
├── blox/                    # Core library
│   ├── blox_manager.py      #   BloxManager — central orchestrator
│   ├── cluster_state.py     #   ClusterState data structure
│   ├── job_state.py         #   JobState data structure
│   ├── utils.py             #   Utility functions
│   └── deployment/          #   gRPC stubs, server/client implementations
├── schedulers/              # Scheduling policies (FIFO, LAS, SRTF, Optimus, Tiresias, …)
├── placement/               # Placement policies (Consolidated, Synergy, …)
├── admission_control/       # Admission policies (AcceptAll, LoadBased, …)
├── workload/                # Workload trace parsing & job generation
├── models/                  # Per-model profiling data (ResNet, BERT, LSTM, …)
├── blox_examples/           # Multi-scheduler & dynamic-policy example scripts
├── simulator_runner/        # Extended simulator variants & prediction modules
├── trace-data/              # Philly cluster trace (cluster_job_log)
├── simulator.py             # Main multi-scheduler simulator
├── simulator_simple.py      # Single-scheduler simulator
├── simulator_dual_load.py   # Dual-load simulator (bursty workloads)
├── las_scheduler.py         # LAS scheduler entry point
├── las_scheduler_cluster.py # LAS scheduler for cluster mode
├── srtf_scheduler.py        # SRTF scheduler entry point
└── node_manager.py          # Worker node manager (cluster mode)
```

---

## FAQ

<details>
<summary><b>Q: I get <code>TypeError: Descriptors cannot be created directly</code></b></summary>

This occurs because the pre-generated gRPC stubs use the legacy protobuf API. **Always** prefix your commands with:
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python
```
</details>

<details>
<summary><b>Q: <code>ValueError: numpy.dtype size changed</code> when importing pandas</b></summary>

`pandas==1.3.0` is binary-incompatible with `numpy >= 2.0`. Fix:
```bash
pip install numpy==1.23.5
```
</details>

<details>
<summary><b>Q: Simulator starts but scheduler gets empty config (load=-1)</b></summary>

The trace file path is wrong. Use `--cluster-job-log ./trace-data/cluster_job_log` (not `./cluster_job_log`).
</details>

<details>
<summary><b>Q: <code>ModuleNotFoundError: No module named 'schedulers'</code> when running scripts in <code>blox_examples/</code></b></summary>

Scripts in subdirectories need the project root on PYTHONPATH:
```bash
PYTHONPATH=.:$PYTHONPATH python blox_examples/blox_new_flow_multi_run.py ...
```
</details>

<details>
<summary><b>Q: Can I run multiple simulations on the same machine?</b></summary>

Yes. Use `--simulator-rpc-port` to assign different ports. See [Parallel Simulations](#parallel-simulations).
</details>

<details>
<summary><b>Q: <code>ModuleNotFoundError: No module named 'redis'</code></b></summary>

`redis` is only needed for **Cluster Mode**. Install it with `pip install redis`.
</details>

---

## Citation

```bibtex
@inproceedings{agarwal2024blox,
  title     = {Blox: A Modular Toolkit for Deep Learning Schedulers},
  author    = {Agarwal, Saurabh and Phanishayee, Amar and Venkataraman, Shivaram},
  booktitle = {Proceedings of the European Conference on Computer Systems (EuroSys)},
  year      = {2024}
}
```

---

## License

This project is licensed under the [MIT License](LICENSE.txt).