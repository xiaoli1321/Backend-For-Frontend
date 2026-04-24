import sqlite3

# 连接到 SQLite 数据库（如果不存在则创建）
conn = sqlite3.connect("data.db", check_same_thread=False)
cursor = conn.cursor()

# 创建用于持久化存储飞书与 Zendesk 工单对应关系的表
cursor.execute("""
CREATE TABLE IF NOT EXISTS ticket_map (
    ticket_id TEXT,
    chat_id TEXT,
    user_id TEXT
)
""")

def save_mapping(ticket_id, chat_id, user_id):
    """保存飞书消息与 Zendesk 工单的映射关系"""
    cursor.execute(
        "INSERT INTO ticket_map VALUES (?, ?, ?)",
        (ticket_id, chat_id, user_id)
    )
    conn.commit()

def get_ticket(chat_id, user_id):
    """根据飞书会话和用户 ID 获取已存在的 Zendesk 工单 ID"""
    cursor.execute(
        "SELECT ticket_id FROM ticket_map WHERE chat_id=? AND user_id=?",
        (chat_id, user_id)
    )
    row = cursor.fetchone()
    return row[0] if row else None

def get_mapping_by_ticket(ticket_id):
    """根据 Zendesk 工单 ID 获取对应的飞书会话 ID"""
    cursor.execute(
        "SELECT chat_id FROM ticket_map WHERE ticket_id=?",
        (ticket_id,)
    )
    row = cursor.fetchone()
    return row[0] if row else None
