import discord
from discord.ext import commands
import anthropic
import json
import os
from datetime import datetime
import asyncio

# ===== 設定 =====
DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "")  # ウェブ検索用（任意）

# ===== データ保存ファイル =====
TASKS_FILE = "tasks.json"
MEMOS_FILE = "memos.json"
SCHEDULES_FILE = "schedules.json"

# ===== ファイル読み書き =====
def load_data(filename):
    if os.path.exists(filename):
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_data(filename, data):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ===== Discord Bot 設定 =====
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# ===== Anthropic クライアント =====
ai_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

# 会話履歴（ユーザーごと）
conversation_history = {}

SYSTEM_PROMPT = """あなたは優秀な個人秘書AIです。ユーザーのDiscordサーバーで秘書として働いています。

あなたの役割：
- タスク・TODO管理（追加・完了・削除・一覧表示）
- スケジュール管理（予定の追加・確認・削除）
- メモ・情報整理（メモの保存・検索・削除）
- 調査・質問への回答
- 日常会話と相談

コマンドの解釈：
ユーザーが自然な日本語で話しかけてきたとき、意図を読み取って適切に対応してください。

タスク操作の場合、以下のJSON形式で返してください（自然な文章の後に追加）：
```action
{"type": "task_add", "content": "タスク内容"}
{"type": "task_done", "id": 番号}
{"type": "task_delete", "id": 番号}
{"type": "task_list"}
```

スケジュール操作：
```action
{"type": "schedule_add", "date": "YYYY-MM-DD", "time": "HH:MM", "content": "内容"}
{"type": "schedule_list", "date": "YYYY-MM-DD"}
{"type": "schedule_delete", "id": 番号}
```

メモ操作：
```action
{"type": "memo_add", "title": "タイトル", "content": "内容"}
{"type": "memo_list"}
{"type": "memo_search", "keyword": "キーワード"}
{"type": "memo_delete", "id": 番号}
```

常に丁寧で親切に、でも効率的に対応してください。"""

# ===== タスク管理 =====
def get_tasks(user_id):
    data = load_data(TASKS_FILE)
    return data.get(str(user_id), [])

def save_tasks(user_id, tasks):
    data = load_data(TASKS_FILE)
    data[str(user_id)] = tasks
    save_data(TASKS_FILE, data)

# ===== スケジュール管理 =====
def get_schedules(user_id):
    data = load_data(SCHEDULES_FILE)
    return data.get(str(user_id), [])

def save_schedules(user_id, schedules):
    data = load_data(SCHEDULES_FILE)
    data[str(user_id)] = schedules
    save_data(SCHEDULES_FILE, data)

# ===== メモ管理 =====
def get_memos(user_id):
    data = load_data(MEMOS_FILE)
    return data.get(str(user_id), [])

def save_memos(user_id, memos):
    data = load_data(MEMOS_FILE)
    data[str(user_id)] = memos
    save_data(MEMOS_FILE, data)

# ===== アクション処理 =====
def process_action(user_id, action_data):
    action_type = action_data.get("type")
    result_msg = ""

    if action_type == "task_add":
        tasks = get_tasks(user_id)
        new_task = {
            "id": len(tasks) + 1,
            "content": action_data["content"],
            "done": False,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M")
        }
        tasks.append(new_task)
        save_tasks(user_id, tasks)
        result_msg = f"✅ タスクを追加しました：**{action_data['content']}**"

    elif action_type == "task_done":
        tasks = get_tasks(user_id)
        task_id = action_data["id"]
        for task in tasks:
            if task["id"] == task_id:
                task["done"] = True
                result_msg = f"🎉 タスク完了：**{task['content']}**"
                break
        save_tasks(user_id, tasks)

    elif action_type == "task_delete":
        tasks = get_tasks(user_id)
        task_id = action_data["id"]
        tasks = [t for t in tasks if t["id"] != task_id]
        save_tasks(user_id, tasks)
        result_msg = f"🗑️ タスクID {task_id} を削除しました"

    elif action_type == "task_list":
        tasks = get_tasks(user_id)
        if not tasks:
            result_msg = "📋 タスクはまだありません"
        else:
            lines = ["📋 **タスク一覧**"]
            for t in tasks:
                status = "✅" if t["done"] else "⬜"
                lines.append(f"{status} `{t['id']}` {t['content']}")
            result_msg = "\n".join(lines)

    elif action_type == "schedule_add":
        schedules = get_schedules(user_id)
        new_schedule = {
            "id": len(schedules) + 1,
            "date": action_data["date"],
            "time": action_data.get("time", ""),
            "content": action_data["content"]
        }
        schedules.append(new_schedule)
        save_schedules(user_id, schedules)
        time_str = f" {action_data['time']}" if action_data.get("time") else ""
        result_msg = f"📅 予定を追加しました：{action_data['date']}{time_str} **{action_data['content']}**"

    elif action_type == "schedule_list":
        schedules = get_schedules(user_id)
        date_filter = action_data.get("date")
        if date_filter:
            schedules = [s for s in schedules if s["date"] == date_filter]
        if not schedules:
            result_msg = "📅 予定はありません"
        else:
            lines = ["📅 **スケジュール一覧**"]
            for s in sorted(schedules, key=lambda x: (x["date"], x.get("time", ""))):
                time_str = f" {s['time']}" if s.get("time") else ""
                lines.append(f"`{s['id']}` {s['date']}{time_str} — {s['content']}")
            result_msg = "\n".join(lines)

    elif action_type == "schedule_delete":
        schedules = get_schedules(user_id)
        schedules = [s for s in schedules if s["id"] != action_data["id"]]
        save_schedules(user_id, schedules)
        result_msg = f"🗑️ 予定ID {action_data['id']} を削除しました"

    elif action_type == "memo_add":
        memos = get_memos(user_id)
        new_memo = {
            "id": len(memos) + 1,
            "title": action_data["title"],
            "content": action_data["content"],
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M")
        }
        memos.append(new_memo)
        save_memos(user_id, memos)
        result_msg = f"📝 メモを保存しました：**{action_data['title']}**"

    elif action_type == "memo_list":
        memos = get_memos(user_id)
        if not memos:
            result_msg = "📝 メモはまだありません"
        else:
            lines = ["📝 **メモ一覧**"]
            for m in memos:
                lines.append(f"`{m['id']}` **{m['title']}** — {m['created_at']}")
            result_msg = "\n".join(lines)

    elif action_type == "memo_search":
        memos = get_memos(user_id)
        keyword = action_data["keyword"].lower()
        found = [m for m in memos if keyword in m["title"].lower() or keyword in m["content"].lower()]
        if not found:
            result_msg = f"🔍 「{action_data['keyword']}」に一致するメモはありません"
        else:
            lines = [f"🔍 **検索結果：{action_data['keyword']}**"]
            for m in found:
                lines.append(f"`{m['id']}` **{m['title']}**\n> {m['content'][:100]}...")
            result_msg = "\n".join(lines)

    elif action_type == "memo_delete":
        memos = get_memos(user_id)
        memos = [m for m in memos if m["id"] != action_data["id"]]
        save_memos(user_id, memos)
        result_msg = f"🗑️ メモID {action_data['id']} を削除しました"

    return result_msg

