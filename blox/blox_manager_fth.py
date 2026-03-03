import os  # 导入操作系统相关模块
import sys  # 导入Python运行环境相关的模块
import time  # 导入时间相关模块
import copy  # 导入对象拷贝模块
import grpc  # 导入grpc通信模块
import json  # 导入json序列化模块
import logging  # 导入日志模块
import argparse  # 导入命令行参数解析模块
import pandas as pd  # 导入pandas模块，简称pd
import time  # 再次导入时间模块，和上面重复
from concurrent import futures  # 导入用于多线程并发的futures包

from typing import Tuple, List  # 导入类型注解

# import scheduler  # 导入调度器模块（已注释）
# import placement  # 导入资源放置模块（已注释）

# from profile_parsers import pparsers  # 导入profile解析器（已注释）
sys.path.append(os.path.dirname(__file__))  # 把当前文件路径添加到sys.path，便于本地导入
import deployment.grpc_server_rm as rm_serve  # 导入grpc_server_rm模块并重命名
import deployment.grpc_client_rm as rm_client  # 导入grpc_client_rm模块并重命名

# from cluster_state import ClusterState  # 导入集群状态类（已注释）
# from job_state import JobState  # 导入作业状态类（已注释）


class BloxManager(object):  # 定义BloxManager类
    """
    Implements the Blox bookkeeping interface, including accepting, scheduling and running jobs
    实现Blox的簿记接口，包括作业的接收、调度和运行功能
    """

    def __init__(self, args: argparse.ArgumentParser) -> None:  # 构造函数，初始化BloxManager
        self.args = args  # 接收参数
        self.scheduler_name = args.scheduler_name  # 调度器名称
        self.placement_name = args.placement_name  # 放置策略名称
        self.acceptance_policy = args.acceptance_policy  # 作业接受策略
        self.exp_prefix = args.exp_prefix  # 实验文件名前缀
        self.load = args.load  # 负载水平
        self.round_duration = args.round_duration  # 一轮调度的持续时间
        self.comm_node_manager = rm_client.ResourceManagerComm(  # 初始化资源管理通信客户端
            node_manager_port=args.node_manager_port  # 节点管理端口
        )
        self.priority_thresh = 3600 * 1000  # 优先级阈值，超过该值将有优先级需求（3600秒*1000毫秒）
        self.server, self.rmserver = launch_server(  # 启动gRPC服务器
            rm_server_rpc_port=args.central_scheduler_port,  # gRPC服务器端口
            simulator_rpc_port=args.simulator_rpc_port,  # 模拟器端口
        )
        self.time = 0  # 初始化当前调度器的时间
        self.terminate = False  # 初始化终止状态，开始时为False
        return None  # 构造函数无返回

    def reset(self, args: argparse.ArgumentParser) -> None:  # 重置BloxManager运行参数
        """
        Change some runtime parameters post launch
        启动后改变某些运行时参数
        """
        self.args = args  # 更新参数
        self.scheduler_name = args.scheduler_name  # 更新调度器名称
        self.placement_name = args.placement_name  # 更新放置策略名称
        self.acceptance_policy = args.acceptance_policy  # 更新作业接受政策
        self.exp_prefix = args.exp_prefix  # 更新实验前缀
        self.load = args.load  # 更新负载
        self.round_duration = args.round_duration  # 更新一轮持续时间
        # self.comm_node_manager = rm_client.ResourceManagerComm()  # 通信管理重置（注释）
        # self.priority_thresh = 3600 * 1000  # 优先级阈值重置（注释）
        # self.server, self.rmserver = launch_server()  # 重新启动服务器（注释）
        self.time = 0  # 重置时间
        self.terminate = False  # 取消终止标记
        return None  # 无返回

    def terminate_server(self):  # 终止gRPC服务器
        """
        Shut down grpc server
        关闭gRPC服务器
        """
        # print("In terminate")  # 打印调试信息（注释）
        self.server.stop(0)  # 停止服务器

    def update_cluster(self, cluster_state):  # 更新集群状态
        """
        Update cluster state
        更新集群状态

        Args:
            cluster_state - Cluster State Object
            集群状态对象
        Returns:
            new_nodes - New nodes added in this cluster
            集群中新加的节点
        """
        # new_nodes = cluster_state.update()  # 更新获得新节点（注释）
        new_nodes = self.rmserver.get_new_nodes()  # 从rmserver拉取新节点
        cluster_state.update(new_nodes)  # 更新集群状态对象
        return new_nodes  # 返回新节点列表

    def _get_avg_jct(self, time_dict):  # 计算平均作业完成时间JCT
        """
        Fetch the avg jct from the dict
        从dict字典获取平均作业完成时间JCT
        """
        values = list(time_dict.values())  # 提取所有记录
        count = 0  # 作业数量计数
        jct_time = 0  # 完成时间总和
        for v in values:  # 遍历每条统计（起始和结束时间组成的list）
            jct_time += v[1] - v[0]  # 累加作业完成时间
            count += 1  # 计数+1

        return jct_time / count  # 返回平均JCT

    def update_metrics(self, cluster_state, job_state):  # 更新指标并裁剪作业状态
        """
        Perform metric collection also prunes the jobs.
        执行指标收集，同时裁剪作业。

        Args:
            cluster_state: Cluster State object
            集群状态对象
            job_state: Job State object
            作业状态对象

        Return:
            None
        """
        job_id_to_fetch = list()  # 要查询指标的作业ID列表
        ipaddress_to_fetch_from = list()  # 要从哪些IP拉取
        if_simulation = list()  # 是否仿真

        for jid in job_state.active_jobs:  # 遍历活动作业
            if job_state.active_jobs[jid]["is_running"] == True:  # 如果作业正在运行
                job_id_to_fetch.append(jid)  # 添加作业ID
                if_simulation.append(job_state.active_jobs[jid]["simulation"])  # 是否仿真
                ipaddress_to_fetch_from.append(
                    job_state.active_jobs[jid]["running_ip_address"]  # 运行作业所在IP
                )
        metric_data = self.comm_node_manager.get_metrics(
            job_id_to_fetch,
            ipaddress_to_fetch_from,
            if_simulation,
            self.round_duration,
            job_state.active_jobs,
        )  # 获取指标数据
        print("Metric Data {}".format(metric_data))  # 打印指标数据

        job_state.update_metrics(metric_data, self.round_duration)  # 更新作业状态指标
        # prune jobs which have been completed
        # 裁剪已经完成的作业

        jid_to_terminate = list()  # 要终止的作业ID列表
        for jid in job_state.active_jobs:  # 遍历所有活动作业
            if job_state.active_jobs[jid]["is_running"] == True:  # 如果正在运行
                if jid in job_state.active_jobs:
                    if "tracked_metrics" in job_state.active_jobs[jid]:
                        if "job_exit" in job_state.active_jobs[jid]["tracked_metrics"]:
                            if (
                                job_state.active_jobs.get(jid)
                                .get("tracked_metrics")
                                .get("job_exit")
                                == True
                            ):  # 如果该作业已经退出
                                # TODO: put a condition to check if need
                                # plotting
                                if (
                                    jid >= job_state.job_ids_to_track[0]
                                    and jid <= job_state.job_ids_to_track[-1]
                                ):  # 在追踪记录区间内
                                    # log the exit  # 记录作业退出
                                    job_state.job_completion_stats[jid] = [
                                        job_state.active_jobs[jid]["submit_time"],
                                        self.time,
                                    ]

                                    job_state.job_runtime_stats[jid] = copy.deepcopy(
                                        job_state.active_jobs[jid]
                                    )

                                jid_to_terminate.append(jid)  # 添加终止列表
                                # delete GPU utilization
                                _free_gpu_by_jobid(jid, cluster_state.gpu_df)  # 释放作业占用的GPU
                                # log the finished jobs
                                job_state.finished_job[jid] = 1  # 标记作业已完成

        # additional information for logging responsiveness
        # 记录响应性相关的额外信息
        for jid in job_state.active_jobs:
            if job_state.active_jobs[jid]["is_running"] == True:  # 正在运行
                if jid in job_state.active_jobs:
                    if "job_launched_first_time" in job_state.active_jobs[jid]:
                        if (
                            job_state.active_jobs.get(jid).get(
                                "job_launched_first_time"
                            )
                            == True
                        ):
                            # TODO: put a condition to check if need
                            # plotting
                            if (
                                jid >= job_state.job_ids_to_track[0]
                                and jid <= job_state.job_ids_to_track[-1]
                            ):
                                # 记录首次启动响应时间
                                job_state.job_responsiveness_stats[jid] = [
                                    job_state.active_jobs[jid]["submit_time"],
                                    self.time,
                                ]

        for jid in jid_to_terminate:
            job_state.active_jobs.pop(jid)  # 从活跃队列删除已完成作业

        # update cluster use
        # 更新集群利用率等统计项
        total_jobs, jobs_in_queue, jobs_running = _get_jobs_status(job_state)

        # gpu utilization
        # GPU利用率

        free_gpus = len(
            cluster_state.gpu_df[cluster_state.gpu_df["IN_USE"] == False][
                "GPU_ID"
            ].tolist()
        )  # 空闲GPU数量

        gpu_demand = 0  # GPU需求累加
        for jid in job_state.active_jobs:  # 遍历所有活跃作业
            gpu_demand += job_state.active_jobs[jid]["num_GPUs"]  # 累加GPU请求

        cluster_state.cluster_stats[cluster_state.time] = {
            "total_jobs": total_jobs,
            "jobs_in_queue": jobs_in_queue,
            "jobs_running": jobs_running,
            "free_gpus": free_gpus,
            "gpu_demand": gpu_demand,
        }  # 记录该时间点的集群统计值

        #

        total_jobs, jobs_in_queue, jobs_running = _get_jobs_status(job_state)  # 冗余，重复上面

        # gpu utilization
        # GPU利用率

        free_gpus = len(
            cluster_state.gpu_df[cluster_state.gpu_df["IN_USE"] == False][
                "GPU_ID"
            ].tolist()
        )  # 空闲GPU数量

        gpu_demand = 0  # GPU需求
        for jid in job_state.active_jobs:  # 遍历作业
            gpu_demand += job_state.active_jobs[jid]["num_GPUs"]  # 累加需求

        cluster_state.cluster_stats[cluster_state.time] = {
            "total_jobs": total_jobs,
            "jobs_in_queue": jobs_in_queue,
            "jobs_running": jobs_running,
            "free_gpus": free_gpus,
            "gpu_demand": gpu_demand,
        }  # 当前时刻的集群统计

        # find the jobs have been finished
        # 查找哪些作业完成了
        # print(
        # "Not finished job {}".format(
        # list(set(job_state.job_ids_to_track) - set(job_state.finished_job))
        # )
        # )

        if all(jid in job_state.finished_job for jid in job_state.job_ids_to_track):  # 如果所有待跟踪作业已完成
            with open(
                f"{self.exp_prefix}_{job_state.job_ids_to_track[0]}_{job_state.job_ids_to_track[-1]}_{self.scheduler_name}_{self.acceptance_policy}_load_{self.load}_job_stats.json",
                "w",
            ) as fopen:  # 打开文件
                # fopen.write(json.dumps(self.job_completion_stats))
                avg_jct = self._get_avg_jct(job_state.job_completion_stats)  # 计算平均JCT
                print(
                    f"Scheduler: {self.scheduler_name}, Acceptance Policy: {self.acceptance_policy}, Load: {self.load}, Avg JCT {avg_jct}"
                )
                json.dump(job_state.job_completion_stats, fopen)  # 保存作业完成信息

            with open(
                f"{self.exp_prefix}_{job_state.job_ids_to_track[0]}_{job_state.job_ids_to_track[-1]}_{self.scheduler_name}_{self.acceptance_policy}_load_{self.load}_cluster_stats.json",
                "w",
            ) as fopen:  # 保存集群统计
                # fopen.write(json.dumps(self.cluster_stats))
                json.dump(cluster_state.cluster_stats, fopen)
            # sys.exit(0)
            with open(
                f"{self.exp_prefix}_{job_state.job_ids_to_track[0]}_{job_state.job_ids_to_track[-1]}_{self.scheduler_name}_{self.acceptance_policy}_load_{self.load}_run_time_stats.json",
                "w",
            ) as fopen:  # 保存运行时状态
                # fopen.write(json.dumps(self.cluster_stats))
                json.dump(job_state.job_runtime_stats, fopen)

            with open(
                f"{self.exp_prefix}_{job_state.job_ids_to_track[0]}_{job_state.job_ids_to_track[-1]}_{self.scheduler_name}_{self.acceptance_policy}_load_{self.load}_responsivness.json",
                "w",
            ) as fopen:  # 保存响应性统计
                # fopen.write(json.dumps(self.cluster_stats))
                avg_responsiveness = self._get_avg_jct(
                    job_state.job_responsiveness_stats
                )
                print(
                    f"Scheduler: {self.scheduler_name}, Acceptance Policy: {self.acceptance_policy}, Load: {self.load}, Avg responsiveness {avg_responsiveness}"
                )
                json.dump(job_state.job_responsiveness_stats, fopen)
            with open(
                f"{self.exp_prefix}_{job_state.job_ids_to_track[0]}_{job_state.job_ids_to_track[-1]}_{self.scheduler_name}_{self.acceptance_policy}_load_{self.load}_custom_metrics.json",
                "w",
            ) as fopen:  # 保存自定义指标
                # fopen.write(json.dumps(self.cluster_stats))
                json.dump(job_state.custom_metrics, fopen)

            self.terminate = True  # 标记终止
        return None  # 无返回

    def pop_wait_queue(self, is_simulation: bool):  # 拉取到达等待队列的新作业
        """
        Get jobs which have arrived during the previous scheduling round
        获取上轮调度期间到达的新作业
        """

        if is_simulation:
            # get jobs for simulation
            # 仿真环境获取作业
            new_jobs = self.rmserver.get_jobs_sim(self.time)

        else:
            # get jobs for real cluster
            # 实际集群环境获取作业
            new_jobs = self.rmserver.get_new_jobs()
        return new_jobs  # 返回新作业字典

    def exec_jobs(
        self,
        jobs_to_launch: dict,
        jobs_to_terminate: list,
        cluster_state,
        active_jobs,
    ) -> None:  # 执行作业，包括终止和启动
        """
        First terminates the jobs. Then marks the jobs to launch.
        首先终止给定作业，然后启动新的作业。
        Args:
            jobs_to_launch: {Job_ID: [GPUs to launch]}
            要启动的作业及其分配GPU列表
            jobs_to_terminate : List of Job IDs to Terminate
            要终止的作业ID列表
            cluster_state : ClusterState class
            集群状态类对象
            active_jobs: JobState
            作业状态对象
        Return:
          None
        """
        terminate_list_id = list()  # 终止作业的ID列表
        terminate_rank_0_ipaddr = list()  # rank_0节点的IP
        terminate_ipaddr = list()  # 终止作业所在ip
        terminate_simulation = list()  # 是否仿真
        print("Job IDs to terminate {}".format(jobs_to_terminate))  # 打印需要终止的作业ID
        for jid in jobs_to_terminate:
            # find ipaddresses for corresponding jobs to terminate
            # 查找需要终止的作业的ip地址
            running_ipddr = list(
                set(_find_ipaddr_by_job_ids(jid, cluster_state.gpu_df))
            )
            rank_0_ipaddr = active_jobs.active_jobs[jid]["rank_0_ip"]
            # terminate_list_id.extend([jid] * len(running_ipddr))  # 注释
            terminate_list_id.append(jid)
            terminate_rank_0_ipaddr.append(rank_0_ipaddr)
            terminate_ipaddr.append(running_ipddr)
            # terminate_simulation.extend(
            # [active_jobs.active_jobs[jid]["simulation"]] * len(running_ipddr)
            # )
            terminate_simulation.append(active_jobs.active_jobs[jid]["simulation"])
            # mark the job that is running is false
            # 作业标记为未运行
            active_jobs.active_jobs[jid]["is_running"] = False
            active_jobs.active_jobs[jid]["rank_0_ip"] = None
            active_jobs.active_jobs[jid]["running_ip_address"] = None
            # the job was suspended
            # 作业被暂停
            active_jobs.active_jobs[jid]["suspended"] = 1
            # mark corresponding GPUs on which the jobs are running as
            # available
            # 作业运行的GPU重新变为可用
            _free_gpu_by_jobid(jid, cluster_state.gpu_df)

        self.comm_node_manager.terminate_jobs(
            terminate_list_id,
            terminate_rank_0_ipaddr,
            terminate_ipaddr,
            terminate_simulation,
        )  # 远程终止作业

        # jobs terminated
        # 已经终止作业后

        def launch_job_func(jid):  # 启动指定作业的函数
            gpus_to_launch = jobs_to_launch[jid]  # 启动该作业分配的GPU列表
            ipaddress_to_launch = _find_ipaddr_by_gpu_ids(
                gpus_to_launch, cluster_state.gpu_df
            )  # 找到这些GPU所对应的IP
            local_gpu_ids = _find_local_gpu_id(gpus_to_launch, cluster_state.gpu_df)  # 找到这些GPU的本地ID
            self.comm_node_manager.launch_job(
                jid, active_jobs.active_jobs[jid], local_gpu_ids, ipaddress_to_launch
            )  # 远程调用节点启动作业
            active_jobs.active_jobs[jid]["is_running"] = True  # 标记为运行
            active_jobs.active_jobs[jid]["rank_0_ip"] = list(set(ipaddress_to_launch))[
                0
            ]  # rank0的IP地址

            active_jobs.active_jobs[jid]["running_ip_address"] = list(
                set(ipaddress_to_launch)
            )  # 运行节点IP集

            if "suspended" in active_jobs.active_jobs[jid]:  # 如果有暂停字段
                active_jobs.active_jobs[jid]["suspended"] = 0  # 标记已经恢复
            _mark_gpu_in_use_by_gpu_id(gpus_to_launch, jid, cluster_state.gpu_df)  # 标记GPU占用
            return True  # 返回成功

        # for jid in jobs_to_launch:
        with futures.ThreadPoolExecutor(max_workers=16) as executor:  # 启动线程池并发
            future_results = [
                executor.submit(launch_job_func, jid) for jid in jobs_to_launch
            ]

            results = [
                future.result() for future in futures.as_completed(future_results)
            ]
            print("Launched")  # 打印任务启动完成

        # update the time for training
        # 更新训练持续计时

        for jid in active_jobs.active_jobs:
            if jid in jobs_to_terminate:
                active_jobs.active_jobs[jid]["time_since_scheduled"] = 0  # 被终止，重置时间
            elif jid in jobs_to_launch:
                active_jobs.active_jobs[jid]["time_since_scheduled"] = 0  # 新启动也重置
            elif active_jobs.active_jobs[jid]["is_running"]:
                active_jobs.active_jobs[jid]["time_since_scheduled"] = 0  # 正在运行也重置
            else:
                active_jobs.active_jobs[jid][
                    "time_since_scheduled"
                ] += self.round_duration  # 其他情况累计等待时间
                if (
                    active_jobs.active_jobs[jid]["time_since_scheduled"]
                    >= self.priority_thresh
                ):
                    active_jobs.active_jobs[jid]["job_priority"] = 1  # 超时则提优先级


