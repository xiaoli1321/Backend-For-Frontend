import requests
from config import *

def get_token():
    """获取飞书 tenant_access_token"""
    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"

    try:
        resp = requests.post(url, json={
            "app_id": FEISHU_APP_ID,
            "app_secret": FEISHU_APP_SECRET
        }).json()

        if "tenant_access_token" not in resp:
            print(f"❌ 获取飞书 Token 失败: {resp}")
            return None
        return resp["tenant_access_token"]
    except Exception as e:
        print(f"❌ 获取飞书 Token 时发生异常: {e}")
        return None

def send_message(chat_id, text):
    """向飞书会话发送文本消息"""
    try:
        token = get_token()
        if not token:
            return
        url = "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id"

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8"
        }

        import json
        content = json.dumps({"text": text})
        data = {
            "receive_id": chat_id,
            "msg_type": "text",
            "content": content
        }

        print(f"🚀 正在发送飞书消息: chat_id={chat_id}, text={text}")
        resp = requests.post(url, headers=headers, json=data)
        resp_json = resp.json()
        
        if resp.status_code != 200 or resp_json.get("code") != 0:
            print(f"❌ 飞书消息发送失败: {resp_json}")
        else:
            print(f"✅ 飞书消息发送成功: message_id={resp_json.get('data', {}).get('message_id')}")
            
    except Exception as e:
        print(f"❌ 发送飞书消息时发生异常: {e}")
