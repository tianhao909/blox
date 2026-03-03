import os  # 导入os模块
import sys  # 导入sys模块
import json  # 导入json模块
import grpc  # 导入grpc模块
import argparse  # 导入argparse模块
import numpy as np  # 导入numpy模块，简写为np
from workload import Workload  # 从workload模块导入Workload类
from concurrent import futures  # 从concurrent.futures导入futures
from typing import Tuple  # 从typing导入Tuple类型

import matplotlib  # 导入matplotlib
import matplotlib.pyplot as plt  # 导入matplotlib的pyplot子模块，简写为plt
import matplotlib.lines as lines  # 导入matplotlib的lines子模块
from collections import defaultdict  # 从collections导入defaultdict

# pylab的某些内容会影响random库，这里强制重新导入random，避免被覆盖
import random  # 导入random模块

sys.path.append(os.path.join(os.path.dirname(__file__), "./deployment/grpc_stubs"))  # 将grpc_stubs目录加入系统路径

from blox.deployment.grpc_stubs import rm_pb2  # 导入rm_pb2
from blox.deployment.grpc_stubs import rm_pb2_grpc  # 导入rm_pb2_grpc
from blox.deployment.grpc_stubs import simulator_pb2  # 导入simulator_pb2
from blox.deployment.grpc_stubs import simulator_pb2_grpc  # 导入simulator_pb2_grpc
import traceback  # 导入traceback模块，用于异常追踪


