import pandas as pd  # 导入 pandas 库，用于数据处理
import copy  # 导入 copy 模块，用于深拷贝对象
from typing import Tuple, List  # 从 typing 导入类型注解

class JobPlacement(object):  # 定义作业放置类
    def __init__(self, args):  # 构造函数，传入参数 args
        pass  # 目前未做任何初始化

    @staticmethod
    def copy_arguments(function):  # 静态方法装饰器，用于深拷贝参数
        def function_wrapper(
            self, job_state, cluster_state, new_job_schedule, **kwargs  # 包装参数
        ):
            return function(
                self,
                job_state.active_jobs,  # 取出活动作业内存字典
                copy.deepcopy(new_job_schedule),  # 深拷贝新的调度计划
                copy.deepcopy(cluster_state.server_map),  # 深拷贝服务器信息
                copy.deepcopy(cluster_state.gpu_df),  # 深拷贝 GPU 资源表
                **copy.deepcopy(kwargs),  # 深拷贝其他关键参数
            )
        return function_wrapper  # 返回包装后的函数

    @copy_arguments.__func__  # 使用上面定义的copy_arguments装饰器包装 place
    def place(
        self,
        active_jobs: dict,  # 活动作业字典
        new_job_schedule: dict,  # 新作业调度计划
        node_info: dict,  # 节点信息
        gpu_df: pd.DataFrame,  # GPU 状态表
        **kwargs,  # 其他参数
    ) -> dict:
        """
        解析排序后的作业，执行相应的放置策略

        # 注意：该函数会对 active_jobs 和 gpu_df 进行原地修改
        """
        job_order = new_job_schedule["job_order"]  # 获取作业优先级队列
        scheduler = new_job_schedule.get("scheduler")  # 尝试获取调度器名称
        jobs_to_terminate = list()  # 需要终止的作业列表
        job_to_launch = dict()  # 需要启动的作业字典
        launched_job_ids = list()  # 已经启动的作业 ID 集

        # 按顺序遍历作业，调度 policy 不同分支
        if scheduler == "Gavel":  # 如果采用 Gavel 调度器策略
            for idx, job_priority_sorted in enumerate(job_order):  # 遍历所有按优先级排序的作业
                job_id, gpu_preference = list(job_priority_sorted.keys())[0]  # 取出作业 ID 和 GPU 偏好
                job = active_jobs[job_id]  # 获取作业信息
                found = False  # 标志变量，标明是否找到放置点
                if job["is_running"] == True:  # 如果作业正在运行
                    if job["running_accel"] == gpu_preference:  # 已在期望的加速器上则继续
                        # 无操作
                        continue
                    else:
                        # 正在另一个加速器上跑，需要终止并准备迁移
                        jobs_to_terminate.append(job_id)
                        job["is_running"] = False  # 作业状态标记为未运行
                        delete_job_by_id(gpu_df, job_id)  # 对应GPU资源回收

                if job_id in launched_job_ids:  # 若本轮已调度，则跳过
                    continue
                if job["is_running"] == False:  # 仅未运行的才需要分配资源
                    place_consolidated = (
                        job.get("placement_preference") == "consolidated"
                    )  # 是否要求集中资源分配

                    free_gpus = find_free_GPUs_by_type(gpu_df, gpu_preference)  # 查找相应类型空闲GPU
                    if place_consolidated:
                        placement, found = self._consolidated_placement(job, free_gpus)  # 集中放置
                    else:
                        placement, found = self._scattered_placement(job, free_gpus)  # 分散放置
                    if not found:
                        # 若无可用 GPU，再倒序寻找可抢占的同类型作业
                        for rev_idx in range(1, len(active_jobs) - idx):
                            potential_terminate_job_pair = job_order[-rev_idx]
                            if potential_terminate_job_pair[1] != gpu_preference:
                                # 不同 GPU 类型，跳过
                                continue
                            else:
                                # 类型一致，检查是否可抢占
                                potential_terminate_job_info = active_jobs[
                                    potential_terminate_job_pair[0]
                                ]
                                if (
                                    potential_terminate_job_info["is_running"] == True
                                ) and (
                                    potential_terminate_job_info["running_accel"]
                                    == gpu_preference
                                ):
                                    # 在同类型GPU上运行，可以终止抢占
                                    jobs_to_terminate.append(
                                        potential_terminate_job_pair[0]
                                    )
                                    potential_terminate_job_info["is_running"] = False  # 设置为未运行
                                    # 回收 GPU 资源
                                    delete_job_by_id(
                                        gpu_df, potential_terminate_job_pair[0]
                                    )
                                    free_gpus = find_free_GPUs_by_type(
                                        gpu_df, gpu_preference
                                    )

                                    if place_consolidated:
                                        placement, found = self._consolidated_placement(
                                            job, free_gpus
                                        )
                                    else:
                                        placement, found = self._scattered_placement(
                                            job, free_gpus
                                        )

                                    if found:
                                        # 找到放置点，提前退出
                                        break
                                else:
                                    # 不能抢占
                                    continue
                if found:
                    launched_job_ids.append(job_id)
                    job_to_launch[job_id] = placement
                    active_jobs[job_id]["running_accel"] = gpu_preference
                    mark_gpu_in_use(gpu_df, placement, job_id)  # 标记GPU被占用
                else:
                    break  # 本轮没有新资源可用，终止安排
            return (jobs_to_terminate, job_to_launch)  # 返回终止和准备启动的作业

        if scheduler is None:  # 若无特殊调度策略，普通优先级调度
            running_jobs = 0  # 已经在运行的作业数
            new_scheduled_jobs = 0  # 新安排作业数
            jobs_to_schedule = 0  # 需调度作业数（未用到）
            for idx, job_id in enumerate(job_order):
                job_id, _ = job_id  # job_id, gpu_type
                job = active_jobs[job_id]
                found = False  # 是否找到资源
                if job["is_running"] == True:
                    # 跳过已运行的作业
                    running_jobs += 1
                    continue
                if job["is_running"] == False:
                    # 仅未运行的才调度
                    place_consolidated = (
                        job.get("placement_preference") == "consolidated"
                    )

                    free_gpus = find_free_GPUs(gpu_df)  # 查找所有空闲GPU
                    if place_consolidated:
                        placement, found = self._consolidated_placement(job, free_gpus)
                    else:
                        placement, found = self._scattered_placement(job, free_gpus)
                    if not found:
                        # 没资源，尝试抢占低优先级作业
                        for rev_idx in range(1, len(active_jobs) - idx):
                            potential_job_to_terminate = active_jobs[
                                job_order[-rev_idx][0]
                            ]
                            if potential_job_to_terminate["is_running"] == True:
                                # 抢占此作业
                                jobs_to_terminate.append(job_order[-rev_idx][0])
                                potential_job_to_terminate["is_running"] = False
                                delete_job_by_id(gpu_df, job_order[-rev_idx][0])
                                free_gpus = find_free_GPUs(gpu_df)
                                if place_consolidated:
                                    placement, found = self._consolidated_placement(
                                        job, free_gpus
                                    )
                                else:
                                    placement, found = self._scattered_placement(
                                        job, free_gpus
                                    )
                                if found:
                                    # 找到资源退出抢占
                                    break
                if found:
                    new_scheduled_jobs += 1
                    job_to_launch[job_id] = placement
                    mark_gpu_in_use(gpu_df, placement, job_id)
                else:
                    # 当前已无资源可调度，终止本轮安排
                    break
            return (jobs_to_terminate, job_to_launch)  # 返回终止和新安排作业

    def _consolidated_placement(
        self, job_param: dict, free_gpus: dict
    ) -> Tuple[list, bool]:
        """
        查找集中放置方案（全部GPU分配在同一节点）
        参数:
        job_param: 作业参数配置
        free_gpus: {node_id: [空闲GPU列表]}
        返回:
        满足条件的GPU列表, 是否找到放置
        """
        numGPUs_needed = job_param["num_GPUs"]
        for node in free_gpus:
            if len(free_gpus[node]) == numGPUs_needed:
                # 恰好可用
                return (free_gpus[node], True)
        # 找不到完全匹配的，找最接近的更大 GPU 数的节点
        min_more_GPUs = 256  # 足够大的数
        node_with_min_more_GPUs = None
        for node in free_gpus:
            if len(free_gpus[node]) >= numGPUs_needed:
                if min_more_GPUs > len(free_gpus[node]):
                    min_more_GPUs = len(free_gpus[node])
                    node_with_min_more_GPUs = node
        if node_with_min_more_GPUs is not None:
            # 仅取需要的数量
            return (free_gpus[node_with_min_more_GPUs][:numGPUs_needed], True)
        # 没有找到合适节点
        return ([], False)

    def _scattered_placement(
        self, job_param: dict, free_gpus: dict
    ) -> Tuple[list, bool]:
        """
        查找分散放置（不要求同一节点）
        参数:
        job_param: 作业参数配置
        free_gpus: {node_id: [空闲GPU列表]}
        返回:
        满足条件的GPU列表, 是否找到
        """
        numGPUs_needed = job_param["num_GPUs"]
        gpus_for_job = list()
        found = False
        for node in free_gpus:
            gpus_for_job.extend(free_gpus[node][:numGPUs_needed])  # 追加各节点可用GPU
            if len(gpus_for_job) == numGPUs_needed:
                found = True
                break
        if found:
            return (gpus_for_job, found)
        else:
            return ([], False)

