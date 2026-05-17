"""
Pavilion — Cricbuzz Service
Polls the Cricbuzz API on RapidAPI for live match data and ball-by-ball commentary.

Falls back to a rich simulated IPL match when:
  - No live match is available
  - The API key is not configured
  - DEMO_MODE=true is set
  - The API rate limit is hit

The demo match cycles through realistic commentary every 30 seconds,
ensuring the hackathon demo always works regardless of real match schedules.
"""

import os
import asyncio
import logging
import random
from typing import Optional

import httpx

logger = logging.getLogger("pavilion.cricbuzz")

# ── API config ─────────────────────────────────────────────────────────────────
RAPIDAPI_HOST = "cricbuzz-cricket.p.rapidapi.com"
RAPIDAPI_BASE = f"https://{RAPIDAPI_HOST}"
REQUEST_TIMEOUT = 10  # seconds

# ── Demo match data ────────────────────────────────────────────────────────────
# Realistic IPL final scenario — India vs Australia, 2nd innings chase
DEMO_MATCH = {
    "match_id": "demo_ind_aus_final",
    "teams": ["India", "Australia"],
    "venue": "Narendra Modi Stadium, Ahmedabad",
    "format": "ODI",
    "status": "India need 63 runs from 104 balls",
}

DEMO_COMMENTARY = [
    "Good length delivery outside off stump, Kohli drives it crisply through the covers for four!",
    "Short ball from Starc, Kohli pulls it hard but finds deep square leg, just the single.",
    "Full toss from Cummins, Rahul flicks it to mid-wicket for two.",
    "Beautiful in-swinger from Starc, beats the outside edge — very close! Australia appeal but umpire not interested.",
    "Kohli down the track, lofts it over mid-on for a magnificent six! The crowd goes wild!",
    "Dot ball — Bumrah bowls a yorker that Kohli digs out, no run. Excellent pressure delivery.",
    "Wide outside off, Rahul leaves it alone — four wides called by the umpire.",
    "Kohli clips it off his pads through square leg, easy two runs, good running between the wickets.",
    "WICKET! Rahul caught at mid-off! Hazlewood gets his man — he goes for 34. India 164/4.",
    "New batsman Jadeja walks in. Starc steams in — full delivery, Jadeja drives to long-on for one.",
    "FOUR! Kohli's fifty is up! He raises his bat to the roaring crowd — 50 off 52 balls, what an innings!",
    "Leg spin from Zampa, Kohli reads it early and sweeps it fine for two.",
    "Jadeja reverse sweeps Zampa for four! Unorthodox but effective.",
    "Back of a length from Cummins, Kohli rocks back and cuts hard — straight to point, no run.",
    "Another yorker from Starc — Jadeja squeezes it out to third man for a single.",
    "SIX! Jadeja launches Zampa over long-on! Pavilion erupts as India smell victory.",
    "Tight line from Maxwell, Kohli pushes to mid-off, they run hard — two very quick runs.",
    "India need 20 from 24 balls — this is getting tight. Cummins steams in to Kohli.",
    "Edge and four! Kohli goes for the drive outside off, gets a thick outside edge past gully.",
    "INDIA WIN! Kohli smashes the winning boundary through the covers — India win by 5 wickets!",
]

DEMO_STATS_SEQUENCE = [
    {"runs": 124, "wickets": 2, "overs": 22.0, "crr": 5.64, "rrr": 7.12, "overs_remaining": 28.0, "target": 250},
    {"runs": 142, "wickets": 3, "overs": 26.0, "crr": 5.46, "rrr": 7.58, "overs_remaining": 24.0, "target": 250},
    {"runs": 159, "wickets": 3, "overs": 29.0, "crr": 5.48, "rrr": 8.43, "overs_remaining": 21.0, "target": 250},
    {"runs": 172, "wickets": 4, "overs": 32.4, "crr": 5.26, "rrr": 8.99, "overs_remaining": 17.2, "target": 250},
    {"runs": 191, "wickets": 4, "overs": 36.0, "crr": 5.31, "rrr": 9.43, "overs_remaining": 14.0, "target": 250},
    {"runs": 214, "wickets": 4, "overs": 40.0, "crr": 5.35, "rrr": 9.00, "overs_remaining": 10.0, "target": 250},
    {"runs": 231, "wickets": 4, "overs": 44.0, "crr": 5.25, "rrr": 9.50, "overs_remaining": 6.0, "target": 250},
    {"runs": 248, "wickets": 5, "overs": 47.0, "crr": 5.28, "rrr": 6.00, "overs_remaining": 3.0, "target": 250},
]

