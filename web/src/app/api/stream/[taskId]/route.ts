import type { Job } from "bullmq";

import {
  buildTaskSnapshot,
  createQueueEvents,
  getAnalysisQueue,
  type AnalysisJobData,
  type AnalysisJobResult,
} from "@/lib/queue";

// Node.js 运行时，强制动态渲染（禁止静态生成，因为这是一个 SSE 流接口）
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

/**
 * 辅助函数：将字符串编码为 Uint8Array 以便写入字节流
 */
function encodeSse(payload: string): Uint8Array {
  return new TextEncoder().encode(payload);
}

/**
 * 辅助函数：构造标准格式的 SSE (Server-Sent Events) 消息片段
 * 格式为:
 * event: <eventName>\n
 * data: <json_string>\n\n
 */
function sseMessage(data: unknown, event?: string): Uint8Array {
  const prefix = event ? `event: ${event}\n` : "";
  return encodeSse(`${prefix}data: ${JSON.stringify(data)}\n\n`);
}

/**
 * GET 请求处理器：暴露流式订阅接口
 * 客户端 (前端) 会通过 EventSource 访问此路径，实时监听队列中某个任务的状态变化。
 */
export async function GET(
  request: Request,
  { params }: { params: Promise<{ taskId: string }> },
) {
  // 解析路由参数 taskId
  const { taskId } = await params;
  
  // 从 BullMQ 队列中获取对应的作业 (job)
  const analysisQueue = getAnalysisQueue();
  const job = await analysisQueue.getJob(taskId);
  if (!job) {
    // 如果任务不存在，则立刻返回 404
    return new Response(JSON.stringify({ error: "Task not found." }), {
      status: 404,
      headers: { "Content-Type": "application/json" },
    });
  }

  // 构建一个底层字节级可读流 (ReadableStream)，用于向客户端源源不断地推送数据
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      // 记录流是否被关闭，防止出现多次关闭抛错
      let closed = false;
      // 创建队列事件监听器，用于监听同一个 redis 连接下各个任务广播的 progress/completed 等事件
      const queueEvents = createQueueEvents();
      
      // 心跳定时器，防止某些代理网关（如 Nginx、Cloudflare）因为长连接没有数据传输而主动切断连接
      let keepAlive: ReturnType<typeof setInterval> | undefined;
      // 具体事件的回调处理函数
      let onProgress: ((payload: { jobId: string }) => Promise<void>) | undefined;
      let onCompleted: ((payload: { jobId: string }) => Promise<void>) | undefined;
      let onFailed: ((payload: { jobId: string }) => Promise<void>) | undefined;

      // 监听到客户端主动断开连接（abort）时的处理
      const handleAbort = () => {
        void safeClose();
      };

      /**
       * 核心清理函数：
       * 停止心跳、卸载事件监听、关闭队列事件系统并释放对应的 Redis 连接
       */
      const safeClose = async () => {
        if (closed) {
          return;
        }
        closed = true;
        request.signal.removeEventListener("abort", handleAbort);
        if (keepAlive) {
          clearInterval(keepAlive);
        }
        if (onProgress) {
          queueEvents.off("progress", onProgress);
        }
        if (onCompleted) {
          queueEvents.off("completed", onCompleted);
        }
        if (onFailed) {
          queueEvents.off("failed", onFailed);
        }
        try {
          controller.close();
        } catch {
          // 在断开连接过程中的双重关闭竞争忽略即可
        }
        await queueEvents.close();
      };

      /**
       * 读取任务最新快照（包含当前进度、logs 和状态等），并将其作为 SSE 事件通过流发送给客户端
       */
      const emitSnapshot = async (
        currentJob: Job<AnalysisJobData, AnalysisJobResult, "analyze">,
        event?: string,
      ) => {
        const snapshot = await buildTaskSnapshot(currentJob);
        controller.enqueue(sseMessage(snapshot, event));
        return snapshot;
      };

      // 绑定 abort 监听，随时准备迎接客户端的离线
      request.signal.addEventListener("abort", handleAbort);

      // ===== 定义回调逻辑 =====
      
      // 任务进度更新时
      onProgress = async ({ jobId }: { jobId: string }) => {
        // 只过滤属于本并发 SSE 连接目标任务的消息
        if (jobId !== taskId || closed) {
          return;
        }

        const currentJob = await analysisQueue.getJob(taskId);
        if (!currentJob) {
          await safeClose();
          return;
        }
        await emitSnapshot(currentJob);
      };

      // 任务彻底解析完成时
      onCompleted = async ({ jobId }: { jobId: string }) => {
        if (jobId !== taskId || closed) {
          return;
        }

        const currentJob = await analysisQueue.getJob(taskId);
        if (currentJob) {
          // 发送终态数据（附带 event: complete 类型供前端特殊识别）
          await emitSnapshot(currentJob, "complete");
        }
        // 既然任务已结束，主动清理资源关闭流
        await safeClose();
      };

      // 任务失败崩掉时
      onFailed = async ({ jobId }: { jobId: string }) => {
        if (jobId !== taskId || closed) {
          return;
        }

        const currentJob = await analysisQueue.getJob(taskId);
        if (currentJob) {
          // 使用 failed 事件，避免和 EventSource 自身的 error 事件混淆
          await emitSnapshot(currentJob, "failed");
        }
        await safeClose();
      };

      try {
        // 等待 Redis 订阅系统就绪
        await queueEvents.waitUntilReady();
        // 告知浏览器如果意外断线，在 1000ms 后自动尝试重连
        controller.enqueue(encodeSse("retry: 1000\n\n"));

        // ===== 第一次连上时立刻吐出当前的最新状态 =====
        const initialSnapshot = await emitSnapshot(job, "snapshot");
        
        // 边缘情况处理：如果客户端连上来的时候，任务早就已经结束或失败了，那就不用挂起监听了，直接发完就关
        if (initialSnapshot.state === "completed") {
          controller.enqueue(sseMessage(initialSnapshot, "complete"));
          await safeClose();
          return;
        }
        if (initialSnapshot.state === "failed") {
          controller.enqueue(sseMessage(initialSnapshot, "failed"));
          await safeClose();
          return;
        }

        // ===== 挂载实时监听 =====
        queueEvents.on("progress", onProgress);
        queueEvents.on("completed", onCompleted);
        queueEvents.on("failed", onFailed);

        // ===== 开启长链接保活心跳 =====
        // 每隔 15 秒发个空指令，告诉网关“连接仍活跃别踢我”
        keepAlive = setInterval(() => {
          if (!closed) {
            controller.enqueue(encodeSse(": keepalive\n\n"));
          }
        }, 15_000);
      } catch (error) {
        // 全局异常捕获，推给客户端
        controller.enqueue(
          sseMessage(
            {
              error: error instanceof Error ? error.message : "Unable to subscribe to task stream.",
            },
            "failed",
          ),
        );
        await safeClose();
      }
    },
    async cancel() {
      // ReadableStream 的 cancel 回调，实际上已经被 request.abort 和 safeClose 处理了
    },
  });

  // 返回原生的 Fetch Response，头部声明这是一个 EventStream (SSE 通信模式)
  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive", // 维持持久连接
    },
  });
}