def _get_jobs_status(job_state) -> Tuple[int]:  # 计算作业相关统计信息
    """
    Get number of jobs running, jobs in queue and total jobs
    获取总作业数、队列中作业数、运行中作业数
    """
    total_jobs = len(job_state.active_jobs.keys())  # 总数
    jobs_in_queue = 0  # 队列数量
    jobs_running = 0  # 运行数量
    for jid in job_state.active_jobs:  # 遍历全部活跃作业
        if job_state.active_jobs[jid]["is_running"]:
            jobs_running += 1  # 统计正在运行
        if not job_state.active_jobs[jid]["is_running"]:
            jobs_in_queue += 1  # 没在运行的都算在队列
    return (total_jobs, jobs_in_queue, jobs_running)  # 返回三元组


# NOTE: Utilities for querying the GPU DF
# 下面是用于查询GPU表格的辅助函数

def _find_ipaddr_by_job_ids(job_id: str, gpu_df: pd.DataFrame) -> List[str]:  # 根据job_id查找GPU所在IP
    """
    Given a jobID finds the ip-addresses on which the job runs.
    给定jobID找到其运行所在的IP地址
    Args:
        job_id: ID of the job to find corresponding ipaddress
        要查找的作业ID
    Returns:
        List of IP addresses on which the job is running
        返回运行该作业的所有IP
    """
    return gpu_df[gpu_df["JOB_IDS"] == job_id]["IP_addr"].tolist()  # 查表并转为列表


