"""Hydrogram tiruan untuk tes: cukup untuk launcher dan handler, tanpa jaringan."""
import shutil
from types import SimpleNamespace

from . import enums, filters, handlers, types  # noqa: F401
from .types import Message

INSTANCES: list["Client"] = []
FAIL_LOGIN: set[str] = set()      # nama client yang login-nya harus gagal
FAIL_SEND: set[str] = set()       # nama client yang tidak bisa kirim ke grup log
MEMBERS: dict[tuple[int, int], str] = {}  # (chat, user) -> status
CHATS: dict[int, SimpleNamespace] = {}


class Client:
    def __init__(self, name, api_id=None, api_hash=None, bot_token=None, session_string=None,
                 in_memory=False, no_updates=False, workdir="."):
        self.name = name
        self.bot_token = bot_token
        self.session_string = session_string
        self.handlers = []
        self.sent = []          # (chat_id, text)
        self.actions = []       # (nama_aksi, args...)
        self.started = False
        self._next_id = 1000
        INSTANCES.append(self)

    def _id(self):
        self._next_id += 1
        return self._next_id

    def add_handler(self, handler, group=0):
        self.handlers.append((group, handler))

    async def start(self):
        if self.name in FAIL_LOGIN:
            raise RuntimeError(f"AUTH_KEY_UNREGISTERED token {self.bot_token}")
        self.started = True

    async def stop(self):
        self.started = False

    async def get_me(self):
        return SimpleNamespace(id=42, username=f"{self.name}_bot".replace("-", "_"), first_name="x")

    async def send_message(self, chat_id, text, **kwargs):
        if self.name in FAIL_SEND:
            raise RuntimeError("CHAT_WRITE_FORBIDDEN")
        self.sent.append((chat_id, text))
        return Message(text, chat_id, client=self, message_id=self._id())

    async def send_document(self, chat_id, document, caption=None, **kwargs):
        self.sent.append((chat_id, f"[dokumen {getattr(document, 'name', '')}] {caption}"))

    async def send_sticker(self, chat_id, sticker, **kwargs):
        self.actions.append(("sticker", chat_id, sticker))
        return Message("", chat_id, client=self, message_id=self._id())

    async def send_voice(self, chat_id, voice, **kwargs):
        self.actions.append(("voice", chat_id, voice))

    async def copy_message(self, chat_id, from_chat_id, message_id, **kwargs):
        self.actions.append(("copy", chat_id, from_chat_id, message_id))
        return Message("", chat_id, client=self, message_id=self._id())

    async def download_media(self, message, file_name=""):
        src = message.media_path
        dst = file_name + src.split("/")[-1] if file_name.endswith("/") else file_name
        shutil.copy(src, dst)
        return dst

    async def delete_messages(self, chat_id, ids):
        self.actions.append(("delete", chat_id, ids))

    async def get_chat(self, chat_id):
        if chat_id in CHATS:
            return CHATS[chat_id]
        return SimpleNamespace(id=chat_id, username=None, invite_link=None,
                               permissions=types.ChatPermissions(can_send_messages=True))

    async def export_chat_invite_link(self, chat_id):
        return f"https://t.me/+invite{abs(chat_id)}"

    async def join_chat(self, link):
        self.actions.append(("join", link))

    async def get_dialogs(self, limit=0):
        self.actions.append(("dialogs", limit))
        for chat in list(CHATS.values())[:limit or None]:
            yield SimpleNamespace(chat=chat)

    async def get_chat_member(self, chat_id, user_id):
        status = MEMBERS.get((chat_id, user_id), "member")
        if status == "absent":
            raise type("UserNotParticipant", (Exception,), {})("USER_NOT_PARTICIPANT")
        return SimpleNamespace(status=SimpleNamespace(value=status))

    async def get_users(self, ref):
        return SimpleNamespace(id=int(ref) if str(ref).lstrip("-").isdigit() else 999, first_name="u", is_bot=False)

    async def restrict_chat_member(self, chat_id, user_id, permissions, until_date=None):
        self.actions.append(("restrict", chat_id, user_id, permissions.can_send_messages, until_date))

    async def ban_chat_member(self, chat_id, user_id, until_date=None):
        self.actions.append(("ban", chat_id, user_id))

    async def unban_chat_member(self, chat_id, user_id):
        self.actions.append(("unban", chat_id, user_id))

    async def dispatch(self, update):
        """Jalankan handler seperti Hydrogram: per grup, berhenti di handler pertama yang cocok."""
        for group in sorted({g for g, _ in self.handlers}):
            for g, handler in self.handlers:
                if g != group or not isinstance(update, handler.update_type):
                    continue
                if handler.filters is None or await handler.filters(self, update):
                    await handler.callback(self, update)
                    break
