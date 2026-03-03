# 导入系统模块
import sys
# 导入时间模块
import time
# 导入深拷贝模块
import copy
# 导入gRPC模块
import grpc
# 导入JSON模块
import json
# 导入日志模块
import logging
# 导入命令行解析模块
import argparse
# 导入pandas数据处理模块
import pandas as pd
# 导入并发执行模块
from concurrent import futures
# 从typing模块导入元组和列表类型注解
from typing import Tuple, List

# 从blox_manager模块导入BloxManager类
from blox_manager import BloxManager


class JobState(object):
    """
    作业状态管理类
    功能：跟踪作业状态及其关联的元数据
    """

    def __init__(self, args: argparse.ArgumentParser):
        """
        初始化作业状态跟踪器
        参数:
            args: 命令行参数解析对象
        """
        # 活跃作业字典（作业ID -> 作业信息）
        self.active_jobs = dict()
        # 已接受作业计数器
        self.job_counter = 0
        # 作业完成统计信息
        self.job_completion_stats = dict()
        # 作业响应统计信息
        self.job_responsiveness_stats = dict()
        # 集群统计信息
        self.cluster_stats = dict()
        # 自定义指标存储
        self.custom_metrics = dict()
        # 作业运行时统计
        self.job_runtime_stats = dict()
        # 已完成作业字典（作业ID -> 完成状态）
        self.finished_job = dict()
        # 需要跟踪的作业ID范围
        self.job_ids_to_track = list(range(args.start_id_track, args.stop_id_track + 1))
        # 当前时间戳
        self.time = 0

    def update_metrics(self, metric_data: dict, round_duration: int) -> None:
        """
        更新每个调度周期结束时获取的指标数据
        参数:
            metric_data: 指标数据字典
            round_duration: 调度周期时长（秒）
        """
        # 遍历所有活跃作业
        for jid in self.active_jobs:
            # 如果作业正在运行
            if self.active_jobs[jid]["is_running"] == True:
                # 如果存在对应指标数据
                if len(metric_data.get(jid)) > 0:
                    # 更新调度器侧指标数据
                    if (
                        "attained_service_scheduler"
                        in self.active_jobs[jid]["tracked_metrics"]
                    ):
                        # 累加已获得服务时间（考虑GPU数量）
                        metric_data[jid][
                            "attained_service_scheduler"
                        ] = self.active_jobs[jid]["tracked_metrics"][
                            "attained_service_scheduler"
                        ] + (
                            round_duration * self.active_jobs[jid]["num_GPUs"]
                        )
                    else:
                        # 初始化调度器侧服务时间
                        metric_data[jid]["attained_service_scheduler"] = round_duration
                    # 更新作业跟踪指标
                    self.active_jobs[jid]["tracked_metrics"].update(
                        metric_data.get(jid)
                    )
        return None

    def add_new_jobs(self, new_jobs: List[dict]) -> None:
        """
        添加新作业到活跃作业池
        参数:
            new_jobs: 新提交的作业列表（包含作业字典）
        """
        # 如果有新作业需要处理
        if len(new_jobs) > 0:
            while True:
                try:
                    # 弹出作业信息
                    jobs = new_jobs.pop(0)
                    # TODO: 此实现需后续完善（需要更持久化的方案）
                    if "tracked_metrics" not in jobs:
                        # 如果作业字典中没有跟踪指标
                        # 需要跟踪的参数列表
                        params_to_track = ["per_iter_time", "attained_service"]
                        # 默认初始值
                        default_values_param = [0, 0]
                        # 构建跟踪字典
                        tracking_dict = dict()
                        for p, v in zip(params_to_track, default_values_param):
                            tracking_dict[p] = v
                        # 添加跟踪指标
                        jobs["tracked_metrics"] = tracking_dict

                    # 初始化作业自调度时间
                    jobs["time_since_scheduled"] = 0
                    # 设置默认优先级
                    jobs["job_priority"] = 999
                    # 标记是否已启动过
                    jobs["previously_launched"] = False
                    # 添加到活跃作业池
                    self.active_jobs[self.job_counter] = jobs
                    # 初始化运行状态为未运行
                    self.active_jobs[self.job_counter]["is_running"] = False
                    # 作业计数器递增
                    self.job_counter += 1
                except IndexError:
                    # 处理完所有作业后退出循环
                    break