"""Database query module using SQLite."""

import logging
import os
import aiosqlite

logger = logging.getLogger(__name__)


class DatabaseQuery:
    """Queries a local SQLite database for information."""

    def __init__(self, config: dict):
        self.db_path = config["database"]["path"]

    async def initialize(self):
        """Create the database and default tables if they don't exist."""
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS weather (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    location TEXT NOT NULL,
                    temperature REAL,
                    conditions TEXT,
                    wind_speed REAL,
                    humidity REAL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS sensors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    value REAL,
                    unit TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            # Insert sample data if tables are empty
            cursor = await db.execute("SELECT COUNT(*) FROM weather")
            row = await cursor.fetchone()
            if row[0] == 0:
                await db.execute(
                    "INSERT INTO weather (location, temperature, conditions, wind_speed, humidity) "
                    "VALUES (?, ?, ?, ?, ?)",
                    ("marina", 72.5, "partly cloudy", 8.3, 65.0),
                )
                await db.execute(
                    "INSERT INTO weather (location, temperature, conditions, wind_speed, humidity) "
                    "VALUES (?, ?, ?, ?, ?)",
                    ("downtown", 74.1, "sunny", 5.1, 58.0),
                )
            await db.commit()
        logger.info("Database initialized at %s", self.db_path)

    async def execute(self, query_type: str, target: str) -> str:
        """Execute a database query and return a human-readable result."""
        if query_type == "weather":
            return await self._query_weather(target)
        elif query_type in ("query", "lookup", "search", "find"):
            return await self._search(target)
        else:
            return f"Unknown query type: {query_type}"

    async def _query_weather(self, location: str) -> str:
        """Get weather data for a location."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM weather WHERE LOWER(location) = LOWER(?) "
                "ORDER BY updated_at DESC LIMIT 1",
                (location,),
            )
            row = await cursor.fetchone()
            if row is None:
                return f"No weather data found for {location}."
            return (
                f"Weather at {row['location']}: {row['temperature']}°F, "
                f"{row['conditions']}, wind {row['wind_speed']} mph, "
                f"humidity {row['humidity']}%."
            )

    async def _search(self, target: str) -> str:
        """Search notes and sensors for a keyword."""
        results = []
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT title, content FROM notes WHERE title LIKE ? OR content LIKE ? LIMIT 5",
                (f"%{target}%", f"%{target}%"),
            )
            rows = await cursor.fetchall()
            for row in rows:
                results.append(f"Note: {row['title']} - {row['content']}")

            cursor = await db.execute(
                "SELECT name, value, unit FROM sensors WHERE name LIKE ? LIMIT 5",
                (f"%{target}%",),
            )
            rows = await cursor.fetchall()
            for row in rows:
                results.append(f"Sensor {row['name']}: {row['value']} {row['unit']}")

        if not results:
            return f"No results found for '{target}'."
        return " | ".join(results)
