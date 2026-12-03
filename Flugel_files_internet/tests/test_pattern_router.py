from router.pattern_router import PatternRouter

def test_router_matches_open_file():
    router = PatternRouter()
    d = router.route("открой файл отчёт.txt")
    assert d.action == "file_crud"
    assert d.params["operation"] == "open"
    assert d.source == "pattern"