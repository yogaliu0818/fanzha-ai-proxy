import json

from .config import MODEL


class Problem(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code
        super().__init__(code)

    def error(self):
        return {"message": self.code, "code": self.code,
                "type": "invalid_request_error" if self.status < 500 else "upstream_error"}


def require(ok, code="invalid_input"):
    if not ok:
        raise Problem(400, code)


def text_of(value):
    if isinstance(value, list):
        parts = []
        for part in value:
            require(isinstance(part, dict) and part.get("type") in
                    ("text", "input_text", "output_text") and
                    set(part) == {"type", "text"} and isinstance(part["text"], str),
                    "only_text_supported")
            parts.append(part["text"])
        value = "\n".join(parts)
    require(isinstance(value, str) and value.strip())
    return value


def parse(body, responses):
    require(isinstance(body, dict))
    allowed = {"model", "stream"} | ({"input", "instructions", "store"} if responses
                                     else {"messages"})
    require(not body.keys() - allowed, "unsupported_parameter")
    require(body.get("model", MODEL) == MODEL, "unknown_model")
    require(isinstance(body.get("stream", False), bool))
    require(body.get("store", False) is False, "storage_not_supported")
    items = body.get("input" if responses else "messages")
    if responses and isinstance(items, str):
        items = [{"role": "user", "content": items}]
    require(isinstance(items, list) and 0 < len(items) <= 128)
    turns = []
    if "instructions" in body:
        turns.append({"role": "system", "content": text_of(body["instructions"])})
    for msg in items:
        require(isinstance(msg, dict) and not msg.keys() - {"role", "content", "type"}
                and msg.get("type", "message") == "message"
                and msg.get("role") in ("system", "developer", "user", "assistant"),
                "unsupported_message")
        turns.append({"role": msg["role"], "content": text_of(msg.get("content"))})
    require(turns[-1]["role"] == "user", "last_message_must_be_user")
    # 上游只有一個 query 欄位，保留角色邊界但無法保證指令優先順序。
    query = (turns[0]["content"] if len(turns) == 1 else
             "請依照以下對話脈絡回答最後一則使用者訊息。\n" +
             json.dumps(turns, ensure_ascii=False))
    if len(query) > 32000:
        raise Problem(413, "context_too_long")
    try:
        query.encode()
    except UnicodeError:
        raise Problem(400, "invalid_unicode") from None
    return query, body.get("stream", False)
