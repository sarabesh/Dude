from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel


def make_model(name: str, **kwargs: Any) -> BaseChatModel:
    provider, sep, model = name.partition(":")
    if not sep or not provider or not model:
        raise ValueError(f"model must look like 'provider:model', got {name!r}")
    chat = init_chat_model(model, model_provider=provider, **kwargs)
    if not isinstance(chat, BaseChatModel):
        raise TypeError(f"unexpected chat model type for {name!r}: {type(chat).__name__}")
    return chat
