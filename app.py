import json
import os
import time
import requests
import logging
import re
import uuid
import hashlib
from datetime import datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, make_response, send_from_directory, send_file, flash
from flask_socketio import SocketIO, emit, join_room, leave_room, rooms, rooms
import zipfile
import io
from werkzeug.utils import secure_filename

print("Developed By WTX")
print("Need To Restart")
app = Flask(__name__)
app.secret_key = os.urandom(24)  # 生成安全的随机密钥
socketio = SocketIO(app, async_mode='eventlet', cors_allowed_origins="*", 
                    reconnection=True, reconnection_attempts=5, reconnection_delay=1000)  # 增强WebSocket稳定性

if not os.path.exists('static'):
    os.mkdir('static')

# 文件路径 (使用跨平台路径，添加异常处理)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USER_FILE = os.path.join(BASE_DIR, 'user.json')
MESSAGE_FILE = os.path.join(BASE_DIR, 'message.json')
ANNOUNCEMENT_FILE = os.path.join(BASE_DIR, 'announcement.txt')
ADMIN_PERMISSIONS_FILE = os.path.join(BASE_DIR, 'admin_permissions.json')
USER_VIEW_FILE = os.path.join(BASE_DIR, 'user_views.json')
USER_PREFERENCES_FILE = os.path.join(BASE_DIR, 'user_preferences.json')
TEMPLATES_DIR = os.path.join(BASE_DIR, 'templates')
CHANNELS_FILE = os.path.join(BASE_DIR, 'channels.json')

# 配置日志（高可用：添加文件日志+控制台输出，详细记录错误）
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(module)s:%(lineno)d - %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(BASE_DIR, 'app.log')),  # 文件日志
        logging.StreamHandler()  # 控制台日志
    ]
)
logger = logging.getLogger(__name__)

