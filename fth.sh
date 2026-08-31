# FTH 260303

git config core.fileMode false

git config --global core.fileMode false

cd /disk2/futianhao/software2/blox && git commit -m "feat: integrate fth scheduler & simulator extensions
集成 fth 调度器与模拟器扩展模块

- Add fth variants: gavel/las/optimus/tiresias/proportional schedulers
  新增 gavel/las/optimus/tiresias/proportional 的 fth 版本调度器
- Add policy_fth.py and job_id_pair.py as scheduler utilities
  新增 policy_fth.py 和 job_id_pair.py 作为调度工具类
- Add cluster_state_fth.py, cluster_state_ori.py, refactor cluster_state.py
  新增 cluster_state_fth/ori.py，重构集群状态模块
- Add placement_fth.py and update existing placement modules
  新增 placement_fth.py，更新现有 placement 模块
- Add blox_manager_fth.py, job_state_fth.py for core management
  新增 blox_manager_fth.py、job_state_fth.py 核心管理模块
- Add simulator_fth.py and simulator_simple_fth.py
  新增 simulator_fth.py 和 simulator_simple_fth.py
- Add example scripts blox_new_flow_multi_run_fth*.py and fth.sh
  新增示例脚本 blox_new_flow_multi_run_fth*.py 和 fth.sh
- Add requirements.txt and update .gitignore
  新增 requirements.txt，更新 .gitignore"


# 方案二：用 stash 暂存，切完分支再恢复
# bash
# git stash       # 暂存改动
# git checkout qoder-260303
# git stash pop   # 需要