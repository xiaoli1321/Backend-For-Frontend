from fastapi import FastAPI, Request
from feishu import send_message
from zendesk import create_ticket, add_comment
from db import *
import time

# ==============================
# 在途追踪：记录「本系统刚写入 Zendesk」的工单
# 结构：{ ticket_id(str): write_timestamp(float) }
# 当 Zendesk Webhook 在窗口期内回传时，视为回声并跳过
# ==============================
_feishu_sent: dict = {}
ECHO_SUPPRESS_WINDOW = 30  # 秒，Zendesk 通常在几秒内回调

app = FastAPI()

# ==============================
# 飞书事件订阅接收端
# ==============================
@app.post("/feishu/event")
async def feishu_event(req: Request):
    data = await req.json()

    # 🔐 路径验证（用于飞书开放平台配置开启）
    if "challenge" in data:
        return {"challenge": data["challenge"]}

    event = data.get("event", {})
    message = event.get("message", {})
    sender = event.get("sender", {})

    chat_id = message.get("chat_id")
    message_id = message.get("message_id")
    user_id = sender.get("sender_id", {}).get("open_id")

    msg_type = message.get("message_type")
    content = message.get("content")

    # ==============================
    # ✅ 消息过滤规则
    # ==============================
    # 仅处理文本消息
    if msg_type != "text":
        return {"msg": "ignore non-text"}

    import json
    text = json.loads(content).get("text")

    # 忽略空消息
    if not text.strip():
        return {"msg": "empty"}

    print(f"\n{'='*40}")
    print(f"📩 收到飞书消息")
    print(f"📍 会话ID (chat_id): {chat_id}")
    print(f"👤 用户ID (user_id): {user_id}")
    print(f"📝 消息内容: {text}")

    # ==============================
    # Zendesk 处理逻辑
    # ==============================
    # 检查是否已存在关联的工单
    ticket_id = get_ticket(chat_id, user_id)

    if ticket_id:
        print(f"🔄 [追加] 发现现有工单 Ticket ID: {ticket_id}，正在追加评论...")
        add_comment(ticket_id, text)
        # 标记该工单刚被本系统写入，抑制随后 Zendesk 回传的 Webhook
        _feishu_sent[str(ticket_id)] = time.time()
    else:
        print(f"🆕 [创建] 未发现关联工单，正在创建新工单...")
        ticket_id = create_ticket(text)
        if ticket_id:
            save_mapping(ticket_id, chat_id, user_id)
            _feishu_sent[str(ticket_id)] = time.time()
            print(f"✅ [成功] 新工单已创建并保存映射: Ticket ID: {ticket_id}")
        else:
            print(f"❌ [错误] 工单创建失败")

    print(f"{'='*40}\n")

    return {"status": "ok"}


# ==============================
# Zendesk Webhook 接收端
# ==============================
@app.post("/zendesk/webhook")
async def zendesk_webhook(req: Request):
    try:
        data = await req.json()
        print(f"📩 收到 Zendesk Webhook: {data}")
    except Exception as e:
        print(f"❌ 解析 Zendesk Webhook JSON 失败: {e}")
        return {"status": "json error"}

    ticket_id = data.get("ticket_id")
    if ticket_id is None:
        # 尝试通用 ID 字段，以防配置不同
        ticket_id = data.get("id")
    
    ticket_id = str(ticket_id)
    comment = data.get("comment", "")
    agent = data.get("agent", "客服")

    # ==============================
    # ✅ 过滤规则：防止飞书→Zendesk→飞书回路
    # ==============================

    # 1. 跳过空评论
    if not comment or not comment.strip():
        print(f"⏭️  跳过空评论")
        return {"status": "skip empty comment"}

    # 2. 在途追踪：若该工单在窗口期内由本系统写入，则视为回声跳过
    now = time.time()
    # 顺手清理过期条目
    expired = [k for k, ts in _feishu_sent.items() if now - ts > ECHO_SUPPRESS_WINDOW]
    for k in expired:
        del _feishu_sent[k]

    if ticket_id in _feishu_sent:
        elapsed = now - _feishu_sent[ticket_id]
        del _feishu_sent[ticket_id]  # 消费掉这次抑制机会（一写一读）
        print(f"⏭️  跳过飞书回声（ticket {ticket_id}，{elapsed:.1f}s 前由本系统写入）")
        return {"status": "skip feishu echo"}

    # 根据工单 ID 查找关联的飞书会话 ID
    chat_id = get_mapping_by_ticket(ticket_id)
    print(f"🔍 查找映射: ticket_id={ticket_id} -> chat_id={chat_id}")

    if not chat_id:
        print(f"⚠️ 未找到工单 {ticket_id} 对应的飞书映射")
        return {"status": "no mapping", "ticket_id": ticket_id}

    # 构造回复消息并推送到飞书
    print(f"✅ 真实客服回复，转发至飞书: agent={agent}")
    msg = f"客服 {agent} 回复：\n{comment}"
    send_message(chat_id, msg)

    return {"status": "ok"}
