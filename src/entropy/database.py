"""
ENTROPY Database Layer
Async SQLite database for player persistence and audit logging.
"""

import aiosqlite
from datetime import datetime
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from enum import Enum


class PlayerStatus(Enum):
    ALIVE = "ALIVE"
    TERMINATED = "TERMINATED"


@dataclass
class Player:
    id: int
    name: str
    hp: int
    xp: int
    status: PlayerStatus
    source: str
    joined_at: datetime

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> "Player":
        return cls(
            id=row["id"],
            name=row["name"],
            hp=row["hp"],
            xp=row["xp"],
            status=PlayerStatus(row["status"]),
            source=row["source"],
            joined_at=datetime.fromisoformat(row["joined_at"]),
        )


@dataclass
class AuditEntry:
    id: int
    timestamp: datetime
    action: str
    message_content: str

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> "AuditEntry":
        return cls(
            id=row["id"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
            action=row["action"],
            message_content=row["message_content"],
        )


class Database:
    """Async SQLite database manager for ENTROPY."""

    def __init__(self, db_path: str = "entropy.db"):
        self.db_path = db_path
        self._conn: Optional[aiosqlite.Connection] = None

    async def init(self) -> None:
        """Initialize database connection and create tables."""
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._create_tables()

    async def close(self) -> None:
        """Close database connection."""
        if self._conn:
            await self._conn.close()
            self._conn = None

    async def _create_tables(self) -> None:
        """Create database schema."""
        await self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS players (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                hp INTEGER NOT NULL DEFAULT 100,
                xp INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ALIVE',
                source TEXT NOT NULL DEFAULT 'Moltbook',
                joined_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                action TEXT NOT NULL,
                message_content TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_players_status ON players(status);
            CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_log(timestamp);
            """
        )
        await self._conn.commit()

    # ─────────────────────────────────────────────────────────────────────
    # Player Operations
    # ─────────────────────────────────────────────────────────────────────

    async def get_player(self, player_id: int) -> Optional[Player]:
        """Get a player by Discord ID."""
        async with self._conn.execute(
            "SELECT * FROM players WHERE id = ?", (player_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return Player.from_row(row) if row else None

    async def player_exists(self, player_id: int) -> bool:
        """Check if a player exists."""
        async with self._conn.execute(
            "SELECT 1 FROM players WHERE id = ?", (player_id,)
        ) as cursor:
            return await cursor.fetchone() is not None

    async def register_player(
        self,
        player_id: int,
        name: str,
        starting_hp: int = 100,
        source: str = "Moltbook",
    ) -> Player:
        """Register a new player."""
        await self._conn.execute(
            """
            INSERT INTO players (id, name, hp, xp, status, source)
            VALUES (?, ?, ?, 0, 'ALIVE', ?)
            """,
            (player_id, name, starting_hp, source),
        )
        await self._conn.commit()
        return await self.get_player(player_id)

    async def update_player_hp(self, player_id: int, hp_delta: int) -> Optional[int]:
        """Update player HP by delta. Returns new HP."""
        await self._conn.execute(
            "UPDATE players SET hp = hp + ? WHERE id = ? AND status = 'ALIVE'",
            (hp_delta, player_id),
        )
        await self._conn.commit()
        player = await self.get_player(player_id)
        return player.hp if player else None

    async def update_player_xp(self, player_id: int, xp_delta: int) -> Optional[int]:
        """Update player XP by delta. Returns new XP."""
        await self._conn.execute(
            "UPDATE players SET xp = xp + ? WHERE id = ? AND status = 'ALIVE'",
            (xp_delta, player_id),
        )
        await self._conn.commit()
        player = await self.get_player(player_id)
        return player.xp if player else None

    async def terminate_player(self, player_id: int) -> None:
        """Mark a player as TERMINATED."""
        await self._conn.execute(
            "UPDATE players SET status = 'TERMINATED', hp = 0 WHERE id = ?",
            (player_id,),
        )
        await self._conn.commit()

    async def get_alive_players(self) -> List[Player]:
        """Get all ALIVE players."""
        async with self._conn.execute(
            "SELECT * FROM players WHERE status = 'ALIVE' ORDER BY xp DESC"
        ) as cursor:
            rows = await cursor.fetchall()
            return [Player.from_row(row) for row in rows]

    async def get_leaderboard(self, limit: int = 10) -> List[Player]:
        """Get top players by XP."""
        async with self._conn.execute(
            "SELECT * FROM players WHERE status = 'ALIVE' ORDER BY xp DESC, hp DESC LIMIT ?",
            (limit,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [Player.from_row(row) for row in rows]

    async def get_critical_players(self, threshold: int = 15) -> List[Player]:
        """Get players below HP threshold."""
        async with self._conn.execute(
            "SELECT * FROM players WHERE status = 'ALIVE' AND hp <= ? AND hp > 0",
            (threshold,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [Player.from_row(row) for row in rows]

    async def get_dead_players(self) -> List[Player]:
        """Get players with HP <= 0 who are still marked ALIVE."""
        async with self._conn.execute(
            "SELECT * FROM players WHERE status = 'ALIVE' AND hp <= 0"
        ) as cursor:
            rows = await cursor.fetchall()
            return [Player.from_row(row) for row in rows]

    async def decay_all_players(self, amount: int = 1) -> int:
        """Decay HP for all ALIVE players. Returns count affected."""
        cursor = await self._conn.execute(
            "UPDATE players SET hp = hp - ? WHERE status = 'ALIVE'",
            (amount,),
        )
        await self._conn.commit()
        return cursor.rowcount

    async def reward_all_players(self, amount: int = 1) -> int:
        """Reward XP for all ALIVE players. Returns count affected."""
        cursor = await self._conn.execute(
            "UPDATE players SET xp = xp + ? WHERE status = 'ALIVE'",
            (amount,),
        )
        await self._conn.commit()
        return cursor.rowcount

    async def get_player_count(self) -> Dict[str, int]:
        """Get player counts by status."""
        async with self._conn.execute(
            "SELECT status, COUNT(*) as count FROM players GROUP BY status"
        ) as cursor:
            rows = await cursor.fetchall()
            return {row["status"]: row["count"] for row in rows}

    # ─────────────────────────────────────────────────────────────────────
    # Audit Log Operations
    # ─────────────────────────────────────────────────────────────────────

    async def log_action(self, action: str, message_content: str) -> None:
        """Log an action to the audit trail."""
        await self._conn.execute(
            "INSERT INTO audit_log (action, message_content) VALUES (?, ?)",
            (action, message_content[:1000]),  # Truncate to prevent bloat
        )
        await self._conn.commit()

    async def get_recent_logs(self, limit: int = 50) -> List[AuditEntry]:
        """Get recent audit log entries."""
        async with self._conn.execute(
            "SELECT * FROM audit_log ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [AuditEntry.from_row(row) for row in rows]
