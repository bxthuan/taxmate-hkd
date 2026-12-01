"""LLM gia cho unit test (khong mang): tra lan luot cac phan hoi da dinh san, ghi lai input."""


class FakeLLM:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    async def ainvoke(self, messages, config=None):
        self.calls.append(messages)
        r = self.responses.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r
