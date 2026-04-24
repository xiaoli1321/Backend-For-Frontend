import requests
import base64
from config import *

# Zendesk API 基础地址
BASE_URL = f"https://{ZENDESK_SUBDOMAIN}.zendesk.com/api/v2"

def headers():
    """构造 Zendesk API 认证请求头"""
    auth_str = f"{ZENDESK_EMAIL}/token:{ZENDESK_API_TOKEN}"
    auth = base64.b64encode(auth_str.encode()).decode()
    return {
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/json"
    }

def create_ticket(text):
    """在 Zendesk 中创建新工单"""
    url = f"{BASE_URL}/tickets.json"

    data = {
        "ticket": {
            "subject": "来自飞书的工单",
            "comment": {"body": text},
            "requester": {
                "name": "user",
                "email": "feishu_user@example.com"
            },
            "tags": ["feishu"]
        }
    }

    try:
        r = requests.post(url, json=data, headers=headers())

        # 检查请求是否成功（状态码 201）
        if r.status_code != 201:
            print(f"❌ 创建工单失败，状态码: {r.status_code}")
            print(f"错误信息: {r.text}")
            r.raise_for_status()

        # 解析响应 JSON
        response_json = r.json()

        # 检查是否包含'ticket'字段
        if "ticket" not in response_json:
            raise ValueError(f"响应中缺少 'ticket' 字段: {response_json}")

        ticket_id = response_json["ticket"]["id"]
        print(f"✅ 工单创建成功，Ticket ID: {ticket_id}")
        return ticket_id

    except requests.exceptions.RequestException as e:
        print(f"请求失败: {e}")
        return None

def add_comment(ticket_id, text):
    """为已存在的 Zendesk 工单添加回复"""
    url = f"{BASE_URL}/tickets/{ticket_id}.json"

    data = {
        "ticket": {
            "comment": {"body": text}
        }
    }

    try:
        r = requests.put(url, json=data, headers=headers())

        # 检查请求是否成功
        if r.status_code != 200:
            print(f"❌ 追加评论失败，状态码: {r.status_code}")
            print(f"错误信息: {r.text}")
            r.raise_for_status()

        print("✅ 评论成功追加！")

    except requests.exceptions.RequestException as e:
        print(f"请求失败: {e}")