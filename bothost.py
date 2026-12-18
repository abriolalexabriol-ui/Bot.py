import json
import os
import subprocess
import time
import urllib.request
import urllib.error
import zipfile
import shutil
import math
import io

# ==================== CONFIG ====================
BOT_TOKEN = "9080487917:AAEx1aLOcd9riRTnkUmKTYr13MjLpmsGrmM"
ADMIN_IDS = [8457498407]
POWERED_BY = "@Alex"

API = f"https://api.telegram.org/bot{BOT_TOKEN}"
HOST_DIR = "hosted_bots"
MAX_BOTS = 5 # Hard limit

if not os.path.exists(HOST_DIR):
    os.makedirs(HOST_DIR)

# ==================== TELEGRAM API ====================
def api_call(method, payload=None, files=None):
    url = f"{API}/{method}"
    
    if files:
        # Multipart form data for file upload
        boundary = '----WebKitFormBoundary7MA4YWxkTrZu0gW'
        data = b''
        for key, value in payload.items():
            data += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode('utf-8')
        
        for key, (filename, file_data) in files.items():
            data += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode('utf-8')
            data += file_data + b'\r\n'
            
        data += f'--{boundary}--\r\n'.encode('utf-8')
        
        req = urllib.request.Request(url, data=data)
        req.add_header('Content-Type', f'multipart/form-data; boundary={boundary}')
    else:
        data = json.dumps(payload).encode("utf-8") if payload else None
        headers = {"Content-Type": "application/json"} if data else {}
        req = urllib.request.Request(url, data=data, headers=headers)
        
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            print(f"[api error {e.code}] {e.read().decode('utf-8')}")
            return None
        except Exception as e:
            print(f"[api fail attempt {attempt+1}/3] {e}")
            if attempt == 2:
                return None
            time.sleep(2)

def send_msg(chat_id, text, reply_markup=None):
    p = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if reply_markup: p["reply_markup"] = reply_markup
    return api_call("sendMessage", p)

def send_document(chat_id, filename, file_data):
    p = {"chat_id": chat_id}
    return api_call("sendDocument", p, files={"document": (filename, file_data)})

def edit_msg(chat_id, message_id, text, reply_markup=None):
    p = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML"}
    if reply_markup: p["reply_markup"] = reply_markup
    api_call("editMessageText", p)

def answer_cb(cb_id, text=None, alert=False):
    p = {"callback_query_id": cb_id}
    if text:
        p["text"] = text
        p["show_alert"] = alert
    api_call("answerCallbackQuery", p)

def get_file_path(file_id):
    res = api_call("getFile", {"file_id": file_id})
    if not res or not res.get("ok"): return None
    return res["result"]["file_path"]

def download_file(file_path, dest):
    url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}"
    try:
        with urllib.request.urlopen(url, timeout=120) as r:
            with open(dest, "wb") as f:
                f.write(r.read())
        return True
    except Exception as e:
        print(f"[dl fail] {e}")
        return False

# ==================== PROCESS MANAGER ====================
running_processes = {}

def get_hosted_bots():
    if not os.path.exists(HOST_DIR):
        return []
    return [d for d in os.listdir(HOST_DIR) if os.path.isdir(os.path.join(HOST_DIR, d))]

def start_bot(bot_name):
    if bot_name in running_processes:
        return False, "Already running."
    
    bot_path = os.path.join(HOST_DIR, bot_name)
    main_script = os.path.join(bot_path, "bot.py")
    
    if not os.path.exists(main_script):
        main_script = os.path.join(bot_path, "main.py")
        if not os.path.exists(main_script):
            return False, "No bot.py or main.py found."

    try:
        log_file = open(os.path.join(bot_path, "console.log"), "a")
        proc = subprocess.Popen(
            ["python", os.path.basename(main_script)],
            cwd=bot_path,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True
        )
        running_processes[bot_name] = {
            "proc": proc, 
            "log": log_file,
            "start_time": time.time()
        }
        return True, "Started successfully."
    except Exception as e:
        return False, f"Error starting: {e}"

