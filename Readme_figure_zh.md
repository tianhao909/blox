### Blox

本文档为 Blox 论文各实验图的**逐步复现指南**。

---

#### 图 6 & 图 7

图 6 和图 7 在开源 Philly Trace 上对 FiFo、Tiresias 和 Optimus 三种调度器进行评估。

**终端 1：**
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator.py \
    --cluster-job-log ./cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 6 \
    --exp-prefix test
```

**终端 2：**
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python blox_new_flow_multi_run.py \
    --simulate --load 6 --exp-prefix test
```

> 仿真结束后，将自动生成 FIFO、Tiresias 和 LAS 调度器的**响应性（Responsiveness）**与**作业完成时间（JCT）**结果。

---

#### 图 12 & 图 13

在不同准入策略下运行 LAS 调度器，输出图 12 和图 13 的平均 JCT 数据。

**终端 1：**
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator_dual_load.py \
    --cluster-job-log ./cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 6 \
    --exp-prefix test
```

**终端 2：**
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python blox_new_flow_multi_run.py \
    --simulate --load 6 --exp-prefix test
```

---

#### 图 14 & 图 15a / 图 15b

运行以下命令将生成**动态调度器的运行时统计数据**。

**复现图 14 和图 15b：**

终端 1：
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator_dual_load.py \
    --cluster-job-log ./cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 6 \
    --exp-prefix test
```

终端 2：
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python blox_new_flow_dynamic_policy.py \
    --cluster-job-log ./cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 6 \
    --exp-prefix test
```

**复现图 15a：**

终端 1：
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python simulator_dual_load_small_large.py \
    --cluster-job-log ./cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 6 \
    --exp-prefix test
```

终端 2：
```bash
PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python python blox_new_flow_dynamic_policy.py \
    --cluster-job-log ./cluster_job_log \
    --sim-type trace-synthetic \
    --jobs-per-hour 6 \
    --exp-prefix test
```

---

#### 各图对应关系速查

| 论文图 | 评估内容 | 仿真器脚本 | 调度器脚本 |
|:---:|---|---|---|
| 图 6 / 图 7 | FIFO、Tiresias、LAS 对比（Philly Trace） | `simulator.py` | `blox_new_flow_multi_run.py` |
| 图 12 / 图 13 | 不同准入策略下 LAS 的平均 JCT | `simulator_dual_load.py` | `blox_new_flow_multi_run.py` |
| 图 14 / 图 15b | 动态调度器运行时统计 | `simulator_dual_load.py` | `blox_new_flow_dynamic_policy.py` |
| 图 15a | 动态调度器（大小作业混合负载） | `simulator_dual_load_small_large.py` | `blox_new_flow_dynamic_policy.py` |
