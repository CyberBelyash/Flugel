import pytest
from modules.file_crud.module import FileCRUD, SandboxConfig
from pathlib import Path

@pytest.fixture
def crud(tmp_path):
    return FileCRUD(SandboxConfig(allowed_roots=[tmp_path]))

def test_write_read_roundtrip(crud, tmp_path):
    res = crud.execute({"operation": "write", "path": "test.txt", "content": "hello"})
    assert res.success
    res = crud.execute({"operation": "read", "path": "test.txt"})
    assert res.data["content"] == "hello"

def test_sandbox_blocks_escape(crud):
    res = crud.execute({"operation": "read", "path": "../../etc/passwd"})
    assert not res.success
    assert "Доступ запрещён" in res.error

def test_delete_requires_confirmation(crud):
    crud.execute({"operation": "write", "path": "temp.txt", "content": "x"})
    res = crud.execute({"operation": "delete", "path": "temp.txt"})
    assert res.requires_confirmation
    # подтверждаем
    res2 = crud.execute({"operation": "confirm", "confirmation_token": res.confirmation_token})
    assert res2.success