# 飞书与 Zendesk 桥接服务 (Backend-For-Frontend) 开发文档

本文档详细介绍了本项目（飞书 - Zendesk 中间件）的架构设计、核心业务流程、避免消息死循环的策略以及附件处理逻辑，旨在帮助后续开发者快速理解和二次开发。

---

## 1. 架构概览

本项目是一个基于 [FastAPI](https://fastapi.tiangolo.com/) 构建的轻量级 Web 服务，主要充当「飞书 (Feishu) 」与「Zendesk」之间的双向消息桥梁（通常可理解为 BFF / Webhook 聚合代理层）。

### 1.1 技术栈
- **Web 框架**：FastAPI + Uvicorn (支持高并发和自动异步处理)
- **数据库**：SQLite3 (轻量级，用于持久化会话与工单 ID 的映射关系)
- **HTTP 客户端**：`requests` (用于发起对飞书和 Zendesk 开放 API 的请求)
- **依赖管理**：`uv` / `pyproject.toml`
- **环境变量**：`python-dotenv` 管理凭据

### 1.2 核心模块职责
- **`app.py`**：应用入口与路由控制器，负责接收双方的 Webhook 请求、处理去重逻辑以及调度具体的业务。
- **`feishu.py`**：飞书 API 封装层。包含 Token 获取、文本消息发送、图片多段 (multipart) 上传及图片消息发送等能力。
- **`zendesk.py`**：Zendesk API 封装层。包含工单创建、追加评论、最新评论获取及附件信息提取等能力。
- **`db.py`**：本地存储封装层。负责持久化存储飞书用户的 `chat_id` 与对应 Zendesk `ticket_id` 的关联。
- **`config.py`**：环境变量加载中心。

---

## 2. 核心业务与数据流向

### 2.1 飞书 $\rightarrow$ Zendesk 流向
当飞书用户在应用对话框中发送消息时：
1. **接收事件**：`POST /feishu/event` 接收飞书推过来的 JSON 载荷（其中含有 `chat_id` 和文本）。
2. **状态映射查询**：通过 `db.get_ticket(chat_id, user_id)` 检查该用户是否已经有一个进行中的工单。
3. **工单创建或追加**：
   - **创建新工单**：如果没有关联过，系统调用 Zendesk 的 `POST /api/v2/tickets.json` 创建工单，并将 Zendesk 返回的 `ticket_id` 存入 SQLite 的 `ticket_map`。
   - **追加评论**：如果存在，则调用 Zendesk 的 `PUT /api/v2/tickets/{ticket_id}.json` 将用户文本作为追加评论。
4. **环路预防标记**：在 `_feishu_sent` 全局字典中记录这次是由**本系统主动写入** Zendesk 的动作时间。

### 2.2 Zendesk $\rightarrow$ 飞书 流向 (并支持图片附件)
当 Zendesk 中的客服针对工单进行回复时（由后端的 Trigger -> Webhook 触发）：
1. **接收事件**：`POST /zendesk/webhook` 收到 Zendesk Webhook 载荷。
2. **过滤回声（死循环预防）**：利用刚才记录在 `_feishu_sent` 字典中的时间戳来判断。如果这是系统自己刚才发往 Zendesk 引起的更新回调，直接舍弃；否则继续。
3. **查询映射关系**：根据回调里的 `ticket_id` 去 SQLite 中反查它属于哪个飞书 `chat_id`。
4. **推送文本回复**：将客服内容转发到飞书用户的聊天界面中 (`send_message`)。
5. **处理和同步附件**：
   - 调用 Zendesk API (`GET /api/v2/tickets/{ticket_id}/comments.json`) 找出最近一条评论。
   - 提取该评论中的 `attachments`，筛选所有 `content_type` 属于图像类的附件 (`image/jpeg`, `image/png` 等)。
   - 服务端将图片从 Zendesk 的 `content_url` 完整下载到内存。
   - 服务端调用飞书的图片上传 API 把流文件传到飞书，得到一个特定的 `image_key`。
   - 服务端最后调用飞书的发件接口，利用这个 `image_key` 向用户直接下发一个原生图片卡片。

---

## 3. 防“死循环”机制（回声抑制）

**为什么会有死循环？**
因为系统同时监听飞书事件并写入 Zendesk，同时监听 Zendesk Webhook 并写回飞书。如果不受控制：
1. 飞书发一句「你好」 $\rightarrow$ 写入 Zendesk 评论。
2. Zendesk 发出 Webhook：票据有更新（增加了一条“你好”的评论）。
3. 服务器收到 Webhook $\rightarrow$ 以为是客服说的 $\rightarrow$ 发给飞书。
4. ... 永无完结。

**解决方案**：采用时间窗记忆法 (`_feishu_sent`)
在 `app.py` 中有如下数据结构及常量：
```python
_feishu_sent: dict = {}
ECHO_SUPPRESS_WINDOW = 30  # 秒
```
- 当发生**飞书到Zendesk**的写入时，将 `_feishu_sent[ticket_id] = 当前时间戳`。
- 当收到**Zendesk的回调**时，检查当前的 `ticket_id` 是否在字典内；如果在且没有过期（30秒内），证明这是自己刚造成的“回声”。此时跳过并从字典中移除该条目，成功切断死循环。

---

## 4. API 接口备忘与扩展规划

### 当前使用的外部 API:

#### Zendesk
- 创建工单：`POST https://{domain}.zendesk.com/api/v2/tickets.json`
- 追加评论：`PUT https://{domain}.zendesk.com/api/v2/tickets/{ticket_id}.json`
- 获取工单级评论及其附件：`GET https://{domain}.zendesk.com/api/v2/tickets/{ticket_id}/comments.json`

#### Feishu (Lark)
- 租户凭据授权：`POST https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal`
- 向用户/群组发消息：`POST https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id`
- 图片上传（多段传输）：`POST https://open.feishu.cn/open-apis/im/v1/images`

### 未来开发建议 / 潜能：
1. **多格式附件**：目前已完成了 `image/*` 的提取。对于 `.pdf`, `.docx` 格式等文件，后续可在 `feishu.py` 补充 `/open-apis/im/v1/files` 的调用以渲染文件卡片。
2. **多进程级别的回声锁**：目前字典 `_feishu_sent` 是单进程内存级的。如果未来此 FastAPI 以 uvicorn 的 multiprocess mode (`--workers 4`) 启动，目前的字典锁会因进程隔离而失效。建议在集群部署时改用 Redis 带有 TTL 的 Key 来当去重锁。
3. **关闭工单的状态同步**：当 Zendesk 的工单状态变为 `Closed` 或 `Solved`，您可以在 Zendesk 端配一个新的 Trigger 调用此应用，通知用户的飞书聊天“您的工单已关闭”。

---

## 5. 项目运行

开发环境下直接使用 Uvicorn 启动：
```bash
# 激活环境后 (如果是使用 uv 创建的)
uv run uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```
注意在根目录同级提供 `.env` 配置文件（参见 `.env.example` 范例）。
