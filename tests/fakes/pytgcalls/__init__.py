"""py-tgcalls tiruan (gaya 2.x)."""
from . import filters, types  # noqa: F401

INSTANCES = []


class PyTgCalls:
    def __init__(self, client):
        self.client = client
        self.calls = []
        self.handler = None
        INSTANCES.append(self)

    def on_update(self, flt=None):
        def deco(func):
            self.handler = func
            return func
        return deco

    async def start(self):
        self.calls.append(("start",))

    async def play(self, chat_id, stream):
        self.calls.append(("play", chat_id, stream.url))

    async def pause(self, chat_id):
        self.calls.append(("pause", chat_id))

    async def resume(self, chat_id):
        self.calls.append(("resume", chat_id))

    async def leave_call(self, chat_id):
        self.calls.append(("leave", chat_id))

    async def change_volume_call(self, chat_id, volume):
        self.calls.append(("volume", chat_id, volume))

    async def end_stream(self, chat_id):
        """Bantuan tes: picu event lagu selesai."""
        from types import SimpleNamespace
        await self.handler(self, SimpleNamespace(chat_id=chat_id))
