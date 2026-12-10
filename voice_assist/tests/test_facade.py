# test_facade.py
import asyncio
from core.bootstrap import build_registry
from core.pattern_router import PatternRouter
from core.whitelist import WhitelistStore
from api.facade import FlugelAPI


async def main():
    registry = await build_registry()
    api = FlugelAPI(
        registry=registry,
        router=PatternRouter(),
        whitelist=WhitelistStore("data/whitelist.json"),
        stt_backend="vosk",
        tts_backend="http",
    )

    # route
    dec = api.route("найди котиков")
    print("route:", dec.action, dec.params, dec.confidence)

    # tool
    res = await api.run_tool("file_crud", {"operation": "list", "path": "."})
    print("tool:", res["success"], res.get("error"))

    # llm
    resp = await api.llm_reply("Ты краток", "Скажи 'привет'")
    print("llm:", resp["content"][:60])

    # tts (если TTS_API_URL задан)
    # tts = await api.synthesize("тест")
    # print("tts:", tts["audio_path"])


asyncio.run(main())