class SimulatorRunner(simulator_pb2_grpc.SimServerServicer):  # 定义SimulatorRunner类，继承SimServerServicer
    """
    以模拟模式运行作业
    """
    def __init__(
        self,
        cluster_job_log,
        list_jobs_per_hour,
        job_ids_to_track,
        schedulers,
        placement_policies,
        acceptance_policies,
        model_class_split=(34, 33, 33),
        ipaddr_resource_manager="localhost",
        exponential=True,
        multigpu=False,
        small_trace=False,
        placement=True,
        prioritize=False,
        round_duration=300,
        number_of_machines=32,
        gpus_per_machine=4,
        memory_per_machine=16,
        is_numa_available=False,
        num_cpu_cores=16,
        num_jobs_default=0,
        exp_prefix="test",
    ):
        self.cluster_job_log = cluster_job_log  # 集群作业日志文件
        self.list_jobs_per_hour = list_jobs_per_hour  # 不同负载（每小时作业数）列表
        self.job_ids_to_track = job_ids_to_track  # 要跟踪的job id范围
        self.schedulers = schedulers  # 调度器列表
        self.placement_policies = placement_policies  # 资源分配策略
        self.acceptance_policies = acceptance_policies  # 作业接收策略

        self.model_class_split = model_class_split  # 模型类别分割配置
        self.exponential = exponential  # 是否采用指数间隔到达时间
        self.multigpu = multigpu  # 是否要求多卡
        self.small_trace = small_trace  # 是否使用小规模trace
        self.placement = placement  # 是否资源分配
        self.prioritize = prioritize  # 是否优先级调度
        self.round_duration = round_duration  # 调度轮次时长（秒）
        self.num_jobs_default = num_jobs_default  # 默认作业数

        # 集群参数
        self.number_of_machines = number_of_machines  # 机器数
        self.gpus_per_machine = gpus_per_machine  # 每台机器GPU数
        self.memory_per_machine = memory_per_machine  # 每台机器内存
        self.is_numa_available = is_numa_available  # 是否支持NUMA
        self.num_cpu_cores = num_cpu_cores  # 每台机器CPU核心数
        self.ipaddr_rm = f"{ipaddr_resource_manager}:50051"  # 资源管理器的ip:port

        # self.jobs_to_run = Workload(cluster_job_log)  #（注释）初始化要运行的作业
        # 设置训练相关内容
        self.simulator_config = list()  # 保存所有组合实验的配置
        self._generate_simulator_configs()  # 生成所有实验参数组合
        self.prev_job_time = 0  # 上一个作业的到达时间
        self.latest_job = None  # 最新的作业
        self.prev_job = None  # 上一个作业
        # first_job_config = self.simulator_config.pop(0)  #（注释）弹出第一个配置
        # self.workload = self._generate_workload(first_job_config)  #（注释）生成初始工作负载

        self.random_seed = 1  # 随机种子
        self.exp_prefix = exp_prefix  # 实验前缀（文件名）

        return None  # 不返回任何值，初始化完成

    def GetConfig(self, request, context):  # grpc接口，获取当前实验配置
        """
        提供新的作业配置来运行模拟器。
        """
        # 获取新的作业配置
        try:
            job_config = self.simulator_config.pop(0)  # 取出一个实验配置
            # 设置新的工作负载
            self.workload = self._generate_workload(job_config)  # 生成该配置下的工作负载
            job_config_send = rm_pb2.JsonResponse()  # 创建响应对象
            job_config_send.response = json.dumps(job_config)  # JSON序列化该配置
            self.setup_cluster()  # 配置集群
            # 重置作业时间
            self.prev_job_time = 0  # 上一个作业时间清零
            self.prev_job = None  # 上一个作业对象归空
            print("Job config {}".format(job_config))  # 打印当前配置
            return job_config_send  # 返回配置
        except IndexError:  # 若实验全部完成，则队列弹空
            # 列表为空，返回空配置，通知终止
            job_config = dict()
            job_config["scheduler"] = ""  # 空调度器
            job_config["load"] = -1  # 无负载
            job_config["start_id_track"] = 0  # 起止id都归零
            job_config["stop_id_track"] = 0
            job_config_send = rm_pb2.JsonResponse()  # 创建返回响应
            job_config_send.response = json.dumps(job_config)  # JSON序列化
            # self.setup_cluster()  #（注释）无需再配置集群
            # self._plot_graphs()   #（注释）无需再画图
            return job_config_send  # 返回空配置响应

    def GetJobs(self, request, context) -> rm_pb2.JsonResponse:  # grpc接口，获取可模拟的作业集
        """
        返回用于模拟的作业字典。
        """
        simulator_time = request.value  # 获取当前的模拟器时间（秒）
        job_to_run_dict = dict()  # 存储本轮可提交的作业
        jcounter = 0  # 计数当前作业编号
        print("Simulator time {}".format(simulator_time))  # 打印当前模拟器时间
        new_job = None  # 新作业初始化为None
        while True:  # 循环生成作业
            try:
                if self.prev_job is None:  # 如果没有上一个遗留作业
                    new_job = self.workload.generate_next_job(self.prev_job_time)  # 按上一个作业时间生成下一个作业
                    new_job_dict = self._clean_sim_job(new_job.__dict__)  # 对作业对象字段清理
                if self.prev_job is not None:  # 如果有遗留作业
                    print("Self previous job")  # 打印标记
                    new_job_dict = self.prev_job  # 复用上一个作业
                print(
                    "New job dict arrival time {}".format(
                        new_job_dict["job_arrival_time"]
                    )
                )  # 打印作业的到达时间
                if new_job_dict["job_arrival_time"] <= simulator_time:  # 若作业已可提交
                    print("In getting more jobs")  # 可提交作业
                    job_to_run_dict[jcounter] = new_job_dict  # 加入可提交字典
                    self.prev_job_time = new_job_dict["job_arrival_time"]  # 更新上一个作业时间
                    self.prev_job = None  # 本次提交完后不留遗留
                    jcounter += 1  # 编号加1
                if new_job_dict["job_arrival_time"] > simulator_time:  # 新作业还未到时间
                    # 没有更多的作业，本轮返回
                    print("returning previos job")  # 打印回退信息
                    valid_jobs = rm_pb2.JsonResponse()  # 创建响应对象
                    valid_jobs.response = json.dumps(job_to_run_dict)  # 可提交作业JSON化
                    self.prev_job = new_job_dict  # 本作业留做下轮
                    self.prev_job_time = new_job_dict["job_arrival_time"]  # 更新时间指针
                    print("Json dump and return")  # 打印完成信息
                    return valid_jobs  # 返回grpc响应
            except Exception as e:
                # 尽量避免workload中的未知日志异常
                print("Exception e {}".format(e))  # 打印异常内容
                traceback.print_exc()  # 打印详细堆栈
                # pass   # 注释

    def _get_avg_jct(self, time_dict):
        """
        从字典中获取平均作业完成时间（JCT）
        """
        values = list(time_dict.values())  # 获取所有作业完成时间对
        count = 0  # 作业计数
        jct_time = 0  # 总JCT
        for v in values:
            jct_time += v[1] - v[0]  # 完成时间-提交时间
            count += 1  # 数量增加
        return jct_time / count  # 返回平均JCT

    def _plot_graphs(self):
        """
        模拟完成后，绘图统计
        """
        # print("plot called")  # 注释：调用画图
        jct_dict = defaultdict(dict)  # 各调度器JCT词典
        file_names_job_stats = list()  # 作业统计文件名
        file_names_cluster_stats = list()  # 集群统计文件名

        for scheduler in self.schedulers:  # 对于每个调度器
            file_names_job_stats = list()  # 清空job文件名
            file_names_cluster_stats = list()  # 清空cluster文件名
            for load in self.list_jobs_per_hour:  # 对每个负载
                stat_fname = f"{self.exp_prefix}_{self.job_ids_to_track[0]}_{self.job_ids_to_track[1]}_{scheduler}_load_{load}_job_stats.json"  # 拼文件名
                print(stat_fname)  # 打印文件名
                with open(stat_fname, "r") as fin:  # 读取文件
                    data_job = json.load(fin)  # 解析json
                print(scheduler, load)  # 打印进度
                jct_dict[scheduler][load] = self._get_avg_jct(data_job)  # 计算平均JCT，存字典
                # print("Wrote to dict")  # 注释

        fig, ax1 = plt.subplots(1, 1)  # 创建一个画布和坐标轴
        fig.set_size_inches(10, 3)  # 设置图片尺寸
        matplotlib.rcParams["pdf.fonttype"] = 42  # 字体类型参数
        matplotlib.rcParams["ps.fonttype"] = 42  # 字体类型参数
        print("Job completion dict {}".format(jct_dict))  # 打印JCT结果词典

        for scheduler in self.schedulers:  # 对每个调度器
            plot_list = list()  # y轴数值
            # x_labels = list()  # 注释
            for load in self.list_jobs_per_hour:  # 遍历负载
                plot_list.append(jct_dict[scheduler][load])  # 收集对应JCT
            ax1.plot(self.list_jobs_per_hour, plot_list, label=scheduler)  # 曲线图

        ax1.legend()  # 显示图例
        ax1.set_title("Average JCT")  # 设置标题
        plt.savefig("jct.pdf", format="pdf", dpi=600, bbox_inches="tight")  # 保存为pdf

        # 绘制JCT的cdf

        for scheduler in self.schedulers:
            for load in self.list_jobs_per_hour:
                stat_fname = f"{self.exp_prefix}_{self.job_ids_to_track[0]}_{self.job_ids_to_track[1]}_{scheduler}_load_{load}_job_stats.json"  # 文件名
                with open(stat_fname, "r") as fin:
                    data_job = json.load(fin)
                vals = data_job.values()
                vals = [val[1] - val[0] for val in vals]  # 全部JCT
                vals = sorted(vals)  # 排序
                plot_y_val = list()
                for idx, val in enumerate(vals):
                    plot_y_val.append(float(idx) / len(vals))  # 构造cdf纵轴
                write_folder = f"./plots/{self.exp_prefix}_{self.job_ids_to_track[0]}_{self.job_ids_to_track[1]}_{scheduler}_load_{load}"  # 输出目录
                if not os.path.exists(write_folder):  # 若不存在则创建

                    os.makedirs(write_folder)
                fig, ax1 = plt.subplots(1, 1)
                fig.set_size_inches(10, 3)
                ax1.set_xscale("log")  # log尺度x轴
                ax1.set_title(f"{scheduler}_load_{load}_cdf")  # 标题
                ax1.plot(vals, plot_y_val)  # 画cdf
                plt.savefig(
                    os.path.join(write_folder, f"{scheduler}_load_{load}_cdf.pdf"),
                    format="pdf",
                    dpi=600,
                    bbox_inches="tight",
                )

        # 绘制GPU需求变化曲线

        for scheduler in self.schedulers:
            for load in self.list_jobs_per_hour:
                stat_fname = f"{self.exp_prefix}_{self.job_ids_to_track[0]}_{self.job_ids_to_track[1]}_{scheduler}_load_{load}_cluster_stats.json"
                with open(stat_fname, "r") as fin:
                    data_job = json.load(fin)
                gpu_demand = list()
                free_gpus = list()
                for d in data_job.keys():
                    gpu_demand.append(data_job[d]["gpu_demand"])  # 每时刻GPU需求
                    free_gpus.append(data_job[d]["free_gpus"])  # 每时刻空闲GPU数
                fig, ax1 = plt.subplots(1, 1)
                fig.set_size_inches(10, 3)
                ax1.set_title(f"{scheduler}_load_{load}_gpu_demand")
                ax1.set_xscale("log")
                ax1.plot(data_job.keys(), gpu_demand)

                write_folder = f"./plots/{self.exp_prefix}_{self.job_ids_to_track[0]}_{self.job_ids_to_track[1]}_{scheduler}_load_{load}"
                if not os.path.exists(write_folder):

                    os.makedirs(write_folder)
                plt.savefig(
                    os.path.join(
                        write_folder, f"{scheduler}_load_{load}_gpu_demand.pdf"
                    ),
                    format="pdf",
                    dpi=600,
                    bbox_inches="tight",
                )
                # 绘制空闲GPU数变化曲线
                fig, ax1 = plt.subplots(1, 1)
                fig.set_size_inches(10, 3)
                ax1.set_title(f"{scheduler}_load_{load}_free_GPUs")
                ax1.plot(data_job.keys(), free_gpu)  # 这里应该写 free_gpus（小错误，后续可修正）
                plt.savefig(
                    os.path.join(write_folder, f"{scheduler}_load_{load}_free_gpu.pdf"),
                    format="pdf",
                    dpi=600,
                    bbox_inches="tight",
                )

    def _clean_sim_job(self, new_job: dict) -> dict:
        """
        模拟前处理job字段，清理不必要内容和不可序列化数据
        """
        # new_job_time = random.randint(36000, 86400)  #（注释）可作迭代数生成
        # new_job["job_total_iteration"] = new_job_time
        # new_job["job_duration"] = new_job_time
        new_job["simulation"] = True  # 添加模拟标签
        new_job["submit_time"] = new_job["job_arrival_time"]  # 保存提交时间
        # 临时修复，不清楚怎么多出以下字段
        if "logger" in new_job:
            new_job.pop("logger")  # 移除logger
        if "job_task" in new_job:
            new_job.pop("job_task")  # 移除job_task
        if "job_model" in new_job:
            new_job.pop("job_model")  # 移除job_model

        new_job["num_GPUs"] = new_job["job_gpu_demand"]  # 赋值GPU需求
        # new_job["params_to_track"] = [
        # "per_iter_time",
        # "attained_service",
        # ]
        # new_job["default_values"] = [0, 0]
        return new_job  # 返回处理后数据

    def _generate_workload(self, workload_config):
        """
        为指定配置生成工作负载
        """
        # 在生成前先设置随机种子，确保可复现
        random.seed(self.random_seed)
        # print("After random seed")  # 注释
        return Workload(
            self.cluster_job_log,  # 日志文件
            jobs_per_hour=workload_config["load"],  # 每小时作业数（负载）
            exponential=self.exponential,  # 是否采用指数分布到达间隔
            multigpu=self.multigpu,  # 是否多GPU
            small_trace=self.small_trace,  # 是否小规模trace
            series_id_filter=self.job_ids_to_track,  # 作业范围过滤
            model_class_split=self.model_class_split,  # 模型类别分布
            # TODO: 后续修复
            per_server_size=[
                self.gpus_per_machine,
                self.num_cpu_cores,
                self.memory_per_machine,
                500,
                40,
            ],  # 单台server规格
            num_jobs_default=self.num_jobs_default,  # 默认作业数量
        )

    def _generate_simulator_configs(self):  # 生成所有调度器+策略+负载组合
        for scheduler in self.schedulers:
            for placement_policy in self.placement_policies:
                for acceptance_policy in self.acceptance_policies:
                    for load in self.list_jobs_per_hour:
                        self.simulator_config.append(
                            {
                                "scheduler": scheduler,  # 调度器
                                "load": load,  # 负载
                                "start_id_track": self.job_ids_to_track[0],  # 跟踪范围
                                "stop_id_track": self.job_ids_to_track[1],
                                "placement_policy": placement_policy,  # 资源分配策略
                                "acceptance_policy": acceptance_policy,  # 接收策略
                            }
                        )

    def setup_cluster(self):
        """
        集群初始化: 向资源管理器注册所有worker
        """
        count = 0  # 统计注册次数
        for _ in range(self.number_of_machines):  # 遍历所有机器
            count += 1  # 编号自增
            request_to_rm = rm_pb2.RegisterRequest()  # 创建注册请求
            request_to_rm.ipaddr = ""  # IP地址留空
            request_to_rm.numGPUs = self.gpus_per_machine  # 填GPU数
            request_to_rm.gpuUUIDs = "\n".join(
                [str(x) for x in range(self.gpus_per_machine)]
            )  # 拼接GPU编号
            request_to_rm.memoryCapacity = self.memory_per_machine  # 内存容量
            request_to_rm.numCPUcores = self.num_cpu_cores  # CPU核数
            request_to_rm.numaAvailable = self.is_numa_available  # NUMA可用性
            request_to_rm.cpuMaping[0] = 0  # CPU映射，第一位填0
            with grpc.insecure_channel(self.ipaddr_rm) as channel:  # 连接到资源管理器
                stub = rm_pb2_grpc.RMServerStub(channel)  # 创建gRPC存根
                response = stub.RegisterWorker(request_to_rm)  # 执行注册
        print("Number of machines sent {}".format(count))  # 打印已注册机器数
        return None  # 不返回值

    def NotifyCompletion(self, request, context):  # gRPC通知作业全部完成
        """
        通知作业已经完成
        """
        pass  # 此处空实现