def stop_bot(bot_name):
    if bot_name not in running_processes:
        return False, "Not running."
    
    proc_info = running_processes[bot_name]
    proc = proc_info["proc"]
    
    try:
        proc.terminate()
        proc.wait(timeout=5)
        proc_info["log"].close()
        del running_processes[bot_name]
        return True, "Stopped successfully."
    except Exception as e:
        return False, f"Error stopping: {e}"

def get_bot_status(bot_name):
    if bot_name in running_processes:
        proc = running_processes[bot_name]["proc"]
        if proc.poll() is None:
            return "🟢 Online"
        else:
            running_processes[bot_name]["log"].close()
            del running_processes[bot_name]
    return "🔴 Offline"

def get_bot_metrics(bot_name):
    if bot_name not in running_processes:
        return None
    
    proc_info = running_processes[bot_name]
    proc = proc_info["proc"]
    
    if proc.poll() is not None:
        return None
    
    pid = proc.pid
    ram_mb = 0.0
    cpu_percent = 0.0

    try:
        with open(f"/proc/{pid}/statm", "r") as f:
            statm = f.read().split()
            rss_pages = int(statm[1])
            page_size = os.sysconf("SC_PAGE_SIZE")
            ram_mb = (rss_pages * page_size) / (1024 * 1024)

        with open(f"/proc/{pid}/stat", "r") as f:
            stat = f.read().split()
            utime = int(stat[13])
            stime = int(stat[14])
            total_time = utime + stime
            seconds = time.time() - proc_info["start_time"]
            
            if seconds > 0:
                clock_ticks = os.sysconf(os.sysconf_names['SC_CLK_TCK'])
                cpu_percent = 100.0 * (total_time / clock_ticks) / seconds

        uptime = time.time() - proc_info["start_time"]
        hours, remainder = divmod(int(uptime), 3600)
        minutes, seconds = divmod(remainder, 60)
        uptime_str = f"{hours}h {minutes}m {seconds}s"
        
        return {
            "ram_mb": ram_mb,
            "cpu": cpu_percent,
            "uptime": uptime_str
        }
    except Exception as e:
        print(f"[metrics error] {e}")
        return None

def get_bot_logs(bot_name):
    log_path = os.path.join(HOST_DIR, bot_name, "console.log")
    if not os.path.exists(log_path):
        return "No logs yet."
    
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
            return "".join(lines[-30:]) if lines else "Log is empty."
    except Exception as e:
        return f"Error reading logs: {e}"

def create_backup_zip():
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for root, dirs, files in os.walk(HOST_DIR):
            # Skip console.log to keep the backup small
            if "console.log" in files:
                files.remove("console.log")
                
            for file in files:
                file_path = os.path.join(root, file)
                arcname = os.path.relpath(file_path, HOST_DIR)
                zip_file.write(file_path, arcname)
    zip_buffer.seek(0)
    return zip_buffer.read()

# ==================== UI ====================
def main_menu():
    bots = get_hosted_bots()
    slots_used = len(bots)
    
    kb = [
        [{"text": f"🖥 My Bots ({slots_used}/{MAX_BOTS})", "callback_data": "host:list"}],
    ]
    
    if slots_used < MAX_BOTS:
        kb.append([{"text": "📤 Upload New Bot (.py / .zip)", "callback_data": "host:upload"}])
        
    kb.append([{"text": "💾 Backup All (.zip)", "callback_data": "host:backup"}])
    kb.append([{"text": "ℹ️ Info", "callback_data": "host:info"}])
    
    return {"inline_keyboard": kb}

def bot_list_menu():
    bots = get_hosted_bots()
    kb = []
    for b in bots:
        status = get_bot_status(b)
        kb.append([{"text": f"🤖 {b} ({status})", "callback_data": f"host:view:{b}"}])
    
    kb.append([{"text": "⬅️ Back", "callback_data": "host:home"}])
    return {"inline_keyboard": kb}