def _find_ipaddr_by_gpu_ids(gpu_ids: List[int], gpu_df: pd.DataFrame) -> List[str]:  # 通过GPU_ID查找IP
    """
    Return the IP address for given GPU IDs
    返回指定GPU ID的IP地址

    Args:
        gpu_ids: GPU ids to search
        要查找的GPU ID列表
    Returns:
        List of IP addresses for corresponding gpu_ids
        返回与之对应的IP地址列表
    """

    ipaddress_to_launch = list()
    for gid in gpu_ids:
        gid_ipaddr = gpu_df[gpu_df["GPU_ID"] == gid]["IP_addr"].tolist()
        assert len(gid_ipaddr) == 1, "Multiple IP addr for same GPU, something wrong"  # 每个GPU只能有唯一IP

        ipaddress_to_launch.extend(gid_ipaddr)  # 添加进列表
    return ipaddress_to_launch  # 返回所有IP地址

def _free_gpu_by_jobid(job_id: int, gpu_df: pd.DataFrame) -> None:  # 释放分配给指定作业的GPU
    """
    Marks the corresponding GPU free for a given job ID
    标记job_id使用的GPU为可用
    Args:
        job_id: ID of the job to terminate
        要终止的作业ID
    """
    gpu_df.loc[gpu_df["JOB_IDS"] == job_id, ["JOB_IDS", "IN_USE"]] = (
        None,
        False,
    )  # 对应的GPU置空，不在用
    return None

