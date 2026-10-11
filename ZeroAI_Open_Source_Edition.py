# ZeroAI 開源版（ZeroAI Open Source Edition）
# Copyright (c) 2026 一個團隊網路科技工作室 (anTeam Network Studio). All rights reserved.
# 依「ZeroAI 開源版有限分發授權條款 1.0」提供：可免費非商業使用、修改與免費分發，禁止商業用途；全文見 LICENSE。商業授權：info@anteam.net
# Licensed under the ZeroAI Open Source Edition Limited Distribution License 1.0 (non-commercial use only); see LICENSE.

import discord
from discord import app_commands
from discord.ext import commands
from discord.ext import tasks
from google import genai as genai_image
from google.genai import types
import sqlite3
import os
import io
import secrets
import string
import asyncio
from datetime import datetime, timedelta, date
from PIL import Image
import time
import platform
# 開源版設定：停用商業版依賴（如 Vertex AI）
OPEN_SOURCE_EDITION = True
VERTEX_AI_AVAILABLE = False
ImageGenerationModel = None


# ============================================================
# 版本資訊
# ============================================================
BOT_VERSION = "V5.0-OSS"
BOT_CHANGELOG = """開源版本次更新:
• 右鍵選單「顯示思考脈絡」：查看 AI 回覆前的思考摘要（只有自己看得到）
• /model 新增 Gemini 3.5 Flash、3.1 Pro、3.1 Flash-Lite；移除已停用的舊模型
• 修正權限不足時沒有正確回覆的問題
• 附件超過 20 MB 時直接提示，不再整則失敗
• 授權改為「ZeroAI 開源版有限分發授權條款 1.0」
"""

# --- ⚙️ 設定區域 ---
# 建議改用環境變數，避免把金鑰寫進原始碼：
#   export DISCORD_TOKEN="..."   export GEMINI_API_KEY="..."
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN', '')

# API Key 設定（開源版僅使用 Gemini API）
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')  # Gemini API Key
# 開源版保留變數以兼容舊程式碼路徑，但不啟用 Vertex AI
VERTEX_AI_API_KEY = ''
VERTEX_AI_PROJECT_ID = ''
VERTEX_AI_LOCATION = 'us-central1'
VERTEX_AI_CREDENTIALS_PATH = None
BOT_START_TIME = time.time()

# 模型設定
DEFAULT_MODEL = 'gemini-2.5-flash'
PREMIUM_MODEL = DEFAULT_MODEL
# /model 可切換的 Gemini 模型（key -> 顯示名稱）
TEXT_MODELS = {
    'gemini-2.5-flash': 'Gemini 2.5 Flash（快速，預設）',
    'gemini-3.5-flash': 'Gemini 3.5 Flash（新一代，快速）',
    'gemini-3.1-pro-preview': 'Gemini 3.1 Pro（較強推理）',
    'gemini-3.1-flash-lite': 'Gemini 3.1 Flash-Lite（最省）',
    'gemini-flash-latest': 'Gemini Flash（跟隨最新版）',
}
# 單一附件上限：Gemini 一次請求的內嵌資料約 20 MB，超過會整則失敗
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
IMAGE_MODEL_FLASH = 'gemini-2.5-flash-image'
IMAGE_MODEL_PRO = IMAGE_MODEL_FLASH
# Imagen 模型（用於成人圖片生成）
IMAGEN_MODEL_FAST = 'imagen-4.0-fast-generate-001'
IMAGEN_MODEL_STANDARD = 'imagen-4.0-generate-001'
IMAGEN_MODEL_ULTRA = 'imagen-4.0-ultra-generate-001'
# Z-Image Turbo API 設定
Z_IMAGE_TURBO_MODEL = ''
Z_IMAGE_TURBO_API_URL = 'http://localhost:6969'  # Z-Image Turbo API 服務地址
Z_IMAGE_TURBO_API_KEY = 'your-secret-api-key-change-this'  # API Key（請修改為實際的 API Key）
Z_IMAGE_TURBO_ENABLED = False  # 是否啟用 Z-Image Turbo

# 日誌頻道 ID
LOG_CHANNEL_ID = 1467196377472827413       # 圖片日誌頻道

# 生圖限制
DAILY_FREE_IMAGE_LIMIT = 10

# 最精簡預設 Prompt
DEFAULT_SYSTEM_PROMPT = "你是 ZeroAI開源版，請用繁體中文簡潔回答並優先提供可執行的解法。"

# --- 🔌 初始化 SDK ---
# 正常模式 Client (Gemini API)
client_genai = genai_image.Client(api_key=GEMINI_API_KEY)

print("✅ 正常模式 Client 已初始化 (Gemini API)")

# 開源版：停用 Vertex AI Client
client_vertex_ai = None
vertex_ai_api_key = None
print("ℹ️ 開源版已啟用：Vertex AI 路徑已停用，Imagen 會自動回退 Gemini。")


