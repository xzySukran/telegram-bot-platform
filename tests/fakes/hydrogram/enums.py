from enum import Enum


class ChatMemberStatus(Enum):
    OWNER = "owner"
    ADMINISTRATOR = "administrator"
    MEMBER = "member"