_demo_commentary_index = 0
_demo_stats_index = 0


class CricbuzzService:
    """
    Service layer for Cricbuzz RapidAPI integration.

    Polls for live match data every 30 seconds (called by the background loop
    in main.py). Returns structured match data including commentary lines
    and match statistics.

    Automatically falls back to demo mode when the API is unavailable.
    """

    def __init__(self):
        self.api_key = os.getenv("CRICBUZZ_RAPIDAPI_KEY", "")
        self.demo_mode = (
            os.getenv("DEMO_MODE", "false").lower() == "true"
            or not self.api_key
        )
        if self.demo_mode:
            logger.info("🏏 CricbuzzService running in DEMO mode")
        else:
            logger.info("🏏 CricbuzzService connected to Cricbuzz RapidAPI")

    async def get_live_match_data(self) -> Optional[dict]:
        """
        Returns the current live match data including latest commentary.
        Falls back to demo data if the API is unavailable.
        """
        if self.demo_mode:
            return self._get_demo_match_data()

        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                # Step 1: Get list of live matches
                matches_resp = await client.get(
                    f"{RAPIDAPI_BASE}/matches/v1/live",
                    headers={
                        "X-RapidAPI-Key": self.api_key,
                        "X-RapidAPI-Host": RAPIDAPI_HOST,
                    },
                )
                matches_resp.raise_for_status()
                matches_data = matches_resp.json()

                live_matches = matches_data.get("typeMatches", [])
                if not live_matches:
                    logger.info("No live matches found — switching to demo mode")
                    return self._get_demo_match_data()

                # Pick the first live international or T20 match
                match_id = self._pick_best_match(live_matches)
                if not match_id:
                    return self._get_demo_match_data()

                # Step 2: Get commentary for the selected match
                commentary_resp = await client.get(
                    f"{RAPIDAPI_BASE}/mcenter/v1/{match_id}/comm",
                    headers={
                        "X-RapidAPI-Key": self.api_key,
                        "X-RapidAPI-Host": RAPIDAPI_HOST,
                    },
                )
                commentary_resp.raise_for_status()
                comm_data = commentary_resp.json()

                # Step 3: Get match stats
                stats = await self._fetch_match_stats(client, match_id)

                return self._parse_match_response(match_id, comm_data, stats)

        except httpx.HTTPStatusError as e:
            logger.error(f"Cricbuzz API HTTP error {e.response.status_code}: {e}")
            return self._get_demo_match_data()
        except httpx.RequestError as e:
            logger.error(f"Cricbuzz API request error: {e}")
            return self._get_demo_match_data()
        except Exception as e:
            logger.error(f"Cricbuzz service unexpected error: {e}")
            return self._get_demo_match_data()

    async def get_latest_commentary_line(self, match_id: str = "demo") -> str:
        """Returns just the latest single commentary line for a match."""
        if match_id == "demo" or self.demo_mode:
            return self._next_demo_commentary()

        data = await self.get_live_match_data()
        if data and data.get("commentary"):
            return data["commentary"][0]
        return self._next_demo_commentary()

    async def get_match_stats(self, match_id: str = "demo") -> dict:
        """Returns current match statistics for the pressure index calculation."""
        if match_id == "demo" or self.demo_mode:
            return self._next_demo_stats()

        data = await self.get_live_match_data()
        if data and data.get("stats"):
            return data["stats"]
        return self._next_demo_stats()

    # ── Private helpers ────────────────────────────────────────────────────────

    def _pick_best_match(self, type_matches: list) -> Optional[str]:
        """
        Picks the best live match to follow.
        Preference: International > IPL > other T20s
        """
        priority_types = ["International", "League", "Domestic"]
        for match_type in type_matches:
            category = match_type.get("matchType", "")
            if any(p in category for p in priority_types):
                series_list = match_type.get("seriesMatches", [])
                for series in series_list:
                    series_data = series.get("seriesAdWrapper", {})
                    matches = series_data.get("matches", [])
                    for match in matches:
                        match_info = match.get("matchInfo", {})
                        if match_info.get("state") == "In Progress":
                            return str(match_info.get("matchId"))
        return None

    async def _fetch_match_stats(self, client: httpx.AsyncClient, match_id: str) -> dict:
        """Fetches live scorecard stats for pressure index calculation."""
        try:
            resp = await client.get(
                f"{RAPIDAPI_BASE}/mcenter/v1/{match_id}/hscard",
                headers={
                    "X-RapidAPI-Key": self.api_key,
                    "X-RapidAPI-Host": RAPIDAPI_HOST,
                },
            )
            resp.raise_for_status()
            return self._parse_stats(resp.json())
        except Exception as e:
            logger.warning(f"Could not fetch match stats: {e}")
            return self._next_demo_stats()

    def _parse_match_response(self, match_id: str, comm_data: dict, stats: dict) -> dict:
        """Parses raw Cricbuzz API response into Pavilion's internal format."""
        commentary_items = comm_data.get("commentaryList", [])
        commentary_lines = [
            item.get("commText", "").strip()
            for item in commentary_items
            if item.get("commText", "").strip()
        ]

        match_header = comm_data.get("matchHeader", {})
        teams = [
            match_header.get("team1", {}).get("name", "Team A"),
            match_header.get("team2", {}).get("name", "Team B"),
        ]

        return {
            "match_id": match_id,
            "teams": teams,
            "score": match_header.get("status", ""),
            "commentary": commentary_lines[:10],  # Latest 10 lines
            "stats": stats,
            "over_complete": stats.get("over_complete", False),
            "is_demo": False,
        }

    def _parse_stats(self, scorecard: dict) -> dict:
        """Extracts pressure-relevant stats from the Cricbuzz scorecard."""
        try:
            innings = scorecard.get("scoreCard", [])
            if not innings:
                return self._next_demo_stats()

            # Get the current batting innings (last in list)
            current = innings[-1]
            score_details = current.get("scoreDetails", {})

            runs = score_details.get("runs", 0)
            wickets = score_details.get("wickets", 0)
            overs = float(score_details.get("overs", 0))

            # Try to get target from match header
            target = scorecard.get("matchHeader", {}).get("result", {}).get("winningMargin", 0)

            crr = runs / max(overs, 1)
            overs_remaining = max(0, 50 - overs)  # ODI default
            rrr = max(0, (target - runs) / max(overs_remaining / 6, 1)) if target > 0 else 0

            return {
                "runs": int(runs),
                "wickets": int(wickets),
                "overs": round(overs, 1),
                "crr": round(crr, 2),
                "rrr": round(rrr, 2),
                "overs_remaining": round(overs_remaining, 1),
                "target": int(target),
                "over_complete": str(overs).endswith(".0"),
            }
        except Exception as e:
            logger.warning(f"Stats parse error: {e}")
            return self._next_demo_stats()

    # ── Demo data generators ───────────────────────────────────────────────────

    def _get_demo_match_data(self) -> dict:
        """Returns a full demo match data object."""
        return {
            **DEMO_MATCH,
            "commentary": [self._next_demo_commentary()],
            "stats": self._next_demo_stats(),
            "over_complete": random.random() > 0.8,  # ~20% chance per poll
            "is_demo": True,
            "score": "IND 187/3 (32.4 ov) | Target: 250",
            "batters": [
                {"name": "Virat Kohli", "runs": 78, "balls": 82, "fours": 8, "sixes": 2},
                {"name": "KL Rahul", "runs": 34, "balls": 41, "fours": 3, "sixes": 0},
            ],
            "bowler": {
                "name": "Mitchell Starc",
                "overs": "6.4",
                "wickets": 2,
                "runs": 41,
                "economy": 6.15,
            },
        }

    def _next_demo_commentary(self) -> str:
        """Returns the next commentary line from the demo sequence."""
        global _demo_commentary_index
        line = DEMO_COMMENTARY[_demo_commentary_index % len(DEMO_COMMENTARY)]
        _demo_commentary_index += 1
        return line

    def _next_demo_stats(self) -> dict:
        """Returns the next stats snapshot from the demo sequence."""
        global _demo_stats_index
        stats = DEMO_STATS_SEQUENCE[_demo_stats_index % len(DEMO_STATS_SEQUENCE)]
        _demo_stats_index += 1
        return {**stats, "over_complete": True}