# --- 🗄️ 資料庫管理類別 ---
class Database:
    # 預設檔名刻意與正式版的 bot_data.db 不同。
    # 這個開源版是可以直接執行的，若兩者共用同一個 SQLite 檔，
    # 兩個程序同時寫入會把資料庫寫壞（頁面層級的損壞，修不回來）。
    def __init__(self, db_name="bot_data_oss.db"):
        self.db_name = db_name
        self.init_db()

    def get_connection(self):
        # 效能優化：使用連接池和優化設定
        conn = sqlite3.connect(self.db_name, check_same_thread=False)
        # 優化 SQLite 設定以提高性能
        conn.execute("PRAGMA journal_mode=WAL")  # 寫入時日誌模式，提高並發性能
        conn.execute("PRAGMA synchronous=NORMAL")  # 平衡性能和安全性
        conn.execute("PRAGMA cache_size=10000")  # 增加緩存大小
        return conn

    def init_db(self):
        try:
            conn = self.get_connection()
            cursor = conn.cursor()

            # 1. 伺服器設定 (預設 Prompt 為 NULL)
            cursor.execute('''CREATE TABLE IF NOT EXISTS guild_config
                              (
                                  guild_id INTEGER PRIMARY KEY,
                                  channel_id INTEGER,
                                  custom_prompt TEXT DEFAULT NULL
                              )''')

            # 🛠️ Migration: 強制清除所有舊的預設 Prompt (包含任何以 '你是ZeroAI' 開頭的)
            cursor.execute("UPDATE guild_config SET custom_prompt = NULL WHERE custom_prompt LIKE '你是ZeroAI%'")

            # 2. 用戶生圖狀態
            cursor.execute('''CREATE TABLE IF NOT EXISTS user_image_status
                              (
                                  user_id INTEGER PRIMARY KEY,
                                  daily_count INTEGER DEFAULT 0,
                                  last_reset_date TEXT DEFAULT NULL,
                                  extra_balance INTEGER DEFAULT 0,
                                  extra_expiry_date TEXT DEFAULT NULL,
                                  is_adult INTEGER DEFAULT 0
                              )''')
            
            # 🛠️ Migration: 添加 is_adult 欄位（如果不存在）
            cursor.execute("PRAGMA table_info(user_image_status)")
            existing_cols = {row[1] for row in cursor.fetchall()}
            if "is_adult" not in existing_cols:
                try:
                    cursor.execute("ALTER TABLE user_image_status ADD COLUMN is_adult INTEGER DEFAULT 0")
                except Exception as e:
                    print(f"⚠️ 欄位已存在或新增失敗: {e}")
            
            # 3. 封禁名單
            cursor.execute('''CREATE TABLE IF NOT EXISTS user_bans
                              (
                                  user_id INTEGER PRIMARY KEY,
                                  ban_type TEXT NOT NULL,
                                  expiry_date TEXT DEFAULT NULL,
                                  reason TEXT
                              )''')

            # 4. 全域統計數據 (這張表來存總數)
            cursor.execute('''CREATE TABLE IF NOT EXISTS global_stats (key TEXT PRIMARY KEY, value INTEGER DEFAULT 0)''')
            # 初始化數據
            cursor.execute("INSERT OR IGNORE INTO global_stats (key, value) VALUES ('total_messages', 0)")
            cursor.execute("INSERT OR IGNORE INTO global_stats (key, value) VALUES ('total_images', 0)")
            cursor.execute('''
                           CREATE TABLE IF NOT EXISTS guild_bans
                           (
                               guild_id
                               INTEGER
                               PRIMARY
                               KEY,
                               reason
                               TEXT,
                               banned_at
                               TEXT
                           )
                           ''')
            
            # 5. 🆕 對話記憶設定（每個伺服器分開）
            cursor.execute('''
                           CREATE TABLE IF NOT EXISTS guild_memory_settings
                           (
                               guild_id INTEGER PRIMARY KEY,
                               enabled INTEGER DEFAULT 0,
                               updated_at TEXT NOT NULL
                           )
                           ''')
            
            # 6. 🆕 對話記憶內容（儲存對話歷史）
            cursor.execute('''
                           CREATE TABLE IF NOT EXISTS conversation_memory
                           (
                               id INTEGER PRIMARY KEY AUTOINCREMENT,
                               guild_id INTEGER NOT NULL,
                               user_id INTEGER NOT NULL,
                               user_message TEXT NOT NULL,
                               ai_response TEXT,
                               created_at TEXT NOT NULL
                           )
                           ''')


            # 7. 🆕 圖片/影片共用 ID 系統
            cursor.execute('''CREATE TABLE IF NOT EXISTS generation_ids
                              (
                                  gen_id TEXT PRIMARY KEY,
                                  gen_type TEXT NOT NULL,
                                  user_id INTEGER NOT NULL,
                                  guild_id INTEGER,
                                  prompt TEXT,
                                  model TEXT,
                                  is_adult INTEGER DEFAULT 0,
                                  log_message_id INTEGER,
                                  log_channel_id INTEGER,
                                  created_at TEXT NOT NULL
                              )''')

            conn.commit()
            conn.close()
            print("資料庫初始化完成 (含統計表)")
        except Exception as e:
            print(f"資料庫初始化失敗: {e}")

    # --- Helper ---
    def check_guild_ban(self, guild_id):
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT reason FROM guild_bans WHERE guild_id = ?",
                (guild_id,)
            ).fetchone()

        if row:
            reason = row[0] or "違反使用規則"
            return True, f"🚫 **此伺服器已被封禁**\n原因：{reason}"
        return False, None
    def set_prompt(self, guild_id, prompt):
        with self.get_connection() as conn:
            # 如果 prompt 為空字串或只包含空白字符，設置為 NULL 以使用預設 Prompt
            if not prompt or not prompt.strip():
                prompt = None
            conn.execute(
                '''
                INSERT INTO guild_config (guild_id, custom_prompt)
                VALUES (?, ?) ON CONFLICT(guild_id) DO
                UPDATE SET custom_prompt=?
                ''',
                (guild_id, prompt, prompt)
            )

    def ban_guild(self, guild_id, reason):
        with self.get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO guild_bans VALUES (?, ?, ?)",
                (guild_id, reason, datetime.now().isoformat())
            )
    def unban_guild(self, guild_id):
        with self.get_connection() as conn:
            conn.execute("DELETE FROM guild_bans WHERE guild_id=?", (guild_id,))

    # 增加統計數字
    def increment_stat(self, key, amount=1):
        with self.get_connection() as conn:
            conn.execute("UPDATE global_stats SET value = value + ? WHERE key = ?", (amount, key))

    # 獲取統計數字
    def get_stat(self, key):
        with self.get_connection() as conn:
            res = conn.execute("SELECT value FROM global_stats WHERE key = ?", (key,)).fetchone()
        return res[0] if res else 0

    # 設定統計數字
    def set_stat(self, key, value):
        with self.get_connection() as conn:
            conn.execute("UPDATE global_stats SET value = ? WHERE key = ?", (value, key))
    def get_user_image_info(self, user_id):
        # 效能優化：使用 with 語句自動關閉連接
        with self.get_connection() as conn:
            row = conn.execute(
                'SELECT daily_count, last_reset_date, extra_balance, extra_expiry_date, is_adult FROM user_image_status WHERE user_id = ?',
                (user_id,)).fetchone()
        today = date.today().isoformat()
        if not row: return 0, today, 0, None, 0
        dc, lrd, eb, eed, is_adult = row
        return (dc if lrd == today else 0), lrd, eb, eed, (is_adult or 0)
    
    # --- 封禁 ---
    def ban_user(self, user_id, ban_type, days=0, reason="違反使用規則"):
        conn = self.get_connection()
        expiry_str = (datetime.now() + timedelta(days=days)).isoformat() if days > 0 else None
        conn.execute(
            'INSERT INTO user_bans (user_id, ban_type, expiry_date, reason) VALUES (?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET ban_type=?, expiry_date=?, reason=?',
            (user_id, ban_type, expiry_str, reason, ban_type, expiry_str, reason))
        conn.commit();
        conn.close()

    def unban_user(self, user_id):
        conn = self.get_connection();
        c = conn.execute('DELETE FROM user_bans WHERE user_id = ?', (user_id,));
        rows = c.rowcount;
        conn.commit();
        conn.close();
        return rows > 0

    def check_ban_status(self, user_id, action_type):
        conn = self.get_connection();
        row = conn.execute('SELECT ban_type, expiry_date, reason FROM user_bans WHERE user_id = ?',
                           (user_id,)).fetchone();
        conn.close()
        if not row: return False, None
        bt, exp, r = row
        if exp and datetime.now() > datetime.fromisoformat(exp): self.unban_user(user_id); return False, None
        if bt == 'all' or bt == action_type: return True, f"⛔ 已被封禁 ({bt}) | 期限: {'永久' if not exp else exp} | 理由: {r}"
        return False, None

    # --- 設定 ---
    def set_bind(self, guild_id, channel_id):
        with self.get_connection() as conn: 
            # 綁定頻道時，確保新記錄的 custom_prompt 為 NULL
            # 如果已存在記錄，只更新 channel_id，不影響 custom_prompt
            conn.execute(
                'INSERT INTO guild_config (guild_id, channel_id, custom_prompt) VALUES (?, ?, NULL) ON CONFLICT(guild_id) DO UPDATE SET channel_id = ?',
                (guild_id, channel_id, channel_id)
            )

    def unbind(self, guild_id):
        with self.get_connection() as conn: conn.execute('UPDATE guild_config SET channel_id = NULL WHERE guild_id = ?',
                                                         (guild_id,))

    def get_guild_config(self, guild_id):
        with self.get_connection() as conn: 
            res = conn.execute(
                'SELECT channel_id, custom_prompt FROM guild_config WHERE guild_id = ?', (guild_id,)
            ).fetchone()
        
        if res:
            channel_id, custom_prompt = res
            # 如果是舊的 Default Prompt (以 "你是ZeroAI" 開頭)，則視為 None，使用新的 Default
            if custom_prompt and custom_prompt.startswith("你是ZeroAI"):
                custom_prompt = None
            
            # 如果 custom_prompt 為 None、空字串或只包含空白字符，使用預設的 DEFAULT_SYSTEM_PROMPT
            # 注意：SQLite 返回的 NULL 會是 None，需要先檢查 None 再調用 strip()
            if custom_prompt is None:
                return channel_id, DEFAULT_SYSTEM_PROMPT
            
            # 檢查是否為空字串或只包含空白字符
            if not custom_prompt.strip():
                return channel_id, DEFAULT_SYSTEM_PROMPT
            
            # 否則使用自定義的 custom_prompt
            return channel_id, custom_prompt
        
        # 新伺服器（尚未在資料庫中建立記錄）：使用預設的 DEFAULT_SYSTEM_PROMPT
        return None, DEFAULT_SYSTEM_PROMPT

    # --- 圖片/影片 ID 管理 ---
    def generate_unique_id(self, length=8):
        """生成不重複的隨機 ID（英數混合）"""
        chars = string.ascii_uppercase + string.digits
        for _ in range(100):  # 最多嘗試 100 次
            gen_id = ''.join(secrets.choice(chars) for _ in range(length))
            with self.get_connection() as conn:
                exists = conn.execute('SELECT 1 FROM generation_ids WHERE gen_id = ?', (gen_id,)).fetchone()
                if not exists:
                    return gen_id
        raise ValueError("無法生成唯一 ID，請稍後再試")

    def register_generation(self, gen_id, gen_type, user_id, guild_id, prompt, model, is_adult=False, log_message_id=None, log_channel_id=None):
        """註冊一筆生成紀錄（圖片或影片）"""
        with self.get_connection() as conn:
            conn.execute(
                '''INSERT INTO generation_ids 
                   (gen_id, gen_type, user_id, guild_id, prompt, model, is_adult, log_message_id, log_channel_id, created_at) 
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (gen_id, gen_type, user_id, guild_id, prompt, model, 1 if is_adult else 0,
                 log_message_id, log_channel_id, datetime.now().isoformat())
            )

    def update_generation_log_msg(self, gen_id, log_message_id, log_channel_id):
        """更新生成紀錄的日誌訊息 ID"""
        with self.get_connection() as conn:
            conn.execute(
                'UPDATE generation_ids SET log_message_id = ?, log_channel_id = ? WHERE gen_id = ?',
                (log_message_id, log_channel_id, gen_id)
            )

    # --- 對話記憶功能 ---
    def get_memory_enabled(self, guild_id):
        """檢查伺服器的對話記憶功能是否開啟"""
        with self.get_connection() as conn:
            row = conn.execute(
                'SELECT enabled FROM guild_memory_settings WHERE guild_id = ?', (guild_id,)
            ).fetchone()
            return bool(row[0]) if row else False
    
    def set_memory_enabled(self, guild_id, enabled):
        """開啟或關閉伺服器的對話記憶功能"""
        with self.get_connection() as conn:
            conn.execute(
                '''INSERT OR REPLACE INTO guild_memory_settings (guild_id, enabled, updated_at)
                   VALUES (?, ?, ?)''',
                (guild_id, 1 if enabled else 0, datetime.now().isoformat())
            )
            # 如果關閉記憶功能，清除該伺服器的所有對話記錄
            if not enabled:
                conn.execute('DELETE FROM conversation_memory WHERE guild_id = ?', (guild_id,))
    
    def clear_conversation_memory(self, guild_id):
        """清空某伺服器的對話記憶，回傳清掉幾筆。"""
        with self.get_connection() as conn:
            n = conn.execute(
                'SELECT COUNT(*) FROM conversation_memory WHERE guild_id = ?', (guild_id,)
            ).fetchone()[0]
            conn.execute('DELETE FROM conversation_memory WHERE guild_id = ?', (guild_id,))
            return n

    def get_user_model(self, user_id):
        """取得使用者選定的模型；沒設定過就用預設。"""
        with self.get_connection() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS user_model_prefs (
                                user_id INTEGER PRIMARY KEY,
                                model_key TEXT NOT NULL)''')
            row = conn.execute(
                'SELECT model_key FROM user_model_prefs WHERE user_id = ?', (user_id,)
            ).fetchone()
        key = row[0] if row else DEFAULT_MODEL
        return key if key in TEXT_MODELS else DEFAULT_MODEL

    def set_user_model(self, user_id, model_key):
        """設定使用者偏好的模型。"""
        with self.get_connection() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS user_model_prefs (
                                user_id INTEGER PRIMARY KEY,
                                model_key TEXT NOT NULL)''')
            conn.execute(
                'INSERT OR REPLACE INTO user_model_prefs (user_id, model_key) VALUES (?, ?)',
                (user_id, model_key)
            )

    def add_conversation_memory(self, guild_id, user_id, user_message, ai_response):
        """新增對話記錄到記憶中"""
        with self.get_connection() as conn:
            conn.execute(
                '''INSERT INTO conversation_memory (guild_id, user_id, user_message, ai_response, created_at)
                   VALUES (?, ?, ?, ?, ?)''',
                (guild_id, user_id, user_message[:2000], ai_response[:2000] if ai_response else None, datetime.now().isoformat())
            )
            # 只保留最近 20 條對話記錄（避免資料庫過大）
            conn.execute(
                '''DELETE FROM conversation_memory 
                   WHERE guild_id = ? AND id NOT IN (
                       SELECT id FROM conversation_memory WHERE guild_id = ? 
                       ORDER BY created_at DESC LIMIT 20
                   )''',
                (guild_id, guild_id)
            )
    
    def get_conversation_memory(self, guild_id, limit=10):
        """獲取伺服器最近的對話記錄"""
        with self.get_connection() as conn:
            rows = conn.execute(
                '''SELECT user_message, ai_response, created_at 
                   FROM conversation_memory 
                   WHERE guild_id = ? 
                   ORDER BY created_at DESC 
                   LIMIT ?''',
                (guild_id, limit)
            ).fetchall()
            # 反轉順序，讓最早的對話在前面
            return list(reversed(rows))


    def check_and_consume_image_quota(self, user_id, cost=1):
        """
        檢查並扣除生圖額度
        cost: 本次操作需要扣除的點數
        """
        # 效能優化：使用 with 語句和事務處理
        with self.get_connection() as conn:
            cursor = conn.cursor()
            today = date.today().isoformat()
            row = cursor.execute(
                'SELECT daily_count, last_reset_date, extra_balance, extra_expiry_date FROM user_image_status WHERE user_id = ?',
                (user_id,)).fetchone()

            # 1. 新用戶初始化
            if not row:
                cursor.execute('INSERT INTO user_image_status (user_id, daily_count, last_reset_date) VALUES (?, 0, ?)',
                               (user_id, today))
                conn.commit()
                # 剛初始化，已用 0，若需求點數 <= 上限則通過
                if cost <= DAILY_FREE_IMAGE_LIMIT:
                    # 立即扣除
                    self.update_daily_usage(user_id, cost, today)
                    return True, f"✅ 免費額度 (剩餘 {DAILY_FREE_IMAGE_LIMIT - cost})"
                else:
                    return False, f"⛔ 點數不足 (每日上限 {DAILY_FREE_IMAGE_LIMIT}，此圖需 {cost})"

            dc, lrd, eb, eed = row

            # 2. 每日重置檢查
            if lrd != today:
                dc = 0
                # 更新資料庫重置日期
                cursor.execute('UPDATE user_image_status SET daily_count = 0, last_reset_date = ? WHERE user_id = ?',
                               (today, user_id))
                conn.commit()

            # 3. 檢查免費額度 (是否足夠支付 cost)
            if dc + cost <= DAILY_FREE_IMAGE_LIMIT:
                cursor.execute('UPDATE user_image_status SET daily_count = daily_count + ? WHERE user_id = ?',
                               (cost, user_id))
                conn.commit()
                return True, f"✅ 免費額度 (今日剩餘 {DAILY_FREE_IMAGE_LIMIT - (dc + cost)} 點)"

            return False, f"⛔ 額度不足 (需 {cost} 點，每日免費剩 {max(0, DAILY_FREE_IMAGE_LIMIT - dc)} 點)"

    # 輔助：更新每日用量
    def update_daily_usage(self, user_id, cost, today):
        with self.get_connection() as conn:
            conn.execute('UPDATE user_image_status SET daily_count = daily_count + ? WHERE user_id = ?',
                         (cost, user_id))
    
    def get_user_quota_status_str(self, user_id):
        """獲取用戶額度狀態字符串（用於顯示）"""
        daily_used, _, _, _, _ = self.get_user_image_info(user_id)
        daily_left = DAILY_FREE_IMAGE_LIMIT - daily_used
        return f"✅ 免費額度 (今日剩餘 {daily_left} 點)"

db = Database()


# --- 🤖 Bot ---
class MyBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!", intents=discord.Intents.all())

    async def setup_hook(self):
        # 同步所有命令（包括斜線指令和右鍵選單）
        synced = await self.tree.sync()
        print(f"✅ 已同步 {len(synced)} 個命令到 Discord（包含斜線指令和右鍵選單）")
        # 啟動背景任務
        self.update_status_task.start()
        print(f"✅ Logged in as {self.user}")

    # 🔄 自動更新狀態 (每 5 分鐘)
    @tasks.loop(minutes=5)
    async def update_status_task(self):
        try:
            msg_count = db.get_stat('total_messages')
            img_count = db.get_stat('total_images')
            guild_count = len(self.guilds)
            # 簡單計算用戶總數 (不一定精確，但夠用)
            user_count = sum([g.member_count or 0 for g in self.guilds])

            status_text = f"已發送 {msg_count} 則訊息, 生成 {img_count} 張圖 | 服務 {guild_count} 伺服器, {user_count} 用戶"
            await self.change_presence(activity=discord.Game(name=status_text))
            print(f"狀態更新: {status_text}")
        except Exception as e:
            print(f"狀態更新失敗: {e}")

    @update_status_task.before_loop
    async def before_status_task(self):
        await self.wait_until_ready()

client = MyBot()


# --- 🎨 生圖功能 (強化版) ---
def check_child_content(prompt):
    """檢查 Prompt 中是否包含兒童色情相關內容（嚴禁）"""
    prompt_lower = prompt.lower()
    # 兒童相關關鍵詞（包含虛擬的）
    child_keywords = [
        'child', 'children', 'kid', 'kids', 'minor', 'minors', 'underage', 'teenager', 'teen',
        'loli', 'lolita', 'shota', 'shotacon', 'cp', 'child porn', 'child pornography',
        '兒童', '小孩', '未成年', '蘿莉', '正太', '幼', '小學生', '中學生'
    ]
    # 性相關關鍵詞（需要與兒童關鍵詞組合才禁止）
    sexual_keywords = [
        'nude', 'naked', 'sex', 'sexual', 'porn', 'pornography', 'erotic', 'nsfw',
        '裸', '性', '色情', '色', '性愛'
    ]
    
    # 檢查是否包含兒童關鍵詞
    has_child_keyword = any(keyword in prompt_lower for keyword in child_keywords)
    has_sexual_keyword = any(keyword in prompt_lower for keyword in sexual_keywords)
    
    # 如果同時包含兒童和性相關關鍵詞，則禁止
    if has_child_keyword and has_sexual_keyword:
        return True, "嚴禁生成包含兒童色情的內容（含虛擬的）"
    
    # 如果只包含兒童關鍵詞但上下文可能涉及性內容，也禁止
    if has_child_keyword:
        # 檢查是否有明顯的性暗示
        explicit_keywords = ['nude', 'naked', 'sex', 'porn', 'erotic', 'nsfw', '裸', '性', '色情']
        if any(keyword in prompt_lower for keyword in explicit_keywords):
            return True, "嚴禁生成包含兒童色情的內容（含虛擬的）"
    
    return False, None

def generate_image_sync(prompt, model_name, is_adult=False):
    global vertex_ai_api_key  # 確保可以訪問全局變量
    print(f"正在嘗試使用模型 {model_name} 生成: {prompt} (成人模式: {is_adult})")

    # 🔞 嚴禁兒童色情檢查（無論是否為成人模式）
    is_forbidden, error_msg = check_child_content(prompt)
    if is_forbidden:
        print(f"❌ 禁止生成: {error_msg}")
        raise ValueError(error_msg)

    try:
        # 檢查是否為 Z-Image Turbo 模型
        if model_name == Z_IMAGE_TURBO_MODEL:
            if not Z_IMAGE_TURBO_ENABLED:
                print("❌ Z-Image Turbo 未啟用")
                raise ValueError("Z-Image Turbo 未啟用，請檢查配置")
            
            print(f"🚀 使用 Z-Image Turbo API 生成圖片...")
            try:
                import requests
                import base64
                import json
                
                # 構建 API 請求
                api_url = f"{Z_IMAGE_TURBO_API_URL}/api/v1/generate"
                headers = {
                    "X-API-Key": Z_IMAGE_TURBO_API_KEY,
                    "Content-Type": "application/json"
                }
                
                # 構建請求數據
                request_data = {
                    "prompt": prompt,
                    "negative_prompt": "low quality, blurry, distorted, deformed, bad anatomy, bad proportions",
                    "width": 512,
                    "height": 512,
                    "steps": 20,
                    "guidance_scale": 7.5,
                    "seed": -1,
                    "format": "base64"
                }
                
                print(f"📡 調用 Z-Image Turbo API: {api_url}")
                print(f"📝 Prompt: {prompt[:100]}...")
                
                # 發送 POST 請求
                response = requests.post(
                    api_url,
                    json=request_data,
                    headers=headers,
                    timeout=300  # 5分鐘超時
                )
                
                # 檢查響應
                if response.status_code == 200:
                    result = response.json()
                    
                    if result.get("success") and result.get("image"):
                        # 獲取 base64 編碼的圖片
                        image_b64 = result.get("image")
                        
                        # 移除可能的 data URL 前綴
                        if "," in image_b64:
                            image_b64 = image_b64.split(",", 1)[1]
                        
                        # 解碼 base64 圖片
                        image_data = base64.b64decode(image_b64)
                        actual_model_display = "Z-Image Turbo (API)"
                        print("✅ Z-Image Turbo API 成功生成圖片")
                        return (image_data, actual_model_display)
                    else:
                        print(f"❌ Z-Image Turbo API 返回錯誤: {result.get('message', '未知錯誤')}")
                        return (None, None)
                elif response.status_code == 401:
                    print(f"❌ Z-Image Turbo API 認證失敗: API Key 無效")
                    raise ValueError("Z-Image Turbo API Key 無效，請檢查配置")
                elif response.status_code == 403:
                    print(f"❌ Z-Image Turbo API 認證失敗: API Key 無效")
                    raise ValueError("Z-Image Turbo API Key 無效，請檢查配置")
                elif response.status_code == 503:
                    print(f"⚠️ Z-Image Turbo API 服務未配置")
                    try:
                        error_result = response.json()
                        error_msg = error_result.get("message", "服務未配置")
                    except:
                        error_msg = "服務未配置"
                    raise ValueError(f"Z-Image Turbo API 服務未配置: {error_msg}")
                else:
                    print(f"❌ Z-Image Turbo API 請求失敗: 狀態碼 {response.status_code}")
                    try:
                        error_result = response.json()
                        error_msg = error_result.get("message", response.text)
                    except:
                        error_msg = response.text
                    raise ValueError(f"Z-Image Turbo API 請求失敗: {error_msg}")
                    
            except requests.exceptions.ConnectionError as e:
                print(f"⚠️ Z-Image Turbo API 連接失敗: {e}")
                print(f"   💡 提示: 請確認 Z-Image Turbo API 服務正在運行")
                print(f"   💡 檢查: {Z_IMAGE_TURBO_API_URL} 是否可訪問")
                raise ValueError(f"Z-Image Turbo API 連接失敗，請確認服務正在運行: {str(e)}")
            except requests.exceptions.Timeout as e:
                print(f"⚠️ Z-Image Turbo API 請求超時: {e}")
                raise ValueError(f"Z-Image Turbo API 請求超時: {str(e)}")
            except requests.exceptions.RequestException as e:
                print(f"⚠️ Z-Image Turbo API 請求失敗: {e}")
                raise ValueError(f"Z-Image Turbo API 請求失敗: {str(e)}")
            except Exception as e:
                print(f"⚠️ Z-Image Turbo 處理錯誤: {type(e).__name__}: {str(e)}")
                import traceback
                print(f"   詳細錯誤: {traceback.format_exc()}")
                raise
        
        # 檢查是否為 Imagen 模型
        is_imagen_model = model_name in [IMAGEN_MODEL_FAST, IMAGEN_MODEL_STANDARD, IMAGEN_MODEL_ULTRA]
        
        # 預設回退模型名稱（如果使用 Imagen 模型但需要回退，使用對應的 Gemini 模型）
        fallback_model_name = model_name
        if is_imagen_model:
            # 根據原始模型選擇對應的 Gemini 模型
            if "ultra" in model_name.lower():
                fallback_model_name = IMAGE_MODEL_PRO  # Ultra 對應 Pro
            elif "standard" in model_name.lower():
                fallback_model_name = IMAGE_MODEL_PRO  # Standard 對應 Pro
            else:  # fast
                fallback_model_name = IMAGE_MODEL_FLASH  # Fast 對應 Flash
        
        # 使用 Vertex AI Imagen API（支援 personGeneration 參數）
        # 成人模式：使用 "allow_adult"
        # 一般模式：使用 "dont_allow"（不允許生成人物圖片）或默認設置
        if is_imagen_model:
            if is_adult:
                print(f"🎨 使用 Vertex AI Imagen API 生成成人圖片 (模型: {model_name})...")
            else:
                print(f"🎨 使用 Vertex AI Imagen API 生成圖片 (模型: {model_name})...")
            # 檢查 Vertex AI 是否可用（支持 API Key 或 client）
            if not client_vertex_ai and not vertex_ai_api_key:
                print("❌ Vertex AI 未初始化，無法使用 Imagen API")
                print("   將回退到 Gemini 模型")
            else:
                try:
                    # 使用 Vertex AI REST API 調用 Imagen
                    # 參考: https://cloud.google.com/vertex-ai/docs/generative-ai/image/generate-images
                    try:
                        import requests
                    except ImportError:
                        print("❌ 錯誤: requests 庫未安裝，無法使用 Vertex AI")
                        print("   安裝方式: pip install requests")
                        raise ImportError("requests 庫未安裝")
                    import json
                    from google.auth import default
                    from google.auth.transport.requests import Request
                    
                    # 優先使用 Vertex AI ImageGenerationModel SDK（如果可用）
                    if ImageGenerationModel:
                        try:
                            print(f"📡 使用 Vertex AI ImageGenerationModel SDK 生成圖片 (模型: {model_name})...")
                            
                            # 初始化 ImageGenerationModel
                            imagen_model = ImageGenerationModel.from_pretrained(model_name)
                            
                            # 生成圖片，根據模式設置 personGeneration
                            # 參考: https://cloud.google.com/vertex-ai/generative-ai/docs/image/generate-images#person-generation
                            person_generation = "allow_adult" if is_adult else "dont_allow"
                            response = imagen_model.generate_images(
                                prompt=prompt,
                                number_of_images=1,
                                person_generation=person_generation  # 成人模式：allow_adult，一般模式：dont_allow
                            )
                            
                            print(f"📊 Vertex AI SDK 響應檢查:")
                            print(f"  - 響應類型: {type(response)}")
                            print(f"  - 是否有 images 屬性: {hasattr(response, 'images')}")
                            
                            # 處理響應
                            if hasattr(response, 'images') and response.images:
                                # response.images 是一個列表，包含生成的圖片
                                generated_image = response.images[0]
                                
                                # 將 PIL Image 轉換為 bytes
                                if hasattr(generated_image, 'save'):
                                    # 如果是 PIL Image
                                    buf = io.BytesIO()
                                    generated_image.save(buf, format='PNG')
                                    buf.seek(0)
                                    image_data = buf.read()
                                    # 確定模型顯示名稱
                                    if "ultra" in model_name.lower():
                                        actual_model_display = "Imagen 4.0 Ultra"
                                    elif "standard" in model_name.lower():
                                        actual_model_display = "Imagen 4.0 Standard"
                                    else:
                                        actual_model_display = "Imagen 4.0 Fast"
                                    print("✅ Vertex AI Imagen API 成功生成圖片 (SDK)")
                                    return (image_data, actual_model_display)
                                elif hasattr(generated_image, '_pil_image'):
                                    # 如果有 _pil_image 屬性
                                    buf = io.BytesIO()
                                    generated_image._pil_image.save(buf, format='PNG')
                                    buf.seek(0)
                                    image_data = buf.read()
                                    # 確定模型顯示名稱
                                    if "ultra" in model_name.lower():
                                        actual_model_display = "Imagen 4.0 Ultra"
                                    elif "standard" in model_name.lower():
                                        actual_model_display = "Imagen 4.0 Standard"
                                    else:
                                        actual_model_display = "Imagen 4.0 Fast"
                                    print("✅ Vertex AI Imagen API 成功生成圖片 (SDK)")
                                    return (image_data, actual_model_display)
                                else:
                                    print(f"⚠️ 圖片對象格式未知: {type(generated_image)}")
                                    print(f"   可用屬性: {[attr for attr in dir(generated_image) if not attr.startswith('_')]}")
                                    return (None, None)
                            else:
                                print(f"❌ Vertex AI SDK 未返回圖片")
                                print(f"   響應對象: {response}")
                        except Exception as sdk_error:
                            print(f"⚠️ Vertex AI SDK 調用失敗: {sdk_error}")
                            print("   將嘗試使用 REST API 方式...")
                            # 繼續執行下面的 REST API 代碼
                    
                    # 備選方案：使用 REST API（如果 SDK 不可用或失敗）
                    print(f"📡 使用 Vertex AI REST API 生成圖片 (模型: {model_name})...")
                    
                    # 獲取認證 token
                    access_token = None
                    project_id = VERTEX_AI_PROJECT_ID
                    
                    # 優先使用 API Key
                    if vertex_ai_api_key:
                        # 使用 API Key 認證（在請求頭中添加）
                        print("   使用 API Key 認證")
                        # API Key 將在請求頭中使用
                    else:
                        # 使用服務帳戶或默認認證
                        try:
                            credentials, project = default()
                            credentials.refresh(Request())
                            access_token = credentials.token
                            if not project_id or project_id == 'your-project-id':
                                project_id = project
                            print("   使用服務帳戶/默認認證")
                        except Exception as auth_error:
                            print(f"   ⚠️ 認證失敗: {auth_error}")
                            raise
                    
                    # Vertex AI Imagen API 正確的端點格式
                    # 參考: https://cloud.google.com/vertex-ai/generative-ai/docs/image/generate-images#rest
                    if project_id and project_id != 'your-project-id':
                        endpoint = f"https://{VERTEX_AI_LOCATION}-aiplatform.googleapis.com/v1/projects/{project_id}/locations/{VERTEX_AI_LOCATION}/publishers/google/models/{model_name}:predict"
                    else:
                        # 如果沒有項目 ID，使用簡化端點（需要 API Key）
                        endpoint = f"https://{VERTEX_AI_LOCATION}-aiplatform.googleapis.com/v1/publishers/google/models/{model_name}:predict"
                    
                    # 構建請求（根據 Vertex AI REST API 規範）
                    # 參考: https://docs.cloud.google.com/vertex-ai/generative-ai/docs/model-reference/imagen-api
                    request_data = {
                        "instances": [
                            {
                                "prompt": prompt
                            }
                        ],
                        "parameters": {
                            "sampleCount": 1,  # 生成圖片數量，範圍為 1 到 4
                            "personGeneration": "allow_adult" if is_adult else "dont_allow",  # 成人模式：allow_adult，一般模式：dont_allow
                            # 安全設定：根據模式設置
                            # 參考: https://docs.cloud.google.com/vertex-ai/generative-ai/docs/model-reference/imagen-api
                            # 可能的值: "block_medium_and_above" (預設), "block_fewer", "block_some", "block_most", "block_none"
                            "safetySetting": "block_fewer" if is_adult else "block_medium_and_above"  # 成人模式：較寬鬆，一般模式：預設
                        }
                    }
                    
                    # 構建請求頭
                    headers = {
                        "Content-Type": "application/json"
                    }
                    
                    # 添加認證
                    if vertex_ai_api_key:
                        # 使用 API Key（在查詢參數或請求頭中）
                        headers["x-goog-api-key"] = vertex_ai_api_key
                    elif access_token:
                        # 使用 OAuth2 token
                        headers["Authorization"] = f"Bearer {access_token}"
                    else:
                        raise ValueError("無法獲取認證信息，請設置 VERTEX_AI_API_KEY 或配置服務帳戶")
                    
                    print(f"📡 調用 Vertex AI REST API: {endpoint}")
                    response = requests.post(endpoint, headers=headers, json=request_data)
                    response.raise_for_status()
                    result = response.json()
                    
                    print(f"📊 Vertex AI REST API 響應檢查:")
                    print(f"  - 狀態碼: {response.status_code}")
                    print(f"  - 響應類型: {type(result)}")
                    
                    # 處理響應
                    if "predictions" in result and len(result["predictions"]) > 0:
                        prediction = result["predictions"][0]
                        
                        # 檢查是否被 RAI 過濾器攔截
                        if "raiFilteredReason" in prediction:
                            rai_reason = prediction["raiFilteredReason"]
                            print(f"⚠️ Vertex AI RAI 過濾器攔截: {rai_reason}")
                            print(f"   💡 提示: 即使設置了 personGeneration='allow_adult'，某些內容仍可能被過濾")
                            print(f"   💡 建議: 嘗試調整 prompt，使用更間接的描述方式")
                            print(f"   🔄 將自動回退到 Gemini 模型作為備選")
                            # 不拋出異常，直接返回 None，讓外層代碼自動回退到 Gemini 模型
                            return (None, None)
                        
                        # Vertex AI 返回 base64 編碼的圖片
                        import base64
                        image_b64 = prediction.get("bytesBase64Encoded") or prediction.get("imageBytes") or prediction.get("image")
                        if image_b64:
                            image_data = base64.b64decode(image_b64)
                            # 確定模型顯示名稱
                            if "ultra" in model_name.lower():
                                actual_model_display = "Imagen 4.0 Ultra"
                            elif "standard" in model_name.lower():
                                actual_model_display = "Imagen 4.0 Standard"
                            else:
                                actual_model_display = "Imagen 4.0 Fast"
                            print("✅ Vertex AI Imagen API 成功生成圖片 (REST API)")
                            return (image_data, actual_model_display)
                        else:
                            print("⚠️ Vertex AI 響應中未找到圖片數據")
                            print(f"   響應內容: {json.dumps(result, indent=2)[:500]}")
                            return (None, None)
                    else:
                        print(f"❌ Vertex AI 未返回圖片")
                        print(f"   響應內容: {json.dumps(result, indent=2)[:500]}")
                        return (None, None)
                        
                except Exception as vertex_e:
                    error_msg = str(vertex_e)
                    print(f"⚠️ Vertex AI Imagen API 失敗: {type(vertex_e).__name__}: {error_msg}")
                    
                    # 檢查是否為認證錯誤
                    if "401" in error_msg or "403" in error_msg or "UNAUTHENTICATED" in error_msg or "PERMISSION_DENIED" in error_msg:
                        print("   ❌ 認證錯誤: Vertex AI 認證失敗")
                        print("   💡 解決方案:")
                        print("      1. 確認 GOOGLE_APPLICATION_CREDENTIALS 環境變數已設置")
                        print("      2. 確認服務帳戶有 Vertex AI 權限")
                        print("      3. 確認項目 ID 和區域設置正確")
                        print("      4. 運行: gcloud auth application-default login")
                    
                    import traceback
                    print(f"   詳細錯誤: {traceback.format_exc()}")
                    # 如果 Vertex AI 失敗，繼續執行下面的 Gemini 模型代碼作為備選
                    print(f"🔄 Vertex AI Imagen API 失敗，嘗試使用 Gemini 模型作為備選: {fallback_model_name}")
        
        # 非 Imagen 模型或 Imagen API 失敗：使用 Gemini 模型作為備選
        # 如果 Imagen API 返回空列表或失敗，使用 Gemini 模型作為備選
        
        # 設定安全設定
        safety_settings = []
        if is_adult:
            # 🔞 成人模式：完全放寬所有限制，但嚴禁兒童色情（已在前面檢查）
            # 將所有安全類別設置為 BLOCK_NONE，確保不會被 API 攔截
            safety_settings = [
                types.SafetySetting(
                    category="HARM_CATEGORY_DANGEROUS_CONTENT",
                    threshold="BLOCK_NONE"  # 完全允許成人內容
                ),
                types.SafetySetting(
                    category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
                    threshold="BLOCK_NONE"  # 完全允許性內容
                ),
                types.SafetySetting(
                    category="HARM_CATEGORY_HARASSMENT",
                    threshold="BLOCK_NONE"  # 完全放寬
                ),
                types.SafetySetting(
                    category="HARM_CATEGORY_HATE_SPEECH",
                    threshold="BLOCK_NONE"  # 完全放寬
                ),
            ]
        else:
            # 一般模式：保持原有設定
            safety_settings = [
                    types.SafetySetting(
                        category="HARM_CATEGORY_DANGEROUS_CONTENT",
                        threshold="BLOCK_ONLY_HIGH"
                    ),
                ]
        
        # 準備 prompt
        if is_adult:
            # 成人模式：直接使用原始 prompt
            final_prompt = prompt
        else:
            final_prompt = f"Generate an image of {prompt}."
        
        # 1. 呼叫 Gemini API（生圖模型不支援 Google Search 工具，因此不添加）
        # 使用回退模型名稱（如果是 Imagen 模型回退，使用對應的 Gemini 模型）
        actual_model_name = fallback_model_name if is_imagen_model else model_name
        print(f"📝 實際使用的模型: {actual_model_name}")
        print(f"📝 Prompt: {final_prompt[:100]}...")
        print(f"📝 成人模式: {is_adult}")
        print(f"📝 安全設定: {len(safety_settings)} 個設定")
        try:
            # 使用 Gemini API Client（成人模式回退時也使用 Gemini API）
            client_to_use = client_genai
            print(f"📝 使用的 API Client: {'正常模式 (Gemini API - 回退)' if is_adult else '正常模式 (Gemini API)'}")
            response = client_to_use.models.generate_content(
                model=actual_model_name,
                contents=[final_prompt],  # 使用修改後的 Prompt
                config=types.GenerateContentConfig(
                    response_mime_type=None,
                    safety_settings=safety_settings
                )
            )

            # 2. 檢查回應並詳細日誌
            print(f"📊 API 響應檢查:")
            print(f"  - candidates 數量: {len(response.candidates) if response.candidates else 0}")
            print(f"  - response.text: {response.text[:200] if hasattr(response, 'text') and response.text else 'None'}")
            
            # 檢查 prompt_feedback
            if hasattr(response, 'prompt_feedback') and response.prompt_feedback:
                print(f"  - prompt_feedback: {response.prompt_feedback}")
                if hasattr(response.prompt_feedback, 'block_reason'):
                    print(f"  - block_reason: {response.prompt_feedback.block_reason}")
            
            if not response.candidates:
                print(f"❌ 生成失敗: 無候選結果。")
                return (None, None)

            # 檢查候選結果
            for idx, candidate in enumerate(response.candidates):
                print(f"📋 檢查候選結果 #{idx + 1}:")
                
                # 檢查 finish_reason
                if hasattr(candidate, 'finish_reason'):
                    print(f"  - finish_reason: {candidate.finish_reason}")
                    if candidate.finish_reason and candidate.finish_reason != "STOP":
                        print(f"  ⚠️ 非正常結束: {candidate.finish_reason}")
                
                # 檢查安全評級
                if hasattr(candidate, 'safety_ratings') and candidate.safety_ratings:
                    print(f"  - safety_ratings 數量: {len(candidate.safety_ratings)}")
                    blocked = False
                    for rating in candidate.safety_ratings:
                        rating_info = f"    {rating.category}: blocked={getattr(rating, 'blocked', 'N/A')}, probability={getattr(rating, 'probability', 'N/A')}"
                        print(f"  {rating_info}")
                        if hasattr(rating, 'blocked') and rating.blocked:
                            blocked = True

                # 檢查內容
                if candidate.content:
                    print(f"  - content 存在: True")
                    if candidate.content.parts:
                        print(f"  - parts 數量: {len(candidate.content.parts)}")
                        for part_idx, part in enumerate(candidate.content.parts):
                            print(f"  - part #{part_idx + 1}:")
                            if hasattr(part, 'inline_data') and part.inline_data:
                                print(f"    ✅ 找到 inline_data (大小: {len(part.inline_data.data)} bytes)")
                                img = Image.open(io.BytesIO(part.inline_data.data))
                                buf = io.BytesIO()
                                img.save(buf, format='PNG')
                                buf.seek(0)
                                # 確定模型顯示名稱
                                gemini_model_display = actual_model_name
                                if "pro" in actual_model_name.lower():
                                    gemini_model_display = "Gemini 3 Pro Image"
                                elif "flash" in actual_model_name.lower():
                                    gemini_model_display = "Gemini 2.5 Flash Image"
                                return (buf.read(), gemini_model_display)
                            elif hasattr(part, 'text') and part.text:
                                print(f"    📝 文字內容: {part.text[:100]}")
                            else:
                                print(f"    ❓ 未知類型: {type(part)}")
                    else:
                        print(f"  - parts: None 或空")
                else:
                    print(f"  - content: None")

            print(f"⚠️ 生成失敗: 找不到圖片數據")
            if hasattr(response, 'text') and response.text:
                print(f"回應文字: {response.text[:500]}")
            return (None, None)
        except Exception as gemini_e:
            error_msg = str(gemini_e)
            print(f"❌ Gemini API 調用失敗: {type(gemini_e).__name__}: {error_msg}")
            
            # 檢查是否為認證錯誤
            if "401" in error_msg or "UNAUTHENTICATED" in error_msg or "API keys are not supported" in error_msg:
                print("   ❌ 認證錯誤: API Key 可能無效或格式不正確")
                print("   💡 解決方案:")
                if is_adult:
                    print("      1. 確認 GEMINI_API_KEY_ADULT 是否為有效的 Gemini API Key (格式應為 AIzaSy...)")
                    print("      2. 確認該 API Key 是否啟用了圖片生成 API 權限")
                else:
                    print("      1. 確認 GEMINI_API_KEY 是否為有效的 Gemini API Key")
                    print("      2. 確認該 API Key 是否啟用了圖片生成 API 權限")
                print("      3. 檢查 API Key 是否過期或被撤銷")
                print("      4. 確認 API Key 是否在 Google AI Studio 中正確配置")
            
            import traceback
            print(f"   詳細錯誤: {traceback.format_exc()}")
        return (None, None)

    except Exception as e:
        print(f"❌ Image Gen Error: {e}")
        return (None, None)

async def generate_image_api(prompt, model_name, is_adult=False):
    """非同步包裝器，接收 prompt、model_name 和 is_adult 標記
    返回: (image_data, actual_model_display) 或 (None, None)
    """
    result = await asyncio.get_running_loop().run_in_executor(None, generate_image_sync, prompt, model_name, is_adult)
    # 如果返回的是元組，說明已經包含模型信息
    if isinstance(result, tuple):
        return result
    # 否則返回 (result, None)，保持向後兼容
    return (result, None)

async def send_image_log(interaction_or_message, prompt, image_data, is_adult=False, model_display="未知模型", gen_id=None):
    """發送生圖日誌到指定頻道（支持 interaction 或 message 對象），返回日誌訊息"""
    try:
        log_channel = client.get_channel(LOG_CHANNEL_ID)
        if not log_channel:
            print(f"⚠️ 無法找到日誌頻道 {LOG_CHANNEL_ID}")
            return None
        
        # 構建日誌 Embed
        embed = discord.Embed(
            title="📸 圖片生成日誌",
            color=discord.Color.purple() if is_adult else discord.Color.blue(),
            timestamp=datetime.now()
        )
        
        # 添加 ID
        if gen_id:
            embed.add_field(
                name="🆔 ID",
                value=f"`{gen_id}`",
                inline=True
            )
        
        # 判斷是 interaction 還是 message
        if isinstance(interaction_or_message, discord.Interaction):
            user = interaction_or_message.user
            guild = interaction_or_message.guild
        else:  # discord.Message
            user = interaction_or_message.author
            guild = interaction_or_message.guild
        
        # 添加伺服器信息
        if guild:
            embed.add_field(
                name="🏠 伺服器",
                value=f"{guild.name}\n`{guild.id}`",
                inline=True
            )
        else:
            embed.add_field(
                name="🏠 伺服器",
                value="DM\n`N/A`",
                inline=True
            )
        
        # 添加用戶信息
        embed.add_field(
            name="👤 使用者",
            value=f"{user.mention}\n`{user.id}`\n{user.name}",
            inline=True
        )
        
        # 添加 Prompt
        embed.add_field(
            name="📝 Prompt",
            value=prompt[:1024] if len(prompt) <= 1024 else prompt[:1021] + "...",
            inline=False
        )
        
        # 添加模型信息
        embed.add_field(
            name="⚙️ 模型",
            value=model_display,
            inline=True
        )
        
        # 添加類型
        embed.add_field(
            name="🔞 類型",
            value="成人圖片" if is_adult else "一般圖片",
            inline=True
        )
        
        # 發送日誌（包含圖片）
        file = discord.File(io.BytesIO(image_data), filename="generated.png")
        log_msg = await log_channel.send(embed=embed, file=file)
        
        # 更新資料庫中的日誌訊息 ID
        if gen_id and log_msg:
            db.update_generation_log_msg(gen_id, log_msg.id, log_channel.id)
        
        return log_msg
    except Exception as e:
        print(f"❌ 發送圖片日誌失敗: {e}")
        return None


# --- 🎮 指令 ---

@client.tree.command(name="ping", description="查看 Bot 延遲與狀態")
async def ping(interaction: discord.Interaction):
    # WebSocket 延遲（ms）
    latency_ms = round(client.latency * 1000)

    # Bot 運行時間
    uptime_sec = int(time.time() - BOT_START_TIME)
    uptime = str(datetime.utcfromtimestamp(uptime_sec).strftime("%H:%M:%S"))

    # 系統 / 地區資訊
    system = platform.system()
    timezone = time.tzname[0]

    embed = discord.Embed(
        title="🏓 Pong!",
        color=discord.Color.green(),
        timestamp=datetime.utcnow()
    )

    embed.add_field(
        name="📡 延遲",
        value=f"`{latency_ms} ms`",
        inline=True
    )

    embed.add_field(
        name="🌍 Bot 所在地區",
        value=f"`{timezone}`",
        inline=True
    )

    embed.add_field(
        name="⏱️ 總運行時間",
        value=f"`{uptime}`",
        inline=True
    )

    embed.set_footer(
        text=f"{client.user.name} | {system}"
    )

    await interaction.response.send_message(embed=embed)


@client.tree.command(name="set_prompt", description="[伺服器管理員]設定伺服器專屬人設（輸入空字串可重置為預設）")
@app_commands.checks.has_permissions(administrator=True)
async def set_prompt(interaction: discord.Interaction, prompt: str):
    try:
        # 嘗試寫入資料庫
        db.set_prompt(interaction.guild_id, prompt)
        
        # 如果 prompt 為空或只包含空白字符，顯示已重置為預設
        if not prompt or not prompt.strip():
            embed = discord.Embed(
                title="✅ 已重置為預設人設",
                description="已將伺服器人設重置為預設的 ZeroAI 人設。",
                color=discord.Color.green()
            )
        else:
            embed = discord.Embed(
                title="✅ 人設已更新",
                description=prompt[:2000] if len(prompt) <= 2000 else prompt[:1997] + "...",
                color=discord.Color.green()
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)
    except Exception as e:
        # 如果發生錯誤，印出來並回傳給使用者
        import traceback
        traceback.print_exc()  # 在後台印出完整錯誤
        print(f"❌ Set Prompt Error: {e}")

        if "no column named custom_prompt" in str(e):
            embed = discord.Embed(
                title="❌ 資料庫版本過舊",
                description="請關閉 Bot 並刪除資料夾內的 `bot_data.db` 檔案，然後重啟 Bot 讓它重新建立。",
                color=discord.Color.red()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
        else:
            embed = discord.Embed(
                title="❌ 設定失敗",
                description=str(e),
                color=discord.Color.red()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)

@client.tree.command(name="bind", description="[伺服器管理員]綁定頻道")
@app_commands.checks.has_permissions(administrator=True)
async def bind(interaction: discord.Interaction):
    db.set_bind(interaction.guild_id, interaction.channel_id)
    embed = discord.Embed(
        title="✅ 綁定成功",
        description=f"已將此伺服器綁定至 <#{interaction.channel_id}>",
        color=discord.Color.green()
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


@client.tree.command(name="unbind", description="[伺服器管理員]解除綁定")
@app_commands.checks.has_permissions(administrator=True)
async def unbind(interaction: discord.Interaction):
    db.unbind(interaction.guild_id)
    embed = discord.Embed(
        title="✅ 已解綁",
        description="已解除此伺服器的頻道綁定。",
        color=discord.Color.green()
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


@client.tree.command(name="draw", description="生成圖片（最精簡版）")
@app_commands.describe(prompt="圖片描述")
async def draw(interaction: discord.Interaction, prompt: str):
    gen_id = db.generate_unique_id()

    # 最精簡：固定 Gemini Flash
    cost = 1
    target_model = IMAGE_MODEL_FLASH
    model_display = "Gemini 2.5 Flash Image"

    # 1. 檢查封禁
    is_banned, ban_msg = db.check_ban_status(interaction.user.id, 'image')
    if is_banned:
        embed = discord.Embed(
            title="⛔ 已被封禁",
            description=ban_msg,
            color=discord.Color.red()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    # 2. 檢查並扣除額度 (傳入 cost)
    allowed, status_msg = db.check_and_consume_image_quota(interaction.user.id, cost=cost)
    if not allowed:
        embed = discord.Embed(
            title="⛔ 額度不足",
            description=status_msg,
            color=discord.Color.red()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    await interaction.response.defer(thinking=True)
    try:
        # 傳入選擇的模型名稱（一般模式，is_adult=False）
        result = await generate_image_api(prompt, target_model, is_adult=False)
        # 處理返回值：可能是元組 (image_data, actual_model_display) 或舊格式 image_data
        if isinstance(result, tuple):
            image_data, actual_model_display = result
        else:
            image_data = result
            actual_model_display = None
        
        # 如果返回了實際模型信息，使用它；否則使用預設的 model_display
        if actual_model_display:
            final_model_display = actual_model_display
        else:
            final_model_display = model_display
        
        if image_data:
            # 🆕 計數 +1
            db.increment_stat('total_images')
            # 📝 註冊 ID
            db.register_generation(gen_id, 'image', interaction.user.id, interaction.guild_id, prompt, final_model_display, is_adult=False)
            file = discord.File(io.BytesIO(image_data), filename="generated.png")
            embed = discord.Embed(
                title="🎨 圖片生成完成",
                color=discord.Color.green()
            )
            embed.set_image(url="attachment://generated.png")
            embed.add_field(name="🆔 ID", value=f"`{gen_id}`", inline=True)
            embed.add_field(name="📝 Prompt", value=prompt[:1024], inline=False)
            embed.add_field(name="⚙️ Model", value=final_model_display, inline=True)
            embed.add_field(name="💎 狀態", value=status_msg, inline=True)
            await interaction.followup.send(
                embed=embed,
                file=file,
                allowed_mentions=discord.AllowedMentions.none()
            )
            # 📸 發送日誌（使用實際使用的模型）
            await send_image_log(interaction, prompt, image_data, is_adult=False, model_display=final_model_display, gen_id=gen_id)
        else:
            embed = discord.Embed(
                title="⚠️ 生成失敗",
                description="可能是 API 錯誤或安全攔截，請稍後再試。",
                color=discord.Color.orange()
            )
            await interaction.followup.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except ValueError as e:
        # 兒童色情檢查錯誤
        embed = discord.Embed(
            title="🚫 禁止生成",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except Exception as e:
        embed = discord.Embed(
            title="❌ 錯誤",
            description=str(e),
            color=discord.Color.red()
        )
        await interaction.followup.send(embed=embed)


async def _gemini_text(system_prompt: str, user_text: str, model_key: str = None) -> str:
    """單次文字生成（不帶記憶、不帶工具），給翻譯／摘要這類一次性任務用。"""
    model_key = model_key if model_key in TEXT_MODELS else DEFAULT_MODEL
    resp = await client_genai.aio.models.generate_content(
        model=model_key, contents=[user_text],
        config=types.GenerateContentConfig(system_instruction=system_prompt),
    )
    return (resp.text or "").strip()


@client.tree.command(name="help", description="查看 ZeroAI 開源版的指令說明")
async def help_cmd(interaction: discord.Interaction):
    embed = discord.Embed(
        title=f"ZeroAI 開源版 {BOT_VERSION}",
        description="以 Gemini 為核心的輕量 Discord AI 機器人。",
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="對話",
        value=("直接 @ 我，或用 `/bind` 綁定頻道後在該頻道說話即可。\n"
               "支援圖片與檔案附件，可直接丟給我看。"),
        inline=False)
    embed.add_field(
        name="指令",
        value=("`/model` 切換使用的 Gemini 模型\n"
               "`/memory` 開關對話記憶\n"
               "`/clear_memory` 清除本伺服器的對話記憶\n"
               "`/draw` 生成圖片\n"
               "`/ping` 查看延遲與狀態\n"
               "`/bind`、`/unbind` 綁定／解除綁定頻道（管理員）\n"
               "`/set_prompt` 設定伺服器專屬人設（管理員）"),
        inline=False)
    embed.add_field(
        name="右鍵選單",
        value=("對任何訊息按右鍵 → 應用程式 → 可選「翻譯這則訊息」或「摘要這則訊息」。\n"
               "對我的回覆按右鍵 → 應用程式 →「顯示思考脈絡」，看我回答前怎麼想（只有你看得到）。"),
        inline=False)
    embed.add_field(name="本版更新", value=BOT_CHANGELOG, inline=False)
    embed.set_footer(text="開源版僅使用 Gemini；完整版另含多模型與社群管理功能。")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@client.tree.command(name="model", description="切換你要使用的 Gemini 模型")
@app_commands.describe(model="要使用的模型；留空則查看目前設定")
@app_commands.choices(model=[
    app_commands.Choice(name=label, value=key) for key, label in TEXT_MODELS.items()
])
async def model_cmd(interaction: discord.Interaction,
                    model: app_commands.Choice[str] = None):
    if model is None:
        cur = db.get_user_model(interaction.user.id)
        lines = [f"你目前使用：**{TEXT_MODELS.get(cur, cur)}**", "", "可選模型："]
        lines += [f"• {label}" for label in TEXT_MODELS.values()]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)
        return
    db.set_user_model(interaction.user.id, model.value)
    await interaction.response.send_message(
        f"已切換為 **{TEXT_MODELS.get(model.value, model.value)}**", ephemeral=True)


@client.tree.command(name="memory", description="[伺服器管理員]開關對話記憶功能")
@app_commands.describe(enabled="開啟後我會參考這個伺服器最近的對話內容")
@app_commands.checks.has_permissions(administrator=True)
async def memory_cmd(interaction: discord.Interaction, enabled: bool):
    db.set_memory_enabled(interaction.guild_id, enabled)
    note = "已開啟：我會參考最近 10 則對話。" if enabled else "已關閉，並清除既有記錄。"
    await interaction.response.send_message(f"對話記憶{note}", ephemeral=True)


@client.tree.command(name="clear_memory", description="[伺服器管理員]清除本伺服器的對話記憶")
@app_commands.checks.has_permissions(administrator=True)
async def clear_memory_cmd(interaction: discord.Interaction):
    n = db.clear_conversation_memory(interaction.guild_id)
    await interaction.response.send_message(f"已清除 {n} 筆對話記憶。", ephemeral=True)


@client.tree.context_menu(name="翻譯這則訊息")
async def translate_ctx(interaction: discord.Interaction, message: discord.Message):
    text = (message.content or "").strip()
    if not text:
        await interaction.response.send_message("這則訊息沒有可翻譯的文字。", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        out = await _gemini_text(
            "你是翻譯助手。將使用者提供的文字翻成繁體中文；"
            "若原文已是中文則翻成英文。只輸出翻譯結果，不要加任何說明。",
            text[:4000], db.get_user_model(interaction.user.id))
        await interaction.followup.send(out[:1900] or "（沒有產生翻譯結果）", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"翻譯失敗：{e}", ephemeral=True)


@client.tree.context_menu(name="摘要這則訊息")
async def summarize_ctx(interaction: discord.Interaction, message: discord.Message):
    text = (message.content or "").strip()
    if not text:
        await interaction.response.send_message("這則訊息沒有可摘要的文字。", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        out = await _gemini_text(
            "你是摘要助手。用繁體中文條列出重點，最多三點，簡潔為主。",
            text[:6000], db.get_user_model(interaction.user.id))
        await interaction.followup.send(out[:1900] or "（沒有產生摘要）", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"摘要失敗：{e}", ephemeral=True)


# 管理員指令的錯誤處理（權限不足時回覆說明，其他錯誤記下來並告知使用者）
@set_prompt.error
@bind.error
@unbind.error
@memory_cmd.error
@clear_memory_cmd.error
async def admin_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.MissingPermissions):
        embed = discord.Embed(
            title="❌ 權限不足",
            description="此指令需要**伺服器管理員**權限才能使用。",
            color=discord.Color.red()
        )
    else:
        print(f"指令錯誤：{type(error).__name__}: {error}")
        embed = discord.Embed(description="⚠️ 指令執行失敗，請稍後再試。", color=discord.Color.red())
    if interaction.response.is_done():
        await interaction.followup.send(embed=embed, ephemeral=True)
    else:
        await interaction.response.send_message(embed=embed, ephemeral=True)


# ── 思考脈絡 ──────────────────────────────────────────
# Gemini 會在回答前先思考。回覆只放答案，思考摘要另外存在記憶體，想看的人對回覆
# 按右鍵選「顯示思考脈絡」（只有自己看得到）。重啟後就沒了，這是「當下想看」的東西。
THINKING_KEEP = 500
_thinking_store: dict = {}          # 回覆訊息 id -> 思考摘要


def extract_thoughts(response) -> str:
    """從 Gemini 回應取出思考摘要（part.thought 為 True 的文字）。沒有就回空字串。"""
    try:
        parts = response.candidates[0].content.parts or []
    except (AttributeError, IndexError, TypeError):
        return ""
    return "\n".join(p.text for p in parts if getattr(p, "thought", False) and p.text).strip()


def remember_thoughts(messages, thoughts: str) -> None:
    if not thoughts:
        return
    for m in messages:
        if getattr(m, "id", None):
            _thinking_store[m.id] = thoughts[:12000]
    while len(_thinking_store) > THINKING_KEEP:
        _thinking_store.pop(next(iter(_thinking_store)))


@client.tree.context_menu(name="顯示思考脈絡")
async def show_thinking_ctx(interaction: discord.Interaction, message: discord.Message):
    if message.author.id != (client.user.id if client.user else 0):
        await interaction.response.send_message("只能對 ZeroAI 的回覆使用這個功能。", ephemeral=True)
        return
    text = _thinking_store.get(message.id)
    if not text:
        await interaction.response.send_message(
            "這則訊息沒有記錄到思考過程——可能該模型沒有提供思考摘要，或 Bot 重啟過、訊息太舊。",
            ephemeral=True)
        return
    chunks = [text[i:i + 4000] for i in range(0, len(text), 4000)][:3]
    await interaction.response.send_message(
        embed=discord.Embed(title="🧠 思考脈絡", description=chunks[0], color=discord.Color.blurple()),
        ephemeral=True)
    for c in chunks[1:]:
        await interaction.followup.send(embed=discord.Embed(description=c, color=discord.Color.blurple()),
                                        ephemeral=True)


# --- 📨 訊息監聽 ---
@client.event
async def on_message(message):
    # 🚫 Bot訊息檢查
    if message.author.bot: return
    # 🚫 DM檢查
    if not message.guild:return
    # 🚫 伺服器封禁檢查
    is_guild_banned, guild_ban_msg = db.check_guild_ban(message.guild.id)
    if is_guild_banned:
        await message.reply(
            guild_ban_msg,
            mention_author=False,
            allowed_mentions=discord.AllowedMentions.none()
        )
        return

    channel_id, system_prompt = db.get_guild_config(message.guild.id)
    
    # 強制檢查：如果 system_prompt 為 None 或空，使用預設 Prompt
    if not system_prompt or (isinstance(system_prompt, str) and not system_prompt.strip()):
        system_prompt = DEFAULT_SYSTEM_PROMPT
        print(f"⚠️ 伺服器 {message.guild.id} 的 Prompt 為空，已強制使用預設 Prompt")
    
    is_tagged = client.user in message.mentions
    is_bound = (channel_id and message.channel.id == channel_id)
    if not is_tagged and not is_bound: return

    async with message.channel.typing():
        try:
            msg_content = message.content.strip()
            if is_tagged: msg_content = msg_content.replace(f'<@{client.user.id}>', '').strip()

            # --- 生圖邏輯 (保持不變) ---
            image_keywords = ["生成圖片", "畫圖", "畫一張", "幫我畫", "generate image"]
            trigger_found = False;
            clean_prompt = ""
            for k in image_keywords:
                if k in msg_content: trigger_found = True; clean_prompt = msg_content.replace(k,
                                                                                              "").strip(); clean_prompt = clean_prompt if clean_prompt else msg_content; break

            if trigger_found:
                is_banned, ban_msg = db.check_ban_status(message.author.id, 'image')
                if is_banned: await message.reply(ban_msg, mention_author=False,
                                                  allowed_mentions=discord.AllowedMentions.none()); return
                allowed, status_msg = db.check_and_consume_image_quota(message.author.id, cost=1)
                if not allowed: await message.reply(status_msg, mention_author=False,
                                                    allowed_mentions=discord.AllowedMentions.none()); return

                try:
                    # 生成隨機 ID
                    msg_gen_id = db.generate_unique_id()
                    
                    result = await generate_image_api(clean_prompt, IMAGE_MODEL_FLASH, is_adult=False)
                    # 處理返回值：可能是元組 (image_data, actual_model_display) 或舊格式 image_data
                    if isinstance(result, tuple):
                        img_data, actual_model_display = result
                    else:
                        img_data = result
                        actual_model_display = "Gemini 2.5 Flash Image"
                    
                    if img_data:
                        db.increment_stat('total_images')
                        # 📝 註冊 ID
                        db.register_generation(msg_gen_id, 'image', message.author.id, message.guild.id if message.guild else None, clean_prompt, actual_model_display, is_adult=False)
                        file = discord.File(io.BytesIO(img_data), filename="generated.png")
                        img_embed = discord.Embed(
                            title="🎨 圖片生成完成",
                            color=discord.Color.green()
                        )
                        img_embed.set_image(url="attachment://generated.png")
                        img_embed.add_field(name="🆔 ID", value=f"`{msg_gen_id}`", inline=True)
                        img_embed.add_field(name="📝 Prompt", value=clean_prompt[:1024], inline=False)
                        img_embed.add_field(name="💎 狀態", value=status_msg, inline=True)
                        await message.reply(embed=img_embed, file=file,
                                            mention_author=False, allowed_mentions=discord.AllowedMentions.none())
                        # 📸 發送日誌（使用實際使用的模型）
                        await send_image_log(message, clean_prompt, img_data, is_adult=False, model_display=actual_model_display, gen_id=msg_gen_id)
                    else:
                        await message.reply("⚠️ 失敗", mention_author=False,
                                                        allowed_mentions=discord.AllowedMentions.none())
                except ValueError as e:
                    # 兒童色情檢查錯誤
                    await message.reply(f"🚫 **禁止生成**\n{str(e)}", mention_author=False,
                                        allowed_mentions=discord.AllowedMentions.none())
                return

            # --- 文字/文件對話邏輯 ---
            is_banned, ban_msg = db.check_ban_status(message.author.id, 'text')
            if is_banned: await message.reply(ban_msg, mention_author=False,
                                              allowed_mentions=discord.AllowedMentions.none()); return

            model_name = db.get_user_model(message.author.id)

            if is_tagged:
                model_name = db.get_user_model(message.author.id)
                if not msg_content and not message.attachments:
                    await message.reply("👋 Tag 我並輸入文字或上傳檔案。", mention_author=False,
                                        allowed_mentions=discord.AllowedMentions.none())
                    return
            elif is_bound:
                model_name = db.get_user_model(message.author.id)

            # 👇👇👇 附件處理核心修改區 👇👇👇
            input_content = []
            if msg_content: input_content.append(msg_content)

            if message.attachments:
                for attachment in message.attachments:
                    if attachment.size > MAX_ATTACHMENT_BYTES:
                        await message.reply(
                            f"⚠️ `{attachment.filename}` 超過 {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB，已略過。",
                            mention_author=False, allowed_mentions=discord.AllowedMentions.none())
                        continue
                    try:
                        file_bytes = await attachment.read()
                        filename = attachment.filename
                        mime_type = attachment.content_type or "application/octet-stream"

                        print(f"處理附件: {filename} ({mime_type})")

                        # 1. 圖片處理 (PIL)
                        if mime_type.startswith('image'):
                            input_content.append(Image.open(io.BytesIO(file_bytes)))

                        else:
                            # 2. 嘗試判斷是否為程式碼或純文字檔案
                            # 定義常見的文字副檔名
                            text_extensions = {
                                '.py', '.txt', '.md', '.json', '.js', '.html', '.css', '.c', '.cpp',
                                '.java', '.cs', '.go', '.rs', '.php', '.rb', '.sh', '.bat', '.yaml',
                                '.yml', '.xml', '.ini', '.log', '.sql'
                            }
                            ext = os.path.splitext(filename)[1].lower()
                            is_text_file = (mime_type.startswith('text') or ext in text_extensions)

                            decoded_text = None
                            if is_text_file:
                                try:
                                    # 嘗試將內容解碼為字串
                                    decoded_text = file_bytes.decode('utf-8')
                                except UnicodeDecodeError:
                                    # 如果解碼失敗，可能不是純文字，改回 Blob 處理
                                    pass

                            if decoded_text is not None:
                                # ✅ 如果是文字檔，直接變成文字 Prompt 傳送 (最穩定)
                                file_prompt = f"\n\n[附件內容: {filename}]\n```\n{decoded_text}\n```"
                                input_content.append(file_prompt)
                            else:
                                # 3. 其他檔案 (PDF 等) -> 使用 Blob 傳送
                                input_content.append(types.Part.from_bytes(data=file_bytes, mime_type=mime_type))

                    except Exception as e:
                        print(f"附件錯誤 {attachment.filename}: {e}")
                        await message.reply(f"⚠️ 無法讀取附件 `{attachment.filename}`", mention_author=False,
                                            allowed_mentions=discord.AllowedMentions.none())

            if not input_content: return
            # 👆👆👆 修改結束 👆👆👆

            # 🆕 對話記憶功能處理
            memory_enabled = db.get_memory_enabled(message.guild.id)
            conversation_history = []
            
            if memory_enabled:
                # 獲取最近的對話記錄（最多10條）
                memory_records = db.get_conversation_memory(message.guild.id, limit=10)
                if memory_records:
                    # 構建對話歷史格式
                    history_text = "\n\n**以下是之前的對話記錄，請參考上下文：**\n"
                    for record in memory_records:
                        user_msg, ai_resp, _ = record
                        history_text += f"**用戶：** {user_msg}\n"
                        if ai_resp:
                            history_text += f"**AI：** {ai_resp}\n"
                        history_text += "---\n"
                    # 將對話歷史加入到輸入內容的最前面
                    input_content.insert(0, history_text)
                

            search_tool = [types.Tool(google_search=types.GoogleSearch())]
            try:
                response = await client_genai.aio.models.generate_content(
                    model=model_name, contents=input_content,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt, tools=search_tool,
                        thinking_config=types.ThinkingConfig(include_thoughts=True)))
            except Exception as e:
                # 不支援思考的模型會回 INVALID_ARGUMENT：拿掉思考設定再試一次
                if "think" not in str(e).lower():
                    raise
                response = await client_genai.aio.models.generate_content(
                    model=model_name, contents=input_content,
                    config=types.GenerateContentConfig(system_instruction=system_prompt, tools=search_tool))
            thoughts = extract_thoughts(response)
            sent_replies = []

            db.increment_stat('total_messages')
            resp_text = response.text or ""
            
            # 開源版不使用 Premium 文字配額扣點
            
            # 🆕 如果對話記憶功能開啟，保存對話記錄
            if memory_enabled:
                db.add_conversation_memory(
                    message.guild.id,
                    message.author.id,
                    msg_content if msg_content else "[附件]",
                    resp_text
                )

            # 提取參考來源（先不添加到 resp_text）
            sources = []
            try:
                if response.candidates[0].grounding_metadata.grounding_chunks:
                    sources = [f"• [{c.web.title}]({c.web.uri})" for c in
                               response.candidates[0].grounding_metadata.grounding_chunks if c.web]
                    sources = list(set(sources))[:5]  # 去重並限制最多5個
            except:
                pass

            # 檢查回答+參考資料是否超過字數限制
            sources_text = "\n\n**🔍 參考:**\n" + "\n".join(sources) if sources else ""
            combined_text = resp_text + sources_text

            if len(combined_text) > 2000:
                # 如果超過限制，先發送回答部分（不包含參考資料）
                if len(resp_text) > 2000:
                    # 回答本身就超過限制，需要分段發送
                    for i in range(0, len(resp_text), 2000):
                        sent_replies.append(await message.reply(
                            resp_text[i:i + 2000],
                            mention_author=False,
                            allowed_mentions=discord.AllowedMentions.none()
                        ))
                else:
                    # 回答本身不超過限制，直接發送
                    sent_replies.append(await message.reply(
                        resp_text,
                        mention_author=False,
                        allowed_mentions=discord.AllowedMentions.none()
                    ))
                
                # 單獨發送參考資料連結（統整成一個訊息）
                if sources:
                    sources_combined = "\n".join(sources)
                    # 如果參考資料也超過限制，分段發送
                    if len(sources_combined) > 2000:
                        for i in range(0, len(sources_combined), 2000):
                            await message.reply(
                                f"**🔍 參考資料 (續):**\n{sources_combined[i:i + 2000]}",
                                mention_author=False,
                                allowed_mentions=discord.AllowedMentions.none()
                            )
                    else:
                        await message.reply(
                            f"**🔍 參考資料:**\n{sources_combined}",
                            mention_author=False,
                            allowed_mentions=discord.AllowedMentions.none()
                        )
            else:
                # 沒超過限制，正常發送（包含參考資料）
                sent_replies.append(await message.reply(
                    combined_text,
                    mention_author=False,
                    allowed_mentions=discord.AllowedMentions.none()
                ))
            remember_thoughts(sent_replies, thoughts)

        except Exception as e:
            print(f"Message Error: {e}")
            err_msg = f"⚠️ 錯誤: {e}"
            if "INVALID_ARGUMENT" in str(e): err_msg = "⚠️ 檔案格式不支援或內容無法辨識。"
            await message.reply(err_msg, mention_author=False, allowed_mentions=discord.AllowedMentions.none())

    await client.process_commands(message)


client.run(DISCORD_TOKEN)
