from .types import CallbackQuery, Message


class MessageHandler:
    update_type = Message

    def __init__(self, callback, filters=None):
        self.callback, self.filters = callback, filters


class CallbackQueryHandler:
    update_type = CallbackQuery

    def __init__(self, callback, filters=None):
        self.callback, self.filters = callback, filters
