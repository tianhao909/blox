import os  # 导入 os 库
import sys  # 导入 sys 库
import json  # 导入 json 库
import grpc  # 导入 grpc 库
import logging  # 导入 logging 库
from typing import List  # 从 typing 导入 List
from concurrent import futures  # 从 concurrent.futures 导入 futures
from collections import defaultdict  # 从 collections 导入 defaultdict

sys.path.append(os.path.join((__file__), "./grpc_stubs"))  # 向系统路径添加 grpc_stubs 目录

import nm_pb2  # 导入 nm_pb2
import nm_pb2_grpc  # 导入 nm_pb2_grpc

import rm_pb2  # 导入 rm_pb2

import simulator_pb2  # 导入 simulator_pb2
import simulator_pb2_grpc  # 导入 simulator_pb2_grpc

class ResourceManagerComm(object):  # 定义资源管理通信类
    """
    资源管理器通信类
    """

    def __init__(self, node_manager_port) -> None:  # 初始化方法，参数为节点管理端口
        self.rpc_port = node_manager_port  # 保存 RPC 端口号
        return None  # 没有返回值

    def launch_job(
        self,
        job_id: int,  # 作业 ID
        job_description: dict,  # 作业描述字典
        local_gpu_ids: List[int],  # 本地 GPU ID 列表
        ipaddr_list: List[str],  # IP 地址列表
    ) -> None:
        """
        通知相关节点管理器启动作业。
        对于每个作业，本函数只调用一次。
        参数:
            job_description: 作业描述，来源于作业 ID 映射字典
            gpu_ids: 启动作业用的 GPU 数
            ipaddr : 节点管理器的 IP 地址列表
        返回:
            None
        """
        dist_rank = 0  # 初始化分布式序号
        world_size = len(local_gpu_ids)  # 获取 GPU 总数作为 world_size
        if job_description["simulation"] == False:  # 非模拟作业
            for ipaddr, lgid in zip(ipaddr_list, local_gpu_ids):  # 遍历所有 IP 和 GPU ID
                if dist_rank == 0:  # 如果是 rank 0，则记录 master IP 地址
                    master_ip_address = ipaddr  # 设置主节点 IP
                ipaddr = f"{ipaddr}:{self.rpc_port}"  # 拼接端口后的 IP 地址
                launch_dict = dict()  # 初始化启动参数字典
                launch_dict["job_id"] = job_id  # 设置作业 ID
                # if job_id == 2:
                # import ipdb
                # ipdb.set_trace()
                launch_dict["local_GPU_ID"] = lgid  # 指定本地 GPU ID
                if "launch_command" not in job_description:  # 如果缺失启动命令则报错
                    raise Exception("缺少启动命令")
                launch_dict["launch_command"] = job_description["launch_command"]  # 设置启动命令
                if "suspended" in job_description:  # 如果存在挂起状态，则加入
                    launch_dict["should_resume"] = job_description["suspended"]
                else:  # 默认不挂起
                    launch_dict["should_resume"] = "0"

                # 启动参数简化处理
                launch_params = list()  # 启动参数列表
                launch_params.append(lgid)  # 添加本地 GPU ID
                launch_params.append(master_ip_address)  # 添加主节点 IP
                launch_params.append(world_size)  # 添加世界大小
                launch_params.append(dist_rank)  # 添加此进程分布式编号
                launch_params.extend(job_description["launch_params"])  # 添加其他参数
                launch_params.append(str(launch_dict["job_id"]))  # 添加作业 ID（字符串）
                # launch_params_string = ",".join(launch_params)

                # 发送环境变量等参数
                environment_variable_pairs = dict()  # 环境变量字典
                environment_variable_pairs["local_gpu_id"] = str(lgid)  # 本地 GPU ID
                environment_variable_pairs["master_ip_address"] = master_ip_address  # 主节点 IP
                environment_variable_pairs["world_size"] = str(world_size)  # 总共 GPU 数
                environment_variable_pairs["dist_rank"] = str(dist_rank)  # 分布式 rank
                environment_variable_pairs["job_id"] = str(launch_dict["job_id"])  # 作业 ID
                environment_variable_pairs["local_accessible_gpus"] = ",".join(
                    [str(x) for x in local_gpu_ids]
                )  # 本地可用 GPU ID 列表，逗号连接
                launch_dict["env_variables"] = environment_variable_pairs  # 保存环境变量
                launch_dict["launch_params"] = launch_params  # 保存启动参数
                print("启动参数: {}".format(launch_params))  # 输出启动参数
                # ["0,", "6001", "1", "resnet50", "64" ]
                launch_request = rm_pb2.JsonResponse()  # 构造 JsonResponse 请求
                launch_request.response = json.dumps(launch_dict)  # 请求内容为 json 串
                with grpc.insecure_channel(ipaddr) as channel:  # 建立 grpc 连接
                    stub = nm_pb2_grpc.NMServerStub(channel)  # 创建 NodeManager stub
                    response = stub.LaunchJob(launch_request)  # 发送作业启动请求
                print(
                    f"已启动作业 {job_id}, 返回值 {response}, 请求为 {launch_dict}"
                )  # 输出启动信息
                dist_rank += 1  # 分布式 rank 加 1

            return None  # 无返回值
        elif job_description["simulation"] == True:  # 如果是模拟任务
            # TODO: 添加检查点存储与恢复
            return None  # 直接返回

    def terminate_jobs(
        self,
        job_id_list: List[int],  # 需要终止的作业号列表
        terminate_rank_0_ipaddr: List[int],  # rank 0 的 IP 地址列表
        all_ipaddr_list: List[List[str]],  # 所有参与节点 IP 地址的列表列表
        terminate_simulation: List[bool],  # 是否为模拟任务的布尔列表
    ) -> None:
        """
        给定一组作业 ID 及对应 IP 地址列表。
        终止这些作业。
        参数:
            job_id: 需要终止的作业 ID 列表
            ipaddr: 对应 IP 地址
            terminate_simulation : 是否是模拟作业
        返回:
            None
        """
        # TODO: 用多线程实现
        print("进入模拟终止")
        print("作业 id 列表: {}".format(job_id_list))  # 输出作业id信息
        assert len(job_id_list) == len(terminate_simulation)  # 确保列表长度一致
        assert len(job_id_list) == len(terminate_rank_0_ipaddr)  # 确保 rank0 地址长度匹配
        assert len(job_id_list) == len(all_ipaddr_list)  # 确保所有地址长度匹配

        send_request_dict = defaultdict(list)  # 目标 IP 到作业 ID 的字典
        other_ip_address_to_send = defaultdict(list)  # 目标 IP 到其他 IP 地址的字典
        for job_id, rank_0_ipaddr, all_ip_addr, simulation in zip(
            job_id_list, terminate_rank_0_ipaddr, all_ipaddr_list, terminate_simulation
        ):  # 打包遍历所有要终止的作业

            if not simulation:  # 非模拟作业
                all_ip_addr = [f"{all_ip}:{self.rpc_port}" for all_ip in all_ip_addr]  # 所有 IP 拼接端口

                for send_ip_address in all_ip_addr:  # 遍历所有目标 IP
                    # ipaddr = f"{send_ip_address}:{self.rpc_port}"
                    send_request_dict[send_ip_address].append(job_id)  # 加入作业ID
                    other_ip_address_to_send[send_ip_address].append(all_ip_addr)  # 加入所有相关 IP 列表

        for send_ip_address in send_request_dict:  # 遍历所有实际要通知的节点
            terminate_request = rm_pb2.JsonResponse()  # 创建终止请求

            terminate_request.response = json.dumps(
                {
                    "Job_ID_list": send_request_dict[send_ip_address],  # 被终止作业 ID 列表
                    "IP_addr_terminate": other_ip_address_to_send[send_ip_address],  # 所有关联 IP
                }
            )
            # TODO: 添加模拟器调用

            print("调用终止接口, 目标 IP {}".format(send_ip_address))  # 输出目标 IP
            print("终止作业 id: {}".format(send_request_dict[send_ip_address]))  # 输出作业ID
            print(
                "被通知终止的 IP: {}".format(other_ip_address_to_send[send_ip_address])
            )  # 输出结束 IP

            with grpc.insecure_channel(send_ip_address) as channel:  # 建立 grpc 通道
                stub = nm_pb2_grpc.NMServerStub(channel)  # 创建 NMServerStub
                response = stub.TerminateJob(terminate_request)  # 发送终止请求
        return None  # 无返回值

    def get_metrics(
        self,
        job_id_list: List[int],  # 作业 ID 列表
        ipaddr_list: List[str],  # IP 地址列表
        if_simulation: List[bool],  # 是否模拟布尔列表
        round_duration: int,  # 一个轮次的时长
        active_job_dict: dict,  # 当前活动作业字典
    ) -> dict:
        """
        给定作业编号列表，从所有节点管理器获 metrics
        job_id_list : 作业 ID 列表
        ipaddr_list : 作业所对应 IP 列表
        if_simulation: 是否是模拟作业的布尔列表
        round_duration: 一轮时长
        active_job_dict: 活跃作业字典
        #注意: 模拟情况下此函数会原地修改一些参数
        """
        # TODO: 多线程实现
        metric_data_dict = dict()  # 保存所有 metrics 的字典
        for idx, job_id in enumerate(job_id_list):  # 遍历所有作业
            ipaddr_to_query = ipaddr_list[idx]  # 待查询 IP
            if_sim = if_simulation[idx]  # 是否模拟
            job_exit = False  # 作业是否结束
            if not if_sim:  # 非模拟
                # 增加 tracking
                previous_metric = active_job_dict[job_id]["tracked_metrics"]  # 读旧 metrics
                metric_data_dict[job_id] = previous_metric  # 初始化为旧 metrics
                for ipaddr in ipaddr_to_query:
                    ipaddr = f"{ipaddr}:{self.rpc_port}"  # 拼接端口
                    metric_request = rm_pb2.JsonResponse()  # 构造请求
                    metric_request.response = json.dumps({"Job_ID": job_id})  # 只带作业 id
                    with grpc.insecure_channel(ipaddr) as channel:  # 建立连接
                        stub = nm_pb2_grpc.NMServerStub(channel)  # 创建 Stub
                        response = stub.GetMetrics(metric_request)  # 获取 metrucs
                    metric_data = json.loads(response.response)  # 解析结果
                    # 确保是累加而不是覆盖
                    if job_id in metric_data_dict:  # 若已初始化
                        for key in metric_data:  # 遍历每个 metric
                            if key == "attained_service":  # 若是服务时间
                                metric_data_dict[job_id][key] += metric_data[key]  # 累加
                            if key == "per_iter_time":  # 若是单步时长
                                # 求平均
                                if key in metric_data_dict[job_id]:  # 已有历史数据
                                    metric_data_dict[job_id][key] = (
                                        metric_data_dict[job_id][key] + metric_data[key]
                                    ) / 2  # 求均值
                                else:
                                    pass  # 没有数据跳过
                            if key == "iter_num":  # 若是迭代次数
                                metric_data_dict[job_id][key] += metric_data[key]  # 累加

                    else:  # 首次出现，直接登记
                        metric_data_dict[job_id] = metric_data

                    # 添加前一次的数据
                    print(
                        "作业 id {} 聚合后的指标数据 {}".format(
                            job_id, metric_data
                        )
                    )
                    # 同一个作业可能在多个 IP 地址上
            else:
                # 下面是模拟分支
                # profile scaling by number of GPUs
                # total_gpus = [5, 3, 1.4, 1.2, 1.1, 1.0, 1.0, 1.0, 1.0]
                # self.optimus_scale_by_gpus = {
                # "1.0": total_gpus[0],
                # "2.0": total_gpus[1],
                # "3.0": total_gpus[2],
                # "4.0": total_gpus[3],
                # "5.0": total_gpus[4],
                # "6.0": total_gpus[5],
                # "7.0": total_gpus[6],
                # "8.0": total_gpus[7],
                # "9.0": total_gpus[8],
                # }
                if active_job_dict[job_id]["previously_launched"] == False:  # 首次启动
                    active_job_dict[job_id]["job_launched_first_time"] = True
                if active_job_dict[job_id]["previously_launched"] == True:  # 不是首次
                    active_job_dict[job_id]["job_launched_first_time"] = False

                active_job_dict[job_id]["previously_launched"] = True  # 已启动置为 True

                total_iterations_in_round = (
                    round_duration / active_job_dict[job_id]["job_iteration_time"]
                )  # 本轮总迭代次数
                attained_service = (
                    active_job_dict[job_id]["tracked_metrics"]["attained_service"]
                    + round_duration
                )  # 本轮获得的服务时间

                per_iteration_time = active_job_dict[job_id]["job_iteration_time"]  # 单轮时长

                total_iteration_achieved = (
                    total_iterations_in_round
                    + active_job_dict[job_id]["job_executed_iteration"]
                )  # 总完成迭代数
                if os.environ["sched_policy"] == "Optimus":  # 若使用 optimus 策略
                    total_iteration_achieved = (
                        total_iterations_in_round
                        * self.optimus_scale_by_gpus[
                            active_job_dict[job_id]["total_gpus"]
                        ]
                        + active_job_dict[job_id]["job_executed_iteration"]
                    )  # 乘以比例
                if (
                    total_iteration_achieved
                    >= active_job_dict[job_id]["job_total_iteration"]
                ):  # 已完成所有迭代
                    job_exit = True

                # 注意：原地更新
                # TODO: 改善此部分逻辑
                active_job_dict[job_id][
                    "job_executed_iteration"
                ] = total_iteration_achieved  # 记录新的迭代数

                if job_exit == True:  # 若作业退出
                    metric_data_dict[job_id] = {
                        "attained_service": attained_service,  # 记录服务时间
                        "per_iter_time": per_iteration_time,  # 单次时长
                        "job_exit": True,  # 作业已退出
                    }
                if not job_exit:  # 若未退出
                    metric_data_dict[job_id] = {
                        "attained_service": attained_service,
                        "per_iter_time": per_iteration_time,
                    }

        return metric_data_dict  # 返回所有作业的 metric 字典
