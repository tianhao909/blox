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
# 从typing模块导入元组和列表类型注解
from typing import Tuple, List

# 被注释的调度器模块导入（暂不使用）
# import scheduler
# 被注释的部署模块导入（暂不使用）
# import placement

# 从blox_manager模块导入BloxManager类
from blox_manager import BloxManager

# 被注释的profile_parsers模块导入（暂不使用）
# from profile_parsers import pparsers


class ClusterState(object):
    """
    集群状态管理类
    功能：跟踪集群状态信息，包括节点、GPU资源、集群统计等
    """

    def __init__(self, args: argparse.ArgumentParser) -> None:
        # 服务器映射表（节点ID到节点信息的字典）
        self.server_map = dict()
        # 节点计数器
        self.node_counter = 0
        # GPU总数
        self.gpu_number = 0
        # GPU信息DataFrame（表格化存储）
        self.gpu_df = pd.DataFrame(
            columns=[
                "GPU_ID",          # GPU全局唯一ID
                "GPU_UUID",        # GPU硬件UUID
                "Local_GPU_ID",    # 本地节点内GPU编号
                "Node_ID",         # 所属节点ID
                "IP_addr",         # 节点IP地址
                "IN_USE",          # 使用状态（True/False）
                "JOB_IDS",         # 当前运行的作业ID列表
            ]
        )
        # 当前时间戳
        self.time = 0
        # 集群统计信息字典
        self.cluster_stats = dict()

    def _add_new_machines(self, new_nodes: List[dict]) -> None:
        """
        添加新节点到集群状态
        参数:
            new_nodes: 新节点信息列表（包含节点字典）
        """
        while True:
            try:
                # 弹出节点信息
                node_info = new_nodes.pop(0)
                # 将节点加入服务器映射表
                self.server_map[self.node_counter] = node_info
                # 获取节点GPU数量
                numGPUs_on_node = node_info["numGPUs"]
                # 解析GPU UUID列表（按换行符分割）
                gpu_uuid_list = node_info["gpuUUIDs"].split("\n")
                # 验证GPU数量与UUID数量一致
                assert (
                    len(gpu_uuid_list) == numGPUs_on_node
                ), f"GPU UUID数量 {len(gpu_uuid_list)} 与节点GPU数量 {numGPUs_on_node} 不匹配"
                if numGPUs_on_node > 0:
                    gpuID_list = list()
                    # 遍历生成GPU信息
                    for local_gpu_id, gpu_uuid in zip(
                        range(numGPUs_on_node), gpu_uuid_list
                    ):
                        # 构建GPU信息字典
                        gpuID_list.append(
                            {
                                "GPU_ID": self.gpu_number,          # 全局唯一GPU ID
                                "Node_ID": self.node_counter,       # 所属节点ID
                                "GPU_UUID": gpu_uuid,              # GPU硬件UUID
                                "Local_GPU_ID": local_gpu_id,      # 本地节点内编号
                                "IP_addr": node_info["ipaddr"],    # 节点IP地址
                                "IN_USE": False,                   # 初始使用状态为未使用
                                "JOB_IDS": None,                   # 初始无作业关联
                            }
                        )
                        # 全局GPU计数递增
                        self.gpu_number += 1
                    # 将GPU信息追加到DataFrame
                    self.gpu_df = self.gpu_df.append(gpuID_list)
                    # 节点计数器递增
                    self.node_counter += 1
            except IndexError:
                # 处理完所有新节点后退出循环
                break

    def update(self, new_nodes):
        """
        更新集群状态（添加新节点）
        参数:
            new_nodes: 新节点信息列表
        返回:
            处理后的新节点列表（空列表）
        """
        # 如果有新节点需要处理
        if len(new_nodes) > 0:
            self._add_new_machines(new_nodes)
        return new_nodes