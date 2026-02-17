import pytest
import asyncio
import os
from entropy.database import Database, PlayerStatus

@pytest.fixture
async def db():
    test_db_path = "test_entropy.db"
    if os.path.exists(test_db_path):
        os.remove(test_db_path)
    
    database = Database(test_db_path)
    await database.init()
    yield database
    await database.close()
    
    if os.path.exists(test_db_path):
        os.remove(test_db_path)

@pytest.mark.asyncio
async def test_player_registration(db):
    player = await db.register_player(12345, "TestPlayer", 100, "Test")
    assert player.id == 12345
    assert player.name == "TestPlayer"
    assert player.hp == 100
    assert player.status == PlayerStatus.ALIVE

@pytest.mark.asyncio
async def test_update_hp(db):
    await db.register_player(12345, "TestPlayer", 100, "Test")
    new_hp = await db.update_player_hp(12345, -10)
    assert new_hp == 90
    
    player = await db.get_player(12345)
    assert player.hp == 90

@pytest.mark.asyncio
async def test_terminate_player(db):
    await db.register_player(12345, "TestPlayer", 100, "Test")
    await db.terminate_player(12345)
    
    player = await db.get_player(12345)
    assert player.status == PlayerStatus.TERMINATED
    assert player.hp == 0
