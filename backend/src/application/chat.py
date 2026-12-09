"""Chat about a transcription: validation and history rules; the model is behind ChatPort."""
from backend.src.domain.entities import ConversationMessage
from backend.src.domain.exceptions import InvalidRequestError


class ChatService:
    def __init__(self, chat):
        self.chat = chat

    def stream(self, message, transcription, summaries, history):
        if not message:
            raise InvalidRequestError("message is required")
        # The last history entry is the current message, which is sent separately.
        previous = [ConversationMessage(h["role"], h["content"]) for h in (history or [])[:-1]]
        return self.chat.stream(message, transcription or "", summaries or {}, previous)
