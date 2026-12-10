"""Chat about a transcription: context loading and history rules; the model is behind ChatPort."""
from backend.src.domain.entities import ConversationMessage
from backend.src.domain.exceptions import InvalidRequestError

# Older turns are dropped: each one is paid again on every message.
MAX_HISTORY_MESSAGES = 10


class ChatService:
    def __init__(self, chat, history):
        self.chat = chat
        self.history = history

    def stream(self, owner, job_id, message, history, include_transcription=False):
        if not message:
            raise InvalidRequestError("message is required")
        record = self.history.get(owner, job_id)
        summaries = dict(record.summaries or {})
        if not summaries and record.summary_output:
            summaries = {record.mode: record.summary_output}
        # Summaries are the compact context; the full text goes in only on demand or when nothing else exists.
        transcription = (record.transcription_text or "") if include_transcription or not summaries else ""
        # The last history entry is the current message, which is sent separately.
        previous = [ConversationMessage(h["role"], h["content"]) for h in (history or [])[:-1]]
        return self.chat.stream(message, transcription, summaries, previous[-MAX_HISTORY_MESSAGES:])