def _mark_gpu_in_use_by_gpu_id(
    gpu_id_list: List[int], job_id: int, gpu_df: pd.DataFrame
) -> None:  # 标记这些GPU分配给指定作业
    """
    Marks the corresponding GPU in use for a given job ID
    将GPU列表标记为被指定作业占用
    Args:
        gpu_id_list : List of GPU ID's to terminate
        GPU ID列表
        job_id: ID of the job to terminate
        作业ID
    """
    gpu_df.loc[gpu_df["GPU_ID"].isin(gpu_id_list), ["JOB_IDS", "IN_USE"]] = (
        job_id,
        True,
    )  # 标记这些GPU可用
    return None

def _find_local_gpu_id(global_gpu_ids: List[int], gpu_df: pd.DataFrame) -> List[int]:  # 找到本地GPU ID
    """
    Given a list of Global GPU ID's find the corresponding local GPU id's
    给定全局GPU ID，找到其在本地节点上的GPU编号

    Args:
        global_gpu_ids: Global GPU ID's
        全局GPU ID列表
    Returns:
        local_gpu_ids: Local GPU id's corresponding to that value
        返回对应本地ID
    """
    local_gpu_id = list()
    # TODO: Get rid of this for loop using .isin
    # 可以用pandas的isin函数进一步优化
    for gid in global_gpu_ids:
        lgid = gpu_df[gpu_df["GPU_ID"] == gid]["Local_GPU_ID"].tolist()

        assert (
            len(lgid) == 1
        ), "Multiple Local GPUs for same global GPU ID, something wrong"  # 检查唯一性

        local_gpu_id.extend(lgid)  # 添加到本地ID列表

    return local_gpu_id  # 返回本地ID列表

# print(metric_data)
# utility functions
# 通用工具函数
def launch_server(
    rm_server_rpc_port: int, simulator_rpc_port: int
) -> Tuple[grpc.Server, rm_serve.RMServer]:  # 启动gRPC服务器返回对象
    """
    Launches GRPC server and returns the server object
    启动GRPC服务器并返回服务器对象
    Args:
        None
        无
    Returns:
        server : GRPC server object
        GRPC服务器对象
        rmserver : The class object to work with rmserver
        RMServer类实例
    """
    rmserver = rm_serve.RMServer(simulator_rpc_port=simulator_rpc_port)  # 实例化RMServer
    server = rm_serve.start_server(rmserver, rm_server_rpc_port=rm_server_rpc_port)  # 启动gRPC服务器
    print("Server started")  # 打印服务器启动信息
    return server, rmserver  # 返回服务器gRPC对象和RMServer对象
