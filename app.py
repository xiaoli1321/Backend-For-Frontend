from fastapi import FastAPI, Request
from feishu import send_message, upload_image, send_image
from zendesk import create_ticket, add_comment, get_latest_comment_attachments, headers as zendesk_headers
from db import *
import time
import requests
import re

# ==============================
# 在途追踪：记录「本系统刚写入 Zendesk」的工单
# 结构：{ ticket_id(str): write_timestamp(float) }
# 当 Zendesk Webhook 在窗口期内回传时，视为回声并跳过
# ==============================
_feishu_sent: dict = {}
ECHO_SUPPRESS_WINDOW = 30  # 秒，Zendesk 通常在几秒内回调

# 飞书消息去重：记录已处理的 message_id，防止飞书因超时重试导致的重复发送
_processed_msg_ids: dict = {}
MSG_DEDUPE_WINDOW = 3600  # 1小时内的重试会被忽略

# Zendesk 消息去重：防止因大文件下载超时导致的 webhook 重试
_zendesk_processed: dict = {}
ZENDESK_DEDUPE_WINDOW = 600  # 10分钟内的相同评论将被忽略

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
    # 🔁 飞书消息去重 (防止 Feishu Timeout Retries)
    # ==============================
    if message_id:
        now = time.time()
        # 清理过期的 message_id
        expired_msgs = [k for k, ts in _processed_msg_ids.items() if now - ts > MSG_DEDUPE_WINDOW]
        for k in expired_msgs:
            del _processed_msg_ids[k]

        if message_id in _processed_msg_ids:
            print(f"⏭️ 发现飞书重试消息 (忽略): {message_id}")
            return {"status": "ok"}
        
        _processed_msg_ids[message_id] = now

    # ==============================
    # ✅ 消息过滤规则
    # ==============================
    # 仅处理文本、图片和富文本消息
    if msg_type not in ("text", "image", "post"):
        return {"msg": f"ignore unsupported msg_type: {msg_type}"}

    import json
    content_dict = json.loads(content)
    
    parsed_text = ""
    image_keys = []

    if msg_type == "text":
        parsed_text = content_dict.get("text", "")
    elif msg_type == "image":
        image_keys.append(content_dict.get("image_key"))
        parsed_text = "[图片]"
    elif msg_type == "post":
        # 解析富文本，飞书的 post 结构较深，通常是 content_dict["post"]["zh_cn"]["content"]
        post_obj = content_dict.get("post", {})
        for lang, lang_obj in post_obj.items():
            for paragraph in lang_obj.get("content", []):
                for element in paragraph:
                    tag = element.get("tag")
                    if tag == "text":
                        parsed_text += element.get("text", "")
                    elif tag == "img":
                        image_keys.append(element.get("image_key"))
                        parsed_text += "[图片]"
                parsed_text += "\n" # 换行
    
    parsed_text = parsed_text.strip()
    
    # 提取文件/图片上传到 Zendesk
    from feishu import download_message_resource
    from zendesk import upload_attachment
    
    upload_tokens = []
    for idx, key in enumerate(image_keys):
        if not key: continue
        file_data = download_message_resource(message_id, key, "image")
        if file_data:
            # 获取到了二进制数据，上传给 Zendesk
            filename = f"image_{idx}.png"
            token = upload_attachment(file_data, filename, "image/png")
            if token:
                upload_tokens.append(token)

    # 忽略空消息且无附件的情况
    if not parsed_text and not upload_tokens:
        return {"msg": "empty content and no uploads"}

    print(f"\n{'='*40}")
    print(f"📩 收到飞书消息")
    print(f"📍 会话ID (chat_id): {chat_id}")
    print(f"👤 用户ID (user_id): {user_id}")
    print(f"📝 消息内容: {parsed_text}")
    print(f"📎 提取的图片数: {len(upload_tokens)}")

    # ==============================
    # Zendesk 处理逻辑
    # ==============================
    # 检查是否已存在关联的工单
    ticket_id = get_ticket(chat_id, user_id)

    if ticket_id:
        print(f"🔄 [追加] 发现现有工单 Ticket ID: {ticket_id}，正在追加评论...")
        add_comment(ticket_id, parsed_text, uploads=upload_tokens if upload_tokens else None)
        # 标记该工单刚被本系统写入，抑制随后 Zendesk 回传的 Webhook
        _feishu_sent[str(ticket_id)] = time.time()
    else:
        print(f"🆕 [创建] 未发现关联工单，正在创建新工单...")
        ticket_id = create_ticket(parsed_text, uploads=upload_tokens if upload_tokens else None)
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
    # 🔁 Zendesk Webhook 去重 (防止大附件超时导致的重试)
    # ==============================
    import hashlib
    hash_str = f"{ticket_id}-{agent}-{comment}"
    msg_hash = hashlib.md5(hash_str.encode()).hexdigest()
    
    now = time.time()
    # 清理过期
    expired = [k for k, ts in _zendesk_processed.items() if now - ts > ZENDESK_DEDUPE_WINDOW]
    for k in expired:
        del _zendesk_processed[k]
        
    if msg_hash in _zendesk_processed:
        print(f"⏭️ 发现 Zendesk 重复回调 (忽略): {msg_hash}")
        return {"status": "ok"}
        
    _zendesk_processed[msg_hash] = now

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

    # ==============================
    # 提取 Inline 图片并清理文本
    # ==============================
    # 匹配 ![](https://...) 或 !https://...
    inline_image_urls = re.findall(r'!\[.*?\]\((https://[^\s\)]+)\)|!(https://[^\s]+)', comment)
    # findall 包含分组时返回的是 tuple 列表：[('url1', ''), ('', 'url2')]
    extracted_urls = [url for group in inline_image_urls for url in group if url]
    
    clean_comment = re.sub(r'!\[.*?\]\((https://[^\s\)]+)\)|!(https://[^\s]+)', '', comment).strip()

    # 构造回复消息并推送到飞书
    print(f"✅ 真实客服回复，转发至飞书: agent={agent}")
    if clean_comment:
        msg = f"客服 {agent} 回复：\n{clean_comment}"
        send_message(chat_id, msg)

    # 记录已处理的图片 URL 防止重复发图
    processed_urls = set()

    # 1. 处理 Inline 图片
    for url in extracted_urls:
        processed_urls.add(url)
        print(f"⬇️ 下载 Inline 图片: {url}")
        try:
            r = requests.get(url, headers=zendesk_headers())
            if r.status_code == 200:
                file_name = "image.png"
                if "name=" in url:
                    file_name = url.split("name=")[-1]
                content_type = r.headers.get("Content-Type", "image/png")
                
                print(f"⬆️ 上传图片至飞书: {file_name}")
                image_key = upload_image(r.content, file_name, content_type)
                if image_key:
                    send_image(chat_id, image_key)
            else:
                print(f"❌ 下载图片失败，状态码: {r.status_code}")
        except Exception as e:
            print(f"❌ 处理 Inline 图片时发生异常: {e}")

    # 2. 尝试拉取常规附件
    print(f"🔍 检查是否存在其他附件 (ticket_id={ticket_id})")
    attachments = get_latest_comment_attachments(ticket_id)
    if attachments:
        print(f"✅ 找到 {len(attachments)} 个常规附件，开始处理...")
        for att in attachments:
            url = att.get("content_url")
            file_name = att.get("file_name")
            content_type = att.get("content_type", "")
            
            # 去重：如果这个附件的 URL 和 inline 图片的 URL 一样，跳过
            if url in processed_urls:
                continue

            # 处理附件
            if content_type.startswith("image/"):
                print(f"⬇️ 下载图片: {file_name}")
                try:
                    r = requests.get(url, headers=zendesk_headers())
                    if r.status_code == 200:
                        print(f"⬆️ 上传图片至飞书: {file_name}")
                        image_key = upload_image(r.content, file_name, content_type)
                        if image_key:
                            send_image(chat_id, image_key)
                    else:
                        print(f"❌ 下载图片失败，状态码: {r.status_code}")
                except Exception as e:
                    print(f"❌ 处理附件 {file_name} 时发生异常: {e}")
            else:
                print(f"⬇️ 下载非图片文件: {file_name} ({content_type})")
                from feishu import upload_file, send_file
                try:
                    r = requests.get(url, headers=zendesk_headers())
                    if r.status_code == 200:
                        print(f"⬆️ 上传文件至飞书: {file_name}")
                        file_key = upload_file(r.content, file_name, content_type)
                        if file_key:
                            send_file(chat_id, file_key)
                    else:
                        print(f"❌ 下载文件失败，状态码: {r.status_code}")
                except Exception as e:
                    print(f"❌ 处理文件 {file_name} 时发生异常: {e}")

    return {"status": "ok"}
