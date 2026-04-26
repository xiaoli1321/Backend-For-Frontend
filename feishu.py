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

def upload_image(file_data, file_name, content_type):
    """上传图片到飞书并获取 image_key"""
    token = get_token()
    if not token:
        return None
        
    url = "https://open.feishu.cn/open-apis/im/v1/images"
    headers = {
        "Authorization": f"Bearer {token}"
    }
    
    # requests可以直接使用 files 参数上传 multipart/form-data
    data = {
        "image_type": "message"
    }
    files = {
        "image": (file_name, file_data, content_type)
    }
    
    try:
        resp = requests.post(url, headers=headers, data=data, files=files)
        resp_json = resp.json()
        if resp.status_code == 200 and resp_json.get("code") == 0:
            return resp_json.get("data", {}).get("image_key")
        else:
            print(f"❌ 图片上传飞书失败: {resp_json}")
            return None
    except Exception as e:
        print(f"❌ 上传图片到飞书时发生异常: {e}")
        return None

def send_image(chat_id, image_key):
    """向飞书发送图片消息"""
    token = get_token()
    if not token:
        return
        
    url = "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8"
    }
    
    import json
    content = json.dumps({"image_key": image_key})
    data = {
        "receive_id": chat_id,
        "msg_type": "image",
        "content": content
    }
    
    try:
        print(f"🚀 正在发送飞书图片消息: chat_id={chat_id}, image_key={image_key}")
        resp = requests.post(url, headers=headers, json=data)
        resp_json = resp.json()
        
        if resp.status_code != 200 or resp_json.get("code") != 0:
            print(f"❌ 飞书图片发送失败: {resp_json}")
        else:
            print(f"✅ 飞书图片发送成功: message_id={resp_json.get('data', {}).get('message_id')}")
    except Exception as e:
        print(f"❌ 发送图片消息时发生异常: {e}")

def download_message_resource(message_id, file_key, resource_type="image"):
    """下载飞书消息中的图片/文件资源"""
    token = get_token()
    if not token:
        return None
        
    url = f"https://open.feishu.cn/open-apis/im/v1/messages/{message_id}/resources/{file_key}?type={resource_type}"
    headers = {
        "Authorization": f"Bearer {token}"
    }
    
    try:
        print(f"⬇️ 正在从飞书下载资源: message_id={message_id}, file_key={file_key}")
        resp = requests.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.content
        else:
            print(f"❌ 飞书资源下载失败: 状态码 {resp.status_code}, {resp.text}")
            return None
    except Exception as e:
        print(f"❌ 飞书资源下载异常: {e}")
        return None

def upload_file(file_data, file_name, content_type):
    """上传文件到飞书并获取 file_key"""
    token = get_token()
    if not token:
        return None
        
    url = "https://open.feishu.cn/open-apis/im/v1/files"
    headers = {
        "Authorization": f"Bearer {token}"
    }
    
    data = {
        "file_type": "stream",
        "file_name": file_name
    }
    files = {
        "file": (file_name, file_data, content_type)
    }
    
    try:
        resp = requests.post(url, headers=headers, data=data, files=files)
        resp_json = resp.json()
        if resp.status_code == 200 and resp_json.get("code") == 0:
            return resp_json.get("data", {}).get("file_key")
        else:
            print(f"❌ 文件上传飞书失败: {resp_json}")
            return None
    except Exception as e:
        print(f"❌ 上传文件到飞书时发生异常: {e}")
        return None

def send_file(chat_id, file_key):
    """向飞书发送文件消息"""
    token = get_token()
    if not token:
        return
        
    url = "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8"
    }
    
    import json
    content = json.dumps({"file_key": file_key})
    data = {
        "receive_id": chat_id,
        "msg_type": "file",
        "content": content
    }
    
    try:
        print(f"🚀 正在发送飞书文件消息: chat_id={chat_id}, file_key={file_key}")
        resp = requests.post(url, headers=headers, json=data)
        resp_json = resp.json()
        
        if resp.status_code != 200 or resp_json.get("code") != 0:
            print(f"❌ 飞书文件发送失败: {resp_json}")
        else:
            print(f"✅ 飞书文件发送成功: message_id={resp_json.get('data', {}).get('message_id')}")
    except Exception as e:
        print(f"❌ 发送文件消息时发生异常: {e}")