# Gavel 调度按优先级值排序返回 id 列表
def get_ids_sorted_by_priorities(priority_vals: dict) -> list:
    """
    字典由 value 降序排序，返回 id 排序列表
    参数:
    priority_vals: key- job_id, value-优先级数值
    返回:
    作业 id 列表
    """
    sorted_pairs = sorted(priority_vals.items(), key=lambda x: x[1], reverse=True)  # 降序排序
    sorted_ids = [x for x, _ in sorted_pairs]  # 提取 id
    return sorted_ids

# Pandas 工具函数，查找作业对应的 GPU
def find_gpus_matching_JobID(job_id: int, gpu_df: pd.DataFrame) -> list:
    """
    查找正在为该作业 job_id 分配的 GPU 列表
    """
    return gpu_df.loc[gpu_df["JOB_IDS"] == job_id]["GPU_ID"].tolist()  # 通过 filter 取出 GPU_ID

# 查找空闲 GPU
def find_free_GPUs(gpu_df: pd.DataFrame) -> dict:
    """
    查找所有有空闲 GPU 的节点
    参数:
    gpu_df: GPU 信息表
    返回:
    {Node_ID: [空闲 GPU]}
    """
    return (
        gpu_df.loc[gpu_df["IN_USE"] == False]
        .groupby("Node_ID")["GPU_ID"]
        .apply(list)
        .to_dict()
    )