# ===== AI返答処理 =====
async def get_ai_response(user_id, user_message):
    if user_id not in conversation_history:
        conversation_history[user_id] = []

    conversation_history[user_id].append({
        "role": "user",
        "content": user_message
    })

    # 直近20件のみ保持
    if len(conversation_history[user_id]) > 20:
        conversation_history[user_id] = conversation_history[user_id][-20:]

    response = ai_client.messages.create(
        model="claude-opus-4-6",
        max_tokens=1500,
        system=SYSTEM_PROMPT,
        messages=conversation_history[user_id]
    )

    assistant_message = response.content[0].text

    conversation_history[user_id].append({
        "role": "assistant",
        "content": assistant_message
    })

    return assistant_message

# ===== アクション抽出 =====
def extract_and_process_actions(user_id, ai_response):
    action_results = []
    clean_response = ai_response

    if "```action" in ai_response:
        parts = ai_response.split("```action")
        clean_response = parts[0].strip()
        for part in parts[1:]:
            action_block = part.split("```")[0].strip()
            for line in action_block.split("\n"):
                line = line.strip()
                if line.startswith("{"):
                    try:
                        action_data = json.loads(line)
                        result = process_action(user_id, action_data)
                        if result:
                            action_results.append(result)
                    except json.JSONDecodeError:
                        pass

    return clean_response, action_results

# ===== Discord イベント =====
@bot.event
async def on_ready():
    print(f"✅ {bot.user} がログインしました！")

@bot.event
async def on_message(message):
    if message.author == bot.user:
        return

    # BOTへのメンション or DMに反応
    if bot.user.mentioned_in(message) or isinstance(message.channel, discord.DMChannel):
        user_id = message.author.id
        # メンションを除いたテキスト
        content = message.content.replace(f"<@{bot.user.id}>", "").strip()

        if not content:
            await message.reply("何かお手伝いできますか？ 😊")
            return

        async with message.channel.typing():
            ai_response = await get_ai_response(user_id, content)
            clean_response, action_results = extract_and_process_actions(user_id, ai_response)

            # 返信
            if clean_response:
                await message.reply(clean_response)

            # アクション結果
            for result in action_results:
                await message.channel.send(result)

    await bot.process_commands(message)

# ===== 手動コマンド（補助） =====
@bot.command(name="タスク")
async def show_tasks(ctx):
    result = process_action(ctx.author.id, {"type": "task_list"})
    await ctx.send(result)

@bot.command(name="予定")
async def show_schedule(ctx):
    result = process_action(ctx.author.id, {"type": "schedule_list"})
    await ctx.send(result)

@bot.command(name="メモ")
async def show_memos(ctx):
    result = process_action(ctx.author.id, {"type": "memo_list"})
    await ctx.send(result)

@bot.command(name="リセット")
async def reset_history(ctx):
    user_id = ctx.author.id
    if user_id in conversation_history:
        del conversation_history[user_id]
    await ctx.send("🔄 会話履歴をリセットしました")

# ===== 起動 =====
if __name__ == "__main__":
    bot.run(DISCORD_TOKEN)