def bot_controls_menu(bot_name):
    status = get_bot_status(bot_name)
    kb = []
    
    if "Online" in status:
        kb.append([{"text": "🛑 Stop Bot", "callback_data": f"host:stop:{bot_name}"}])
        kb.append([{"text": "📊 Live Dashboard", "callback_data": f"host:dash:{bot_name}"}])
    else:
        kb.append([{"text": "▶️ Start Bot", "callback_data": f"host:start:{bot_name}"}])
        
    kb.append([{"text": "📜 View Logs", "callback_data": f"host:logs:{bot_name}"}])
    kb.append([{"text": "🗑 Delete Bot", "callback_data": f"host:delete:{bot_name}"}])
    kb.append([{"text": "⬅️ Back", "callback_data": "host:list"}])
    
    return {"inline_keyboard": kb}

def back_kb(target="host:home"):
    return {"inline_keyboard": [[{"text": "⬅️ Back", "callback_data": target}]]}

# ==================== HANDLERS ====================
user_states = {}

def handle_message(msg):
    chat_id = msg["chat"]["id"]
    user_id = msg["from"]["id"]
    text = msg.get("text", "")
    document = msg.get("document")

    if user_id not in ADMIN_IDS:
        if text == "/start":
            send_msg(chat_id, "No.")
        return

    if text == "/start":
        welcome = (
            "┏━━━━━━━━━━━━━━━━━━┓\n"
            "   🖥 <b>BOT HOSTING</b> 🖥\n"
            "┗━━━━━━━━━━━━━━━━━━┛\n\n"
            f"You have <b>{len(get_hosted_bots())}/{MAX_BOTS}</b> slots used.\n"
            "Upload a `.py` file or a `.zip` file."
        )
        send_msg(chat_id, welcome, main_menu())
        return

    state = user_states.get(chat_id)
    if state and state.get("action") == "awaiting_file" and document:
        user_states.pop(chat_id, None)
        
        # Check limit
        if len(get_hosted_bots()) >= MAX_BOTS:
            send_msg(chat_id, f"❌ Limit reached! You can only host {MAX_BOTS} bots. Delete one first.", main_menu())
            return

        file_name = document.get("file_name", "")
        is_zip = file_name.endswith(".zip")
        is_py = file_name.endswith(".py")

        if not (is_zip or is_py):
            send_msg(chat_id, "❌ Only `.py` or `.zip` files allowed.", main_menu())
            return
            
        send_msg(chat_id, "⏳ Downloading...")
        
        file_path = get_file_path(document["file_id"])
        if not file_path:
            send_msg(chat_id, "❌ Failed to get file path.", main_menu())
            return

        # Sanitize name
        safe_name = "".join([c for c in file_name if c.isalnum() or c in "._- "]).strip(". ")
        base_name = os.path.splitext(safe_name)[0].replace(" ", "_")
        
        # Ensure unique folder name
        bot_name = base_name
        counter = 1
        while os.path.exists(os.path.join(HOST_DIR, bot_name)):
            bot_name = f"{base_name}_{counter}"
            counter += 1

        extract_dir = os.path.join(HOST_DIR, bot_name)
        os.makedirs(extract_dir)

        if is_py:
            # Single .py file
            dest_path = os.path.join(extract_dir, "bot.py")
            if not download_file(file_path, dest_path):
                send_msg(chat_id, "❌ Download failed.", main_menu())
                return
            send_msg(chat_id, f"✅ <b>{bot_name}</b> uploaded successfully!\nRun <code>bot.py</code> from the menu.", main_menu())

        elif is_zip:
            # Zip file
            zip_dest = os.path.join(extract_dir, "upload.zip")
            if not download_file(file_path, zip_dest):
                send_msg(chat_id, "❌ Download failed.", main_menu())
                return
            
            try:
                with zipfile.ZipFile(zip_dest, 'r') as zip_ref:
                    zip_ref.extractall(extract_dir)
                
                os.remove(zip_dest)
                
                # Flatten single subfolder if present
                extracted_files = os.listdir(extract_dir)
                if len(extracted_files) == 1 and os.path.isdir(os.path.join(extract_dir, extracted_files[0])):
                    subfolder = os.path.join(extract_dir, extracted_files[0])
                    for item in os.listdir(subfolder):
                        shutil.move(os.path.join(subfolder, item), extract_dir)
                    os.rmdir(subfolder)

                send_msg(chat_id, f"✅ <b>{bot_name}</b> uploaded and extracted!", main_menu())
                
            except zipfile.BadZipFile:
                send_msg(chat_id, "❌ Invalid zip file.", main_menu())
                if os.path.exists(extract_dir): shutil.rmtree(extract_dir)
            except Exception as e:
                send_msg(chat_id, f"❌ Extraction error: {e}", main_menu())
                if os.path.exists(extract_dir): shutil.rmtree(extract_dir)
        return