def find_free_GPUs_by_type(gpu_df: pd.DataFrame, gpu_type: str) -> dict:
    """
    查找特定类型的空闲 GPU
    参数:
    gpu_df: GPU 信息表
    gpu_type: GPU类型名
    返回:
    {Node_ID: [空闲 GPU]}
    """
    return (
        gpu_df.loc[(gpu_df["IN_USE"] == False) & (gpu_df["GPU_type"] == gpu_type)]
        .groupby("Node_ID")["GPU_ID"]
        .apply(list)
        .to_dict()
    )

# 标记 GPU 被使用
def mark_gpu_in_use(gpu_df: pd.DataFrame, gpu_id: List[int], job_id: int) -> None:
    """
    把一组 GPU 标记为已分配给某作业
    参数:
    gpu_df: GPU 信息表
    gpu_id: GPU ID 列表
    job_id: 分配作业ID
    返回:
    无（原地修改 gpu_df）
    """
    gpu_df.loc[gpu_df["GPU_ID"].isin(gpu_id), ["JOB_IDS", "IN_USE"]] = job_id, True
    return None

# 删除数据帧的作业信息（回收GPU）
def delete_job_by_id(gpu_df: pd.DataFrame, job_id: int) -> None:
    """
    查找指定作业ID的条目，将其GPU回收
    参数:
    gpu_df: GPU 信息表
    job_id: 作业ID
    返回:
    无（原地修改 gpu_df）
    """
    gpu_df.loc[gpu_df["JOB_IDS"] == job_id, ["JOB_IDS", "IN_USE"]] = None, False
    return None
