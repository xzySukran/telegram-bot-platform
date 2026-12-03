import re


class Filter:
    def __init__(self, func):
        self.func = func

    async def __call__(self, client, update):
        return bool(self.func(self, client, update))

    def __and__(self, other):
        async def both(client, update):
            return await self(client, update) and await other(client, update)
        return _Async(both)

    def __or__(self, other):
        async def either(client, update):
            return await self(client, update) or await other(client, update)
        return _Async(either)

    def __invert__(self):
        async def negate(client, update):
            return not await self(client, update)
        return _Async(negate)


class _Async(Filter):
    def __init__(self, coro_func):
        self.coro_func = coro_func

    async def __call__(self, client, update):
        return await self.coro_func(client, update)


def create(func):
    return Filter(lambda flt, client, update: func(flt, client, update))


def command(commands):
    names = [commands] if isinstance(commands, str) else list(commands)

    def check(_, __, message):
        text = getattr(message, "text", None) or getattr(message, "caption", None) or ""
        if not text.startswith("/"):
            return False
        word = text[1:].split()[0].split("@")[0].lower()
        return word in names
    return Filter(check)


def regex(pattern):
    rx = re.compile(pattern)
    return Filter(lambda _, __, update: bool(rx.search(getattr(update, "data", "") or "")))


def _attr(name):
    return Filter(lambda _, __, m: bool(getattr(m, name, None)))


private = Filter(lambda _, __, m: getattr(getattr(m, "chat", None), "type", "") == "private")
group = Filter(lambda _, __, m: getattr(getattr(m, "chat", None), "type", "") in {"group", "supergroup"})
service = _attr("service")
new_chat_members = _attr("new_chat_members")
photo = _attr("photo")
document = _attr("document")
audio = _attr("audio")
voice = _attr("voice")
video = _attr("video")
animation = _attr("animation")
video_note = _attr("video_note")
sticker = _attr("sticker")
