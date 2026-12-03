class MediaStream:
    class Flags:
        IGNORE = "ignore"

    def __init__(self, url, video_flags=None):
        self.url = url
        self.video_flags = video_flags