def handle_callback(cb):
    chat_id = cb["message"]["chat"]["id"]
    msg_id = cb["message"]["message_id"]
    user_id = cb["from"]["id"]
    data = cb["data"]
    cb_id = cb["id"]

    if user_id not in ADMIN_IDS:
        answer_cb(cb_id, "No.", alert=True)
        return

    if data == "host:home":
        user_states.pop(chat_id, None)
        welcome = (
            "┏━━━━━━━━━━━━━━━━━━┓\n"
            "   🖥 <b>BOT HOSTING</b> 🖥\n"
            "┗━━━━━━━━━━━━━━━━━━┛\n\n"
            f"Slots: {len(get_hosted_bots())}/{MAX_BOTS}"
        )
        edit_msg(chat_id, msg_id, welcome, main_menu())
        answer_cb(cb_id)

    elif data == "host:info":
        text = (
            "ℹ️ <b>Hosting Info</b>\n\n"
            f"Max Bots: {MAX_BOTS}\n"
            "Upload a `.py` file or a `.zip` containing your code.\n"
            "Ensure your main file is named <code>bot.py</code> or <code>main.py</code>."
        )
        edit_msg(chat_id, msg_id, text, back_kb())
        answer_cb(cb_id)

    elif data == "host:upload":
        if len(get_hosted_bots()) >= MAX_BOTS:
            answer_cb(cb_id, "Limit reached. Delete a bot first.", alert=True)
            return
        user_states[chat_id] = {"action": "awaiting_file"}
        edit_msg(chat_id, msg_id, "📤 <b>Upload Mode</b>\n\nSend your `.py` or `.zip` file now.", back_kb())
        answer_cb(cb_id)

    elif data == "host:backup":
        answer_cb(cb_id, "Generating backup...")
        try:
            zip_data = create_backup_zip()
            timestamp = int(time.time())
            filename = f"klen_backup_{timestamp}.zip"
            send_document(chat_id, filename, zip_data)
        except Exception as e:
            send_msg(chat_id, f"❌ Backup failed: {e}", main_menu())

    elif data == "host:list":
        bots = get_hosted_bots()
        if not bots:
            edit_msg(chat_id, msg_id, "No bots uploaded yet.", back_kb())
        else:
            edit_msg(chat_id, msg_id, "🤖 <b>My Hosted Bots</b>\n\nSelect a bot to manage:", bot_list_menu())
        answer_cb(cb_id)

    elif data.startswith("host:view:"):
        bot_name = data.split(":", 2)[2]
        status = get_bot_status(bot_name)
        
        text = (
            f"<b>Bot:</b> {bot_name}\n"
            f"<b>Status:</b> {status}\n\n"
            f"Manage this instance below:"
        )
        edit_msg(chat_id, msg_id, text, bot_controls_menu(bot_name))
        answer_cb(cb_id)

    elif data.startswith("host:start:"):
        bot_name = data.split(":", 2)[2]
        success, msg = start_bot(bot_name)
        if success:
            answer_cb(cb_id, "Bot started successfully.")
        else:
            answer_cb(cb_id, msg, alert=True)
        cb["data"] = f"host:view:{bot_name}"
        handle_callback(cb)

    elif data.startswith("host:stop:"):
        bot_name = data.split(":", 2)[2]
        success, msg = stop_bot(bot_name)
        if success:
            answer_cb(cb_id, "Bot stopped.")
        else:
            answer_cb(cb_id, msg, alert=True)
        cb["data"] = f"host:view:{bot_name}"
        handle_callback(cb)

    elif data.startswith("host:dash:"):
        bot_name = data.split(":", 2)[2]
        metrics = get_bot_metrics(bot_name)
        
        if not metrics:
            answer_cb(cb_id, "Bot is not running.", alert=True)
            return

        text = (
            f"📊 <b>Live Dashboard: {bot_name}</b>\n\n"
            f"⏱ <b>Uptime:</b> {metrics['uptime']}\n"
            f"💾 <b>RAM:</b> {metrics['ram_mb']:.1f} MB\n"
            f"⚙️ <b>CPU:</b> {metrics['cpu']:.1f}%\n\n"
            f"<i>Hit refresh to update stats.</i>"
        )
        
        kb = {"inline_keyboard": [
            [{"text": "🔄 Refresh Stats", "callback_data": f"host:dash:{bot_name}"}],
            [{"text": "📜 Logs", "callback_data": f"host:logs:{bot_name}"}],
            [{"text": "⬅️ Back", "callback_data": f"host:view:{bot_name}"}]
        ]}
        edit_msg(chat_id, msg_id, text, kb)
        answer_cb(cb_id)

    elif data.startswith("host:logs:"):
        bot_name = data.split(":", 2)[2]
        logs = get_bot_logs(bot_name)
        safe_logs = logs.replace("<", "&lt;").replace(">", "&gt;")
        
        text = f"📜 <b>Logs: {bot_name}</b>\n\n<pre>{safe_logs}</pre>"
        
        kb = {"inline_keyboard": [
            [{"text": "🔄 Refresh", "callback_data": f"host:logs:{bot_name}"}],
            [{"text": "⬅️ Back", "callback_data": f"host:view:{bot_name}"}]
        ]}
        edit_msg(chat_id, msg_id, text, kb)
        answer_cb(cb_id)

    elif data.startswith("host:delete:"):
        bot_name = data.split(":", 2)[2]
        
        if bot_name in running_processes:
            stop_bot(bot_name)
            
        bot_path = os.path.join(HOST_DIR, bot_name)
        try:
            shutil.rmtree(bot_path)
            answer_cb(cb_id, "Bot deleted.", alert=True)
            edit_msg(chat_id, msg_id, "🤖 <b>My Hosted Bots</b>\n\nSelect a bot to manage:", bot_list_menu())
        except Exception as e:
            answer_cb(cb_id, f"Error deleting: {e}", alert=True)

# ==================== BOOT ====================
def main():
    print("[klen] Hosting Bot booting — compass open.")
    
    offset = 0
    while True:
        try:
            res = api_call("getUpdates", {"offset": offset, "timeout": 30})
            if not res or not res.get("ok"):
                time.sleep(3)
                continue
            for upd in res["result"]:
                offset = upd["update_id"] + 1
                if "message" in upd:
                    handle_message(upd["message"])
                elif "callback_query" in upd:
                    handle_callback(upd["callback_query"])
        except KeyboardInterrupt:
            print("\n[klen] stopped.")
            break
        except Exception as e:
            print(f"[loop err] {e}")
            time.sleep(3)

if __name__ == "__main__":
    main()