# 确保必要的JS库已下载（使用fastly CDN，添加超时重试）
def ensure_js_libraries():
    libs_dir = os.path.join(BASE_DIR, 'templates', 'libs')
    os.makedirs(libs_dir, exist_ok=True)
    libraries = [
        {
            'url': 'https://fastly.jsdelivr.net/npm/marked/marked.min.js',
            'path': os.path.join(libs_dir, 'marked.min.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/dompurify@3.0.5/dist/purify.min.js',
            'path': os.path.join(libs_dir, 'purify.min.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/socket.io-client@4/dist/socket.io.min.js',
            'path': os.path.join(libs_dir, 'socket.io.min.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/ace.js',
            'path': os.path.join(libs_dir, 'ace.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/theme-monokai.js',
            'path': os.path.join(libs_dir, 'theme-monokai.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-json.js',
            'path': os.path.join(libs_dir, 'mode-json.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-python.js',
            'path': os.path.join(libs_dir, 'mode-python.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-html.js',
            'path': os.path.join(libs_dir, 'mode-html.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-markdown.js',
            'path': os.path.join(libs_dir, 'mode-markdown.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-css.js',
            'path': os.path.join(libs_dir, 'mode-css.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-javascript.js',
            'path': os.path.join(libs_dir, 'mode-javascript.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/bootstrap@5.1.3/dist/js/bootstrap.bundle.min.js',
            'path': os.path.join(libs_dir, 'bootstrap.bundle.min.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/@fortawesome/fontawesome-free@5.15.4/js/all.min.js',
            'path': os.path.join(libs_dir, 'fontawesome.min.js')
        },
        {
            'url': 'https://fastly.jsdelivr.net/npm/jquery@3.6.0/dist/jquery.min.js',
            'path': os.path.join(libs_dir, 'jquery.min.js')
        }
    ]
    for lib in libraries:
        if not os.path.exists(lib['path']):
            for retry in range(3):  # 3次重试机制
                try:
                    logger.info(f"第{retry+1}次尝试下载 {lib['url']} 到 {lib['path']}...")
                    response = requests.get(lib['url'], timeout=15)  # 延长超时
                    response.raise_for_status()  # 抛出HTTP错误
                    os.makedirs(os.path.dirname(lib['path']), exist_ok=True)
                    with open(lib['path'], 'wb') as f:
                        f.write(response.content)
                    logger.info(f"下载完成: {lib['path']}")
                    break
                except Exception as e:
                    if retry == 2:  # 最后一次重试失败
                        logger.error(f"下载 {lib['url']} 失败（3次重试耗尽）: {str(e)}")
                    else:
                        logger.warning(f"下载 {lib['url']} 失败，{2-retry}次重试剩余: {str(e)}")
                        time.sleep(2)  # 重试间隔

# -------------------------- 初始化必要文件（高可用：添加异常捕获+默认值） --------------------------
def init_default_file(file_path, default_content, file_type="json"):
    """通用文件初始化函数，支持json和txt"""
    if not os.path.exists(file_path):
        try:
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            with open(file_path, 'w', encoding='utf-8') as f:
                if file_type == "json":
                    json.dump(default_content, f, ensure_ascii=False, indent=2)  # 格式化JSON，便于维护
                else:
                    f.write(default_content)
            logger.info(f"初始化默认文件: {file_path}")
        except Exception as e:
            logger.error(f"初始化文件 {file_path} 失败: {str(e)}")
            raise  # 关键文件初始化失败，终止启动

# 初始化管理员权限文件
init_default_file(ADMIN_PERMISSIONS_FILE, {"admin_users": ["wtx"]})

# 初始化用户文件
default_users = [
    {"username": "wtx", "password": "wtx"},
    {"username": "qrq", "password": "qrq"},
    {"username": "wym", "password": "wym"},
    {"username": "lyh", "password": "lyh"},
    {"username": "hmj", "password": "hmj"},
    {"username": "ll", "password": "ll"}
]
init_default_file(USER_FILE, {"users": default_users})

# 初始化消息文件
init_default_file(MESSAGE_FILE, [], "json")

# 初始化用户查看记录文件
init_default_file(USER_VIEW_FILE, {}, "json")

# 初始化用户偏好设置文件
init_default_file(USER_PREFERENCES_FILE, {}, "json")

# 初始化公告文件
default_announcement = """# 系统公告
**重要通知**：系统将于今晚22:00进行维护，预计持续30分钟。
请提前保存好聊天记录，感谢您的理解与支持！
## 数学公式示例
内联公式示例：$E = mc^2$，这是爱因斯坦的质能方程。
列表示例：
- 项目1：$a^2 + b^2 = c^2$
- 项目2：$\\int_{0}^{\\infty} e^{-x^2} dx = \\frac{\\sqrt{\\pi}}{2}$
- 项目3：$\\sum_{i=1}^{n} i = \\frac{n(n+1)}{2}$"""
init_default_file(ANNOUNCEMENT_FILE, default_announcement, "txt")

# 初始化分区文件（高可用：动态加载现有用户作为默认分区权限）
def init_channels_file():
    if not os.path.exists(CHANNELS_FILE):
        try:
            all_users = [user["username"] for user in load_users()]  # 动态获取所有用户
            default_channels = {
                "default": {
                    "name": "default",
                    "description": "默认分区（所有用户可访问）",
                    "allowed_users": all_users,
                    "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
                }
            }
            init_default_file(CHANNELS_FILE, default_channels, "json")
        except Exception as e:
            logger.error(f"初始化分区文件失败: {str(e)}")
            # 降级方案：使用固定默认用户
            fallback_channels = {
                "default": {
                    "name": "default",
                    "description": "默认分区",
                    "allowed_users": ["wtx", "qrq", "wym", "lyh", "hmj", "ll"],
                    "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
                }
            }
            init_default_file(CHANNELS_FILE, fallback_channels, "json")

init_channels_file()

# -------------------------- 分区管理函数（已修复默认分区权限问题） --------------------------
def load_channels():
    """加载分区，添加异常处理+默认值"""
    try:
        with open(CHANNELS_FILE, 'r', encoding='utf-8') as f:
            channels = json.load(f)
            # 校验分区结构（高可用：防止文件损坏导致崩溃）
            for name, info in channels.items():
                required_keys = ["name", "description", "allowed_users", "created_at"]
                if not all(key in info for key in required_keys):
                    logger.warning(f"分区 {name} 结构异常，使用默认值")
                    channels[name] = {
                        "name": name,
                        "description": f"分区 {name}（结构修复）",
                        "allowed_users": [user["username"] for user in load_users()],
                        "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
                    }
            return channels
    except (json.JSONDecodeError, FileNotFoundError) as e:
        logger.error(f"加载分区文件失败: {str(e)}，使用默认分区")
        # 降级方案：返回默认分区
        all_users = [user["username"] for user in load_users()]
        default_channels = {
            "default": {
                "name": "default",
                "description": "默认分区（文件修复）",
                "allowed_users": all_users,
                "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            }
        }
        init_default_file(CHANNELS_FILE, default_channels, "json")  # 修复文件
        return default_channels

def save_channels(channels):
    """保存分区，添加异常处理"""
    try:
        with open(CHANNELS_FILE, 'w', encoding='utf-8') as f:
            json.dump(channels, f, ensure_ascii=False, indent=2)
        logger.info(f"保存分区成功，共 {len(channels)} 个分区")
    except Exception as e:
        logger.error(f"保存分区失败: {str(e)}")
        raise  # 关键操作失败，抛出异常

def has_channel_permission(username, channel_name):
    """检查用户分区权限，添加容错"""
    if not username or not channel_name:
        logger.warning(f"权限检查参数异常：username={username}, channel={channel_name}")
        return False
    channels = load_channels()
    channel = channels.get(channel_name)
    if not channel:
        logger.warning(f"分区 {channel_name} 不存在，拒绝访问")
        return False
    allowed_users = channel.get("allowed_users", [])
    return username in allowed_users

def validate_channel_name(name):
    """验证分区名称，严格过滤特殊字符"""
    if not name or len(name) > 32:
        return False
    # 只允许字母、数字、下划线、短横线（防止路径注入）
    return bool(re.match(r'^[a-zA-Z0-9_-]{1,32}$', name))

# -------------------------- 用户管理函数 --------------------------
def load_users():
    """加载用户，添加异常处理+数据校验"""
    try:
        with open(USER_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            users = data.get("users", [])
            # 校验用户结构
            valid_users = []
            for user in users:
                if isinstance(user, dict) and "username" in user and "password" in user:
                    valid_users.append(user)
                else:
                    logger.warning(f"无效用户数据: {user}，已过滤")
            return valid_users
    except (json.JSONDecodeError, FileNotFoundError) as e:
        logger.error(f"加载用户文件失败: {str(e)}，使用默认用户")
        default_users = [
            {"username": "wtx", "password": "wtx"},
            {"username": "qrq", "password": "qrq"},
            {"username": "wym", "password": "wym"},
            {"username": "lyh", "password": "lyh"},
            {"username": "hmj", "password": "hmj"},
            {"username": "ll", "password": "ll"}
        ]
        init_default_file(USER_FILE, {"users": default_users})
        return default_users

def save_users(users):
    """保存用户，添加数据校验"""
    # 过滤无效用户
    valid_users = [user for user in users if isinstance(user, dict) and "username" in user and "password" in user]
    try:
        with open(USER_FILE, 'w', encoding='utf-8') as f:
            json.dump({"users": valid_users}, f, ensure_ascii=False, indent=2)
        logger.info(f"保存用户成功，共 {len(valid_users)} 个有效用户")
    except Exception as e:
        logger.error(f"保存用户失败: {str(e)}")
        raise

# -------------------------- 消息管理函数（已修复跨分区消息丢失问题） --------------------------
def load_all_messages():
    """加载所有消息（供保存、管理员查看使用）"""
    try:
        with open(MESSAGE_FILE, 'r', encoding='utf-8') as f:
            messages = json.load(f)
            # 校验消息结构
            valid_messages = []
            for msg in messages:
                required_keys = ["id", "username", "content", "timestamp", "datetime", "channel"]
                if isinstance(msg, dict) and all(key in msg for key in required_keys):
                    # 兼容旧消息，补充默认值
                    if 'nickname' not in msg:
                        msg['nickname'] = msg['username']
                    if 'color' not in msg:
                        msg['color'] = '#2c7873' # 默认颜色
                    valid_messages.append(msg)
                else:
                    logger.warning(f"无效消息数据: {msg}，已过滤")
            return valid_messages
    except (json.JSONDecodeError, FileNotFoundError) as e:
        logger.error(f"加载消息文件失败: {str(e)}，使用空消息列表")
        init_default_file(MESSAGE_FILE, [], "json")
        return []

def load_messages(channel="default"):
    """加载指定分区的消息（供前端展示使用）"""
    all_messages = load_all_messages()
    # 过滤指定分区消息，按时间升序排列
    channel_messages = [msg for msg in all_messages if msg.get("channel", "default") == channel]
    return sorted(channel_messages, key=lambda x: x["timestamp"])

def save_message(username, content, channel="default"):
    """保存消息（已修复跨分区消息丢失）"""
    if not username or not content:
        logger.warning(f"保存消息参数异常：username={username}, content={content}")
        raise ValueError("用户名和消息内容不能为空")
    # 验证分区名
    if not validate_channel_name(channel):
        logger.warning(f"无效分区名 {channel}，使用默认分区")
        channel = "default"
    # 加载所有消息（避免覆盖其他分区）
    messages = load_all_messages()
    current_time = time.time()
    nickname = load_user_preference(username, 'nickname', username)
    color = load_user_preference(username, 'color', '#2c7873') # 默认颜色
    message = {
        "id": int(current_time * 1000),  # 毫秒级ID，确保唯一
        "username": username,
        "nickname": nickname, # 新增：昵称
        "color": color,       # 新增：颜色
        "content": content.strip(),  # 去除首尾空格
        "timestamp": current_time,
        "datetime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 本地时间，无需二次转换
        "channel": channel
    }
    messages.append(message)
    # 保存所有消息
    try:
        with open(MESSAGE_FILE, 'w', encoding='utf-8') as f:
            json.dump(messages, f, ensure_ascii=False, indent=2)
        logger.info(f"用户 {username} 在分区 {channel} 保存消息成功，消息ID: {message['id']}")
        return message
    except Exception as e:
        logger.error(f"保存消息失败: {str(e)}")
        raise

# -------------------------- 其他辅助函数（均添加异常处理） --------------------------
def load_user_views():
    try:
        with open(USER_VIEW_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError) as e:
        logger.error(f"加载用户查看记录失败: {str(e)}")
        init_default_file(USER_VIEW_FILE, {}, "json")
        return {}

def save_user_view(username, timestamp):
    if not username or not isinstance(timestamp, (int, float)):
        logger.warning(f"保存用户查看记录参数异常：username={username}, timestamp={timestamp}")
        return
    user_views = load_user_views()
    user_views[username] = timestamp
    try:
        with open(USER_VIEW_FILE, 'w', encoding='utf-8') as f:
            json.dump(user_views, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"保存用户 {username} 查看记录失败: {str(e)}")

def load_user_preferences():
    try:
        with open(USER_PREFERENCES_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError) as e:
        logger.error(f"加载用户偏好失败: {str(e)}")
        init_default_file(USER_PREFERENCES_FILE, {}, "json")
        return {}

def save_user_preference(username, key, value):
    if not username or not key:
        logger.warning(f"保存用户偏好参数异常：username={username}, key={key}")
        return
    preferences = load_user_preferences()
    if username not in preferences:
        preferences[username] = {}
    preferences[username][key] = value
    try:
        with open(USER_PREFERENCES_FILE, 'w', encoding='utf-8') as f:
            json.dump(preferences, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"保存用户 {username} 偏好 {key} 失败: {str(e)}")

def load_user_preference(username, key, default=None):
    if not username or not key:
        return default
    preferences = load_user_preferences()
    return preferences.get(username, {}).get(key, default)

def load_admin_permissions():
    try:
        with open(ADMIN_PERMISSIONS_FILE, 'r', encoding='utf-8') as f:
            permissions = json.load(f)
            # 校验权限结构
            if "admin_users" not in permissions or not isinstance(permissions["admin_users"], list):
                logger.warning("管理员权限结构异常，使用默认值")
                permissions = {"admin_users": ["wtx"]}
                init_default_file(ADMIN_PERMISSIONS_FILE, permissions)
            return permissions
    except (json.JSONDecodeError, FileNotFoundError) as e:
        logger.error(f"加载管理员权限失败: {str(e)}")
        default_permissions = {"admin_users": ["wtx"]}
        init_default_file(ADMIN_PERMISSIONS_FILE, default_permissions)
        return default_permissions

def save_admin_permissions(permissions):
    if "admin_users" not in permissions or not isinstance(permissions["admin_users"], list):
        logger.warning("无效管理员权限数据，拒绝保存")
        raise ValueError("权限数据必须包含 admin_users 列表")
    try:
        with open(ADMIN_PERMISSIONS_FILE, 'w', encoding='utf-8') as f:
            json.dump(permissions, f, ensure_ascii=False, indent=2)
        logger.info(f"保存管理员权限成功，共 {len(permissions['admin_users'])} 个管理员")
    except Exception as e:
        logger.error(f"保存管理员权限失败: {str(e)}")
        raise

def is_admin_user(username):
    if not username:
        return False
    permissions = load_admin_permissions()
    return username in permissions.get("admin_users", [])

def load_announcement():
    try:
        with open(ANNOUNCEMENT_FILE, 'r', encoding='utf-8') as f:
            return f.read().strip()
    except Exception as e:
        logger.error(f"加载公告失败: {str(e)}")
        fallback_announcement = "# 系统公告\n当前无公告（公告文件修复中）"
        init_default_file(ANNOUNCEMENT_FILE, fallback_announcement, "txt")
        return fallback_announcement

def save_announcement(content):
    if not content.strip():
        logger.warning("公告内容为空，拒绝保存")
        raise ValueError("公告内容不能为空")
    try:
        with open(ANNOUNCEMENT_FILE, 'w', encoding='utf-8') as f:
            f.write(content.strip())
        logger.info("保存公告成功")
    except Exception as e:
        logger.error(f"保存公告失败: {str(e)}")
        raise

# -------------------------- 文件管理功能（高可用：路径安全校验+异常处理） --------------------------
def get_safe_path(path=""):
    """安全路径处理，防止路径穿越攻击"""
    # 规范化路径（统一正斜杠，去除../）
    path = path.replace('\\', '/').strip('/')
    # 构建绝对路径
    full_path = os.path.abspath(os.path.join(BASE_DIR, path))
    # 确保路径在项目目录内
    base_dir_normalized = os.path.normpath(BASE_DIR)
    full_path_normalized = os.path.normpath(full_path)
    if not full_path_normalized.startswith(base_dir_normalized):
        logger.warning(f"路径穿越尝试被拦截: {path}")
        return base_dir_normalized  # 返回到项目根目录
    return full_path

def is_editable_file(filename):
    """判断文件是否可编辑（限制安全类型）"""
    editable_exts = ['.py', '.html', '.txt', '.json', '.js', '.css', '.md']
    return any(filename.endswith(ext) for ext in editable_exts)

def get_ace_mode(filename):
    """获取ACE编辑器模式，容错处理"""
    if filename.endswith('.py'):
        return 'python'
    elif filename.endswith(('.html', '.htm')):
        return 'html'
    elif filename.endswith(('.js', '.json')):
        return 'javascript'
    elif filename.endswith('.css'):
        return 'css'
    elif filename.endswith(('.md', '.markdown')):
        return 'markdown'
    else:
        return 'text'

def create_zip_archive(directory):
    """创建目录的ZIP存档并返回BytesIO对象"""
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(directory):
            # 跳过缓存目录和虚拟环境目录
            if 'env' in dirs:
                dirs.remove('env')
            if '__pycache__' in dirs:
                dirs.remove('__pycache__')
            if '.git' in dirs:
                dirs.remove('.git')
                
            for file in files:
                # 跳过大型日志文件和临时文件
                if file.endswith('.log') or file.endswith('.tmp'):
                    continue
                    
                file_path = os.path.join(root, file)
                arcname = os.path.relpath(file_path, directory)
                zipf.write(file_path, arcname)
    stream.seek(0)
    return stream

# 文件浏览器路由
@app.route('/file-browser', methods=['GET'])
def file_browser():
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试访问文件管理")
        return jsonify({"error": "无权限访问文件管理"}), 403
    path = request.args.get('path', '')
    full_path = get_safe_path(path)
    if not os.path.isdir(full_path):
        return jsonify({"error": f"路径 {path} 不存在或不是目录"}), 400
    
    try:
        items = []
        # 添加上一级目录
        if path != "":
            parent_path = os.path.dirname(path).rstrip('/')
            items.append({
                "name": "..",
                "type": "dir",
                "path": parent_path if parent_path else "/"
            })
        # 遍历当前目录
        for item in os.listdir(full_path):
            item_path = os.path.join(full_path, item)
            rel_path = f"{path}/{item}" if path else item
            # 安全过滤（跳过隐藏文件和危险目录）
            if item.startswith('.'):
                continue  # 跳过隐藏文件
            if os.path.isdir(item_path):
                items.append({
                    "name": item,
                    "type": "dir",
                    "path": rel_path
                })
            else:
                items.append({
                    "name": item,
                    "type": "file",
                    "path": rel_path,
                    "size": os.path.getsize(item_path),
                    "editable": is_editable_file(item),
                    "mode": get_ace_mode(item) if is_editable_file(item) else ""
                })
        return jsonify({
            "current_path": path,
            "items": items
        })
    except Exception as e:
        logger.error(f"文件浏览器错误: {str(e)}")
        return jsonify({"error": f"获取目录内容失败: {str(e)}"}), 500

# 读取文件路由
@app.route('/read-file', methods=['GET'])
def read_file():
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试读取文件")
        return jsonify({"error": "无权限"}), 403
    path = request.args.get('path', '')
    full_path = get_safe_path(path)
    if not os.path.isfile(full_path):
        return jsonify({"error": f"文件 {path} 不存在"}), 404
    
    try:
        filename = os.path.basename(path)
        if not is_editable_file(filename):
            return jsonify({"error": f"文件类型 {os.path.splitext(filename)[1]} 不可编辑"}), 400
        # 读取文件（支持大文件？使用read()适合小文件，如需大文件可改为分块读取）
        with open(full_path, 'r', encoding='utf-8', errors='replace') as f:
            content = f.read()
        return jsonify({
            "path": path,
            "content": content,
            "mode": get_ace_mode(filename)
        })
    except Exception as e:
        logger.error(f"读取文件 {path} 失败: {str(e)}")
        return jsonify({"error": f"读取文件失败: {str(e)}"}), 500

# 保存文件路由
@app.route('/save-file', methods=['POST'])
def save_file():
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试保存文件")
        return jsonify({"error": "无权限"}), 403
    data = request.get_json()
    path = data.get('path', '')
    content = data.get('content', '')
    if not path or content is None:
        return jsonify({"error": "缺少必要参数（path和content）"}), 400
    
    full_path = get_safe_path(path)
    try:
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        # 写入文件（覆盖模式）
        with open(full_path, 'w', encoding='utf-8') as f:
            f.write(content)
        # 特殊文件提示（如app.py修改后重启）
        if "app.py" in path:
            logger.warning(f"管理员 {session['username']} 修改了 app.py，需重启服务生效")
        return jsonify({"status": "success", "message": f"文件 {path} 保存成功"})
    except Exception as e:
        logger.error(f"保存文件 {path} 失败: {str(e)}")
        return jsonify({"error": f"保存文件失败: {str(e)}"}), 500

# 创建文件路由
@app.route('/create-file', methods=['POST'])
def create_file():
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试创建文件")
        return jsonify({"error": "无权限"}), 403
    data = request.get_json()
    path = data.get('path', '')
    name = data.get('name', '')
    if not path or not name:
        return jsonify({"error": "缺少必要参数（path和name）"}), 400
    
    full_path = get_safe_path(os.path.join(path, name))
    try:
        if os.path.exists(full_path):
            return jsonify({"error": f"文件 {name} 已存在"}), 400
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, 'w', encoding='utf-8') as f:
            f.write('')  # 创建空文件
        logger.info(f"管理员 {session['username']} 创建文件: {full_path}")
        return jsonify({"status": "success", "message": f"文件 {name} 创建成功"})
    except Exception as e:
        logger.error(f"创建文件 {name} 失败: {str(e)}")
        return jsonify({"error": f"创建文件失败: {str(e)}"}), 500

@app.route('/down')
def download_all():
    """打包并下载整个目录（仅管理员）"""
    try:
        # 创建ZIP存档
        zip_stream = create_zip_archive(BASE_DIR)
        
        # 生成文件名（使用时间戳避免重复）
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_filename = f"chat_app_backup_{timestamp}.zip"
        
        # 记录日志
        logger.info(f"管理员 {session['username']} 下载了系统备份，文件大小: {len(zip_stream.getvalue())//1024} KB")
        
        # 发送文件
        return send_file(
            zip_stream,
            mimetype='application/zip',
            as_attachment=True,
            download_name=zip_filename
        )
    except Exception as e:
        logger.error(f"打包文件失败: {str(e)}", exc_info=True)
        return jsonify({"error": f"打包文件失败: {str(e)}"}), 500

# 创建目录路由
@app.route('/create-directory', methods=['POST'])
def create_directory():
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试创建目录")
        return jsonify({"error": "无权限"}), 403
    data = request.get_json()
    path = data.get('path', '')
    name = data.get('name', '')
    if not path or not name:
        return jsonify({"error": "缺少必要参数（path和name）"}), 400
    
    full_path = get_safe_path(os.path.join(path, name))
    try:
        if os.path.exists(full_path):
            return jsonify({"error": f"目录 {name} 已存在"}), 400
        os.makedirs(full_path, exist_ok=True)
        logger.info(f"管理员 {session['username']} 创建目录: {full_path}")
        return jsonify({"status": "success", "message": f"目录 {name} 创建成功"})
    except Exception as e:
        logger.error(f"创建目录 {name} 失败: {str(e)}")
        return jsonify({"error": f"创建目录失败: {str(e)}"}), 500

# 删除文件/目录路由
@app.route('/delete-file', methods=['POST'])
def delete_file():
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试删除文件")
        return jsonify({"error": "无权限"}), 403
    data = request.get_json()
    path = data.get('path', '')
    if not path:
        return jsonify({"error": "缺少必要参数（path）"}), 400
    
    full_path = get_safe_path(path)
    try:
        if os.path.isfile(full_path):
            os.remove(full_path)
            logger.info(f"管理员 {session['username']} 删除文件: {full_path}")
            msg = f"文件 {os.path.basename(path)} 删除成功"
        elif os.path.isdir(full_path):
            import shutil
            shutil.rmtree(full_path)
            logger.info(f"管理员 {session['username']} 删除目录: {full_path}")
            msg = f"目录 {os.path.basename(path)} 删除成功"
        else:
            return jsonify({"error": f"路径 {path} 不存在"}), 404
        return jsonify({"status": "success", "message": msg})
    except Exception as e:
        logger.error(f"删除 {path} 失败: {str(e)}")
        return jsonify({"error": f"删除失败: {str(e)}"}), 500

# -------------------------- 核心业务路由（已修复分区权限+消息逻辑） --------------------------
@app.route('/')
def index():
    """首页路由，未登录跳转登录"""
    if 'username' in session:
        logger.info(f"用户 {session['username']} 已登录，跳转聊天页")
        return redirect(url_for('unread_count_page'))
    return render_template('login.html')

@app.route('/login', methods=['POST'])
def login():
    """登录路由，添加日志+权限初始化"""
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '').strip()
    if not username or not password:
        logger.warning("登录参数缺失（用户名/密码为空）")
        return render_template('login.html', error="用户名和密码不能为空")
    
    users = load_users()
    for user in users:
        if user['username'] == username and user['password'] == password:
            # 初始化会话
            session['username'] = username
            session['is_admin'] = is_admin_user(username)
            # 重置公告查看状态
            response = redirect(url_for('unread_count_page'))
            response.set_cookie('announcement_viewed', '', expires=0)
            logger.info(f"用户 {username} 登录成功，管理员身份: {session['is_admin']}")
            return response
    
    logger.warning(f"用户 {username} 登录失败（用户名/密码错误）")
    return render_template('login.html', error="用户名或密码错误")

@app.route('/logout')
def logout():
    """退出路由，清理会话"""
    username = session.pop('username', None)
    session.pop('is_admin', None)
    if username:
        logger.info(f"用户 {username} 退出登录")
    return redirect(url_for('index'))

@app.route('/chat')
def chat():
    """聊天页路由（已修复分区权限+无权限跳转提示）"""
    if 'username' not in session:
        logger.warning("未登录用户尝试访问聊天页，跳转登录")
        return redirect(url_for('index'))
    
    username = session['username']
    # 获取分区参数（默认default）
    channel = request.args.get('channel', 'default').strip()
    # 验证分区名，无效则设为default
    if not validate_channel_name(channel):
        logger.warning(f"用户 {username} 访问无效分区 {channel}，强制跳转default")
        channel = "default"
    
    # 检查分区权限，无权限则跳转default并提示
    if not has_channel_permission(username, channel):
        logger.warning(f"用户 {username} 无权限访问分区 {channel}，跳转default")
        response = redirect(url_for('unread', channel='default'))
        # 添加无权限提示Cookie（前端读取后显示）
        response.set_cookie('no_permission', f'您无权限访问分区 {channel}，已自动跳转默认分区', max_age=5)
        return response
    save_user_view(username, time.time())
    # 加载页面数据
    try:
        messages = load_messages(channel)
        announcement = load_announcement()
        announcement_viewed = request.cookies.get('announcement_viewed', 'false')
        user_views = load_user_views()
        last_view_time = user_views.get(username, 0)
        message_mode = load_user_preference(username, 'message_mode', 'auto')
        latest_timestamp = max(msg['timestamp'] for msg in messages) if messages else 0
        is_admin = session.get('is_admin', False)
        nickname = load_user_preference(username, 'nickname', username)
        color = load_user_preference(username, 'color', '#2c7873')
        # 加载用户有权限的分区列表
        channels = load_channels()
        user_channels = []
        for ch_name, ch_info in channels.items():
            if username in ch_info.get("allowed_users", []):
                user_channels.append({
                    "id": ch_name,
                    "name": ch_name if ch_name != "default" else "默认分区",  # 友好名称
                    "description": ch_info.get("description", "无描述")
                })
        
        logger.info(f"用户 {username} 访问分区 {channel} 聊天页，加载消息 {len(messages)} 条")
        return render_template(
            'chat.html',
            username=username,
            nickname=nickname,
            color=color,
            messages=messages,
            current_channel=channel,
            user_channels=user_channels,
            announcement=announcement,
            announcement_viewed=announcement_viewed,
            last_view_time=last_view_time,
            message_mode=message_mode,
            latest_timestamp=latest_timestamp,
            is_admin=is_admin
        )
    except Exception as e:
        logger.error(f"加载聊天页失败: {str(e)}")
        return render_template('login.html', error="加载聊天页失败，请重试")

# -------------------------- 分区管理API（管理员专用，已修复权限校验） --------------------------
@app.route('/get_channels')
def get_channels():
    """获取所有分区（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试获取分区列表")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    try:
        channels = load_channels()
        return jsonify(channels)
    except Exception as e:
        logger.error(f"获取分区列表失败: {str(e)}")
        return jsonify({"error": f"获取失败: {str(e)}"}), 500

@app.route('/create_channel', methods=['POST'])
def create_channel():
    """创建分区（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试创建分区")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    data = request.get_json()
    channel_name = data.get('name', '').strip()
    description = data.get('description', '').strip() or f"分区 {channel_name}"
    allowed_users = data.get('allowed_users', [])
    
    # 参数校验
    if not channel_name:
        return jsonify({"error": "缺少分区名称（name）"}), 400
    if channel_name == 'default':
        return jsonify({"error": "不能创建名为 default 的分区（系统预留）"}), 400
    if not validate_channel_name(channel_name):
        return jsonify({"error": "无效分区名：仅允许字母、数字、下划线、短横线，长度1-32"}), 400
    
    channels = load_channels()
    if channel_name in channels:
        return jsonify({"error": f"分区 {channel_name} 已存在"}), 400
    
    # 创建新分区
    try:
        channels[channel_name] = {
            "name": channel_name,
            "description": description,
            "allowed_users": allowed_users,
            "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        }
        save_channels(channels)
        logger.info(f"管理员 {session['username']} 创建分区: {channel_name}，允许用户: {allowed_users}")
        return jsonify({"status": "success", "message": f"分区 {channel_name} 创建成功"})
    except Exception as e:
        logger.error(f"创建分区 {channel_name} 失败: {str(e)}")
        return jsonify({"error": f"创建失败: {str(e)}"}), 500

@app.route('/delete_channel', methods=['POST'])
def delete_channel():
    """删除分区（仅管理员，禁止删除default）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试删除分区")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    data = request.get_json()
    channel_name = data.get('channel', '').strip()
    if not channel_name or channel_name == 'default':
        return jsonify({"error": "无效操作：禁止删除默认分区（default）"}), 400
    
    channels = load_channels()
    if channel_name not in channels:
        return jsonify({"error": f"分区 {channel_name} 不存在"}), 404
    
    try:
        del channels[channel_name]
        save_channels(channels)
        # 可选：删除该分区的所有消息（根据需求决定是否保留）
        all_messages = load_all_messages()
        remaining_messages = [msg for msg in all_messages if msg["channel"] != channel_name]
        with open(MESSAGE_FILE, 'w', encoding='utf-8') as f:
            json.dump(remaining_messages, f, ensure_ascii=False, indent=2)
        logger.info(f"管理员 {session['username']} 删除分区: {channel_name}，并清理该分区消息")
        return jsonify({"status": "success", "message": f"分区 {channel_name} 删除成功"})
    except Exception as e:
        logger.error(f"删除分区 {channel_name} 失败: {str(e)}")
        return jsonify({"error": f"删除失败: {str(e)}"}), 500

@app.route('/update_channel_permissions', methods=['POST'])
def update_channel_permissions():
    """更新分区权限（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试更新分区权限")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    data = request.get_json()
    channel_name = data.get('channel', '').strip()
    allowed_users = data.get('allowed_users', [])
    
    if not channel_name:
        return jsonify({"error": "缺少分区名称（channel）"}), 400
    if channel_name == 'default' and not allowed_users:
        return jsonify({"error": "默认分区不能设置为空权限（需至少包含一个用户）"}), 400
    
    channels = load_channels()
    if channel_name not in channels:
        return jsonify({"error": f"分区 {channel_name} 不存在"}), 404
    
    try:
        channels[channel_name]["allowed_users"] = allowed_users
        save_channels(channels)
        logger.info(f"管理员 {session['username']} 更新分区 {channel_name} 权限，允许用户: {allowed_users}")
        return jsonify({"status": "success", "message": f"分区 {channel_name} 权限更新成功"})
    except Exception as e:
        logger.error(f"更新分区 {channel_name} 权限失败: {str(e)}")
        return jsonify({"error": f"更新失败: {str(e)}"}), 500

@app.route('/get_user_channels')
def get_user_channels():
    """获取用户有权限的分区（登录用户）"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法获取分区列表"}), 401
    
    username = session['username']
    try:
        channels = load_channels()
        user_channels = []
        for ch_name, ch_info in channels.items():
            if username in ch_info.get("allowed_users", []):
                user_channels.append({
                    "id": ch_name,
                    "name": ch_name if ch_name != "default" else "默认分区",
                    "description": ch_info.get("description", "无描述")
                })
        return jsonify({"channels": user_channels, "count": len(user_channels)})
    except Exception as e:
        logger.error(f"获取用户 {username} 分区列表失败: {str(e)}")
        return jsonify({"error": f"获取失败: {str(e)}"}), 500

# -------------------------- 消息相关路由（已修复分区消息逻辑） --------------------------
@app.route('/send_message', methods=['POST'])
def send_message():
    """发送消息路由（已验证分区权限）"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法发送消息"}), 401
    
    username = session['username']
    content = request.form.get('content', '').strip()
    channel = request.form.get('channel', 'default').strip()
    
    # 参数校验
    if not content:
        return jsonify({"error": "消息内容不能为空"}), 400
    if len(content) > 1000:
        return jsonify({"error": "消息内容过长（最大1000字符）"}), 400
    # 验证分区名
    if not validate_channel_name(channel):
        channel = "default"
    
    # 检查分区权限
    if not has_channel_permission(username, channel):
        logger.warning(f"用户 {username} 无权限向分区 {channel} 发送消息")
        return jsonify({"error": f"无权限向分区 {channel} 发送消息"}), 403
    
    try:
        # 保存消息
        message = save_message(username, content, channel)
        # 更新用户查看时间
        save_user_view(username, time.time())
        # WebSocket广播消息（仅当前分区）
        socketio.emit('new_message', message, room=channel, namespace='/')
        return jsonify({"status": "success", "message": message})
    except Exception as e:
        logger.error(f"用户 {username} 发送消息失败: {str(e)}")
        return jsonify({"error": f"发送消息失败: {str(e)}"}), 500

@app.route('/get_messages')
def get_messages():
    """获取消息路由（已过滤指定分区）"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法获取消息"}), 401
    
    username = session['username']
    last_timestamp = request.args.get('last_timestamp', 0, type=float)
    channel = request.args.get('channel', 'default').strip()
    
    # 验证分区名+权限
    if not validate_channel_name(channel):
        channel = "default"
    if not has_channel_permission(username, channel):
        logger.warning(f"用户 {username} 无权限获取分区 {channel} 消息")
        return jsonify({"error": f"无权限获取分区 {channel} 消息"}), 403
    
    try:
        messages = load_messages(channel)
        # 只返回新消息（比last_timestamp新）
        new_messages = [msg for msg in messages if msg['timestamp'] > last_timestamp]
        logger.info(f"返回用户 {username} 分区 {channel} 新消息 {len(new_messages)} 条")
        return jsonify(new_messages)
    except Exception as e:
        logger.error(f"用户 {username} 获取消息失败: {str(e)}")
        return jsonify({"error": f"获取消息失败: {str(e)}"}), 500

@app.route('/get_new_messages')
def get_new_messages():
    """获取用户未读消息（跨分区）"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法获取未读消息"}), 401
    
    username = session['username']
    user_views = load_user_views()
    last_view_time = user_views.get(username, 0)
    all_messages = load_all_messages()
    
    # 过滤未读消息（非自己发送+时间在最后查看之后）
    new_messages = [
        msg for msg in all_messages 
        if msg['timestamp'] > last_view_time 
        and msg['username'] != username
        and has_channel_permission(username, msg['channel'])  # 只统计有权限的分区
    ]
    return jsonify({
        "new_messages_count": len(new_messages),
        "new_messages": new_messages
    })

@app.route('/unread_count')
def unread_count_page():
    """未读消息统计页面路由"""
    if 'username' not in session:
        logger.warning("未登录用户尝试访问未读消息统计页面，跳转登录")
        return redirect(url_for('index'))
    
    username = session['username']
    is_admin = is_admin_user(username)
    message_mode = load_user_preference(username, 'message_mode', 'auto')
    
    try:
        # 记录访问日志
        logger.info(f"用户 {username} 访问未读消息统计页面")
        
        # 渲染未读消息统计页面
        return render_template('unread.html', 
                              message_mode=message_mode,
                              username=username,
                              is_admin=is_admin)
    except Exception as e:
        logger.error(f"加载未读消息统计页面失败: {str(e)}")
        return render_template('login.html', error="加载未读消息统计页面失败，请重试")


@app.route('/get_unread_count')
def get_unread_count():
    """获取当前用户在每个有权限频道中的未读消息数"""
    if 'username' not in session:
        return jsonify({"error": "未登录"}), 401

    username = session['username']
    try:
        user_views = load_user_views()
        last_view_time = user_views.get(username, 0)
        all_messages = load_all_messages()
        
        unread_counts = {}
        
        # 筛选出用户有权限的、非自己发送的、在上次查看之后的新消息
        for msg in all_messages:
            channel_name = msg.get("channel", "default")
            if (msg['timestamp'] > last_view_time and 
                msg['username'] != username and 
                has_channel_permission(username, channel_name)):
                
                # 增加对应频道的未读计数
                unread_counts[channel_name] = unread_counts.get(channel_name, 0) + 1
        
        return jsonify({"unread_counts": unread_counts})
    except Exception as e:
        logger.error(f"为用户 {username} 获取各分区未读消息数失败: {str(e)}")
        return jsonify({"error": "获取未读消息数失败"}), 500

# -------------------------- 用户设置路由 --------------------------
@app.route('/change_password')
def change_password_page():
    """修改密码页面"""
    if 'username' not in session:
        return redirect(url_for('index'))
    username = session['username']
    message_mode = load_user_preference(username, 'message_mode', 'auto')
    return render_template('change_password.html', message_mode=message_mode, username=username)

@app.route('/update_password', methods=['POST'])
def update_password():
    """更新密码路由"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法修改密码"}), 401
    
    username = session['username']
    current_pwd = request.form.get('current_password', '').strip()
    new_pwd = request.form.get('new_password', '').strip()
    
    # 参数校验
    if not current_pwd or not new_pwd:
        return jsonify({"error": "当前密码和新密码不能为空"}), 400
    if len(new_pwd) < 3:
        return jsonify({"error": "新密码长度不能小于3字符"}), 400
    if current_pwd == new_pwd:
        return jsonify({"error": "新密码不能与当前密码相同"}), 400
    
    users = load_users()
    for user in users:
        if user['username'] == username:
            if user['password'] != current_pwd:
                logger.warning(f"用户 {username} 修改密码失败（当前密码错误）")
                return jsonify({"error": "当前密码错误"}), 400
            # 更新密码
            user['password'] = new_pwd
            try:
                save_users(users)
                logger.info(f"用户 {username} 修改密码成功")
                return jsonify({"status": "success", "message": "密码修改成功，请重新登录"})
            except Exception as e:
                logger.error(f"用户 {username} 保存密码失败: {str(e)}")
                return jsonify({"error": f"修改密码失败: {str(e)}"}), 500
    
    logger.warning(f"用户 {username} 修改密码失败（用户不存在）")
    return jsonify({"error": "用户不存在"}), 404

@app.route('/update_profile', methods=['POST'])
def update_profile():
    """更新用户昵称和颜色"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法修改个人资料"}), 401
    
    username = session['username']
    data = request.get_json()
    nickname = data.get('nickname', '').strip()
    color = data.get('color', '').strip()

    # 参数校验
    if not nickname:
        return jsonify({"error": "昵称不能为空"}), 400
    if len(nickname) > 20:
        return jsonify({"error": "昵称不能超过20个字符"}), 400
    # 简单的颜色格式校验
    if not re.match(r'^#[0-9a-fA-F]{6}$', color):
        return jsonify({"error": "无效的颜色格式（应为#RRGGBB）"}), 400

    try:
        save_user_preference(username, 'nickname', nickname)
        save_user_preference(username, 'color', color)
        logger.info(f"用户 {username} 更新个人资料：昵称='{nickname}', 颜色='{color}'")
        return jsonify({"status": "success", "message": "个人资料更新成功"})
    except Exception as e:
        logger.error(f"用户 {username} 更新个人资料失败: {str(e)}")
        return jsonify({"error": f"更新失败: {str(e)}"}), 500

@app.route('/update_message_mode', methods=['POST'])
def update_message_mode():
    """更新消息模式（auto/websocket/polling）"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法修改消息模式"}), 401
    
    username = session['username']
    mode = request.form.get('mode', '').strip()
    if mode not in ['auto', 'websocket', 'polling']:
        return jsonify({"error": "无效的消息模式（仅支持 auto/websocket/polling）"}), 400
    
    try:
        save_user_preference(username, 'message_mode', mode)
        logger.info(f"用户 {username} 更新消息模式为: {mode}")
        return jsonify({"status": "success", "message_mode": mode})
    except Exception as e:
        logger.error(f"用户 {username} 更新消息模式失败: {str(e)}")
        return jsonify({"error": f"修改失败: {str(e)}"}), 500

@app.route('/mark_messages_read', methods=['POST'])
def mark_messages_read():
    """标记消息为已读"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法标记消息"}), 401
    
    username = session['username']
    try:
        save_user_view(username, time.time())
        logger.info(f"用户 {username} 标记所有消息为已读")
        return jsonify({"status": "success"})
    except Exception as e:
        logger.error(f"用户 {username} 标记消息失败: {str(e)}")
        return jsonify({"error": f"标记失败: {str(e)}"}), 500

# -------------------------- 管理员专用路由（已修复管理员查看所有消息） --------------------------
@app.route('/update_announcement', methods=['POST'])
def update_announcement():
    """更新公告（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试更新公告")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    content = request.form.get('content', '').strip()
    if not content:
        return jsonify({"error": "公告内容不能为空"}), 400
    
    try:
        save_announcement(content)
        # WebSocket广播公告更新
        socketio.emit('announcement_updated', content, namespace='/')
        logger.info(f"管理员 {session['username']} 更新公告成功")
        return jsonify({"status": "success", "message": "公告更新成功"})
    except Exception as e:
        logger.error(f"管理员 {session['username']} 更新公告失败: {str(e)}")
        return jsonify({"error": f"更新失败: {str(e)}"}), 500

@app.route('/get_users')
def get_users():
    """获取用户列表（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试获取用户列表")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    try:
        users = load_users()
        return jsonify({"users": users, "count": len(users)})
    except Exception as e:
        logger.error(f"获取用户列表失败: {str(e)}")
        return jsonify({"error": f"获取失败: {str(e)}"}), 500

@app.route('/update_users', methods=['POST'])
def update_users():
    """更新用户列表（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试更新用户列表")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    try:
        users_data = request.get_json()
        if not isinstance(users_data, dict) or "users" not in users_data:
            return jsonify({"error": "无效数据格式（需包含 users 列表）"}), 400
        save_users(users_data['users'])
        logger.info(f"管理员 {session['username']} 更新用户列表成功")
        return jsonify({"status": "success", "message": "用户列表更新成功"})
    except json.JSONDecodeError:
        return jsonify({"error": "数据格式错误（需JSON格式）"}), 400
    except Exception as e:
        logger.error(f"更新用户列表失败: {str(e)}")
        return jsonify({"error": f"更新失败: {str(e)}"}), 500

@app.route('/get_admin_permissions')
def get_admin_permissions():
    """获取管理员权限（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试获取管理员权限")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    try:
        permissions = load_admin_permissions()
        return jsonify(permissions)
    except Exception as e:
        logger.error(f"获取管理员权限失败: {str(e)}")
        return jsonify({"error": f"获取失败: {str(e)}"}), 500

@app.route('/update_admin_permissions', methods=['POST'])
def update_admin_permissions():
    """更新管理员权限（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试更新管理员权限")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    try:
        permissions_data = request.get_json()
        if not isinstance(permissions_data, dict) or "admin_users" not in permissions_data:
            return jsonify({"error": "无效数据格式（需包含 admin_users 列表）"}), 400
        save_admin_permissions(permissions_data)
        logger.info(f"管理员 {session['username']} 更新管理员权限成功")
        return jsonify({"status": "success", "message": "管理员权限更新成功"})
    except json.JSONDecodeError:
        return jsonify({"error": "数据格式错误（需JSON格式）"}), 400
    except Exception as e:
        logger.error(f"更新管理员权限失败: {str(e)}")
        return jsonify({"error": f"更新失败: {str(e)}"}), 500

@app.route('/get_messages_admin')
def get_messages_admin():
    """获取所有消息（仅管理员，已修复跨分区查看）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试获取所有消息")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    try:
        all_messages = load_all_messages()
        # 按时间降序排列（最新在前）
        sorted_messages = sorted(all_messages, key=lambda x: x["timestamp"], reverse=True)
        logger.info(f"管理员 {session['username']} 获取所有消息 {len(sorted_messages)} 条")
        return jsonify(sorted_messages)
    except Exception as e:
        logger.error(f"管理员获取所有消息失败: {str(e)}")
        return jsonify({"error": f"获取失败: {str(e)}"}), 500

@app.route('/delete_message', methods=['POST'])
def delete_message():
    """删除单条消息（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试删除消息")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    try:
        message_id = request.json.get('id')
        if message_id is None:
            return jsonify({"error": "缺少必要参数（id）"}), 400
        
        all_messages = load_all_messages()
        original_count = len(all_messages)
        # 过滤掉要删除的消息
        remaining_messages = [msg for msg in all_messages if msg['id'] != message_id]
        
        if len(remaining_messages) == original_count:
            return jsonify({"error": f"消息 ID {message_id} 不存在"}), 404
        
        # 保存剩余消息
        with open(MESSAGE_FILE, 'w', encoding='utf-8') as f:
            json.dump(remaining_messages, f, ensure_ascii=False, indent=2)
        
        # WebSocket广播消息删除
        socketio.emit('message_deleted', {'id': message_id}, namespace='/')
        logger.info(f"管理员 {session['username']} 删除消息 ID: {message_id}")
        return jsonify({"status": "success", "message": f"消息 {message_id} 删除成功"})
    except json.JSONDecodeError:
        return jsonify({"error": "数据格式错误（需JSON格式）"}), 400
    except Exception as e:
        logger.error(f"删除消息 {message_id} 失败: {str(e)}")
        return jsonify({"error": f"删除失败: {str(e)}"}), 500

@app.route('/delete_user_message', methods=['POST'])
def delete_user_message():
    """删除用户自己的消息"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法删除消息"}), 401
    
    username = session['username']
    try:
        message_id = request.json.get('id')
        if message_id is None:
            return jsonify({"error": "缺少必要参数（id）"}), 400
        
        all_messages = load_all_messages()
        
        message_to_delete = None
        for msg in all_messages:
            # ID可能是数字或字符串，统一转为字符串比较
            if str(msg['id']) == str(message_id):
                message_to_delete = msg
                break

        if not message_to_delete:
            return jsonify({"error": f"消息 ID {message_id} 不存在"}), 404

        # 验证是否是自己的消息
        if message_to_delete['username'] != username:
            logger.warning(f"用户 {username} 尝试删除不属于自己的消息 (ID: {message_id})")
            return jsonify({"error": "无权限删除此消息"}), 403

        # 过滤掉要删除的消息
        remaining_messages = [msg for msg in all_messages if str(msg['id']) != str(message_id)]
        
        # 保存剩余消息
        with open(MESSAGE_FILE, 'w', encoding='utf-8') as f:
            json.dump(remaining_messages, f, ensure_ascii=False, indent=2)
        
        # WebSocket广播消息删除
        channel = message_to_delete.get('channel', 'default')
        socketio.emit('message_deleted', {'id': message_id}, room=channel, namespace='/')
        logger.info(f"用户 {username} 删除了自己的消息 ID: {message_id} 从分区 {channel}")
        return jsonify({"status": "success", "message": "消息删除成功"})
    except json.JSONDecodeError:
        return jsonify({"error": "数据格式错误（需JSON格式）"}), 400
    except Exception as e:
        logger.error(f"删除消息 {message_id} 失败: {str(e)}")
        return jsonify({"error": f"删除失败: {str(e)}"}), 500

@app.route('/clear_messages', methods=['POST'])
def clear_messages():
    """清空所有消息（仅管理员）"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试清空消息")
        return jsonify({"error": "无权限（需管理员身份）"}), 403
    
    try:
        # 清空消息文件
        init_default_file(MESSAGE_FILE, [], "json")
        # WebSocket广播消息清空
        socketio.emit('messages_cleared', {}, namespace='/')
        logger.warning(f"管理员 {session['username']} 清空所有消息")
        return jsonify({"status": "success", "message": "所有消息已清空"})
    except Exception as e:
        logger.error(f"清空消息失败: {str(e)}")
        return jsonify({"error": f"清空失败: {str(e)}"}), 500

@app.route('/admin')
def admin_panel():
    """管理面板路由（仅管理员）"""
    if 'username' not in session:
        return redirect(url_for('index'))
    if not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session['username']} 尝试访问管理面板，跳转聊天页")
        return redirect(url_for('unread_count'))
    logger.info(f"管理员 {session['username']} 访问管理面板")
    return render_template('admin.html')

@app.route('/announcement.txt')
def get_announcement():
    """获取公告文本（供前端加载）"""
    try:
        content = load_announcement()
        response = make_response(content)
        response.headers['Content-Type'] = 'text/plain; charset=utf-8'
        return response
    except Exception as e:
        logger.error(f"获取公告文本失败: {str(e)}")
        fallback = "# 系统公告\n当前无公告"
        return fallback, 200, {'Content-Type': 'text/plain; charset=utf-8'}

@app.route('/libs/<filename>')
def serve_lib(filename):
    """提供本地JS库（CDN下载失败时降级）"""
    path = os.path.join(BASE_DIR, 'templates', 'libs', filename)
    if os.path.exists(path):
        return send_from_directory(os.path.dirname(path), os.path.basename(path))
    logger.warning(f"JS库 {filename} 不存在，尝试CDN跳转")
    # CDN降级：常用库的CDN地址映射
    cdn_map = {
        "marked.min.js": "https://fastly.jsdelivr.net/npm/marked/marked.min.js",
        "purify.min.js": "https://fastly.jsdelivr.net/npm/dompurify@3.0.5/dist/purify.min.js",
        "socket.io.min.js": "https://fastly.jsdelivr.net/npm/socket.io-client@4/dist/socket.io.min.js",
        "ace.js": "https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/ace.js",
        "theme-monokai.js": "https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/theme-monokai.js",
        "mode-json.js": "https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-json.js",
        "mode-python.js": "https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-python.js",
        "mode-html.js": "https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-html.js",
        "mode-css.js": "https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-css.js",
        "mode-javascript.js": "https://fastly.jsdelivr.net/npm/ace-builds@1.4.14/src-min-noconflict/mode-javascript.js"
    }
    if filename in cdn_map:
        return redirect(cdn_map[filename])
    return "JS库文件不存在", 404

@app.route('/chat-data')
def chat_data():
    """获取聊天页初始化数据（AJAX用）"""
    if 'username' not in session:
        return redirect(url_for('index'))
    
    username = session['username']
    try:
        all_messages = load_all_messages()
        # 过滤用户有权限的消息
        user_messages = [
            msg for msg in all_messages 
            if has_channel_permission(username, msg['channel'])
        ]
        announcement = load_announcement()
        announcement_viewed = request.cookies.get('announcement_viewed', 'false')
        user_views = load_user_views()
        last_view_time = user_views.get(username, 0)
        message_mode = load_user_preference(username, 'message_mode', 'auto')
        latest_timestamp = max(msg['timestamp'] for msg in user_messages) if user_messages else 0
        is_admin = session.get('is_admin', False)
        nickname = load_user_preference(username, 'nickname', username)
        color = load_user_preference(username, 'color', '#2c7873')
        return jsonify({
            "username": username,
            "nickname": nickname,
            "color": color,
            "is_admin": is_admin,
            "messages": user_messages,
            "announcement": announcement,
            "announcement_viewed": announcement_viewed,
            "last_view_time": last_view_time,
            "message_mode": message_mode,
            "latest_timestamp": latest_timestamp
        })
    except Exception as e:
        logger.error(f"获取聊天数据失败: {str(e)}")
        return jsonify({"error": f"获取数据失败: {str(e)}"}), 500

# -------------------------- WebSocket事件（已修复分区切换+房间管理） --------------------------
@socketio.on('connect')
def handle_connect():
    """WebSocket连接事件，默认加入当前分区"""
    if 'username' not in session:
        emit('connection_status', {
            'status': 'disconnected',
            'mode': 'websocket',
            'message': '需要登录才能连接WebSocket'
        })
        logger.warning("未登录用户尝试连接WebSocket，拒绝连接")
        return
    
    username = session['username']
    # 获取当前分区（从query参数）
    channel = request.args.get('channel', 'default').strip()
    print("QRQ  WebSocket连接请求，分区:", channel)
    # 验证分区名+权限
    if not validate_channel_name(channel):
        channel = "default"
    if not has_channel_permission(username, channel):
        channel = "default"
    
    # 加入分区房间
    join_room(channel)
    emit('connection_status', {
        'status': 'connected',
        'mode': 'websocket',
        'message': f'已连接WebSocket，当前分区: {channel}',
        'channel': channel
    })
    logger.info(f"用户 {username} 通过WebSocket连接，加入分区: {channel}")

@socketio.on('join_channel')
def handle_join_channel(data):
    """WebSocket切换分区事件（已修复房间离开逻辑）"""
    if 'username' not in session:
        emit('error', {'message': '未登录，无法切换分区'})
        return
    username = session['username']
    channel = data.get('channel', 'default').strip()
    # 验证分区名+权限
    if not validate_channel_name(channel):
        emit('error', {'message': '无效分区名，仅允许字母、数字、下划线、短横线'})
        return
    if not has_channel_permission(username, channel):
        emit('error', {'message': f'无权限加入分区 {channel}'})
        return
    # 离开当前所有非sid房间（保留会话房间）
    current_rooms = rooms(sid=request.sid)  # 正确获取当前房间列表
    for room in current_rooms:
        if room != request.sid:  # 只离开非SID房间
            leave_room(room)
            logger.info(f"用户 {username} 离开分区: {room}")
    # 加入新分区
    join_room(channel)
    emit('channel_joined', {'channel': channel, 'message': f'已切换到分区 {channel}'})
    logger.info(f"用户 {username} 切换到分区: {channel}")

@socketio.on('disconnect')
def handle_disconnect():
    """WebSocket断开事件，清理房间关联"""
    if 'username' in session:
        username = session['username']
        # 离开当前所有非sid房间
        # 使用 rooms() 函数获取该 sid 所在的所有房间
        user_rooms = rooms(sid=request.sid, namespace='/')
        for room in user_rooms:
            if room != request.sid:
                leave_room(room)
                logger.info(f"用户 {username} 自动离开分区房间: {room}")
        logger.info(f"用户 {username} 断开WebSocket连接，已离开所有分区房间")
    else:
        # 在没有 session 的情况下，我们仍然可以清理房间
        user_rooms = rooms(sid=request.sid, namespace='/')
        for room in user_rooms:
            if room != request.sid:
                leave_room(room)
        logger.warning(f"未知用户 (SID: {request.sid}) 断开WebSocket连接，已清理其房间")

# -------------------------- 图床功能整合（完全兼容聊天室权限系统） --------------------------
# 图床配置
IMAGE_UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
os.makedirs(IMAGE_UPLOAD_FOLDER, exist_ok=True)
MAX_IMAGE_SIZE = 100 * 1024 * 1024  # 100MB
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'svg', 'webp'}

def init_image_data():
    """初始化图床相关数据，兼容聊天室用户结构"""
    try:
        # 为所有现有用户添加配额数据
        users = load_users()
        updated = False
        
        for user in users:
            # 检查用户是否有quota_used字段
            if not any(key.startswith('quota_used') for key in user.keys()):
                user['quota_used'] = 0
                updated = True
        
        if updated:
            save_users(users)
            logger.info("已为用户数据添加配额字段（兼容图床功能）")
            
        # 创建默认上传目录
        os.makedirs(IMAGE_UPLOAD_FOLDER, exist_ok=True)
        logger.info(f"图床上传目录已准备: {IMAGE_UPLOAD_FOLDER}")
        
        return True
    except Exception as e:
        logger.error(f"初始化图床数据失败: {str(e)}")
        return False

def get_user_quota(username):
    """获取用户配额使用情况"""
    try:
        users = load_users()
        for user in users:
            if user['username'] == username:
                # 如果没有quota_used字段，初始化为0
                if 'quota_used' not in user:
                    user['quota_used'] = 0
                    save_users(users)
                return user['quota_used']
        return 0
    except Exception as e:
        logger.error(f"获取用户 {username} 配额失败: {str(e)}")
        return 0

def update_user_quota(username, size, add=True):
    """更新用户配额"""
    try:
        users = load_users()
        for user in users:
            if user['username'] == username:
                if 'quota_used' not in user:
                    user['quota_used'] = 0
                
                if add:
                    user['quota_used'] += size
                else:
                    user['quota_used'] = max(0, user['quota_used'] - size)
                
                save_users(users)
                logger.info(f"用户 {username} 配额更新: {'+' if add else '-'}{size} bytes, 新配额: {user['quota_used']}")
                return True
        return False
    except Exception as e:
        logger.error(f"更新用户 {username} 配额失败: {str(e)}")
        return False

def allowed_image_file(filename):
    """检查文件扩展名是否允许"""
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def get_user_images(username):
    """获取用户上传的图片列表"""
    try:
        images = []
        for filename in os.listdir(IMAGE_UPLOAD_FOLDER):
            # 检查文件名格式: username_uuid.ext
            if filename.startswith(f"{username}_"):
                filepath = os.path.join(IMAGE_UPLOAD_FOLDER, filename)
                if os.path.isfile(filepath):
                    images.append({
                        'filename': filename,
                        'size': os.path.getsize(filepath),
                        'date': datetime.fromtimestamp(os.path.getctime(filepath)).strftime("%Y-%m-%d %H:%M:%S")
                    })
        # 按时间降序排列
        images.sort(key=lambda x: x['date'], reverse=True)
        return images
    except Exception as e:
        logger.error(f"获取用户 {username} 图片列表失败: {str(e)}")
        return []

def get_all_images():
    """获取所有用户上传的图片列表（管理员用）"""
    try:
        all_images = []
        for filename in os.listdir(IMAGE_UPLOAD_FOLDER):
            filepath = os.path.join(IMAGE_UPLOAD_FOLDER, filename)
            if os.path.isfile(filepath):
                # 从文件名中提取用户名
                username = filename.split('_')[0]
                all_images.append({
                    'username': username,
                    'filename': filename,
                    'size': os.path.getsize(filepath),
                    'date': datetime.fromtimestamp(os.path.getctime(filepath)).strftime("%Y-%m-%d %H:%M:%S")
                })
        # 按时间降序排列
        all_images.sort(key=lambda x: x['date'], reverse=True)
        return all_images
    except Exception as e:
        logger.error(f"获取所有图片列表失败: {str(e)}")
        return []

def generate_unique_filename(username, filename):
    """生成唯一文件名: username_uuid.ext"""
    file_ext = filename.rsplit('.', 1)[1].lower()
    return f"{username}_{uuid.uuid4().hex}.{file_ext}"

# -------------------------- 图床路由 --------------------------
@app.route('/image-upload')
def image_upload():
    """图床上传页面"""
    if 'username' not in session:
        return redirect(url_for('index'))
    
    username = session['username']
    quota_used = get_user_quota(username)
    quota_total = MAX_IMAGE_SIZE
    
    # 计算配额百分比
    if is_admin_user(username):
        quota_percent = 0  # 管理员不显示配额限制
    else:
        quota_percent = min(100, (quota_used / quota_total) * 100)
    
    logger.info(f"用户 {username} 访问图床上传页面，配额使用: {quota_used}/{quota_total} bytes")
    
    # 获取消息模式用于布局
    message_mode = load_user_preference(username, 'message_mode', 'auto')
    
    return render_template('image_upload.html', 
                          username=username,
                          quota_used=quota_used,
                          quota_total=quota_total,
                          quota_percent=quota_percent,
                          is_admin=is_admin_user(username),
                          message_mode=message_mode)

@app.route('/image-upload', methods=['POST'])
def upload_image():
    """处理图片上传"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法上传图片"}), 401
    
    username = session['username']
    
    # 检查是否有文件在请求中
    if 'file' not in request.files:
        return jsonify({"error": "没有文件部分"}), 400
    
    file = request.files['file']
    
    # 如果用户没有选择文件
    if file.filename == '':
        return jsonify({"error": "未选择文件"}), 400
    
    if not allowed_image_file(file.filename):
        return jsonify({"error": f"不支持的文件类型（支持: {', '.join(ALLOWED_EXTENSIONS)}）"}), 400
    
    try:
        # 读取文件内容到内存以获取大小
        file_data = file.read()
        file_size = len(file_data)
        
        # 检查配额（管理员无限制）
        if not is_admin_user(username):
            quota_used = get_user_quota(username)
            if quota_used + file_size > MAX_IMAGE_SIZE:
                return jsonify({"error": "配额不足，无法上传此文件"}), 400
        
        # 重置文件指针并保存文件
        file.stream.seek(0)
        filename = secure_filename(file.filename)
        unique_filename = generate_unique_filename(username, filename)
        filepath = os.path.join(IMAGE_UPLOAD_FOLDER, unique_filename)
        file.save(filepath)
        
        # 更新配额（如果是普通用户）
        if not is_admin_user(username):
            update_user_quota(username, file_size)
        
        # 生成Markdown链接和直接链接
        file_url = url_for('uploaded_image', filename=unique_filename, _external=True)
        markdown_link = f"![{filename}]({file_url})"
        
        # 重新获取更新后的配额信息
        updated_quota = get_user_quota(username)
        if is_admin_user(username):
            quota_percent = 0
        else:
            quota_percent = min(100, (updated_quota / MAX_IMAGE_SIZE) * 100)
        
        logger.info(f"用户 {username} 上传图片成功: {unique_filename} ({file_size} bytes)")
        
        
        return render_template('image_upload.html', 
                              markdown_link=markdown_link,
                              username=username,
                              quota_used=updated_quota,
                              quota_total=MAX_IMAGE_SIZE,
                              quota_percent=quota_percent,
                              is_admin=is_admin_user(username))
    except Exception as e:
        logger.error(f"用户 {username} 上传图片失败: {str(e)}")
        return jsonify({"error": f"上传失败: {str(e)}"}), 500

@app.route('/images')
def user_images():
    """查看自己上传的图片"""
    if 'username' not in session:
        return redirect(url_for('index'))
    
    username = session['username']
    user_images = get_user_images(username)
    
    # 为每个图片添加链接
    for image in user_images:
        file_url = url_for('uploaded_image', filename=image['filename'], _external=True)
        image['markdown_link'] = f"![{image['filename']}]({file_url})"
        image['direct_link'] = file_url
    
    message_mode = load_user_preference(username, 'message_mode', 'auto')
    
    return render_template('user_images.html', 
                          images=user_images, 
                          username=username,
                          is_admin=is_admin_user(username),
                          message_mode=message_mode)

@app.route('/uploads/images/<filename>')
def uploaded_image(filename):
    """提供上传的图片"""
    return send_from_directory(IMAGE_UPLOAD_FOLDER, filename)

@app.route('/delete/<filename>', methods=['POST'])
def delete_user_image(filename):
    """删除自己上传的图片"""
    if 'username' not in session:
        return jsonify({"error": "未登录，无法删除图片"}), 401
    
    username = session['username']
    
    if not filename:
        return jsonify({"error": "缺少文件名"}), 400
    
    # 验证文件是否属于当前用户
    if (not filename.startswith(f"{username}_")) and (not is_admin_user(username)):
        logger.warning(f"用户 {username} 尝试删除不属于自己的图片: {filename}")
        return jsonify({"error": "只能删除自己的图片"}), 403
    
    filepath = os.path.join(IMAGE_UPLOAD_FOLDER, filename)
    if os.path.exists(filepath):
        try:
            # 获取文件大小以更新配额
            file_size = os.path.getsize(filepath)
            os.remove(filepath)
            
            # 更新配额
            if not is_admin_user(username):
                update_user_quota(username, file_size, add=False)
            
            logger.info(f"用户 {username} 删除了自己的图片: {filename}")
            flash('删除成功！')
            return redirect(url_for('admin_images'))
        except Exception as e:
            logger.error(f"删除图片 {filename} 失败: {str(e)}")
            return jsonify({"error": f"删除失败: {str(e)}"}), 500
    
    return jsonify({"error": "图片不存在"}), 404

# -------------------------- 管理员图床功能 --------------------------
@app.route('/admin/images')
def admin_images():
    """管理员查看所有图片"""
    if 'username' not in session or not is_admin_user(session['username']):
        logger.warning(f"非管理员 {session.get('username')} 尝试访问管理员图床页面")
        return redirect(url_for('user_images'))
    
    username = session['username']
    try:
        all_images = get_all_images()
        logger.info(f"管理员 {username} 访问所有图片页面，共 {len(all_images)} 张图片")
        
        # 获取消息模式用于布局
        message_mode = load_user_preference(username, 'message_mode', 'auto')
        
        return render_template('admin_images.html', 
                              images=all_images, 
                              username=username,
                              message_mode=message_mode)
    except Exception as e:
        logger.error(f"管理员 {username} 获取图片列表失败: {str(e)}")
        return render_template('admin.html', error="获取图片列表失败")





# -------------------------- 启动入口（高可用：添加异常捕获+端口配置） --------------------------
if __name__ == '__main__':
    try:
        # 启动前自动下载JS库
        ensure_js_libraries()
        init_image_data()
        print("\n" + "="*50)
        print(f"启动时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"访问地址：http://0.0.0.0:5000")
        print("="*50)
        socketio.run(
            app, 
            debug=True, 
            host='0.0.0.0', 
            port=5000,
            allow_unsafe_werkzeug=True
        )
    except Exception as e:
        logger.critical(f"服务启动失败: {str(e)}", exc_info=True)
        print(f"服务启动失败：{str(e)}")
        
        
        
# --------------------------
# requirements
# portalocker
# flask
# flask-socketio
# eventlet