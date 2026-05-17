"""
Pavilion — Cloud Pub/Sub Subscriber
Consumes ball events from the 'pavilion-ball-events' topic and routes
each event through the MasterOrchestratorAgent pipeline.

Subscription: projects/{project_id}/subscriptions/pavilion-ball-events-sub

The subscriber runs as a background thread alongside the FastAPI server
on Cloud Run. Each received message is processed asynchronously to avoid
blocking the Pub/Sub ack deadline.

Flow:
    Pub/Sub message received
        → deserialise JSON
        → enrich with user preferences from Firestore
        → hand off to MasterOrchestratorAgent.handle_ball_event()
        → ack message on success / nack on unrecoverable error
"""

import json
import asyncio
import logging
import threading
from typing import Optional, Callable

from google.cloud import pubsub_v1
from google.api_core.exceptions import NotFound, AlreadyExists

logger = logging.getLogger("pavilion.subscriber")

TOPIC_ID = "pavilion-ball-events"
SUBSCRIPTION_ID = "pavilion-ball-events-sub"

# How long to give the orchestrator before nacking the message (seconds)
PROCESSING_DEADLINE = 60


class BallEventSubscriber:
    """
    Cloud Pub/Sub pull subscriber for ball events.

    Runs in a daemon thread so it doesn't block the FastAPI server.
    Each incoming message is dispatched to the orchestrator callback
    via asyncio.run_coroutine_threadsafe() to bridge the sync Pub/Sub
    callback into the async FastAPI event loop.
    """

    def __init__(self, project_id: str, orchestrator_callback: Callable):
        self.project_id = project_id
        self.subscription_path = (
            f"projects/{project_id}/subscriptions/{SUBSCRIPTION_ID}"
        )
        self.topic_path = f"projects/{project_id}/topics/{TOPIC_ID}"
        self.orchestrator_callback = orchestrator_callback
        self._subscriber: Optional[pubsub_v1.SubscriberClient] = None
        self._streaming_pull_future = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None

    def start(self, event_loop: asyncio.AbstractEventLoop):
        """
        Starts the subscriber in a background daemon thread.

        Args:
            event_loop: The running asyncio event loop from FastAPI,
                        used to schedule async orchestrator calls.
        """
        self._loop = event_loop
        self._thread = threading.Thread(
            target=self._run_subscriber,
            daemon=True,
            name="pavilion-pubsub-subscriber",
        )
        self._thread.start()
        logger.info("✅ Pub/Sub subscriber started in background thread")

    def stop(self):
        """Gracefully cancels the streaming pull."""
        if self._streaming_pull_future:
            self._streaming_pull_future.cancel()
            logger.info("👋 Pub/Sub subscriber stopped")

    def _run_subscriber(self):
        """Blocking subscriber loop — runs in its own thread."""
        subscriber = pubsub_v1.SubscriberClient()
        self._subscriber = subscriber

        flow_control = pubsub_v1.types.FlowControl(
            max_messages=5,          # Process up to 5 messages concurrently
            max_lease_duration=PROCESSING_DEADLINE,
        )

        logger.info(f"🔄 Listening on {self.subscription_path}")

        with subscriber:
            self._streaming_pull_future = subscriber.subscribe(
                self.subscription_path,
                callback=self._message_callback,
                flow_control=flow_control,
            )
            try:
                # Block forever — the daemon thread will exit when the
                # main process exits
                self._streaming_pull_future.result()
            except Exception as e:
                logger.error(f"Subscriber stream error: {e}")
                self._streaming_pull_future.cancel()

    def _message_callback(self, message: pubsub_v1.subscriber.message.Message):
        """
        Synchronous callback invoked by the Pub/Sub client for each message.

        Deserialises the event JSON and dispatches to the async orchestrator
        via the FastAPI event loop.
        """
        try:
            event = json.loads(message.data.decode("utf-8"))
            logger.info(
                f"📨 Received ball event "
                f"[match={event.get('match_id')}, type={event.get('event_type')}]"
            )

            # Bridge sync callback → async orchestrator
            if self._loop and self._loop.is_running():
                future = asyncio.run_coroutine_threadsafe(
                    self._process_event(event),
                    self._loop,
                )
                # Wait for processing within the ack deadline
                future.result(timeout=PROCESSING_DEADLINE - 5)

            message.ack()
            logger.debug(f"✅ Acked message {message.message_id}")

        except json.JSONDecodeError as e:
            logger.error(f"Invalid message JSON: {e}")
            message.ack()  # Don't retry malformed messages
        except TimeoutError:
            logger.error("Orchestrator processing timed out — nacking message")
            message.nack()
        except Exception as e:
            logger.error(f"Message processing error: {e}")
            message.nack()  # Will be redelivered by Pub/Sub

    async def _process_event(self, event: dict):
        """
        Async wrapper that calls the orchestrator callback.
        Enriches the event with default user preferences if not present.
        """
        # Default preferences — real app would look these up from Firestore
        # using the user_id stored in the Pub/Sub message attributes
        if "user_preferences" not in event:
            event["user_preferences"] = {
                "expertise_level": "casual",
                "voice_persona": "friend",
            }

        result = await self.orchestrator_callback(event)
        logger.info(
            f"🎯 Orchestrator result: commentary={bool(result.get('commentary'))}, "
            f"pressure={bool(result.get('pressure'))}, "
            f"audio={bool(result.get('audio_url'))}"
        )
        return result

    async def ensure_subscription_exists(self):
        """
        Creates the Pub/Sub subscription if it doesn't already exist.
        Called during app startup.
        """
        try:
            subscriber = pubsub_v1.SubscriberClient()
            with subscriber:
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(
                    None,
                    lambda: subscriber.create_subscription(
                        request={
                            "name": self.subscription_path,
                            "topic": self.topic_path,
                            "ack_deadline_seconds": PROCESSING_DEADLINE,
                            "message_retention_duration": {"seconds": 600},  # 10 min
                        }
                    ),
                )
            logger.info(f"✅ Pub/Sub subscription created: {self.subscription_path}")
        except AlreadyExists:
            logger.info(f"✅ Pub/Sub subscription already exists: {self.subscription_path}")
        except NotFound:
            logger.error(
                "Topic not found when creating subscription. "
                "Run infrastructure/pubsub_setup.py first."
            )
        except Exception as e:
            logger.error(f"Could not create subscription: {e}")