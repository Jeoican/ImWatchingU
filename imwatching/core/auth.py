"""访问鉴权：多 Token + 管理员密码 + 签名会话 Cookie + 登录限流。

为什么需要它
------------
在此之前 /api/* 完全敞开：站在容器外 curl 就能拉走全部存档（实测 200）。
一旦端口映射到公网，等于把私人存档公开，所以这是上线前的第一道必做项。

三种凭证
--------
1. `Authorization: Bearer <token>` —— App / 脚本用。默认 TTL 180 天
   （字段 expires_at，缺省视为不过期，兼容旧文件）。
2. `sw_session` Cookie —— 网页用。**不是**把 token 明文塞进 Cookie，
   而是 HMAC 签名的一次性会话（名+过期时间），泄露后无法当 Bearer 用。
   因为 `<img src="/api/archive/media">` 是浏览器原生加载，发不出自定义
   header；靠 Cookie 才能让图片正常显示。HttpOnly + Secure + SameSite=Lax。
3. 管理员密码 —— bootstrap 用。首次启动自动生成高熵密码写入
   `data/initial_password.txt`（0600）并打印到容器日志；也可用环境变量
   `SW_ADMIN_PASSWORD` 覆盖。用于「网页登录框直接输密码」，
   省掉「先连终端签 token 再粘贴」的门槛，也是全部 token 被吊销后的
   唯一自救入口（fail-closed 状态下仍然能登录）。

Token 的存储与比对
-----------------
只存 sha256 哈希，**不存明文**：备份泄漏、误传仓库都不会直接让人拿到钥匙。
比对用 hmac.compare_digest（防时序攻击）。
Token 本身是 32 字节随机（secrets.token_urlsafe），人手抄不下来也用不猜。

fail-closed 约定（重要）
----------------------
- `enabled` 只看显式开关，**不再**因为 tokens 为空而返回 False。
  吊销最后一枚 token 后仍然拦截所有 /api/*，不会「越删越敞开」。
- auth.json 不存在 → 视为「首次未配置」，鉴权关闭（保持升级不锁门）。
- auth.json 存在但解析失败/结构非法 → 视为「配置损坏」，强制 enabled=True
  且 tokens=[]，即全量 401。宁可锁死也不能放行。
  自救方式：宿主机 `rm data/auth.json`（回到未配置）或 `cli token passwd`。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

#: Cookie 名。改名前先考虑已有客户端会掉线。
COOKIE_NAME = "sw_session"
#: Token 前缀，便于在日志/配置里肉眼区分和搜索。
TOKEN_PREFIX = "sw_"
#: 签名会话 Cookie 的值前缀。老客户端 Cookie 里是裸 token（TOKEN_PREFIX），
#: 两条路都继续认，避免升级瞬间把所有人踢下线。
SESSION_PREFIX = "s1."
#: 网页 Cookie 有效期（秒）。30 天：够久，又不用天天重登。
COOKIE_MAX_AGE = 30 * 86400
#: 新签发 token 的默认有效期（天）。0 = 永不过期。
TOKEN_TTL_DAYS = 180
#: 密码哈希参数（只用于登录，不参与每请求校验，可以放心用贵的）。
PBKDF2_ITER = 120_000
PASSWORD_ALGO = "pbkdf2_sha256"
#: 初始密码文件（明文，权限 600），只写一次。
INITIAL_PASSWORD_FILE = "initial_password.txt"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _pbkdf2(password: str, salt: bytes, iters: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)


class AuthStore:
    """Token 清单的读写。文件格式：

        {"enabled": true,
         "tokens": [{"name": "iphone", "sha256": "...", "created_at": 123,
                     "last_used_at": 456, "expires_at": 789, "note": ""}],
         "password": {"algo": "pbkdf2_sha256", "salt": "...", "hash": "...",
                      "iter": 120000, "updated_at": 123}}

    用文件而非数据库：token 数量个位数，且需要在容器外（宿主机上）
    也能方便地查看/吊销；文件比开 SQLite 直观。
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        # RLock：_save 内部会调 _load，普通 Lock 会自锁死
        self._lock = threading.RLock()
        self._data: dict | None = None
        #: 上次读盘时文件的 (mtime_ns, size, inode)，用于判断是否需要重读
        self._stamp: tuple | None = None
        #: 签名会话用的密钥（懒加载，进程内缓存）
        self._skey: bytes | None = None
        #: 本次读取是否为「损坏兜底」状态，供日志/CLI 提示
        self.corrupt = False

    # ---- 读写 ----
    def _stat_stamp(self) -> tuple | None:
        """文件的变更指纹。取 inode 是因为 os.replace 换的是新 inode，
        单看 mtime+size 在「同一纳秒内改到同样大小」时会漏判。"""
        try:
            st = os.stat(self.path)
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size, st.st_ino)

    def _load(self) -> dict:
        """读 token 清单。

        缓存必须按文件指纹失效，不能只读一次就永久持有：
        CLI 在宿主机签发/吊销 token 时改的是挂载进容器的同一个文件，
        而 webapp 进程里的 AuthStore 是长驻单例。若只读一次，
        就会出现「宿主机上 token 已经生效、容器里 auth_enabled 仍是 false」
        ——请求继续放行，等于鉴权形同虚设（本项目实测踩过这个坑）。
        """
        stamp = self._stat_stamp()
        if self._data is not None and stamp == self._stamp:
            return self._data
        corrupt = False
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("auth.json 顶层不是对象")
            toks = d.get("tokens", [])
            if not isinstance(toks, list):
                raise ValueError("auth.json tokens 不是数组")
            if not all(isinstance(t, dict) for t in toks):
                raise ValueError("auth.json tokens 条目不是对象")
        except FileNotFoundError:
            # 真的没配过：保持「鉴权关闭」，否则升级即锁门
            d = {"enabled": False, "tokens": []}
        except (json.JSONDecodeError, ValueError, TypeError, UnicodeDecodeError, OSError):
            # 文件在但读不懂 —— fail-closed：全部 401，绝不放行
            d = {"enabled": True, "tokens": []}
            corrupt = True
        d.setdefault("enabled", bool(d.get("tokens")))
        d.setdefault("tokens", [])
        self._data = d
        self._stamp = stamp
        self.corrupt = corrupt
        return d

    def _save(self, d: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        # 先收紧权限再 replace，避免出现「已就位但短暂全局可读」的窗口
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)
        self._data = d
        self.corrupt = False
        # 同步指纹，避免刚写完就被改判为「外部变更」而白读一次磁盘
        self._stamp = self._stat_stamp()

    def invalidate(self) -> None:
        with self._lock:
            self._data = None
            self._stamp = None

    # ---- 查询 ----
    def enabled(self) -> bool:
        """只看显式开关。

        绝不再叠加 `and bool(tokens)`：那会让「吊销最后一枚」变成
        「把服务敞开」，是本项目实测确认过的 fail-open 缺陷。
        tokens 为空时仍然是 True —— 结果是全量 401（fail-closed），
        管理员用密码登录后签发新 token 即可恢复。
        """
        d = self._load()
        return bool(d.get("enabled"))

    def public_list(self) -> list[dict]:
        """给前端/接口看的清单，绝不含 sha256（那是可直接使用的凭证等价物）。"""
        d = self._load()
        return [{
            "name": t.get("name"),
            "created_at": t.get("created_at"),
            "last_used_at": t.get("last_used_at"),
            "expires_at": t.get("expires_at") or 0,
            "expired": bool(t.get("expires_at")) and int(t["expires_at"]) < int(time.time()),
            "note": t.get("note") or "",
        } for t in d.get("tokens") or []]

    def verify(self, token: str) -> dict | None:
        """校验一枚 token，成功返回对应条目（并刷新 last_used_at）。"""
        token = (token or "").strip()
        if not token:
            return None
        want = _hash(token)
        d = self._load()
        hit = None
        for t in d.get("tokens") or []:
            # compare_digest：逐字节定长比较，避免靠响应时间猜前缀
            if hmac.compare_digest(str(t.get("sha256") or ""), want):
                hit = t
                break
        if not hit:
            return None
        # 过期校验：字段缺省（老文件）视为不过期
        exp = int(hit.get("expires_at") or 0)
        if exp and int(time.time()) > exp:
            return None
        # 更新最近使用时间，但节流到 1 小时，避免每个请求都写盘
        now = int(time.time())
        if now - int(hit.get("last_used_at") or 0) > 3600:
            with self._lock:
                d2 = self._load()
                for t in d2.get("tokens") or []:
                    if t.get("name") == hit.get("name"):
                        t["last_used_at"] = now
                self._save(d2)
        return hit

    # ---- 变更：Token ----
    def issue(self, name: str, note: str = "", days: int = TOKEN_TTL_DAYS) -> str:
        """签发一枚新 token，返回明文（**只此一次**，之后只存哈希）。

        days=0 表示永不过期；默认 180 天，配合「丢了设备就吊销」。
        """
        name = (name or "").strip() or f"token-{int(time.time())}"
        token = TOKEN_PREFIX + secrets.token_urlsafe(32)
        now = int(time.time())
        with self._lock:
            d = self._load()
            if any(t.get("name") == name for t in d.get("tokens") or []):
                raise ValueError(f"名称已存在：{name}")
            d.setdefault("tokens", []).append({
                "name": name,
                "sha256": _hash(token),
                "created_at": now,
                "last_used_at": 0,
                "expires_at": (now + int(days) * 86400) if int(days or 0) > 0 else 0,
                "note": note or "",
            })
            d["enabled"] = True
            self._save(d)
        return token

    def revoke(self, name: str) -> bool:
        with self._lock:
            d = self._load()
            before = len(d.get("tokens") or [])
            d["tokens"] = [t for t in d.get("tokens") or [] if t.get("name") != name]
            if len(d["tokens"]) == before:
                return False
            # 全部吊销后 enabled 保持 True（fail-closed）：
            # 服务会对所有人返回 401，但绝不会因此敞开。
            # 此时唯一入口是管理员密码，登录后再签发新 token。
            self._save(d)
        return True

    def disable(self) -> None:
        with self._lock:
            d = self._load()
            d["enabled"] = False
            self._save(d)

    def enable(self) -> bool:
        """显式打开鉴权。

        以前要求「至少一枚 token」才允许启用；现在允许 0 枚 ——
        因为管理员密码也能登录，且 fail-closed 状态下能够自救。
        注意：0 枚 token + 未设密码时启用 = 谁都进不来（需宿主机删 auth.json）。
        """
        with self._lock:
            d = self._load()
            d["enabled"] = True
            self._save(d)
        return True

    # ---- 管理员密码 ----
    def has_password(self) -> bool:
        d = self._load()
        p = d.get("password") or {}
        return bool(p.get("hash") and p.get("salt"))

    def set_password(self, password: str) -> None:
        """设置管理员密码（只存 PBKDF2 哈希）。空字符串 = 清除。"""
        password = password or ""
        with self._lock:
            d = self._load()
            if not password:
                d.pop("password", None)
                self._save(d)
                return
            salt = secrets.token_bytes(16)
            d["password"] = {
                "algo": PASSWORD_ALGO,
                "salt": salt.hex(),
                "hash": _pbkdf2(password, salt, PBKDF2_ITER).hex(),
                "iter": PBKDF2_ITER,
                "updated_at": int(time.time()),
            }
            self._save(d)

    def verify_password(self, password: str) -> bool:
        password = password or ""
        if not password:
            return False
        p = self._load().get("password") or {}
        try:
            salt = bytes.fromhex(str(p.get("salt") or ""))
            want = str(p.get("hash") or "")
            iters = int(p.get("iter") or PBKDF2_ITER)
        except (ValueError, TypeError):
            return False
        if not salt or not want:
            return False
        got = _pbkdf2(password, salt, iters).hex()
        return hmac.compare_digest(got, want)

    def bootstrap(self) -> str | None:
        """首次启动的自举：文件不存在时生成高熵密码。

        返回生成的明文（调用方负责打印 + 落盘 initial_password.txt），
        已存在则返回 None。文件损坏时**不动**它（保持 fail-closed）。
        """
        with self._lock:
            if self.path.exists():
                return None
            d = {"enabled": True, "tokens": []}
            self._save(d)
            pw = secrets.token_urlsafe(18)  # 24 字符，~144 bit
            self.set_password(pw)
            return pw

    # ---- 签名会话（网页 Cookie） ----
    def _session_key(self) -> bytes:
        """会话签名密钥。独立文件，避免把 auth.json 备份给别人就泄露签名能力。"""
        with self._lock:
            if self._skey:
                return self._skey
            p = self.path.parent / "session.key"
            try:
                if p.exists():
                    raw = bytes.fromhex(p.read_text(encoding="utf-8").strip())
                    if len(raw) >= 32:
                        self._skey = raw
                        return raw
                raw = secrets.token_bytes(32)
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_suffix(".key.tmp")
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(raw.hex())
                try:
                    os.chmod(tmp, 0o600)
                except OSError:
                    pass
                os.replace(tmp, p)
                self._skey = raw
                return raw
            except OSError:
                # 极端只读场景：退化为进程内密钥（重启后已登录的浏览器需重登）
                self._skey = secrets.token_bytes(32)
                return self._skey

    def make_session(self, name: str, ttl: int = COOKIE_MAX_AGE) -> str:
        """生成签名会话值：s1.<payload>.<sig>。不包含任何长期凭证。"""
        now = int(time.time())
        payload = json.dumps({"u": name or "web", "iat": now, "exp": now + int(ttl)},
                             separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        body = _b64e(payload)
        sig = hmac.new(self._session_key(), body.encode("ascii"), hashlib.sha256).digest()
        return SESSION_PREFIX + body + "." + _b64e(sig)

    def verify_session(self, value: str) -> dict | None:
        """校验签名会话；失败/过期返回 None。"""
        value = (value or "").strip()
        if not value.startswith(SESSION_PREFIX):
            return None
        rest = value[len(SESSION_PREFIX):]
        body, _, sig_text = rest.rpartition(".")
        if not body or not sig_text:
            return None
        try:
            sig = _b64d(sig_text)
        except (ValueError, TypeError):
            return None
        want = hmac.new(self._session_key(), body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(sig, want):
            return None
        try:
            d = json.loads(_b64d(body).decode("utf-8"))
        except (ValueError, TypeError, UnicodeDecodeError):
            return None
        if not isinstance(d, dict):
            return None
        try:
            exp = int(d.get("exp") or 0)
        except (TypeError, ValueError):
            return None
        if exp and int(time.time()) > exp:
            return None
        return d


class LoginThrottle:
    """登录失败退避：按来源 IP 计数，超过阈值后指数退避。

    纯内存、进程级：容器重启即清零。目的不是「绝对防爆破」（token 是
    144 bit 随机，本来就猜不中），而是拦住脚本对 /api/auth/login 的
    无限重试、以及把日志刷爆。
    """

    def __init__(self, limit: int = 5, base: float = 2.0,
                 max_delay: float = 900.0, max_keys: int = 2048):
        self.limit = limit
        self.base = base
        self.max_delay = max_delay
        self.max_keys = max_keys
        self._lock = threading.Lock()
        self._m: dict[str, dict] = {}

    def _prune(self, now: float) -> None:
        if len(self._m) <= self.max_keys:
            return
        # 丢最早活跃的一半，防止被伪造 IP 头撑爆内存
        for k in sorted(self._m, key=lambda x: self._m[x].get("last", 0))[: self.max_keys // 2]:
            self._m.pop(k, None)

    def blocked_for(self, key: str) -> float:
        """还要等多少秒才允许再试；0 = 现在就可以。"""
        now = time.time()
        with self._lock:
            e = self._m.get(key)
            if not e:
                return 0.0
            return max(0.0, float(e.get("until") or 0) - now)

    def fail(self, key: str) -> float:
        """记一次失败，返回该 IP 后续需要等待的秒数。"""
        now = time.time()
        with self._lock:
            e = self._m.setdefault(key, {"fails": 0, "until": 0.0, "last": now})
            e["fails"] += 1
            e["last"] = now
            over = e["fails"] - self.limit
            delay = 0.0
            if over >= 0:
                delay = min(self.max_delay, self.base * (2 ** over))
                e["until"] = now + delay
            self._prune(now)
            return delay

    def success(self, key: str) -> None:
        with self._lock:
            self._m.pop(key, None)


def cookie_header(token: str, max_age: int = COOKIE_MAX_AGE) -> str:
    """构造 Set-Cookie。

    HttpOnly：JS 读不到，防 XSS 窃取。
    Secure：只走 HTTPS（公网站点经 Caddy 终结 TLS，必须加，否则一次
            http 明文请求就能把凭证带走）。
    SameSite=Lax：挡住跨站 POST/iframe，普通导航仍可用。
    """
    return (f"{COOKIE_NAME}={token}; Path=/; Max-Age={max_age}; "
            "HttpOnly; Secure; SameSite=Lax")


def cookie_clear_header() -> str:
    return (f"{COOKIE_NAME}=; Path=/; Max-Age=0; "
            "HttpOnly; Secure; SameSite=Lax")


def parse_cookies(header: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (header or "").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        k, _, v = part.partition("=")
        out[k.strip()] = v.strip()
    return out
