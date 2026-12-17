import json
import logging
import time
import uuid

from .config import MODEL
from .conversation import Problem

log = logging.getLogger("uvicorn.error")


class Output:
    def __init__(self, responses):
        self.responses = responses
        self.id = ("resp_" if responses else "chatcmpl-") + uuid.uuid4().hex
        self.created = int(time.time())
        self.mid = "msg_" + uuid.uuid4().hex
        self.seq = 0

    def message(self, text, status):
        return dict(id=self.mid, type="message", role="assistant", status=status,
                    content=[] if text is None else
                    [dict(type="output_text", text=text, annotations=[])])

    def result(self, text=None, status="completed"):
        if self.responses:
            return dict(id=self.id, model=MODEL, object="response", created_at=self.created,
                        status=status, error=None, usage=None, store=False,
                        output=[] if text is None else [self.message(text, status)])
        return dict(id=self.id, model=MODEL, object="chat.completion", created=self.created,
                    choices=[dict(index=0, message=dict(role="assistant", content=text),
                                  finish_reason="stop")])

    def chunk(self, delta, reason=None):
        return dict(id=self.id, model=MODEL, object="chat.completion.chunk",
                    created=self.created, choices=[dict(index=0, delta=delta,
                                                       finish_reason=reason)])

    def event(self, data, name=None):
        prefix = ""
        if name:
            prefix = f"event: {name}\n"
            data.update(type=name, sequence_number=self.seq)
            self.seq += 1
        return prefix + "data: " + json.dumps(data, ensure_ascii=False) + "\n\n"

    async def stream(self, first, source):
        pos = dict(output_index=0, content_index=0, item_id=self.mid)
        parts = []
        if self.responses:
            for name in ("response.created", "response.in_progress"):
                yield self.event(dict(response=self.result(status="in_progress")), name)
            yield self.event(dict(output_index=0, item=self.message(None, "in_progress")),
                             "response.output_item.added")
            yield self.event(dict(**pos, part=dict(type="output_text", text="", annotations=[])),
                             "response.content_part.added")
        else:
            yield self.event(self.chunk({"role": "assistant", "content": ""}))
        try:
            part = first
            while part is not None:
                if self.responses:
                    parts.append(part)
                    yield self.event(dict(**pos, delta=part, logprobs=[]),
                                     "response.output_text.delta")
                else:
                    yield self.event(self.chunk({"content": part}))
                part = await anext(source, None)
        except Problem as exc:
            log.warning("proxy failure %s %s", self.id, exc.code)
            if self.responses:
                failed = self.result(status="failed")
                failed["error"] = exc.error()
                yield self.event(dict(response=failed), "response.failed")
            else:
                yield self.event({"error": exc.error()})
            return

        if self.responses:
            text = "".join(parts)
            result = self.result(text)
            item = result["output"][0]
            yield self.event(dict(**pos, text=text, logprobs=[]), "response.output_text.done")
            yield self.event(dict(**pos, part=item["content"][0]), "response.content_part.done")
            yield self.event(dict(output_index=0, item=item), "response.output_item.done")
            yield self.event(dict(response=result), "response.completed")
        else:
            yield self.event(self.chunk({}, "stop"))
            yield "data: [DONE]\n\n"