def parse_args(parser):
    """
    解析命令行参数
    """
    parser.add_argument(
        "--sim-type",
        choices=["trace-synthetic", "trace-actual", "synthetic"],
        type=str,
        help="模拟类型，trace-synthetic: 使用philly trace和指定负载，trace-actual: 实际重放philly trace，synthetic: 人造trace",  # 中文注释
    )

    parser.add_argument(
        "--cluster-job-log",
        type=str,
        default="",
        help="要运行的集群日志文件名",  # 中文注释
    )
    parser.add_argument("--jobs-per-hour", type=int, default=5, help="每小时提交的作业数")  # 中文注释
    parser.add_argument(
        "--start-job-track", type=int, default=3000, help="要跟踪的作业开始ID"  # 中文注释
    )

    parser.add_argument(
        "--end-job-track", type=int, default=4000, help="要跟踪的作业结束ID"  # 中文注释
    )
    parser.add_argument(
        "--scheduler", type=str, default="Fifo", help="调度器名称"  # 中文注释
    )
    parser.add_argument(
        "--exp-prefix",
        type=str,
        help="所有日志文件唯一前缀，需与资源管理器一致",  # 中文注释
    )
    args = parser.parse_args()  # 解析参数
    return args  # 返回结果


def launch_server(args) -> grpc.Server:
    """
    启动gRPC模拟器服务
    """
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=1))  # 单线程池启动

    simulator_pb2_grpc.add_SimServerServicer_to_server(
        SimulatorRunner(
            args.cluster_job_log,  # 日志文件
            np.arange(1, 10, 1.0).tolist(),  # 负载列表（1~9）
            (args.start_job_track, args.end_job_track),  # 作业id跟踪
            [
                "Tiresias",  # 调度器1
                "Optimus",   # 调度器2
                "Fifo",      # 调度器3
            ],
            ["Place"],  # 资源分配策略
            ["AcceptAll"],  # 接收策略
            exp_prefix=args.exp_prefix,  # 实验前缀
        ),
        server,
    )
    server.add_insecure_port("[::]:50050")  # 设置监听端口
    server.start()  # 启动服务
    print("Print Server started")  # 打印标志
    return server  # 返回server对象


if __name__ == "__main__":  # 程序主入口
    args = parse_args(argparse.ArgumentParser(description="Arguments for simulation"))  # 解析命令行参数
    try:
        server = launch_server(args)  # 启动gRPC服务端
        server.wait_for_termination()  # 阻塞，直到终止
    except KeyboardInterrupt:  # 捕获ctrl+c
        server.stop(0)  # 停止服务
        print("Exit by ctrl c")  # 打印提示

    # simulator = SimulatorRunner(
    # args.cluster_job_log,
    # args.jobs_per_hour,
    # (args.start_job_track, args.end_job_track),
    # args.scheduler,
    # )
    # simulator.run_simulation()  # 注释：老版本直跑入口

