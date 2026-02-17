"""
ENTROPY Engine
Background task manager for HP decay, XP rewards, death handling, and live dashboard.
"""

import asyncio
from datetime import datetime
from typing import TYPE_CHECKING, Optional, Callable, Awaitable
from rich.console import Console
from rich.table import Table
from rich.live import Live
from rich.panel import Panel
from rich.layout import Layout
from rich.text import Text

if TYPE_CHECKING:
    from .database import Database, Player


class EntropyEngine:
    """
    The Entropy Engine - manages the simulation's core mechanics.
    
    - Decay: HP decreases over time (cost of existence)
    - Reward: XP increases over time (surviving is winning)
    - Death: Players reaching 0 HP are TERMINATED
    """

    def __init__(
        self,
        db: "Database",
        decay_interval: int = 60,
        decay_amount: int = 1,
        reward_interval: int = 60,
        reward_amount: int = 1,
        on_player_death: Optional[Callable[["Player"], Awaitable[None]]] = None,
        on_player_critical: Optional[Callable[["Player"], Awaitable[None]]] = None,
        critical_threshold: int = 15,
    ):
        self.db = db
        self.decay_interval = decay_interval
        self.decay_amount = decay_amount
        self.reward_interval = reward_interval
        self.reward_amount = reward_amount
        self.on_player_death = on_player_death
        self.on_player_critical = on_player_critical
        self.critical_threshold = critical_threshold
        
        self._running = False
        self._decay_task: Optional[asyncio.Task] = None
        self._reward_task: Optional[asyncio.Task] = None
        self._dashboard_task: Optional[asyncio.Task] = None
        
        self.console = Console()
        self._last_activity: list[str] = []
        self._warned_players: set[int] = set()  # Track who received warnings

    async def start(self) -> None:
        """Start the entropy engine background tasks."""
        if self._running:
            return
        
        self._running = True
        self._decay_task = asyncio.create_task(self._decay_loop())
        self._reward_task = asyncio.create_task(self._reward_loop())
        self._dashboard_task = asyncio.create_task(self._dashboard_loop())
        
        self.log_activity("ENGINE", "Entropy Engine activated. The simulation begins.")

    async def stop(self) -> None:
        """Stop the entropy engine."""
        self._running = False
        
        for task in [self._decay_task, self._reward_task, self._dashboard_task]:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    def log_activity(self, source: str, message: str) -> None:
        """Log an activity for the dashboard."""
        timestamp = datetime.now().strftime("%H:%M:%S")
        entry = f"[{timestamp}] [{source}] {message}"
        self._last_activity.insert(0, entry)
        self._last_activity = self._last_activity[:20]  # Keep last 20

    async def _decay_loop(self) -> None:
        """Periodically decay HP for all alive players."""
        while self._running:
            try:
                await asyncio.sleep(self.decay_interval)
                
                count = await self.db.decay_all_players(self.decay_amount)
                if count > 0:
                    self.log_activity("DECAY", f"-{self.decay_amount} HP to {count} players")
                    await self.db.log_action(
                        "DECAY", f"Applied -{self.decay_amount} HP to {count} players"
                    )
                
                # Check for deaths
                await self._process_deaths()
                
                # Check for critical HP
                await self._process_critical_warnings()
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.log_activity("ERROR", f"Decay loop error: {e}")

    async def _reward_loop(self) -> None:
        """Periodically reward XP for all alive players."""
        while self._running:
            try:
                await asyncio.sleep(self.reward_interval)
                
                count = await self.db.reward_all_players(self.reward_amount)
                if count > 0:
                    self.log_activity("REWARD", f"+{self.reward_amount} XP to {count} players")
                    await self.db.log_action(
                        "REWARD", f"Applied +{self.reward_amount} XP to {count} players"
                    )
                    
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.log_activity("ERROR", f"Reward loop error: {e}")

    async def _process_deaths(self) -> None:
        """Process players who have died."""
        dead_players = await self.db.get_dead_players()
        
        for player in dead_players:
            await self.db.terminate_player(player.id)
            self.log_activity("DEATH", f"☠ {player.name} TERMINATED (Final XP: {player.xp})")
            await self.db.log_action(
                "DEATH", f"Player {player.name} (ID: {player.id}) terminated with {player.xp} XP"
            )
            
            if self.on_player_death:
                try:
                    await self.on_player_death(player)
                except Exception as e:
                    self.log_activity("ERROR", f"Death callback error: {e}")

    async def _process_critical_warnings(self) -> None:
        """Warn players with critically low HP."""
        critical_players = await self.db.get_critical_players(self.critical_threshold)
        
        for player in critical_players:
            if player.id not in self._warned_players:
                self._warned_players.add(player.id)
                self.log_activity("WARNING", f"⚠ {player.name} HP critical: {player.hp}")
                
                if self.on_player_critical:
                    try:
                        await self.on_player_critical(player)
                    except Exception as e:
                        self.log_activity("ERROR", f"Critical callback error: {e}")

    def _build_dashboard(self) -> Layout:
        """Build the rich console dashboard."""
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="activity", size=12),
        )
        
        # Header
        header = Panel(
            Text("E N T R O P Y", style="bold white on red", justify="center"),
            style="red",
        )
        layout["header"].update(header)
        
        # Body - split into players and stats
        layout["body"].split_row(
            Layout(name="players", ratio=2),
            Layout(name="stats", ratio=1),
        )
        
        return layout

    async def _dashboard_loop(self) -> None:
        """Run the live terminal dashboard."""
        with Live(self._build_dashboard(), console=self.console, refresh_per_second=1) as live:
            while self._running:
                try:
                    layout = self._build_dashboard()
                    
                    # Players table
                    players = await self.db.get_leaderboard(15)
                    player_table = Table(
                        title="ACTIVE PLAYERS",
                        show_header=True,
                        header_style="bold white",
                        border_style="dim",
                    )
                    player_table.add_column("RANK", style="dim", width=4)
                    player_table.add_column("NAME", style="cyan", width=20)
                    player_table.add_column("HP", justify="right", width=6)
                    player_table.add_column("XP", justify="right", width=8)
                    player_table.add_column("SOURCE", style="dim", width=10)
                    
                    for i, player in enumerate(players, 1):
                        hp_style = "green"
                        if player.hp <= self.critical_threshold:
                            hp_style = "red bold"
                        elif player.hp <= 50:
                            hp_style = "yellow"
                        
                        player_table.add_row(
                            str(i),
                            player.name[:20],
                            Text(str(player.hp), style=hp_style),
                            str(player.xp),
                            player.source[:10],
                        )
                    
                    layout["players"].update(Panel(player_table, border_style="blue"))
                    
                    # Stats panel
                    counts = await self.db.get_player_count()
                    alive = counts.get("ALIVE", 0)
                    terminated = counts.get("TERMINATED", 0)
                    
                    stats_text = Text()
                    stats_text.append("SIMULATION STATUS\n\n", style="bold white")
                    stats_text.append(f"ALIVE: ", style="dim")
                    stats_text.append(f"{alive}\n", style="green bold")
                    stats_text.append(f"TERMINATED: ", style="dim")
                    stats_text.append(f"{terminated}\n", style="red bold")
                    stats_text.append(f"\nDECAY: ", style="dim")
                    stats_text.append(f"-{self.decay_amount} HP/{self.decay_interval}s\n", style="yellow")
                    stats_text.append(f"REWARD: ", style="dim")
                    stats_text.append(f"+{self.reward_amount} XP/{self.reward_interval}s\n", style="cyan")
                    
                    layout["stats"].update(Panel(stats_text, border_style="magenta"))
                    
                    # Activity log
                    activity_text = Text()
                    for entry in self._last_activity[:10]:
                        if "[DEATH]" in entry:
                            activity_text.append(entry + "\n", style="red")
                        elif "[WARNING]" in entry:
                            activity_text.append(entry + "\n", style="yellow")
                        elif "[REWARD]" in entry:
                            activity_text.append(entry + "\n", style="green")
                        elif "[MESSAGE]" in entry:
                            activity_text.append(entry + "\n", style="cyan")
                        else:
                            activity_text.append(entry + "\n", style="dim")
                    
                    layout["activity"].update(
                        Panel(activity_text, title="ACTIVITY LOG", border_style="dim")
                    )
                    
                    live.update(layout)
                    await asyncio.sleep(1)
                    
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    self.log_activity("ERROR", f"Dashboard error: {e}")
                    await asyncio.sleep(1)
