from types import SimpleNamespace


class Message:
    def __init__(self, text, chat_id, user_id=None, chat_type="private", reply_to=None, client=None,
                 message_id=1, **media):
        self.id = message_id
        self.text = text if not media.get("caption_mode") else None
        self.caption = media.pop("caption", None)
        self.chat = SimpleNamespace(id=chat_id, type=chat_type)
        self.from_user = (SimpleNamespace(id=user_id, first_name="Budi", is_bot=False)
                          if user_id is not None else None)
        self.sender_chat = None
        self.reply_to_message = reply_to
        self.entities = media.pop("entities", None)
        self.caption_entities = None
        self.new_chat_members = media.pop("new_chat_members", None)
        self.service = bool(self.new_chat_members)
        self.media_path = media.pop("media_path", None)
        for attr in ("photo", "document", "audio", "voice", "video", "animation", "video_note", "sticker",
                     "forward_from_chat"):
            setattr(self, attr, media.pop(attr, None))
        self.replies = []
        self.deleted = False
        self.edits = []
        self._client = client

    async def reply_text(self, text, quote=None, reply_markup=None, **kwargs):
        self.replies.append((text, reply_markup))
        return Message(text, self.chat.id, message_id=self.id + 500)

    async def edit_text(self, text, reply_markup=None, **kwargs):
        self.edits.append(text)

    async def delete(self):
        self.deleted = True

    async def copy(self, chat_id):
        self._client.actions.append(("copy_from_user", chat_id, self.id))
        return SimpleNamespace(id=self.id + 10000)


class CallbackQuery:
    def __init__(self, data, user_id, message=None):
        self.data = data
        self.from_user = SimpleNamespace(id=user_id)
        self.message = message
        self.answers = []

    async def answer(self, text="", show_alert=False):
        self.answers.append((text, show_alert))


class InlineKeyboardButton:
    def __init__(self, text, callback_data=None, url=None):
        self.text, self.callback_data, self.url = text, callback_data, url


class InlineKeyboardMarkup:
    def __init__(self, inline_keyboard):
        self.inline_keyboard = inline_keyboard


class ChatPermissions:
    def __init__(self, can_send_messages=None, **kwargs):
        self.can_send_messages = can_send_messages
