"""
Pavilion — Cloud Pub/Sub Publisher
Publishes ball events from the Cricbuzz poller to the 'ball-events' topic.

Every new commentary line detected by the polling loop is published here
before being consumed by the subscriber and routed through the Orchestrator.

Topic: projects/{project_id}/topics/pavilion-ball-events
"""

import json
import asyncio
import logging
from typing import Optional

from google.cloud import pubsub_v1
from google.api_core.exceptions import NotFound, AlreadyExists

logger = logging.getLogger("pavilion.publisher")

TOPIC_ID = "pavilion-ball-events"


class BallEventPublisher:
    """
    Async-compatible Cloud Pub/Sub publisher for ball events.

    Uses the synchronous Pub/Sub client wrapped in run_in_executor
    to stay non-blocking inside the FastAPI async event loop.
    """

    def __init__(self, project_id: str):
        self.project_id = project_id
        self.topic_path = f"projects/{project_id}/topics/{TOPIC_ID}"
        self._publisher: Optional[pubsub_v1.PublisherClient] = None

    def _get_publisher(self) -> pubsub_v1.PublisherClient:
        if self._publisher is None:
            self._publisher = pubsub_v1.PublisherClient()
        return self._publisher

    async def publish_ball_event(self, event: dict) -> Optional[str]:
        """
        Serialises a ball event dict to JSON and publishes it to Pub/Sub.

        Args:
            event: {
                event_type: str,
                match_id: str,
                commentary: str,
                match_stats: dict,
                over_complete: bool
            }

        Returns:
            The Pub/Sub message ID, or None on failure.
        """
        try:
            publisher = self._get_publisher()
            data = json.dumps(event, ensure_ascii=False).encode("utf-8")

            # Attributes allow server-side filtering by match_id or event_type
            attributes = {
                "match_id": str(event.get("match_id", "unknown")),
                "event_type": str(event.get("event_type", "ball_commentary")),
            }

            loop = asyncio.get_event_loop()
            future = await loop.run_in_executor(
                None,
                lambda: publisher.publish(self.topic_path, data, **attributes),
            )

            # Resolve the future (blocks briefly in executor)
            message_id = await loop.run_in_executor(None, future.result)
            logger.debug(f"📡 Published event to Pub/Sub [msg_id={message_id}]")
            return message_id

        except NotFound:
            logger.error(
                f"Pub/Sub topic not found: {self.topic_path}. "
                "Run infrastructure/pubsub_setup.py to create it."
            )
            return None
        except Exception as e:
            logger.error(f"Pub/Sub publish error: {e}")
            return None

    async def ensure_topic_exists(self):
        """
        Creates the Pub/Sub topic if it doesn't already exist.
        Safe to call on every startup — handles AlreadyExists gracefully.
        """
        try:
            publisher = self._get_publisher()
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                lambda: publisher.create_topic(request={"name": self.topic_path}),
            )
            logger.info(f"✅ Pub/Sub topic created: {self.topic_path}")
        except AlreadyExists:
            logger.info(f"✅ Pub/Sub topic already exists: {self.topic_path}")
        except Exception as e:
            logger.error(f"Could not create Pub/Sub topic: {e}")